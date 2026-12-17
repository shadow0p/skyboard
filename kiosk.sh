#!/bin/bash
# Opens SkyBoard on every connected screen, each showing what the phone remote says:
#   board (flight board), ceiling (map for a projector) or off.
# Default: 1st screen = board, 2nd screen = ceiling map. Change it in the remote: More -> Screens.
# Runs on X11. Started by the appliance session (or desktop autostart). It keeps itself running:
# when the server asks for a restart (new screen roles) it simply closes the browsers and starts again.

DIR="$(cd "$(dirname "$0")" && pwd)"
CFG="$DIR/config.json"
RUN=/tmp/skyboard-screens; mkdir -p "$RUN"
cfg() { python3 -c "import json,sys;c=json.load(open('$CFG'));v=c.get('$1','$2');print(json.dumps(v) if isinstance(v,(dict,list)) else v)" 2>/dev/null || echo "$2"; }
BROWSER=$(command -v chromium-browser || command -v chromium)
export DISPLAY=${DISPLAY:-:0}

xset s off -dpms s noblank 2>/dev/null
command -v unclutter >/dev/null && ! pgrep -x unclutter >/dev/null && (setsid unclutter -idle 3 -root &)

COMMON="--password-store=basic --disable-pinch --overscroll-history-navigation=0 --noerrdialogs --disable-infobars
 --disable-session-crashed-bubble --check-for-update-interval=31536000 --autoplay-policy=no-user-gesture-required"

launch() {
  PORT=$(cfg port 8090)
  # wait for the board server
  for i in $(seq 1 30); do curl -s "http://localhost:$PORT/api/config" >/dev/null && break; sleep 1; done

  # connected screens, in port order (HDMI-1 is the port next to the power socket)
  mapfile -t OUTS < <(xrandr --query | awk '/ connected/{print $1}' | sort -V)
  printf '%s\n' "${OUTS[@]}" | python3 -c "import json,sys;print(json.dumps([l.strip() for l in sys.stdin if l.strip()]))" > "$RUN/outputs.json"

  ROLES=$(cfg screen_roles "{}")
  ROT=$(cfg screen_rotate normal)
  MIRROR=$(cfg ceiling_mirror False | tr 'A-Z' 'a-z')
  X=0; N=0; PREV=""
  for i in "${!OUTS[@]}"; do
    O=${OUTS[$i]}
    DEF=$([ "$i" = 0 ] && echo board || ([ "$i" = 1 ] && echo board || echo off))
    ROLE=$(python3 -c "import json;print(json.loads('''$ROLES''').get('$O','$DEF'))" 2>/dev/null || echo "$DEF")
    if [ "$ROLE" = "off" ]; then xrandr --output "$O" --off; continue; fi
    xrandr --output "$O" --auto
    [ -n "$PREV" ] && xrandr --output "$O" --right-of "$PREV"
    if [ "$ROLE" = "board" ]; then
      xrandr --output "$O" --rotate "$ROT" --reflect normal
      URL="http://localhost:$PORT/"
    else
      xrandr --output "$O" --rotate normal
      # flip the projector image so planes move the right way when you look UP at the ceiling
      if [ "$MIRROR" = "true" ]; then xrandr --output "$O" --reflect x; else xrandr --output "$O" --reflect normal; fi
      URL="http://localhost:$PORT/"
    fi
    sleep 1
    W=$(xrandr --query | awk -v o="$O" '$1==o{for(i=1;i<=NF;i++) if($i ~ /^[0-9]+x[0-9]+\+/){split($i,a,"x"); print a[1]; exit}}')
    $BROWSER $COMMON --user-data-dir=/tmp/skyboard-profile-$N --window-position=$((X + 10)),10 --kiosk "$URL" &
    X=$((X + ${W:-1920})); N=$((N + 1)); PREV=$O
    sleep 2
  done
  [ "$N" = 0 ] && echo "No screens turned on - check More -> Screens in the remote." && sleep 30
}

while true; do
  pkill -f "skyboard-profile" 2>/dev/null; sleep 1
  launch
  wait            # returns when the browsers close (crash, or the server asked for a restart)
  sleep 2
done
