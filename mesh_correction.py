# Klipper extra: mesh_correction
#
# Adds a stored, smooth correction surface to the active bed mesh, can measure
# that surface itself with a nozzle-contact probe, and can set the mesh level
# with one contact touch at the centre of the print area.
#
# Why: an eddy-current scan probe (e.g. Cartographer "Scan") can read the bed
# with a fixed, position-dependent error, typically a few hundredths of a mm
# that varies in both X and Y. Axis twist compensation (one line per axis)
# cannot describe that. Nozzle contact ("Touch") measures the real surface but
# is slow, so it is done once on a grid, the difference Touch - Scan is fitted
# with a low-order polynomial, and that surface is added to every scan mesh.
#
# Copyright (C) 2026  c-mholm
# This file may be distributed under the terms of the GNU GPLv3 license.
#
# Configuration (see README.md for how to choose the values):
# [mesh_correction]
# x_range: 35, 340       # nozzle X range Touch can reach (measured area)
# y_range: 25, 304       # nozzle Y range Touch can reach
# zero_point: 178, 178   # Touch home / bed_mesh zero_reference_position
#                        # (default: [bed_mesh] zero_reference_position)
# center: 186, 168       # optional, default: middle of x_range/y_range
# scale: 170             # optional, default: half the larger range span
# measure_grid: 8, 8     # Touch points for MESH_CORRECTION_MEASURE
# measure_degree: 3      # polynomial degree MESH_CORRECTION_MEASURE fits
# max_shift: 0.1         # ZERO=OBJECTS aborts (heaters off) above this, mm
# clean_macro:           # optional macro run before each grid touch
# touch_command: CARTOGRAPHER_TOUCH_PROBE
# touch_result: cartographer:touch.last_z_result
# degree / coefficients  # written by SAVE_CONFIG after a measurement
#
# Surface: z = sum c * u^i * v^j for i + j <= degree, u = (X - cx) / scale,
# v = (Y - cy) / scale. Outside x_range/y_range the edge value is used. The
# correction is always relative to zero_point, so the Touch Z0 is unchanged.
#
# Commands:
#   MESH_CORRECTION_APPLY [ZERO=OBJECTS] [MAX_SHIFT=<mm>]
#       Add the surface to the active bed mesh. With ZERO=OBJECTS, Touch the
#       centre of the print area (from EXCLUDE_OBJECT_DEFINE) and shift the
#       whole corrected mesh so it matches Touch there: the map sets the
#       shape, Touch sets the level. Run after the Touch home.
#   MESH_CORRECTION_MEASURE [GRID_X=] [GRID_Y=] [DEGREE=]
#       Touch a grid against the active, uncorrected full scan mesh, fit a
#       new surface and stage it for SAVE_CONFIG.
#   MESH_CORRECTION_SHOW [GRID_X=] [GRID_Y=]
#       Print the stored correction as a table.

import logging
from . import bed_mesh


def cmd_link(command):
    # Mainsail (and Cartographer's own messages) turn <a class="command"> into
    # a link that copies the command to the console input when clicked.
    return '<a class="command">%s</a>' % (command,)


def terms(degree):
    return [(i, j) for i in range(degree + 1) for j in range(degree + 1 - i)]


