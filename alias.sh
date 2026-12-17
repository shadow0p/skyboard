#!/bin/bash
# Publishes the easy name "skyboard.local" for this SkyBoard on the home network (mDNS / Bonjour).
# If another SkyBoard already has the name, avahi refuses and this tries again a minute later - so one
# box always answers to skyboard.local, and its remote can control every SkyBoard in the house.
NAME=skyboard.local
while true; do
  IP=$(hostname -I 2>/dev/null | awk '{print $1}')
  if [ -n "$IP" ] && command -v avahi-publish >/dev/null; then
    avahi-publish -a -R "$NAME" "$IP" &
    PID=$!
    # keep the name while avahi holds it and our address hasn't changed
    while kill -0 "$PID" 2>/dev/null && [ "$(hostname -I 2>/dev/null | awk '{print $1}')" = "$IP" ]; do
      sleep 30
    done
    kill "$PID" 2>/dev/null; wait "$PID" 2>/dev/null
  fi
  sleep 60
done
