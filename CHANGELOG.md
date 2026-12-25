# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/) (0.x, see README "Versioning").

## [Unreleased]

### Changed
- README: tested with a Cartographer V4 (experimental firmware and plugin forks);
  how to start Touch within scan range; new troubleshooting entry for
  `Cannot set a positive z-offset`.

## [0.1.0] - 2026-12-22

### Changed
- Documentation: the example configuration must be copied to the config folder
  before it is included; including it from the repository loses your values on
  the next update. README and the example show the copy command.
- README: status updated after adaptive mesh with `ZERO=OBJECTS` was verified in
  real prints; new troubleshooting entry for scattered Touch home samples; new
  "Versioning" section.

### Added
- `CHANGELOG.md`.

## [0.0.1] - 2026-12-22

### Added
- `[mesh_correction]` Klipper extra: a polynomial correction surface (Touch minus
  Scan) applied to the Cartographer scan mesh, zero at `zero_point`.
- `MESH_CORRECTION_APPLY` with optional `ZERO=OBJECTS`: a Touch at the centre of
  the print's objects sets the mesh level, with a `max_shift` safety limit that
  stops the print and turns the heaters off.
- `MESH_CORRECTION_MEASURE` to measure a new map from a Touch grid, and
  `MESH_CORRECTION_SHOW` to print it.
- Options for other printers and probes: `x_range`, `y_range`, `center`, `scale`,
  `measure_grid`, `measure_degree`, `clean_macro`, `touch_command`,
  `touch_result`.
- Suggested commands in console messages (`SAVE_CONFIG`, `BED_MESH_CALIBRATE`)
  are clickable in Mainsail.
- `install.sh`, an example configuration, Moonraker update manager support and a
  full manual.

[Unreleased]: https://github.com/c-mholm/klipper-mesh-correction/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/c-mholm/klipper-mesh-correction/compare/v0.0.1...v0.1.0
[0.0.1]: https://github.com/c-mholm/klipper-mesh-correction/releases/tag/v0.0.1