class MeshCorrection:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.name = config.get_name()
        self.degree = config.getint('degree', 2, minval=1, maxval=4)
        self.terms = terms(self.degree)
        self.coef = config.getfloatlist('coefficients',
                                        [0.] * len(self.terms),
                                        count=len(self.terms))
        self.x_range = config.getfloatlist('x_range', count=2)
        self.y_range = config.getfloatlist('y_range', count=2)
        if self.x_range[0] >= self.x_range[1] \
                or self.y_range[0] >= self.y_range[1]:
            raise config.error("mesh_correction: x_range/y_range must be "
                               "given as min, max")
        center = config.getfloatlist('center', None, count=2)
        if center is None:
            center = (0.5 * (self.x_range[0] + self.x_range[1]),
                      0.5 * (self.y_range[0] + self.y_range[1]))
        self.cx, self.cy = center
        self.scale = config.getfloat(
            'scale', 0.5 * max(self.x_range[1] - self.x_range[0],
                               self.y_range[1] - self.y_range[0]), above=0.)
        zero_point = config.getfloatlist('zero_point', None, count=2)
        if zero_point is None and config.has_section('bed_mesh'):
            zero_point = config.getsection('bed_mesh').getfloatlist(
                'zero_reference_position', None, count=2)
        if zero_point is None:
            raise config.error("mesh_correction: set zero_point (or "
                               "[bed_mesh] zero_reference_position)")
        self.zero_point = zero_point
        self.grid = [int(v) for v in config.getfloatlist('measure_grid',
                                                          [8, 8], count=2)]
        self.measure_degree = config.getint('measure_degree', 3,
                                            minval=1, maxval=4)
        self.max_shift = config.getfloat('max_shift', 0.1, above=0.)
        self.clean_macro = config.get('clean_macro', '').strip()
        self.touch_command = config.get('touch_command',
                                        'CARTOGRAPHER_TOUCH_PROBE').strip()
        result = config.get('touch_result',
                            'cartographer:touch.last_z_result')
        obj, _, path = result.partition(':')
        if not obj or not path:
            raise config.error("mesh_correction: touch_result must look like "
                               "'object:key.subkey'")
        self.result_object = obj.strip()
        self.result_path = [p for p in path.strip().split('.') if p]
        self.applied_to = None
        self.last_shift = None
        gcode = self.printer.lookup_object('gcode')
        gcode.register_command('MESH_CORRECTION_APPLY', self.cmd_APPLY,
                               desc="Add the stored correction surface to "
                                    "the current bed mesh")
        gcode.register_command('MESH_CORRECTION_MEASURE', self.cmd_MEASURE,
                               desc="Touch a grid against the scan mesh and "
                                    "stage a new correction surface")
        gcode.register_command('MESH_CORRECTION_SHOW', self.cmd_SHOW,
                               desc="Print the stored correction surface")

    def get_status(self, eventtime):
        return {'degree': self.degree,
                'applied': self.applied_to is not None
                and self.applied_to is self.printer.lookup_object(
                    'bed_mesh').get_mesh(),
                'last_shift': self.last_shift}

    # --- surface -----------------------------------------------------------
    def _surface(self, coef, x, y, trms=None):
        trms = self.terms if trms is None else trms
        x = min(max(x, self.x_range[0]), self.x_range[1])
        y = min(max(y, self.y_range[0]), self.y_range[1])
        u = (x - self.cx) / self.scale
        v = (y - self.cy) / self.scale
        return sum(c * u ** i * v ** j for c, (i, j) in zip(coef, trms))

    def correction(self, x, y, coef=None, trms=None):
        coef = self.coef if coef is None else coef
        return (self._surface(coef, x, y, trms)
                - self._surface(coef, self.zero_point[0], self.zero_point[1],
                                trms))

    def _grid_axes(self, nx, ny):
        xs = [self.x_range[0] + (self.x_range[1] - self.x_range[0]) * i
              / (nx - 1) for i in range(nx)]
        ys = [self.y_range[0] + (self.y_range[1] - self.y_range[0]) * i
              / (ny - 1) for i in range(ny)]
        return xs, ys

    # --- apply -------------------------------------------------------------
    def cmd_APPLY(self, gcmd):
        bm = self.printer.lookup_object('bed_mesh')
        mesh = bm.get_mesh()
        if mesh is None:
            raise gcmd.error("MESH_CORRECTION_APPLY: no active bed mesh; run "
                             "%s first" % (cmd_link('BED_MESH_CALIBRATE'),))
        if self.applied_to is mesh:
            raise gcmd.error("MESH_CORRECTION_APPLY: already applied to "
                             "this mesh")
        zero = gcmd.get('ZERO', None)
        if zero is not None and zero.upper() != 'OBJECTS':
            raise gcmd.error("MESH_CORRECTION_APPLY: ZERO must be OBJECTS")
        max_shift = gcmd.get_float('MAX_SHIFT', self.max_shift, above=0.)
        params = dict(mesh.get_mesh_params())
        probed = mesh.get_probed_matrix()
        xc, yc = params['x_count'], params['y_count']
        x0, x1 = params['min_x'], params['max_x']
        y0, y1 = params['min_y'], params['max_y']
        lo = hi = 0.
        new = []
        for yi, row in enumerate(probed):
            y = y0 + (y1 - y0) * yi / (yc - 1)
            line = []
            for xi, z in enumerate(row):
                x = x0 + (x1 - x0) * xi / (xc - 1)
                c = self.correction(x, y)
                lo, hi = min(lo, c), max(hi, c)
                line.append(z + c)
            new.append(line)
        gcmd.respond_info("Mesh correction applied (degree %d): %.3f to "
                          "%+.3f mm, mesh X%.0f-%.0f Y%.0f-%.0f (%dx%d)"
                          % (self.degree, lo, hi, x0, x1, y0, y1, xc, yc))
        self.last_shift = None
        if zero is not None:
            new = self._zero_at_objects(gcmd, params, mesh, new, max_shift)
        zmesh = bed_mesh.ZMesh(params, mesh.get_profile_name())
        zmesh.build_mesh(new)
        bm.set_mesh(zmesh)
        self.applied_to = zmesh

    # --- zero at the print area ---------------------------------------------
    def _objects_center(self):
        eo = self.printer.lookup_object('exclude_object', None)
        if eo is None:
            return None
        objs = eo.get_status().get('objects', [])
        pts = [p for o in objs for p in (o.get('polygon') or [])]
        if not pts:
            return None
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return 0.5 * (min(xs) + max(xs)), 0.5 * (min(ys) + max(ys))

    def _zero_at_objects(self, gcmd, params, mesh, new, max_shift):
        center = self._objects_center()
        if center is None:
            gcmd.respond_info("Mesh correction: no objects defined; level "
                              "not adjusted (Touch home point kept)")
            return new
        # Inside both the Touch-reachable map area and the mesh, if possible
        def window(rng, a, b):
            lo, hi = max(rng[0], a), min(rng[1], b)
            return (lo, hi) if lo <= hi else (rng[0], rng[1])
        wx = window(self.x_range, params['min_x'], params['max_x'])
        wy = window(self.y_range, params['min_y'], params['max_y'])
        px = min(max(center[0], wx[0]), wx[1])
        py = min(max(center[1], wy[0]), wy[1])
        tmp = bed_mesh.ZMesh(params, mesh.get_profile_name())
        tmp.build_mesh(new)
        predicted = tmp.calc_z(px, py)
        run = self.printer.lookup_object('gcode').run_script_from_command
        run("SAVE_GCODE_STATE NAME=_MESH_CORR_ZERO")
        try:
            touched = self._touch(gcmd, px, py, clean=False)
        finally:
            run("RESTORE_GCODE_STATE NAME=_MESH_CORR_ZERO")
        shift = touched - predicted
        logging.info("mesh_correction: zero at objects centre %.2f,%.2f "
                     "(touch at %.2f,%.2f) touch=%.4f mesh=%.4f shift=%.4f",
                     center[0], center[1], px, py, touched, predicted, shift)
        if abs(shift) > max_shift:
            run("TURN_OFF_HEATERS")
            raise gcmd.error("MESH_CORRECTION_APPLY: Touch at %.1f,%.1f "
                             "differs %+.3f mm from the corrected mesh "
                             "(limit %.3f). Heaters off, print stopped. Clean "
                             "the nozzle/plate and retry, or re-measure the "
                             "map." % (px, py, shift, max_shift))
        self.last_shift = shift
        gcmd.respond_info("Mesh correction: Touch at print centre %.1f,%.1f "
                          "-> mesh level shifted %+.3f mm" % (px, py, shift))
        return [[z + shift for z in row] for row in new]

    # --- touch -------------------------------------------------------------
    def _touch_result(self, gcmd):
        obj = self.printer.lookup_object(self.result_object, None)
        if obj is None or not hasattr(obj, 'get_status'):
            raise gcmd.error("mesh_correction: touch_result object '%s' not "
                             "found" % (self.result_object,))
        eventtime = self.printer.get_reactor().monotonic()
        val = obj.get_status(eventtime)
        for key in self.result_path:
            val = val.get(key) if isinstance(val, dict) else None
        return val

    def _touch(self, gcmd, x, y, clean=True):
        run = self.printer.lookup_object('gcode').run_script_from_command
        pre = (self.clean_macro + "\n") if clean and self.clean_macro else ""
        run(pre + "G90\nG1 X%.2f Y%.2f Z5 F9000" % (x, y))
        run(self.touch_command)
        z = self._touch_result(gcmd)
        run("G1 Z5 F600")
        if z is None:
            raise gcmd.error("mesh_correction: no Touch result at "
                             "%.1f,%.1f" % (x, y))
        return float(z)

    # --- measure -----------------------------------------------------------
    def cmd_MEASURE(self, gcmd):
        import numpy as np
        bm = self.printer.lookup_object('bed_mesh')
        mesh = bm.get_mesh()
        if mesh is None:
            raise gcmd.error("MESH_CORRECTION_MEASURE: run a full %s "
                             "(scan) first" % (cmd_link('BED_MESH_CALIBRATE'),))
        if self.applied_to is mesh:
            raise gcmd.error("MESH_CORRECTION_MEASURE: the active mesh is "
                             "already corrected; run a new %s first"
                             % (cmd_link('BED_MESH_CALIBRATE'),))
        mp = mesh.get_mesh_params()
        tol = 0.5
        if (mp['min_x'] > self.x_range[0] + tol
                or mp['max_x'] < self.x_range[1] - tol
                or mp['min_y'] > self.y_range[0] + tol
                or mp['max_y'] < self.y_range[1] - tol):
            raise gcmd.error("MESH_CORRECTION_MEASURE: the mesh (X%.0f-%.0f "
                             "Y%.0f-%.0f) does not cover x_range/y_range; "
                             "run a full, non-adaptive %s first"
                             % (mp['min_x'], mp['max_x'], mp['min_y'],
                                mp['max_y'], cmd_link('BED_MESH_CALIBRATE')))
        nx, ny = self.grid
        nx = gcmd.get_int('GRID_X', nx, minval=3)
        ny = gcmd.get_int('GRID_Y', ny, minval=3)
        degree = gcmd.get_int('DEGREE', self.measure_degree, minval=1,
                              maxval=4)
        trms = terms(degree)
        if nx * ny < 2 * len(trms):
            raise gcmd.error("MESH_CORRECTION_MEASURE: %dx%d points are too "
                             "few for degree %d" % (nx, ny, degree))
        xs, ys = self._grid_axes(nx, ny)
        zx, zy = self.zero_point
        gcmd.respond_info("Mesh correction: touching %dx%d points (+2 at "
                          "the zero point), degree %d fit"
                          % (nx, ny, degree))
        z_first = self._touch(gcmd, zx, zy)
        rows = []
        for y in ys:
            row = []
            for x in xs:
                row.append(self._touch(gcmd, x, y))
            rows.append(row)
            gcmd.respond_info("Mesh correction: row Y%.0f done" % y)
        z_last = self._touch(gcmd, zx, zy)
        z0 = 0.5 * (z_first + z_last)
        mesh_zero = mesh.calc_z(zx, zy)
        data = []
        for y, row in zip(ys, rows):
            for x, z in zip(xs, row):
                data.append((x, y, (z - z0) - (mesh.calc_z(x, y) - mesh_zero)))
        u = np.array([(x - self.cx) / self.scale for x, _, _ in data])
        v = np.array([(y - self.cy) / self.scale for _, y, _ in data])
        d = np.array([e for _, _, e in data])
        A = np.stack([u ** i * v ** j for i, j in trms], 1)
        coef, *_ = np.linalg.lstsq(A, d, rcond=None)
        resid = d - A @ coef
        coef = [float(c) for c in coef]
        # Report
        lines = ["Touch minus scan (mm), rear row first:"]
        for yi in range(ny - 1, -1, -1):
            lines.append("Y%3.0f " % ys[yi] + " ".join(
                "%+.3f" % data[yi * nx + xi][2] for xi in range(nx)))
        lines.append("Fitted correction, rear row first:")
        for y in reversed(ys):
            lines.append("Y%3.0f " % y + " ".join(
                "%+.3f" % self.correction(x, y, coef, trms) for x in xs))
        lines.append("Zero point drift during measurement: %.3f mm"
                     % (z_last - z_first))
        lines.append("Fit residual: rms %.3f mm, max %.3f mm"
                     % (float(np.sqrt((resid ** 2).mean())),
                        float(abs(resid).max())))
        gcmd.respond_info("\n".join(lines))
        logging.info("mesh_correction: data=%s coef=%s", data, coef)
        if abs(z_last - z_first) > 0.02:
            raise gcmd.error("MESH_CORRECTION_MEASURE: zero point moved %.3f "
                             "mm during the measurement; not staged. Let the "
                             "machine settle thermally and try again."
                             % (z_last - z_first))
        configfile = self.printer.lookup_object('configfile')
        configfile.set(self.name, 'degree', str(degree))
        configfile.set(self.name, 'coefficients',
                       ", ".join("%.6f" % c for c in coef))
        gcmd.respond_info("New correction staged. Run %s to keep it "
                          "(Klipper restarts)." % (cmd_link('SAVE_CONFIG'),))

    # --- show --------------------------------------------------------------
    def cmd_SHOW(self, gcmd):
        nx = gcmd.get_int('GRID_X', 7, minval=2)
        ny = gcmd.get_int('GRID_Y', 7, minval=2)
        xs, ys = self._grid_axes(nx, ny)
        lines = ["Mesh correction (degree %d), mm, rear row first:"
                 % self.degree,
                 "     " + " ".join("X%-5.0f" % x for x in xs)]
        for y in reversed(ys):
            lines.append("Y%3.0f " % y + " ".join(
                "%+.3f" % self.correction(x, y) for x in xs))
        lines.append("Zero point %.0f,%.0f; last ZERO=OBJECTS shift: %s"
                     % (self.zero_point[0], self.zero_point[1],
                        "none" if self.last_shift is None
                        else "%+.3f mm" % self.last_shift))
        gcmd.respond_info("\n".join(lines))


def load_config(config):
    return MeshCorrection(config)
