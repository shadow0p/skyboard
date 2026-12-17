#!/bin/bash
# The whole "desktop" of a SkyBoard appliance: a tiny window manager and the board, nothing else.
# Started by startx from the auto-login on the first console (see make-appliance.sh).
APP="$(cd "$(dirname "$0")/.." && pwd)"
xsetroot -solid black 2>/dev/null
openbox --config-file "$APP/appliance/openbox.xml" &
# if the browser ever closes or crashes, bring the screens straight back
while true; do
  "$APP/kiosk.sh"
  sleep 2
done
