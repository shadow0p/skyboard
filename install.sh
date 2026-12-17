#!/bin/bash
# One-time setup on the Raspberry Pi. Run:  bash install.sh
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
USER_NAME=$(whoami)
ROOM="${1:-}"      # optional: bash install.sh "Kids room"

echo "== Installing packages"
sudo apt-get update -y
sudo apt-get install -y python3 curl x11-xserver-utils unclutter avahi-daemon avahi-utils v4l-utils openssl
command -v chromium-browser >/dev/null || command -v chromium >/dev/null || sudo apt-get install -y chromium-browser

chmod +x "$DIR/kiosk.sh" "$DIR/server.py"

echo "== Infrared board (switches projectors that have no HDMI power control, e.g. ANAVI Infrared pHAT)"
# receiver on GPIO18 for learning the remote, transmitter on GPIO17 - harmless if no board is fitted
BOOT=/boot/firmware; [ -d "$BOOT" ] || BOOT=/boot
IR_NEW=0
grep -q '^dtoverlay=gpio-ir,' "$BOOT/config.txt" || { echo "dtoverlay=gpio-ir,gpio_pin=18" | sudo tee -a "$BOOT/config.txt" >/dev/null; IR_NEW=1; }
grep -q '^dtoverlay=gpio-ir-tx' "$BOOT/config.txt" || { echo "dtoverlay=gpio-ir-tx,gpio_pin=17" | sudo tee -a "$BOOT/config.txt" >/dev/null; IR_NEW=1; }
sudo usermod -aG video "$USER_NAME" || true      # /dev/lirc* belongs to the video group
[ "$IR_NEW" = 1 ] && echo "Infrared switched on - it starts working after the next restart"

echo "== Unique name on the network (so several SkyBoards in one house don't clash)"
if [ "$(hostname)" = "raspberrypi" ]; then
  SUFFIX=$(awk '/Serial/{print substr($3,length($3)-3)}' /proc/cpuinfo)
  NEW="skyboard-${SUFFIX:-$RANDOM}"
  sudo raspi-config nonint do_hostname "$NEW" && echo "Renamed this Pi to $NEW (takes effect after reboot)"
fi
[ -f "$DIR/config.json" ] || cp "$DIR/config.default.json" "$DIR/config.json"
if [ -n "$ROOM" ]; then
  python3 - "$DIR/config.json" "$ROOM" <<'PY'
import json, sys
p, room = sys.argv[1], sys.argv[2]
c = json.load(open(p)); c["unit_name"] = room; json.dump(c, open(p, "w"), indent=2)
PY
  echo "Screen name: $ROOM"
fi

echo "== Aerial receiver (readsb) - plug in a USB plane receiver any time and SkyBoard uses it by itself"
if [ "${SKYBOARD_NO_AERIAL:-}" != 1 ] && ! systemctl list-unit-files readsb.service >/dev/null 2>&1; then
  # wiedehopf's readsb: builds from source (a few minutes), stops the TV-tuner driver grabbing the stick, and runs
  # as a service that keeps retrying, so a stick plugged in later is picked up without doing anything.
  if curl -fsSL -o /tmp/readsb-install.sh https://raw.githubusercontent.com/wiedehopf/adsb-scripts/master/readsb-install.sh; then
    sudo bash /tmp/readsb-install.sh || echo "   (aerial receiver didn't install - SkyBoard works without it; run install.sh again to retry)"
  else
    echo "   (couldn't download the aerial receiver - SkyBoard works without it; run install.sh again to retry)"
  fi
fi

echo "== Board server service"
# belt and braces for http://skyboard.local: let normal programs use port 80 even if the service
# capability below gets lost (e.g. the service file is replaced)
echo "net.ipv4.ip_unprivileged_port_start=80" | sudo tee /etc/sysctl.d/99-skyboard.conf >/dev/null
sudo sysctl -q -p /etc/sysctl.d/99-skyboard.conf || true
sudo tee /etc/systemd/system/skyboard.service >/dev/null <<EOF
[Unit]
Description=SkyBoard flight board server
After=network-online.target
Wants=network-online.target

[Service]
User=$USER_NAME
WorkingDirectory=$DIR
ExecStart=/usr/bin/python3 $DIR/server.py
Restart=always
RestartSec=5
# lets the board answer on the normal web port, so phones can use http://skyboard.local
AmbientCapabilities=CAP_NET_BIND_SERVICE

[Install]
WantedBy=multi-user.target
EOF

echo "== Easy address: skyboard.local (the first SkyBoard on the network answers to it)"
chmod +x "$DIR/alias.sh"
sudo tee /etc/systemd/system/skyboard-alias.service >/dev/null <<EOF
[Unit]
Description=SkyBoard easy address (skyboard.local)
After=avahi-daemon.service network-online.target
Wants=avahi-daemon.service

[Service]
ExecStart=/bin/bash $DIR/alias.sh
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now skyboard-alias.service
sudo systemctl enable skyboard.service
sudo systemctl restart skyboard.service

echo "== Start the screens at login"
mkdir -p "$HOME/.config/autostart"
cat > "$HOME/.config/autostart/skyboard.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=SkyBoard
Exec=$DIR/kiosk.sh
X-GNOME-Autostart-enabled=true
EOF

echo
echo "Done. Next:"
echo " 1. Reboot - the board shows a QR code; scan it with your phone to finish setup"
echo " 2. sudo raspi-config -> Advanced Options -> Wayland -> choose X11, then reboot"
echo " 3. Board test from any device on your Wi-Fi: http://$(hostname -I | awk '{print $1}'):8090"
echo " 4. Phone remote: http://skyboard.local   (or http://$(cat /etc/hostname).local)"
echo "    or http://$(hostname -I | awk '{print $1}'):8090/remote  - any SkyBoard's remote can control them all"
