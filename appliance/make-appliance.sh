#!/bin/bash
# Turn a Raspberry Pi running Raspberry Pi OS (Lite is best, Desktop works too) into a SkyBoard
# appliance: no desktop, SkyBoard logo while booting, straight into the board, and a Wi-Fi setup
# hotspot ("SkyBoard-Setup") whenever it can't get online.
#
#   bash ~/skyboard/appliance/make-appliance.sh "Kids room"
#
# Safe to run again. Undo the boot changes with:  bash ~/skyboard/appliance/make-appliance.sh --undo
set -e
APP="$(cd "$(dirname "$0")/.." && pwd)"
ME=$(whoami)
ROOM="${1:-}"
BOOT=/boot/firmware; [ -d "$BOOT" ] || BOOT=/boot
CMDLINE="$BOOT/cmdline.txt"; CONFIG="$BOOT/config.txt"
say() { printf "\n\033[1;33m== %s\033[0m\n" "$*"; }

if [ "$ME" = "root" ]; then echo "Run this as your normal user (it uses sudo when it needs to)."; exit 1; fi

if [ "$1" = "--undo" ]; then
  say "Putting the normal boot back"
  sudo sed -i -e 's/ quiet//; s/ splash//; s/ loglevel=3//; s/ logo.nologo//; s/ vt.global_cursor_default=0//' \
              -e 's/ plymouth.ignore-serial-consoles//; s/console=tty3/console=tty1/' "$CMDLINE"
  sudo sed -i '/^disable_splash=1/d' "$CONFIG"
  sed -i '/# >>> skyboard appliance/,/# <<< skyboard appliance/d' "$HOME/.bash_profile" 2>/dev/null || true
  sudo rm -f /etc/systemd/system/getty@tty1.service.d/skyboard.conf
  sudo systemctl disable skyboard-setup.service 2>/dev/null || true
  command -v raspi-config >/dev/null && sudo raspi-config nonint do_boot_behaviour B4 || true
  echo "Done - reboot to get the normal desktop/login back."
  exit 0
fi

say "1/8 Packages (minimal screen stack, browser, boot splash)"
sudo apt-get update -y
sudo apt-get install -y --no-install-recommends \
  xserver-xorg xinit x11-xserver-utils x11-utils openbox unclutter fonts-dejavu-core \
  plymouth plymouth-themes python3 curl avahi-daemon network-manager v4l-utils openssl
if ! command -v chromium >/dev/null && ! command -v chromium-browser >/dev/null; then
  sudo apt-get install -y --no-install-recommends chromium || sudo apt-get install -y chromium-browser
fi

say "2/8 SkyBoard server"
bash "$APP/install.sh" "$ROOM" >/dev/null
rm -f "$HOME/.config/autostart/skyboard.desktop"      # the appliance starts the screens itself
chmod +x "$APP/kiosk.sh" "$APP/appliance/xsession.sh" "$APP/appliance/skyboard_setup.py" "$APP/appliance/skyboard-lock"

say "3/8 Log straight in on the screen, no desktop"
command -v raspi-config >/dev/null && sudo raspi-config nonint do_boot_behaviour B2
sudo mkdir -p /etc/systemd/system/getty@tty1.service.d
sudo tee /etc/systemd/system/getty@tty1.service.d/skyboard.conf >/dev/null <<EOF
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin $ME --noclear --noissue --skip-login %I \$TERM
EOF
# raspi-config writes its own autologin file; ours (loaded later, same settings) wins either way
touch "$HOME/.hushlogin"
touch "$HOME/.bash_profile"
sed -i '/# >>> skyboard appliance/,/# <<< skyboard appliance/d' "$HOME/.bash_profile"
cat >> "$HOME/.bash_profile" <<EOF
# >>> skyboard appliance
if [ -z "\$DISPLAY" ] && [ "\$(tty)" = "/dev/tty1" ]; then
  exec startx "$APP/appliance/xsession.sh" -- -nolisten tcp vt1 >/dev/null 2>&1
fi
# <<< skyboard appliance
EOF

say "4/8 Quiet boot: no rainbow, no scrolling text"
sudo cp "$CMDLINE" "$CMDLINE.skyboard-backup" 2>/dev/null || true
LINE=$(head -n1 "$CMDLINE" | sed 's/console=tty1/console=tty3/')
for opt in quiet splash loglevel=3 logo.nologo vt.global_cursor_default=0 plymouth.ignore-serial-consoles; do
  case " $LINE " in *" $opt "*) ;; *) LINE="$LINE $opt";; esac
done
echo "$LINE" | sudo tee "$CMDLINE" >/dev/null
grep -q '^disable_splash=1' "$CONFIG" || echo "disable_splash=1" | sudo tee -a "$CONFIG" >/dev/null

say "5/8 SkyBoard boot logo"
sudo mkdir -p /usr/share/plymouth/themes/skyboard
sudo cp "$APP"/appliance/plymouth/* /usr/share/plymouth/themes/skyboard/
sudo plymouth-set-default-theme -R skyboard || echo "(splash theme set; it shows from the next boot)"

say "6/8 Switch off things a display doesn't need"
for unit in apt-daily.timer apt-daily-upgrade.timer man-db.timer triggerhappy.service cups.service \
            cups-browsed.service ModemManager.service lightdm.service; do
  systemctl list-unit-files "$unit" >/dev/null 2>&1 && sudo systemctl disable --now "$unit" >/dev/null 2>&1 || true
done

say "7/8 Wi-Fi setup hotspot (for when it can't get online)"
sudo mkdir -p "$BOOT/skyboard" /etc/NetworkManager/dnsmasq-shared.d
# while the hotspot is up, every web address points at the setup page (makes phones pop it up)
echo "address=/#/10.42.0.1" | sudo tee /etc/NetworkManager/dnsmasq-shared.d/skyboard-captive.conf >/dev/null
sudo tee /etc/systemd/system/skyboard-setup.service >/dev/null <<EOF
[Unit]
Description=SkyBoard Wi-Fi restore and setup hotspot
After=NetworkManager.service
Wants=NetworkManager.service

[Service]
Type=simple
ExecStart=/usr/bin/python3 $APP/appliance/skyboard_setup.py boot --app $APP --boot $BOOT
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable skyboard-setup.service
sudo install -m 755 "$APP/appliance/skyboard-lock" /usr/local/bin/skyboard-lock

say "8/8 Done"
cat <<EOF

  This Pi is now a SkyBoard appliance. Reboot to see it:   sudo reboot

  - Boots to the SkyBoard logo, then straight into the board.
  - No internet? It opens a Wi-Fi network called "SkyBoard-Setup". Join it on a phone and the
    setup page pops up (or go to http://10.42.0.1) to pick the home Wi-Fi and postcode.
  - Phone remote:  http://$(hostname).local:8090/remote
  - Lock the SD card so power cuts can't damage it (do this last):   skyboard-lock on
  - SSH still works for you. To get the normal Pi back:   bash $APP/appliance/make-appliance.sh --undo
EOF
