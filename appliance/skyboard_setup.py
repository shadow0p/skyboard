#!/usr/bin/env python3
"""
SkyBoard network setup (runs as root at boot, via skyboard-setup.service).

1. Puts back the home Wi-Fi saved on the boot partition (so it survives the read-only lock).
2. Waits for the internet. If it gets online, it stops - nothing else to do.
3. If not, it opens an open Wi-Fi network "SkyBoard-Setup" and serves a setup page on port 80.
   Phones joining it are sent straight to the page (captive portal). The page saves the home
   Wi-Fi, the postcode and the room name, then the box joins the home Wi-Fi. If that fails the
   hotspot comes back with an error message on the page and on the board.

The board shows setup instructions while /run/skyboard/setup exists.
Python standard library only; uses NetworkManager's nmcli.
"""
import argparse
import html
import json
import os
import pwd
import re
import shutil
import subprocess
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

AP_NAME = "skyboard-setup"          # NetworkManager connection names
HOME_NAME = "skyboard-wifi"
AP_SSID = "SkyBoard-Setup"
AP_IP = "10.42.0.1"                 # NetworkManager's address for shared (hotspot) connections
RUN = "/run/skyboard"
# the board server owns port 80 and forwards phones here while in setup mode
PORT = int(os.environ.get("SKYBOARD_PORTAL_PORT", 8092))
NMCLI = os.environ.get("SKYBOARD_NMCLI", "nmcli")      # tests swap in a fake

A = None                            # parsed command line
STATE = {"networks": [], "error": "", "busy": False, "touched": 0}


def log(*a):
    print("skyboard-setup:", *a, flush=True)


def nm(*args, timeout=40):
    r = subprocess.run([NMCLI, *args], capture_output=True, text=True, timeout=timeout)
    return r.returncode, r.stdout


def flag(name, text=None):
    os.makedirs(RUN, exist_ok=True)
    p = os.path.join(RUN, name)
    if text is None:
        try:
            os.remove(p)
        except FileNotFoundError:
            pass
    else:
        with open(p, "w") as f:
            f.write(text)


def store():
    d = os.path.join(A.boot, "skyboard")
    os.makedirs(d, exist_ok=True)
    return d


def saved_wifi():
    try:
        return json.load(open(os.path.join(store(), "wifi.json")))
    except (OSError, ValueError):
        return None


def wifi_device():
    code, out = nm("-t", "-f", "DEVICE,TYPE", "device")
    for line in out.splitlines():
        dev, _, typ = line.partition(":")
        if typ == "wifi":
            return dev
    return None


def online(wait):
    """True once NetworkManager reports full connectivity (or wait runs out)."""
    end = time.time() + wait
    while True:
        code, out = nm("-t", "-f", "CONNECTIVITY", "general")
        if out.strip() == "full":
            return True
        if time.time() >= end:
            return False
        time.sleep(2)


def restore_home(dev):
    w = saved_wifi()
    if not w or not dev:
        return False
    nm("connection", "delete", HOME_NAME)
    args = ["connection", "add", "type", "wifi", "ifname", dev, "con-name", HOME_NAME,
            "ssid", w["ssid"], "connection.autoconnect", "yes"]
    if w.get("psk"):
        args += ["wifi-sec.key-mgmt", "wpa-psk", "wifi-sec.psk", w["psk"]]
    code, _ = nm(*args)
    return code == 0


def scan(dev):
    nm("device", "wifi", "rescan", "ifname", dev)
    time.sleep(3)
    code, out = nm("-t", "-f", "SSID,SIGNAL,SECURITY", "device", "wifi", "list", "ifname", dev)
    best = {}
    for line in out.splitlines():
        parts = re.split(r"(?<!\\):", line)
        if len(parts) < 3 or not parts[0]:
            continue
        ssid = parts[0].replace("\\:", ":")
        sig = int(parts[1] or 0)
        if ssid == AP_SSID:
            continue
        if ssid not in best or sig > best[ssid]["signal"]:
            best[ssid] = {"ssid": ssid, "signal": sig, "secure": bool(parts[2].strip() and parts[2] != "--")}
    return sorted(best.values(), key=lambda n: -n["signal"])


