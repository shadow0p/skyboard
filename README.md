# SkyBoard

A live flight board for a Raspberry Pi: the planes flying over your home, on a TV or monitor, in the style of an
airport departures board. Your phone is the remote.

This is the **free edition**. It's yours to install and use at home.

## What you need
- A Raspberry Pi 4 or 5 with Raspberry Pi OS (64-bit, with desktop)
- A TV or monitor on HDMI
- Wi-Fi or a network cable

## Install
On the Pi, open a terminal and run:

    git clone https://github.com/shadow0p/skyboard.git
    cd skyboard
    bash install.sh

When it finishes, the board starts on the screen. On your phone (same Wi-Fi) go to **http://skyboard.local:8090**
to set your home area, the board style, bedtime and more.

## Updating
The free edition updates from here. On the Pi:

    cd ~/skyboard && git pull && sudo systemctl restart skyboard

## What's included
- Four board styles: Classic, Airport, Flip board and LED, plus Random
- Area tracking, aircraft filters and flight tracking
- Sleep timer, bedtime and kid mode
- Logbook counts and alerts
- Aerial support: plug a USB plane receiver (RTL-SDR stick + 1090 MHz aerial) into the Pi and SkyBoard uses it
  by itself - planes straight from the sky, even when the internet is down

## The full SkyBoard
The full version adds the ceiling map for a projector (with the real sky above you), the Spotter board, the
Spotter's Book for kids, and automatic updates. See https://www.studiostrata.uk/flight_deck/board

## Flight data
Planes come from adsb.lol and aircraft/route details from adsbdb. Both are free for personal, non-commercial use -
please respect their terms. The airport list is from OurAirports (public domain).

## Licence
SkyBoard is free for personal and non-commercial use under the PolyForm Noncommercial License 1.0.0 - see LICENSE.
You may not sell it, or sell devices with it installed. Bundled fonts and MapLibre keep their own licences
(static/fonts, static/vendor).
