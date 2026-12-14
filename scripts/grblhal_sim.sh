#!/bin/sh
# grblHAL's own simulator: the real firmware core, built to run on this computer.
# See plans/machine-control/02-cnc-half.md, "The real grblHAL, on a desk".
#
#   scripts/grblhal_sim.sh build        clone and build it into .grblhal-sim/ (once)
#   scripts/grblhal_sim.sh run [port]   run it on a TCP port (default 23230), fresh settings
#   scripts/grblhal_sim.sh validate <file>   does grblHAL parse this program with no errors
#
# Then, in another terminal:
#   python -m machine.grbl console --port tcp://localhost:23230
#   python -m machine.grbl capture --port tcp://localhost:23230 --file real.json --yes
set -e

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
HOME_DIR="$ROOT/.grblhal-sim"
BUILD="$HOME_DIR/Simulator/build"

case "${1:-}" in
build)
    mkdir -p "$HOME_DIR"
    if [ ! -d "$HOME_DIR/Simulator" ]; then
        git clone --recurse-submodules https://github.com/grblHAL/Simulator.git "$HOME_DIR/Simulator"
    fi
    CMAKE="$(command -v cmake || true)"
    if [ -z "$CMAKE" ]; then
        # No cmake on this computer: get one that stays inside .grblhal-sim/
        python3 -m venv "$HOME_DIR/cmake-env"
        "$HOME_DIR/cmake-env/bin/pip" install --quiet cmake
        CMAKE="$HOME_DIR/cmake-env/bin/cmake"
    fi
    mkdir -p "$BUILD"
    cd "$BUILD"
    # Four axes, as our machine has (X, Y, Z and the A rotary)
    "$CMAKE" .. -DCMAKE_C_FLAGS="-DN_AXIS=4" > cmake.log
    make > make.log 2>&1 || { tail -20 make.log; exit 1; }
    echo "Built: $BUILD/grblHAL_sim and grblHAL_validator"
    ;;
run)
    PORT="${2:-23230}"
    [ -x "$BUILD/grblHAL_sim" ] || { echo "Not built yet: scripts/grblhal_sim.sh build"; exit 1; }
    SETTINGS="$(mktemp -d)/EEPROM.DAT"
    echo "grblHAL's simulator on tcp://localhost:$PORT (Ctrl-C to stop)"
    # Its keyboard input is not ours to use: keep stdin open and quiet
    tail -f /dev/null | "$BUILD/grblHAL_sim" -n -p "$PORT" -s /dev/null -b /dev/null -e "$SETTINGS"
    ;;
validate)
    [ -x "$BUILD/grblHAL_validator" ] || { echo "Not built yet: scripts/grblhal_sim.sh build"; exit 1; }
    # As built on macOS (December 2026) the validator crashes before it reads a
    # line. The simulator's own check mode does the same job.
    "$BUILD/grblHAL_validator" "$2" || {
        echo "grblHAL_validator failed or crashed. Use the simulator's check mode instead:"
        echo "  scripts/grblhal_sim.sh run"
        echo "  python -m machine --port tcp://localhost:23230 check $2"
        exit 1
    }
    ;;
*)
    sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'
    exit 2
    ;;
esac
