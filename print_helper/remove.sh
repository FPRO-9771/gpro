#!/bin/bash
# Takes the GPRO print helper off this Mac, with everything install.sh made.
main() {
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
[ "$(id -u)" = 0 ] || { echo 'Paste the whole line, with sudo in it.'; exit 1; }
launchctl bootout system/team.fpro.print-helper >/dev/null 2>&1
rm -f /Library/LaunchDaemons/team.fpro.print-helper.plist
rm -rf '/Library/Application Support/GPRO Print Helper'
dscl . -delete /Users/_gproprint >/dev/null 2>&1
dscl . -delete /Groups/_gproprint >/dev/null 2>&1
echo 'Done. This Mac no longer sends prints. Remove it from the list in GPRO too: Settings > 3D Printers.'
}
main "$@"
