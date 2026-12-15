#!/bin/sh
# GPRO machine agent: remove everything the install script put on this Mac.
#
#   curl -fsSL https://cnc.fpro.team/agent/uninstall.sh | sh

set -eu

LABEL="team.fpro.gpro-machine-agent"
APP="$HOME/Library/Application Support/GPRO Machine Agent"
LOGS="$HOME/Library/Logs/GPRO Machine Agent"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
# What "status" ends with when a program is running (machine/server/service.py)
EXIT_BUSY=4

main() {
    if [ -x "$APP/current/.venv/bin/python" ]; then
        code=0
        (cd "$APP/current" && ./.venv/bin/python -m machine.server status) >/dev/null 2>&1 || code=$?
        if [ "$code" -eq "$EXIT_BUSY" ]; then
            printf '\n✗ A program is running on the machine. Run this again when it has finished.\n' >&2
            exit 1
        fi
    fi
    launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
    rm -f "$PLIST"
    rm -rf "$APP" "$LOGS"
    printf '✓ The GPRO machine agent has been removed from this Mac.\n'
}

main "$@"