def hotspot_up(dev):
    STATE["networks"] = scan(dev) or STATE["networks"]
    code, out = nm("-t", "-f", "NAME", "connection")
    if AP_NAME not in out.split():
        nm("connection", "add", "type", "wifi", "ifname", dev, "con-name", AP_NAME, "ssid", AP_SSID,
           "connection.autoconnect", "no", "802-11-wireless.mode", "ap", "802-11-wireless.band", "bg",
           "ipv4.method", "shared", "ipv4.addresses", AP_IP + "/24")
    nm("connection", "down", HOME_NAME)
    nm("connection", "up", AP_NAME)
    flag("setup", AP_SSID)
    log("hotspot up:", AP_SSID)


def join_home(dev):
    """Called after the page is saved: leave the hotspot and try the home Wi-Fi."""
    STATE["busy"] = True
    time.sleep(2)                                   # let the phone get the "connecting" page first
    nm("connection", "down", AP_NAME)
    ok = restore_home(dev) and nm("connection", "up", HOME_NAME, timeout=60)[0] == 0 and online(40)
    if ok:
        log("joined home Wi-Fi")
        flag("setup"); flag("error")
        STATE["error"] = ""
        STATE["busy"] = False
        os._exit(0)                                 # job done; service stops until next boot
    w = saved_wifi() or {}
    STATE["error"] = f"Couldn't join “{w.get('ssid', '?')}”. Check the password and try again."
    flag("error", STATE["error"])
    log("join failed, hotspot back")
    hotspot_up(dev)
    STATE["busy"] = False


# ---------------------------------------------------------------- saving answers

def app_owner():
    st = os.stat(os.path.join(A.app, "config.json"))
    return st.st_uid, st.st_gid


def save_answers(form):
    ssid = (form.get("ssid_typed") or form.get("ssid") or "").strip()
    if not ssid:
        raise ValueError("Pick your Wi-Fi network")
    psk = form.get("psk") or ""
    if psk and not 8 <= len(psk) <= 63:
        raise ValueError("Wi-Fi passwords are 8 to 63 characters")
    with open(os.path.join(store(), "wifi.json.tmp"), "w") as f:
        json.dump({"ssid": ssid[:32], "psk": psk}, f)
    os.replace(os.path.join(store(), "wifi.json.tmp"), os.path.join(store(), "wifi.json"))

    cfgp = os.path.join(A.app, "config.json")
    cfg = json.load(open(cfgp))
    where = (form.get("where") or "").strip()
    m = re.match(r"^\s*(-?\d+(?:\.\d+)?)\s*[, ]\s*(-?\d+(?:\.\d+)?)\s*$", where)
    if m:
        cfg.update(lat=float(m.group(1)), lon=float(m.group(2)), place_name="Home", view=None)
        cfg.pop("postcode", None)
    elif where:
        pc = re.sub(r"\s+", "", where.upper())
        if not re.fullmatch(r"[A-Z]{1,2}\d[A-Z\d]?\d[A-Z]{2}", pc):
            raise ValueError("That doesn't look like a UK postcode - or type latitude, longitude")
        cfg["postcode"] = pc[:-3] + " " + pc[-3:]
        cfg["postcode_done"] = False
        cfg["view"] = None
    room = (form.get("room") or "").strip()
    if room:
        cfg["unit_name"] = room[:24]
    with open(cfgp + ".tmp", "w") as f:
        json.dump(cfg, f, indent=2)
    uid, gid = app_owner()
    try:
        os.chown(cfgp + ".tmp", uid, gid)
    except OSError:
        pass                                        # FAT boot partition (locked mode) has no owners
    os.replace(cfgp + ".tmp", cfgp)


# ---------------------------------------------------------------- setup page

PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>SkyBoard setup</title>
<style>
*{{box-sizing:border-box}}
body{{margin:0;background:#060a12;color:#f4f1ea;font-family:-apple-system,system-ui,"Segoe UI",Roboto,sans-serif;-webkit-font-smoothing:antialiased}}
.hero{{height:170px;position:relative;background:
  radial-gradient(1.5px 1.5px at 14% 30%,#fffc,transparent),radial-gradient(1px 1px at 38% 18%,#fff9,transparent),
  radial-gradient(1.5px 1.5px at 66% 36%,#fffb,transparent),radial-gradient(1px 1px at 84% 20%,#fff9,transparent),
  radial-gradient(120% 80% at 70% 125%,rgba(255,160,60,.8),rgba(240,110,70,.25) 45%,transparent 70%),
  linear-gradient(180deg,#0a1630,#1b2f5c 60%,#43406a)}}
.hero::after{{content:"";position:absolute;left:0;right:0;bottom:-2px;height:75%;background:linear-gradient(rgba(6,10,18,0),rgba(6,10,18,.85) 70%,#060a12)}}
.brand{{position:absolute;z-index:1;left:22px;top:22px;font-size:12px;font-weight:600;letter-spacing:.38em;color:#ffc35a}}
.in{{max-width:480px;margin:-30px auto 0;position:relative;z-index:1;padding:0 22px 40px}}
.step{{font-size:11px;font-weight:600;letter-spacing:.22em;text-transform:uppercase;color:#ffc35a;margin-bottom:8px}}
h1{{font-size:30px;font-weight:600;letter-spacing:-.02em;margin:0 0 8px}} p{{color:#9aa3b5;margin:0 0 22px;line-height:1.5}}
label{{display:block;font-weight:600;font-size:14px;margin:18px 0 8px;color:#dfe3ea}}
select,input{{width:100%;font-size:17px;padding:16px;border-radius:16px;border:1px solid rgba(255,255,255,.1);
  background:rgba(255,255,255,.05);color:#f4f1ea;outline:none;-webkit-appearance:none;appearance:none}}
input:focus,select:focus{{border-color:#ffc35a;box-shadow:0 0 0 4px rgba(255,195,90,.15)}}
input::placeholder{{color:#5f687a}}
button{{width:100%;margin-top:26px;padding:17px;font-size:17px;font-weight:600;border:0;border-radius:99px;
  background:#ffc35a;color:#1b1406;box-shadow:0 10px 30px rgba(255,170,60,.25)}}
.err{{background:rgba(255,90,100,.14);border:1px solid rgba(255,120,130,.4);color:#ffc2c7;padding:13px 15px;border-radius:16px;margin-bottom:6px}}
small{{color:#7f889a;display:block;margin-top:7px;line-height:1.45}}
details{{margin-top:10px;border-radius:14px;background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.08);padding:12px 14px}}
summary{{color:#ffc35a;font-size:14px;font-weight:600}} details p{{font-size:14px;margin:10px 0 0}} details b{{color:#dfe3ea}}
</style></head><body>
<div class="hero"><div class="brand">SKYBOARD</div></div><div class="in">
<div class="step">Step 1 of 2</div>
<h1>Connect to your Wi-Fi</h1>
<p>Pick your home network. Next, your SkyBoard screen will show a code to finish setting up.</p>
{error}
<form method="post" action="/save">
<label>Your Wi-Fi network</label>
<select name="ssid">{options}</select>
<input name="ssid_typed" placeholder="…or type the name if it isn't listed" style="margin-top:8px">
<label>Wi-Fi password</label>
<input name="psk" type="password" autocomplete="off" placeholder="Leave empty for an open network">
<details><summary>Don't know the password?</summary>
<p><b>iPhone:</b> open Settings → Wi-Fi, tap ⓘ next to your network, tap Password and choose Copy. Then come back and paste it here.</p>
<p><b>Android:</b> open Settings → Wi-Fi, tap your network, then Share. The password is written under the code.</p>
<p>Or look on the sticker on the back of your router.</p></details>
<label>Your postcode</label>
<input name="where" placeholder="e.g. SW1A 1AA" autocapitalize="characters" value="{where}">
<small>Only used to find the sky above your home. Outside the UK, type latitude, longitude.</small>
<label>Which room is it in? <span style="color:#7f889a;font-weight:400">(optional)</span></label>
<input name="room" placeholder="e.g. Kids room" value="{room}">
<button>Connect</button>
</form></div></body></html>"""

DONE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>SkyBoard</title>
<style>*{box-sizing:border-box} body{margin:0;background:#060a12;color:#f4f1ea;font-family:-apple-system,system-ui,sans-serif;padding:60px 24px}
.in{max-width:480px;margin:0 auto} .step{font-size:11px;font-weight:600;letter-spacing:.22em;color:#ffc35a;margin-bottom:8px}
h1{font-size:30px;font-weight:600;letter-spacing:-.02em;margin:0 0 14px} p{color:#9aa3b5;font-size:16px;line-height:1.55}
b{color:#f4f1ea} .card{border-radius:18px;background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.08);padding:16px 18px;margin:20px 0}
.card p{margin:6px 0} small{color:#7f889a}</style></head><body><div class="in">
<div class="step">CONNECTING</div>
<h1>Joining %s…</h1>
<p>This phone will drop off the setup network - that's normal.</p>
<div class="card"><p><b>1.</b> Put this phone back on your home Wi-Fi.</p>
<p><b>2.</b> In about a minute your SkyBoard says <b>"You're online."</b></p>
<p><b>3.</b> Scan the code on the screen to finish.</p></div>
<p>If the password was wrong, the <b>SkyBoard-Setup</b> network comes back so you can try again.</p>
<p><small>Later, open it from any phone on your Wi-Fi at http://skyboard.local (or http://%s.local)</small></p>
</div></body></html>"""


class Portal(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="text/html; charset=utf-8", extra=None):
        b = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def page(self, error=""):
        try:
            cfg = json.load(open(os.path.join(A.app, "config.json")))
        except (OSError, ValueError):
            cfg = {}
        opts = "".join(
            f'<option value="{html.escape(n["ssid"])}">{html.escape(n["ssid"])}'
            f'{" 🔒" if n["secure"] else ""} {"▂▄▆█"[: max(1, n["signal"] // 25)]}</option>'
            for n in STATE["networks"]) or '<option value="">No networks found - type the name below</option>'
        err = error or STATE["error"]
        self.send(200, PAGE.format(options=opts, error=f'<div class="err">{html.escape(err)}</div>' if err else "",
                                   where=html.escape(cfg.get("postcode", "")),
                                   room=html.escape(cfg.get("unit_name", ""))))

    def do_GET(self):
        STATE["touched"] = time.time()
        host = (self.headers.get("Host") or "").split(":")[0]
        if host not in (AP_IP, "localhost", "127.0.0.1") or self.path.split("?")[0] not in ("/", "/index.html"):
            # anything else (phone connectivity checks, other websites) -> the setup page
            return self.send(302, "", extra={"Location": f"http://{AP_IP}:{PORT}/"})
        self.page()

    def do_POST(self):
        if self.path != "/save":
            return self.send(404, "")
        n = min(int(self.headers.get("Content-Length", 0)), 4096)
        form = {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(n).decode(), keep_blank_values=True).items()}
        try:
            save_answers(form)
        except Exception as e:
            return self.page(str(e))
        w = saved_wifi() or {}
        self.send(200, DONE % (html.escape(w.get("ssid", "")), html.escape(os.uname().nodename)))
        if not STATE["busy"]:
            threading.Thread(target=join_home, args=(A.dev,), daemon=True).start()


def retry_loop():
    """If the home Wi-Fi was only down for a while (router restart), quietly try it again every
    5 minutes - but never while someone is using the setup page."""
    while True:
        time.sleep(300)
        if saved_wifi() and not STATE["busy"] and time.time() - STATE["touched"] > 180:
            log("retrying home Wi-Fi")
            join_home(A.dev)


def serve():
    ThreadingHTTPServer(("0.0.0.0", PORT), Portal).serve_forever()


# ---------------------------------------------------------------- main

def main():
    global A
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["boot", "portal"])
    ap.add_argument("--app", required=True)
    ap.add_argument("--boot", default="/boot/firmware")
    ap.add_argument("--wait", type=int, default=45)
    A = ap.parse_args()
    flag("setup"); flag("error")
    A.dev = wifi_device()
    if A.mode == "portal":                       # testing: just serve the page
        STATE["networks"] = scan(A.dev) if A.dev else []
        return serve()
    restore_home(A.dev)
    if online(A.wait):
        log("online - watching the connection")
        # moved house / new router / changed password: if the internet is gone for 10 minutes
        # straight, bring the setup hotspot back so the Wi-Fi can be set again from a phone
        down = 0
        while True:
            time.sleep(60)
            # only count it as "gone" when we're not on any network at all - a broadband
            # outage with the Wi-Fi still connected ("limited") shouldn't start the hotspot
            down = 0 if nm("-t", "-f", "CONNECTIVITY", "general")[1].strip() != "none" else down + 1
            if down == 3:
                log("offline 3 min - nudging the home Wi-Fi")
                nm("connection", "up", HOME_NAME, timeout=60)
            if down >= 10 and A.dev:
                log("offline 10 min - setup hotspot back on")
                break
    if not A.dev:
        log("offline and no Wi-Fi adapter - plug in a network cable")
        return
    hotspot_up(A.dev)
    threading.Thread(target=retry_loop, daemon=True).start()
    serve()


if __name__ == "__main__":
    main()
