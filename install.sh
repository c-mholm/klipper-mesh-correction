#!/usr/bin/env bash
# Install klipper-mesh-correction: link the module into Klipper's extras folder
# and keep Klipper's git checkout clean so Moonraker does not report it dirty.
# Safe to run again. Usage: ./install.sh [path-to-klipper]   (default ~/klipper)
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KLIPPER_DIR="${1:-$HOME/klipper}"
EXTRAS="$KLIPPER_DIR/klippy/extras"
TARGET="$EXTRAS/mesh_correction.py"

if [ ! -d "$EXTRAS" ]; then
    echo "Klipper extras folder not found: $EXTRAS" >&2
    echo "Pass the Klipper path, e.g. ./install.sh ~/klipper" >&2
    exit 1
fi

if [ -e "$TARGET" ] && [ ! -L "$TARGET" ]; then
    echo "$TARGET exists and is not a link; moving it to $TARGET.bak"
    mv "$TARGET" "$TARGET.bak"
fi
ln -sfn "$SRC_DIR/mesh_correction.py" "$TARGET"
echo "Linked $TARGET -> $SRC_DIR/mesh_correction.py"

EXCLUDE="$KLIPPER_DIR/.git/info/exclude"
if [ -f "$EXCLUDE" ] && ! grep -qx "klippy/extras/mesh_correction.py" "$EXCLUDE"; then
    echo "klippy/extras/mesh_correction.py" >> "$EXCLUDE"
    echo "Added the link to $EXCLUDE"
fi

PY="$HOME/klippy-env/bin/python"
if [ -x "$PY" ] && ! "$PY" -c "import numpy" 2>/dev/null; then
    echo "numpy is missing in klippy-env (needed by MESH_CORRECTION_MEASURE):"
    echo "  $HOME/klippy-env/bin/pip install numpy"
fi

cat <<'EOF'

Next steps (see README.md):
  1. Add a [mesh_correction] section to printer.cfg (examples/mesh_correction.cfg).
  2. Optional: add the [update_manager mesh_correction] section to moonraker.conf.
  3. Restart Klipper with: sudo systemctl restart klipper
EOF
