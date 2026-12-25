# klipper-mesh-correction

[![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue)](LICENSE)
[![Klipper extra](https://img.shields.io/badge/Klipper-extra-b12f36)](https://www.klipper3d.org/)
![Tested with Cartographer V3 and V4](https://img.shields.io/badge/tested%20with-Cartographer%20V3%20%7C%20V4-brightgreen)

A Klipper extra that makes an eddy-current **scan** mesh agree with the real bed surface measured by **nozzle contact** (Touch), and sets the mesh level with one Touch at the centre of each print.

It was written for the [Cartographer3D](https://cartographer3d.com/) probe (Scan + Touch). It works with any mesh size, including adaptive meshes.

- **`MESH_CORRECTION_MEASURE`** touches a grid of points once and compares them with the scan mesh. It then fits a smooth correction surface: a polynomial in X and Y.
- **`MESH_CORRECTION_APPLY`** adds that surface to every new scan mesh, so the mesh gets the *shape* of the real bed.
- **`MESH_CORRECTION_APPLY ZERO=OBJECTS`** also touches the centre of the objects being printed and shifts the corrected mesh to match. This gives the right *level* exactly where the print is.

> Status: in use on one Voron Trident 350 (Cartographer V3, plugin 1.11.0, Klipper v0.14.0). The correction map has been in daily use since mid-December 2026. Adaptive mesh with `ZERO=OBJECTS` was verified in real prints on 22 December 2026, at two different spots on the bed (centre shifts −0.011 and −0.016 mm). On 25 December 2026 it was also verified with a **Cartographer V4** in two six-part first-layer prints (centre shifts −0.008 and +0.016 mm), using the experimental forks described under [Cartographer V4 and experimental Touch firmware](#cartographer-v4-and-experimental-touch-firmware). Treat other machines as untested and verify your first layers. Issues and reports from other machines are welcome.

---

## Contents

1. [Why](#why)
2. [How it works](#how-it-works)
3. [Requirements](#requirements)
4. [Installation](#installation)
5. [Moonraker update manager](#moonraker-update-manager)
6. [Configuration](#configuration)
7. [Measuring the correction map](#measuring-the-correction-map)
8. [Using it in PRINT_START](#using-it-in-print_start)
9. [Adaptive mesh and Touch at the print centre](#adaptive-mesh-and-touch-at-the-print-centre)
10. [Commands reference](#commands-reference)
11. [Checking that it works](#checking-that-it-works)
12. [Troubleshooting](#troubleshooting)
13. [Rolling back and uninstalling](#rolling-back-and-uninstalling)
14. [Limitations](#limitations)
15. [Versioning](#versioning)
16. [License](#license)

---

## Why

An eddy-current probe measures the distance to the metal under the build plate, not the top of the plate. On the machine this was developed on, Scan read the plate with a **fixed, position-dependent error**. The error was up to +0.09 mm at the rear left and −0.03 mm at the centre right, and it varied in both X and Y. The first layer was too thin at the back and too thick elsewhere, and no single Z offset fixed both.

The usual tools did not help:

- **Axis twist compensation** corrects one line per axis. It cannot describe an error that varies across the whole bed.
- **Touch-only meshing** measures the real surface, but it is slow and wears the plate.
- **A per-row Z offset in the slicer** fixes one layout, not the bed.

This module measures the difference **Touch − Scan** once on a grid and stores it as a few numbers. It then adds the difference to every scan mesh. Scan stays fast and Touch defines the truth.

On the development machine, an 8×8 grid with a degree-3 fit left a residual of 0.013 mm rms (0.032 mm max). Six parts placed front and back printed evenly at the same Z (0.20 mm first layer) with no per-row adjustment.

## How it works

1. **Touch home** (`CARTOGRAPHER_TOUCH_HOME`) at the zero reference point sets the true Z0 with the nozzle.
2. **Scan mesh** (`BED_MESH_CALIBRATE`). Cartographer normalises the mesh so that it is 0 at `zero_reference_position`.
3. **Correction:** for every mesh point at (X, Y) the module adds

   ```
   c(X, Y) = S(X, Y) − S(zero_point)
   S(X, Y) = Σ a_ij · u^i · v^j     (i + j ≤ degree)
   u = (X − center_x) / scale,  v = (Y − center_y) / scale
   ```

   The surface is relative to `zero_point`, so the Touch Z0 is never changed by the map. Outside `x_range`/`y_range` the value at the nearest edge is used.
4. **Optional level from Touch** (`ZERO=OBJECTS`). The module finds the centre of the bounding box of all objects from `EXCLUDE_OBJECT_DEFINE`. It touches there and compares the result with the corrected mesh at that point. The whole mesh is then shifted by the difference. The shape still comes from the map; only the level changes. If the difference is larger than `max_shift`, the heaters are turned off and the print stops.

The coefficients `a_ij` come from `MESH_CORRECTION_MEASURE`:

1. It touches the zero point, then an `N×M` grid over `x_range`×`y_range`, then the zero point again.
2. It computes `(Touch − Touch_zero) − (Scan − Scan_zero)` at each grid point.
3. It fits the polynomial by least squares.
4. It shows both tables, the zero point drift and the fit residual.
5. It stages the result for `SAVE_CONFIG`.

## Requirements

**Hardware**

| | Required | Notes |
|---|---|---|
| Probe | Cartographer3D with **Touch** (V3 tested; V4 tested with experimental firmware only) | Scan for the mesh, Touch for the map and the centre touch |
| Build plate | Steel sheet the probe can read | The coil must stay fully over steel, so keep the mesh away from the plate edges |
| Nozzle cleaning | Strongly recommended (brush and a `CLEAN_NOZZLE`-style macro) | Plastic on the nozzle makes Touch read high |
| Printer | Any Klipper printer with a mesh | Developed on a Voron Trident 350; nothing in the code depends on kinematics |

**Software**

| | Version | Notes |
|---|---|---|
| Klipper | tested v0.14.0 | Uses `bed_mesh` and, for `ZERO=OBJECTS`, `exclude_object` |
| Cartographer3D plugin | tested 1.11.0 (the Python plugin, `cartographer3d-plugin`), and a 1.12.0 beta fork with V4 | Provides `CARTOGRAPHER_TOUCH_HOME`, `CARTOGRAPHER_TOUCH_PROBE`, adaptive scan meshes |
| numpy | in `~/klippy-env` | Only for `MESH_CORRECTION_MEASURE`. Usually installed already by the Cartographer plugin |
| Moonraker | optional | For the update manager and object processing |
| Slicer | optional | Must label objects (Klipper `EXCLUDE_OBJECT_DEFINE`) to use `ZERO=OBJECTS`. OrcaSlicer: *Process → Others → Exclude objects*; PrusaSlicer/SuperSlicer: *Print Settings → Output options → Label objects: Firmware-specific* |

Kalico and other probes have not been tested. For another contact probe, see `touch_command` and `touch_result` under [Configuration](#configuration).

## Installation

On the printer host:

```bash
cd ~
git clone https://github.com/c-mholm/klipper-mesh-correction.git
cd klipper-mesh-correction
./install.sh
```

`install.sh` does three things:

- Links `mesh_correction.py` into `~/klipper/klippy/extras/`. Pass another path if Klipper lives elsewhere, for example `./install.sh ~/kalico`.
- Adds the link to Klipper's `.git/info/exclude`. Moonraker then does not report Klipper as "dirty", and Klipper updates leave the link alone.
- Warns if numpy is missing in `~/klippy-env`.

Then set up the configuration. The easiest way is to copy the example to your config folder and include the copy:

```bash
cp ~/klipper-mesh-correction/examples/mesh_correction.cfg ~/printer_data/config/mesh_correction.cfg
```

Add `[include mesh_correction.cfg]` to `printer.cfg` and adapt the values marked `ADAPT` in the copy (see [Configuration](#configuration)). You can also paste the sections into `printer.cfg` instead.

> Do **not** include `~/klipper-mesh-correction/examples/mesh_correction.cfg` directly. That file belongs to the repository and is replaced on every update, so your values would be lost.

Restart Klipper with:

```bash
sudo systemctl restart klipper
```

A plain `RESTART` from the console does **not** reload Python modules. Use the service restart after installing or updating.

## Moonraker update manager

Add to `moonraker.conf`:

```ini
[update_manager mesh_correction]
type: git_repo
path: ~/klipper-mesh-correction
origin: https://github.com/c-mholm/klipper-mesh-correction.git
primary_branch: main
managed_services: klipper
```

Mainsail and Fluidd will then offer updates. `managed_services: klipper` restarts the Klipper service after an update, so the new code is loaded. Your map is stored in `printer.cfg`, so it is not touched by updates.

## Configuration

A complete commented example is in [examples/mesh_correction.cfg](examples/mesh_correction.cfg); use a copy in your config folder, not the file itself (see [Installation](#installation)). The measured map (`degree`, `coefficients`) is always written to the `SAVE_CONFIG` block at the end of `printer.cfg`, wherever the section lives. A minimal section:

```ini
[mesh_correction]
x_range: 35, 340
y_range: 25, 304
clean_macro: CLEAN_NOZZLE
```

| Option | Default | Meaning |
|---|---|---|
| `x_range`, `y_range` | required | Nozzle X/Y area measured by Touch. Outside it, the edge value is used |
| `zero_point` | `[bed_mesh] zero_reference_position` | Where the correction is 0. Must be the Touch home point |
| `center` | middle of the ranges | Normalisation centre of the polynomial |
| `scale` | half of the larger range span | Normalisation scale of the polynomial |
| `measure_grid` | `8, 8` | Touch points in X, Y for `MESH_CORRECTION_MEASURE` |
| `measure_degree` | `3` | Polynomial degree fitted (1–4) |
| `max_shift` | `0.1` | mm; `ZERO=OBJECTS` stops the print above this |
| `clean_macro` | empty | Macro run before every grid touch |
| `touch_command` | `CARTOGRAPHER_TOUCH_PROBE` | G-code that performs one Touch at the current XY |
| `touch_result` | `cartographer:touch.last_z_result` | Where to read the result: `object:key.subkey` from that object's status |
| `degree`, `coefficients` | written by `SAVE_CONFIG` | The stored map. Do not edit by hand |

### Choosing x_range and y_range for your bed

These are the most important values. They must satisfy all three conditions below.

1. **Touch must be allowed there.** Cartographer only touches inside its touch boundaries. These are derived from `[bed_mesh] mesh_min`/`mesh_max` and the probe offset from `[cartographer]`:

   ```
   x from  mesh_min_x − min(x_offset, 0)   to  mesh_max_x − max(x_offset, 0)
   y from  mesh_min_y − min(y_offset, 0)   to  mesh_max_y − max(y_offset, 0)
   ```

2. **The nozzle must be over the plate**, with a few mm to spare from the edge.
3. **The scan mesh must cover the area.** A full (non-adaptive) mesh must reach every grid point. `MESH_CORRECTION_MEASURE` refuses to run otherwise.

Choose a range a few mm inside the touch boundaries. The grid points include the corners of the range.

**Worked example (Trident 350, the development machine).** The plate lies at X10–362, Y−9–345 in machine coordinates, and the probe offset is `x_offset: 0`, `y_offset: 23`. The mesh is kept with the coil 18 mm inside the plate edge: `mesh_min: 28, 23`, `mesh_max: 344, 327`. Touch boundaries are then X28–344 and Y23–304 (327 − 23). The chosen values are `x_range: 35, 340` and `y_range: 25, 304`.

**Sketch for other sizes.** Start from your own `[bed_mesh]` and offsets. Do not copy these numbers.

| Bed | Typical mesh | Probe offset | Touch boundaries | Suggested ranges |
|---|---|---|---|---|
| 250 | 25,25 – 225,225 | 0, +20 | X25–225, Y25–205 | `x_range: 30, 220` `y_range: 30, 200` |
| 300 | 30,30 – 270,270 | 0, +20 | X30–270, Y30–250 | `x_range: 35, 265` `y_range: 35, 245` |
| 350 | 30,30 – 320,320 | 0, +20 | X30–320, Y30–300 | `x_range: 35, 315` `y_range: 35, 295` |

### zero_point

Leave it out. Cartographer touches at `[bed_mesh] zero_reference_position` during `CARTOGRAPHER_TOUCH_HOME`. It also normalises scan meshes to that point, and the module uses the same point by default. If you set `zero_point`, it must equal `zero_reference_position`. It should also lie inside `x_range`/`y_range`.

### measure_grid and measure_degree

| Degree | Terms | Minimum points | Use when |
|---|---|---|---|
| 1 | 3 | 6 | Pure tilt (rarely enough) |
| 2 | 6 | 12 | Gentle bow and tilt |
| 3 | 10 | 20 | Typical; recommended |
| 4 | 15 | 30 | Complex error, with at least a 7×7 grid |

The module refuses grids with fewer than twice as many points as terms. Each touch takes roughly 15–25 s including the cleaning macro, so an 8×8 grid takes about 20–30 minutes.

Higher is not automatically better. Compare the fit residual between degrees. If degree 4 is not clearly better than degree 3, keep degree 3.

### center and scale

These only normalise the polynomial so that the numbers stay well conditioned. The defaults are fine. **Do not change them after measuring a map**: the coefficients are only valid for the `center`/`scale` they were measured with. If you change them, measure again.

### max_shift

This is the safety limit for `ZERO=OBJECTS`. Normal shifts are a few hundredths of a mm. Anything beyond 0.1 mm means something is wrong: plastic on the nozzle, debris on the plate, a new plate, or a stale map. The module then turns the heaters off and stops instead of printing a bad first layer.

### Other contact probes

`touch_command` must be a G-code command that probes once at the current XY with the nozzle. `touch_result` must point to a status field that holds the resulting Z in the same frame as the Touch home. As an example, `probe:last_z_result` reads Klipper's generic `[probe]` status. This path is untested. Verify it with `MESH_CORRECTION_SHOW` and a careful first measurement.

### Cartographer V4 and experimental Touch firmware

This module works with the official Cartographer firmware and plugin and does not need anything else. The V4 on the development machine runs two **experimental, unofficial** forks with a different Touch detector and extra travel limits: [firmware](https://github.com/c-mholm/MCU-Firmware---Based-on-Klipper) and [plugin](https://github.com/c-mholm/cartographer3d-plugin). Read the warnings there first. The V4 has not been tested here with the official firmware.

With those forks, Touch must start within scan range, about 3 mm above the bed. Go down before every touch:

```ini
[mesh_correction]
touch_command:
    G1 Z3 F600
    CARTOGRAPHER_TOUCH_PROBE
```

Do the same before `CARTOGRAPHER_TOUCH_HOME` in `PRINT_START` and `MESH_CORRECTION_CALIBRATE`: move to the zero reference point, then `G1 Z3 F600`. Z must already be homed.

The map belongs to one probe. Measure it again after changing between V3 and V4.

## Measuring the correction map

Measure again whenever the plate, its side, the bed or the probe mounting changes. Also measure again if scan settings that affect the mesh change, such as axis twist compensation, scan height or temperature compensation. The map describes whatever the scan gets wrong *with the settings used while measuring*.

1. Add `[gcode_macro MESH_CORRECTION_CALIBRATE]` from [examples/mesh_correction.cfg](examples/mesh_correction.cfg) and adapt the lines marked `ADAPT`:
   - bed temperature
   - levelling command
   - mesh bounds
2. Clean the plate, and the nozzle if you have no brush.
3. Run `MESH_CORRECTION_CALIBRATE`. It homes, heats and soaks, levels, touch-homes, runs a **full** scan mesh, then calls `MESH_CORRECTION_MEASURE`.
4. Read the console:
   - **Touch minus scan:** the measured difference.
   - **Fitted correction:** the surface that will be applied.
   - **Zero point drift:** must be ≤ 0.02 mm, otherwise nothing is staged. Let the machine settle longer and retry.
   - **Fit residual:** below about 0.02 mm rms is good.
5. Run `SAVE_CONFIG`. `degree` and `coefficients` are written to the end of `printer.cfg`, and Klipper restarts.

Measure at the temperatures you print at. Thermal state matters more than anything else, so a long heat soak is worth it on enclosed printers.

## Using it in PRINT_START

The order is important: Touch home, then scan mesh, then correction.

```ini
[gcode_macro PRINT_START]
gcode:
    # ... heat bed, wait for chamber, G28, Z_TILT_ADJUST / QGL, G28 Z ...
    CLEAN_NOZZLE
    CARTOGRAPHER_TOUCH_HOME
    BED_MESH_CALIBRATE
    MESH_CORRECTION_APPLY
    # ... heat to printing temperature, purge, print ...
```

Notes:

- Run `MESH_CORRECTION_APPLY` exactly once per mesh. A second call is refused.
- If you call Cartographer's command under another name, for example because an old KAMP `Adaptive_Meshing.cfg` renamed it to `_BED_MESH_CALIBRATE`, either keep that macro or call `BED_MESH_CALIBRATE` directly. Do not wrap `BED_MESH_CALIBRATE` in a macro that drops parameters such as `RUNS`.
- Loading a saved mesh profile and then applying the correction also works. But a fresh scan mesh at print temperature is what the map was measured against.

## Adaptive mesh and Touch at the print centre

```ini
    CLEAN_NOZZLE
    CARTOGRAPHER_TOUCH_HOME
    BED_MESH_CALIBRATE ADAPTIVE=1 ADAPTIVE_MARGIN=10
    MESH_CORRECTION_APPLY ZERO=OBJECTS
```

- **Adaptive mesh** is a Cartographer feature. It scans only the objects' area plus the margin, clamped to `mesh_min`/`mesh_max`, with the same point density. The correction works on any mesh size, because the surface is evaluated at each mesh point's real X/Y.
- **Why the centre Touch helps.** When the print does not cover the zero reference point, Cartographer measures the mesh level there with a single scan reading. `ZERO=OBJECTS` replaces that level with a Touch at the print itself. It also removes the map's small residual at that spot.
- The centre is the middle of the bounding box of all object polygons. It is clamped into `x_range`/`y_range` and, if possible, into the mesh.
- The touch is done without the cleaning macro: the nozzle was cleaned before the Touch home. It costs about 15–30 s per print.
- If the file has no object labels, no extra touch is made and the mesh is used as corrected.
- Objects need to be defined before `PRINT_START` runs. OrcaSlicer writes `EXCLUDE_OBJECT_DEFINE` at the top of the file. With Moonraker's `[file_manager] enable_object_processing: True`, other slicers' files are processed too.

## Commands reference

| Command | Parameters | Effect |
|---|---|---|
| `MESH_CORRECTION_APPLY` | `ZERO=OBJECTS`, `MAX_SHIFT=<mm>` | Adds the map to the active mesh; with `ZERO=OBJECTS` also touches the print centre and shifts the level |
| `MESH_CORRECTION_MEASURE` | `GRID_X=`, `GRID_Y=`, `DEGREE=` | Measures a new map against the active full, uncorrected scan mesh and stages it for `SAVE_CONFIG` |
| `MESH_CORRECTION_SHOW` | `GRID_X=7`, `GRID_Y=7` | Prints the stored map as a table, plus the last centre shift |

Status variables for macros: `printer.mesh_correction.degree`, `printer.mesh_correction.applied` (true if the active mesh is corrected) and `printer.mesh_correction.last_shift` (mm, or none).

## Checking that it works

- The console shows `Mesh correction applied (degree 3): -0.0xx to +0.0xx mm, mesh X..-.. Y..-.. (NxM)` after the mesh.
- With `ZERO=OBJECTS`, it then shows `Touch at print centre X,Y -> mesh level shifted ±0.0xx mm`. Expect a few hundredths. Values that keep growing between prints mean the map is getting stale.
- `klippy.log` has a line `mesh_correction: zero at objects centre ...` with the raw Touch value, the mesh value and the shift.
- The real test is a first layer covering the bed: one part at each corner and one at the centre, with no Z changes between them.

## Troubleshooting

| Message / symptom | Cause and fix |
|---|---|
| `Unknown command MESH_CORRECTION_APPLY` | Module not loaded: check the link in `klippy/extras/`, the `[mesh_correction]` section, and run `sudo systemctl restart klipper` |
| `no active bed mesh` | Run `BED_MESH_CALIBRATE` before `MESH_CORRECTION_APPLY` |
| `already applied to this mesh` | Called twice for the same mesh; remove the second call |
| `the mesh ... does not cover x_range/y_range` | `MESH_CORRECTION_MEASURE` needs a full, non-adaptive scan mesh |
| `zero point moved ... not staged` | The machine was still drifting thermally. Soak longer and retry |
| `no Touch result` | `touch_command`/`touch_result` do not match your probe, or Touch failed |
| `Touch at ... differs ... (limit ...)` | Nozzle or plate dirty, plate changed, or map stale. Clean and retry; if it repeats, measure the map again |
| First layer uniformly too high/low | That is the Touch offset, not the map. Adjust Z on a first layer and save with `Z_OFFSET_APPLY_PROBE` + `SAVE_CONFIG` |
| `Cannot set a positive z-offset` | Cartographer limits the Touch offset to 0 or below, so the last part of a downward adjustment is not saved. Add the rest in `PRINT_START` after `MESH_CORRECTION_APPLY`, e.g. `SET_GCODE_OFFSET Z=-0.025` |
| First layer uneven in a pattern | Map stale or measured cold. Measure again at print temperature after a full soak |
| `Unable to find 3 samples within 0.010mm` at `CARTOGRAPHER_TOUCH_HOME` | Comes from Cartographer, before this module runs. Scattered values (several hundredths) usually mean residue on the nozzle tip, typically when a print starts right after another one. Brushing at a low temperature may not remove it; brush hot (e.g. 220 °C), cool to the Touch temperature, brush again, then Touch |
| Moonraker shows Klipper "dirty" | The link is not in `~/klipper/.git/info/exclude`; run `./install.sh` again |

## Rolling back and uninstalling

- **Turn off the centre touch:** remove `ZERO=OBJECTS`. Without it, `MESH_CORRECTION_APPLY` only adds the map.
- **Turn off the correction:** remove `MESH_CORRECTION_APPLY` from `PRINT_START`. The stored map stays in `printer.cfg` and does nothing.
- **Older version:** in `~/klipper-mesh-correction`, run `git log` to find the commit, `git checkout <commit>`, then `sudo systemctl restart klipper`. Moonraker will show the repo as detached; `git checkout main` returns to the latest version.
- **Uninstall:**
  1. Remove the calls and the `[mesh_correction]` section (also its `#*#` block at the end of `printer.cfg`).
  2. Remove the `[update_manager mesh_correction]` section.
  3. Run `rm ~/klipper/klippy/extras/mesh_correction.py`.
  4. Remove the line from `~/klipper/.git/info/exclude`.
  5. Run `rm -rf ~/klipper-mesh-correction`.
  6. Run `sudo systemctl restart klipper`.

## Limitations

- The map is a smooth polynomial. It corrects broad, repeatable scan errors, not sharp local defects or plate damage.
- It is only as good as the Touch data and the thermal state it was measured in.
- `ZERO=OBJECTS` uses one point: the centre of the objects' bounding box. If parts sit in opposite corners, that point may be empty plate between them. That is fine, but it is not on a part.
- Only the Cartographer3D plugin 1.x has been tested.

## Versioning

The project follows [Semantic Versioning](https://semver.org/) and stays on 0.x:

- **0.x.Y** (patch): bug fixes and documentation, nothing to change in your configuration.
- **0.X.0** (minor): new features or options. If a release requires a change to your configuration, the [changelog](CHANGELOG.md) says so at the top of that version.

Moonraker shows the version as `v0.1.0-3-g1a2b3c4`: the last tag, the number of commits since it, and the commit id. All changes are listed in [CHANGELOG.md](CHANGELOG.md).

## License

GNU General Public License v3.0, the same as Klipper. See [LICENSE](LICENSE).
