#!/usr/bin/env python3
"""
SkyBoard - live overhead flight board server.

Serves the board web page and a single JSON endpoint (/api/overhead) that
returns the aircraft near your location, with routes where known.

Data source is set in config.json:
  "source": "adsblol"  -> free public adsb.lol API (personal use, needs internet)
  "source": "local"    -> your own RTL-SDR dongle via readsb/dump1090 aircraft.json
  "source": "demo"     -> fake planes, for testing with no internet

Python standard library only - nothing to pip install.
"""
import json
import math
import os
import random
import socket
import threading
import time
import base64
import glob
import io
import hashlib
import shutil
import subprocess
import sys
import tempfile
import re
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import mimetypes
mimetypes.add_type("font/woff2", ".woff2")   # bundled fonts (static/fonts)

HERE = os.environ.get("SKYBOARD_HOME") or os.path.dirname(os.path.abspath(__file__))
COMPILED = "__compiled__" in globals()          # True in the compiled release build (tools/make-release.sh --compiled)
STATIC = os.path.join(HERE, "static")
CONFIG_PATH = os.path.join(HERE, "config.json")
if not os.path.exists(CONFIG_PATH) and os.path.exists(os.path.join(HERE, "config.default.json")):
    shutil.copyfile(os.path.join(HERE, "config.default.json"), CONFIG_PATH)     # fresh unit: factory settings

ROUTE_CACHE = {}          # callsign -> (expires_at, route dict or None)
FOLLOW_POS = {}           # hex -> {"lat","lon","t"} live position of the flight being followed
ROUTE_TTL = 6 * 3600
VERSION_PATH = os.path.join(HERE, "VERSION")
BOOT = int(time.time())


def version():
    try:
        return open(VERSION_PATH).read().strip()
    except OSError:
        return "dev"
LAST = {"t": 0, "data": None, "key": None}
LOCK = threading.Lock()


LEGACY_HOME = (51.47, -0.4543)   # the factory home before 1.27 (Heathrow): a board still on it was never really set up


def home_unset(cfg):
    """True until someone has said where home is (1.27: there is no default home any more)."""
    lat, lon = cfg.get("lat"), cfg.get("lon")
    if lat is None or lon is None:
        return True
    return not cfg.get("postcode_done") and abs(lat - LEGACY_HOME[0]) < 1e-4 and abs(lon - LEGACY_HOME[1]) < 1e-4


def name_home(lat, lon):
    """Give a GPS home a proper name: UK postcodes.io first, OpenStreetMap otherwise."""
    name = ""
    try:
        r = (http_json(f"https://api.postcodes.io/postcodes?lon={lon}&lat={lat}&limit=1").get("result") or [{}])[0]
        name = r.get("admin_ward") or r.get("parish") or r.get("admin_district") or ""
    except Exception:
        pass
    if not name:
        try:
            r = http_json(f"https://nominatim.openstreetmap.org/reverse?format=json&zoom=12&lat={lat}&lon={lon}")
            a = r.get("address") or {}
            name = a.get("village") or a.get("town") or a.get("suburb") or a.get("city") or ""
        except Exception:
            pass
    if name:
        cfg = load_config(raw=True)
        if cfg.get("place_name") == "My location" and abs((cfg.get("lat") or 0) - lat) < 1e-3:
            cfg["place_name"] = name[:24]
            save_config(cfg)


def ip_locate():
    """Rough location of this home from its internet address (the phone shares it, being on the same Wi-Fi).
    Town-level at best - the phone asks the person to check it. Used when the phone can't give GPS (plain http page)."""
    try:
        r = http_json("https://ipapi.co/json/", timeout=6)
        lat, lon = float(r["latitude"]), float(r["longitude"])
        place = ", ".join(x for x in (r.get("city"), r.get("region")) if x) or "your area"
        return {"ok": True, "lat": round(lat, 3), "lon": round(lon, 3), "place": place, "approx": True}
    except Exception as e:
        return {"ok": False, "error": str(e)[:120]}


def load_config(raw=False):
    """raw=True gives the file as saved. Otherwise lat/lon are swapped for the place being
    viewed (e.g. Rome) when the remote has picked one, and the home spot is kept aside."""
    with open(CONFIG_PATH) as f:
        cfg = json.load(f)
    if raw:
        return cfg
    cfg["home_set"] = not home_unset(cfg)
    if not cfg["home_set"]:                       # numbers only so maths elsewhere never breaks; nothing is fetched (get_all)
        cfg["lat"], cfg["lon"] = 0.0, 0.0
        cfg["place_name"] = cfg.get("place_name") or "Home"
    v = cfg.get("view") or None
    cfg["home_lat"], cfg["home_lon"] = cfg["lat"], cfg["lon"]
    cfg["away"] = bool(v)
    if v:
        cfg["lat"], cfg["lon"] = float(v["lat"]), float(v["lon"])
        cfg["place_name"] = v.get("name", "Away")
        cfg["title"] = ("Over " + v.get("name", "")).strip()
        if cfg.get("source") == "local":          # the aerial only hears home - use the internet feed
            cfg["source"] = cfg.get("network_source", "adsblol")
    f = cfg.get("follow") or None
    cfg["following"] = None
    if f:
        pos = FOLLOW_POS.get(f["hex"]) or {"lat": f["lat"], "lon": f["lon"]}
        cfg["lat"], cfg["lon"] = pos["lat"], pos["lon"]
        cfg["away"] = True
        cfg["following"] = f["callsign"] or f["hex"].upper()
        cfg["place_name"] = cfg["following"]
        cfg["title"] = "Following " + (f.get("label") or cfg["following"])
        cfg["board_view"] = "one"                 # every board locks onto the followed plane
        if cfg.get("source") == "local":
            cfg["source"] = cfg.get("network_source", "adsblol")
    elif cfg.get("military_only"):
        cfg["title"] = "Military" + (" over " + cfg["place_name"] if cfg["away"] else " in range")
    return cfg


class RateLimited(Exception):
    pass


# adsb.lol's limits change with how busy they are, and every SkyBoard shares them. One gate for all
# our calls: at most one request every ~1.2 s, and after a 429 we back right off (their Retry-After,
# or 20 s doubling to 5 min) instead of hammering them. Screens keep the last planes meanwhile.
GATE_GAP = 1.2
GATES = {}                        # one gate per flight-data provider (each has its own limits)


def gate_for(url):
    for host in ("adsb.lol", "airplanes.live", "adsb.fi", "flyitalyadsb.com"):
        if host in url:
            return GATES.setdefault(host, {"lock": threading.Lock(), "next": 0.0, "until": 0.0, "strikes": 0})
    return None


GATE = gate_for("adsb.lol")       # the main one, used for status


def gated(url):
    return gate_for(url) is not None


def backoff_left(g=None):
    g = g or GATE
    return max(0, int(g["until"] - time.time()))


def http_json(url, body=None, timeout=8, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, data=data,
        headers={"User-Agent": "SkyBoard/1.0 (home flight board)",
                 "Content-Type": "application/json"})
    GATE = gate_for(url)
    if GATE is None:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    if headers:
        for k, v in headers.items():
            req.add_header(k, v)
    with GATE["lock"]:
        now = time.time()
        if now < GATE["until"]:
            raise RateLimited(f"flight data is busy - trying again in {backoff_left(GATE)}s")
        wait = GATE["next"] - now
        if wait > 0:
            time.sleep(min(wait, GATE_GAP))
        GATE["next"] = time.time() + GATE_GAP
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            out = json.loads(r.read().decode())
        GATE["strikes"] = 0
        return out
    except urllib.error.HTTPError as e:
        if e.code == 429:
            GATE["strikes"] += 1
            try:
                after = int(e.headers.get("Retry-After") or 0)
            except ValueError:
                after = 0
            pause = after or min(300, 20 * 2 ** (GATE["strikes"] - 1))
            GATE["until"] = time.time() + pause
            print(f"{url.split('/')[2]} says slow down - pausing {pause}s", flush=True)
            raise RateLimited(f"flight data is busy - trying again in {pause}s")
        raise


def haversine_nm(lat1, lon1, lat2, lon2):
    r = 3440.065
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def bearing(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    x = math.sin(dl) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


# ---------------------------------------------------------------- sources

def fetch_radius(cfg):
    r = max(cfg["radius_nm"], cfg.get("ceiling_radius_nm", 0))
    return max(r, 150) if cfg.get("military_only") else r


# Free flight-data providers that all speak the same (ADSBexchange v2) format. SkyBoard takes turns
# between the ones switched on, so each gets a fraction of the requests, and if one is busy or down
# the next answers straight away - fewer gaps with no data. Licences differ: adsb.lol is open data
# (ODbL); airplanes.live and adsb.fi are personal, non-commercial use only; FlyItalyADSB allows
# commercial use (100 requests/minute) with a free key - so sold units should use adsblol + flyitaly.
PROVIDERS = {
    "adsblol": {"name": "ADSB.LOL", "point": "https://api.adsb.lol/v2/point/{lat:.4f}/{lon:.4f}/{r}",
                "hex": "https://api.adsb.lol/v2/hex/{hex}",
                "callsign": "https://api.adsb.lol/v2/callsign/{v}", "reg": "https://api.adsb.lol/v2/reg/{v}"},
    "airplaneslive": {"name": "AIRPLANES.LIVE", "point": "https://api.airplanes.live/v2/point/{lat:.4f}/{lon:.4f}/{r}",
                      "hex": "https://api.airplanes.live/v2/hex/{hex}",
                      "callsign": "https://api.airplanes.live/v2/callsign/{v}", "reg": "https://api.airplanes.live/v2/reg/{v}"},
    "adsbfi": {"name": "ADSB.FI", "point": "https://opendata.adsb.fi/api/v2/lat/{lat:.4f}/lon/{lon:.4f}/dist/{r}",
               "hex": "https://opendata.adsb.fi/api/v2/hex/{hex}",
               "callsign": "https://opendata.adsb.fi/api/v2/callsign/{v}",
               "reg": "https://opendata.adsb.fi/api/v2/registration/{v}"},
    "flyitaly": {"name": "FLYITALYADSB", "point": "https://api.flyitalyadsb.com/v2/lat/{lat:.4f}/lon/{lon:.4f}/dist/{km}",
                 "hex": "https://api.flyitalyadsb.com/v2/hex/{hex}", "key": "flyitaly_key"},
}
POOL = {"turn": 0, "last": "adsblol"}


def pool_order(cfg):
    """Providers to try this time: next in turn first, then the rest; busy ones last."""
    names = [n for n in (cfg.get("data_pool") or ["adsblol"]) if n in PROVIDERS]
    names = [n for n in names if not PROVIDERS[n].get("key") or cfg.get(PROVIDERS[n]["key"])] or ["adsblol"]
    POOL["turn"] = (POOL["turn"] + 1) % len(names)
    order = names[POOL["turn"]:] + names[:POOL["turn"]]
    now = time.time()
    return sorted(order, key=lambda n: gate_for(PROVIDERS[n]["point"])["until"] > now)


def pool_get(cfg, kind, **kw):
    """One request (kind 'point' or 'hex') from whichever provider can answer now."""
    last = None
    for n in pool_order(cfg):
        pr = PROVIDERS[n]
        if kind not in pr:
            continue
        url = pr[kind].format(**kw)
        hdr = {"X-Api-Key": cfg[pr["key"]]} if pr.get("key") else None
        try:
            d = http_json(url, headers=hdr)
            POOL["last"] = n
            return d.get("ac") or d.get("aircraft") or []
        except Exception as e:          # busy, down or blocked: ask the next one straight away
            last = e
            print(f"{pr['name']}: {e}", flush=True)
    raise last or RuntimeError("no flight data provider available")


def fetch_adsblol(cfg):
    r = min(250, int(fetch_radius(cfg)))
    return pool_get(cfg, "point", lat=cfg["lat"], lon=cfg["lon"], r=r, km=min(400, int(r * 1.852)))


# ---------------------------------------------------------------- aerial (USB plane receiver)
# Plug and play: install.sh puts readsb on every SkyBoard. Plug in an RTL-SDR stick and its planes are mixed in with
# the internet feed (fresher positions, low planes and helicopters), and keep coming when the internet is down.
# config "aerial": auto (default) | off | only (aerial alone - no internet for positions).
AERIAL_FILES = ["/run/readsb/aircraft.json", "/run/dump1090-fa/aircraft.json", "/run/dump1090/aircraft.json",
                "/run/adsb-feeder-ultrafeeder/readsb/aircraft.json"]
AERIAL = {"t": 0, "state": None}
SDR_IDS = {("0bda", "2838"), ("0bda", "2832"), ("0bda", "2837")}     # RTL2832U sticks (FlightAware, Nooelec, generic)


def sdr_plugged():
    base = "/sys/bus/usb/devices"
    try:
        for d in os.listdir(base):
            try:
                v = open(os.path.join(base, d, "idVendor")).read().strip()
                p = open(os.path.join(base, d, "idProduct")).read().strip()
            except OSError:
                continue
            if (v, p) in SDR_IDS:
                return True
    except OSError:
        pass
    return False


def aerial_state(cfg=None):
    """What the aerial is doing, checked at most every 10 s: plugged in? receiver running? how many planes heard?"""
    if time.time() - AERIAL["t"] < 10 and AERIAL["state"]:
        return AERIAL["state"]
    cfg = cfg or load_config(raw=True)
    st = {"mode": cfg.get("aerial", "auto"), "plugged": sdr_plugged(), "live": False, "planes": 0, "path": None}
    paths = ([cfg["local_aircraft_json"]] if cfg.get("local_aircraft_json") else []) + AERIAL_FILES
    for path in paths:
        try:
            if path.startswith("http"):
                data = http_json(path, timeout=3)
            else:
                if not os.path.exists(path) or time.time() - os.path.getmtime(path) > 60:
                    continue
                with open(path) as f:
                    data = json.load(f)
            if time.time() - float(data.get("now", time.time())) > 60:
                continue
            st.update(live=True, path=path, planes=len([a for a in data.get("aircraft", []) if a.get("lat") is not None]))
            break
        except Exception:
            continue
    if st["live"]:
        st["text"] = f"Aerial working - hearing {st['planes']} plane" + ("" if st["planes"] == 1 else "s") + " with positions"
    elif st["plugged"]:
        st["text"] = "Aerial plugged in, but the receiver isn't running yet - restart the SkyBoard"
    else:
        st["text"] = "No aerial plugged in - planes come from the internet"
    AERIAL.update(t=time.time(), state=st)
    return st


def with_aerial(cfg, fetch):
    """Internet planes plus whatever the aerial hears (the aerial wins - its positions are fresher)."""
    st = aerial_state(cfg) if cfg.get("aerial", "auto") != "off" and not cfg.get("away") else {"live": False}
    if not st["live"]:
        return fetch(cfg)
    local = fetch_local({**cfg, "local_aircraft_json": st["path"]})
    if cfg.get("aerial") == "only":
        return local
    try:
        net = fetch(cfg)
    except Exception as e:                       # offline: the aerial carries on by itself
        print("internet feed down, using the aerial:", e, flush=True)
        return local
    seen = {(a.get("hex") or "").lower() for a in local}
    return local + [a for a in net if (a.get("hex") or "").lower() not in seen]


def fetch_local(cfg):
    path = cfg.get("local_aircraft_json", "http://127.0.0.1/tar1090/data/aircraft.json")
    if path.startswith("http"):
        data = http_json(path, timeout=4)
    else:
        with open(path) as f:
            data = json.load(f)
    return data.get("aircraft", []) or []


DEMO = []
DEMO_T = [0]


def fetch_demo(cfg):
    global DEMO
    if not DEMO:
        samples = [("BAW117", "B77W", "G-STBA"), ("EZY45KP", "A320", "G-EZTH"),
                   ("RYR8PQ", "B738", "EI-DPC"), ("KLM1074", "E190", "PH-EZX"),
                   ("TOM26C", "B789", "G-TUIH"), ("JET2", "B733", "G-GDFL"),
                   ("UAE18", "A388", "A6-EUA"), ("LOG65", "SF34", "G-LGNG"),
                   ("RRR7202", "A400", "ZM404"), ("ASCOT581", "C17", "ZZ177"), ("TARTN11", "EUFI", "ZK310"),
                   ("JUNO23", "EC45", "ZM500"), ("NJE7KQ", "C68A", "CS-LTQ"), ("GBSXL", "C172", "G-BSXL"),
                   ("NPT481", "B744", "G-NPTB")]
        mil = {"RRR7202", "ASCOT581", "TARTN11", "JUNO23"}
        for cs, t, r in samples:
            DEMO.append({"flight": cs, "t": t, "r": r, "hex": "%06x" % random.randint(0x400000, 0x43ffff),
                         "dbFlags": 1 if cs in mil else 0, "ownOp": "Royal Air Force" if cs in mil else "",
                         "lat": cfg["lat"] + random.uniform(-0.4, 0.4),
                         "lon": cfg["lon"] + random.uniform(-0.6, 0.6),
                         "alt_baro": random.randint(30, 380) * 100,
                         "gs": random.randint(180, 480),
                         "track": random.randint(0, 359),
                         "baro_rate": random.choice([-1200, 0, 0, 1500])})
    now = time.time()
    dt = min(30, now - DEMO_T[0]) if DEMO_T[0] else 0
    DEMO_T[0] = now
    for a in DEMO:
        step = a["gs"] / 3600 * dt / 60          # degrees of latitude flown since last time
        a["lat"] += step * math.cos(math.radians(a["track"]))
        a["lon"] += step * math.sin(math.radians(a["track"])) / math.cos(math.radians(a["lat"]))
        if abs(a["lat"] - cfg["home_lat"]) > 0.6 or abs(a["lon"] - cfg["home_lon"]) > 0.9:
            a["track"] = (a["track"] + 180) % 360
    return [dict(a) for a in DEMO]


def demo_route(cs):
    pairs = {"BAW": ("LHR", "London", "JFK", "New York"),
             "EZY": ("LGW", "London", "PMI", "Palma"),
             "RYR": ("STN", "London", "DUB", "Dublin"),
             "KLM": ("AMS", "Amsterdam", "MAN", "Manchester"),
             "TOM": ("MAN", "Manchester", "MCO", "Orlando"),
             "UAE": ("DXB", "Dubai", "LHR", "London"),
             "LOG": ("ABZ", "Aberdeen", "NWI", "Norwich")}
    p = pairs.get(cs[:3])
    if not p:
        return None
    pos = {"LHR": [51.47, -0.4543], "JFK": [40.6413, -73.7781], "LGW": [51.1537, -0.1821], "PMI": [39.5517, 2.7388],
           "STN": [51.885, 0.235], "DUB": [53.4213, -6.2701], "AMS": [52.3105, 4.7683], "MAN": [53.3537, -2.275],
           "MCO": [28.4312, -81.3081], "DXB": [25.2532, 55.3657], "ABZ": [57.2019, -2.1978], "NWI": [52.6758, 1.2828]}
    return {"from": p[0], "from_city": p[1], "to": p[2], "to_city": p[3],
            "from_pos": pos.get(p[0]), "to_pos": pos.get(p[2])}


# ---------------------------------------------------------------- routes

ROUTE_STATS = {"looked_up": 0, "found": 0, "adsblol_ok": 0, "adsbdb_ok": 0,
               "adsblol_err": "", "adsbdb_err": ""}
ROUTE_QUEUE = {}          # callsign -> (lat, lon) waiting for a lookup
ROUTE_LOCK = threading.Lock()


def queue_routes(planes, cfg):
    """Called while serving a request: never touches the network, just notes what needs a route."""
    now = time.time()
    if cfg.get("source") == "demo":
        for p in planes:
            if p["callsign"] and p["callsign"] not in ROUTE_CACHE:
                ROUTE_CACHE[p["callsign"]] = (now + ROUTE_TTL, demo_route(p["callsign"]))
        return
    if not cfg.get("lookup_routes", True):
        return
    with ROUTE_LOCK:
        for p in planes:
            cs = p["callsign"]
            if cs and (cs not in ROUTE_CACHE or ROUTE_CACHE[cs][0] < now):
                ROUTE_QUEUE[cs] = p


def route_worker():
    while True:
        time.sleep(2)
        with ROUTE_LOCK:
            batch = list(ROUTE_QUEUE.values())[:40]
            for p in batch:
                ROUTE_QUEUE.pop(p["callsign"], None)
        if batch:
            try:
                lookup_routes(batch, {"source": "net"})
            except Exception as e:
                print("route worker:", e)
        # forget expired routes so memory doesn't grow over months of running
        now = time.time()
        for cs in [k for k, v in list(ROUTE_CACHE.items()) if v[0] < now - 3600]:
            ROUTE_CACHE.pop(cs, None)


def lookup_routes(planes, cfg):
    """Fill in routes for callsigns we haven't seen, using adsb.lol routeset."""
    now = time.time()
    need = [p for p in planes
            if p["callsign"] and (p["callsign"] not in ROUTE_CACHE
                                  or ROUTE_CACHE[p["callsign"]][0] < now)]
    if cfg["source"] == "demo":
        for p in need:
            ROUTE_CACHE[p["callsign"]] = (now + ROUTE_TTL, demo_route(p["callsign"]))
        return
    # route_source: "adsblol" = adsb.lol only (ODbL open data - OK in a product with attribution)
    #               "both"    = adsb.lol, then adsbdb.com for misses (adsbdb: personal use only)
    #               "off"     = no route lookups at all
    src = cfg.get("route_source", "both")
    if not need or not cfg.get("lookup_routes", True) or src == "off":
        return
    body = {"planes": [{"callsign": p["callsign"], "lat": p["lat"], "lng": p["lon"]}
                       for p in need[:40]]}
    try:
        res = http_json("https://api.adsb.lol/api/0/routeset", body)
        ROUTE_STATS["adsblol_ok"] += 1
    except Exception as e:
        print("adsb.lol route lookup failed:", e, flush=True)
        ROUTE_STATS["adsblol_err"] = f"{time.strftime('%H:%M:%S')} {e}"
        res = []
    seen = set()
    for r in res or []:
        cs = (r.get("callsign") or "").strip()
        seen.add(cs)
        route = None
        airports = r.get("_airports") or []
        if r.get("plausible", True) and len(airports) >= 2:
            a, b = airports[0], airports[-1]
            route = {"from": a.get("iata") or a.get("icao", ""),
                     "from_city": a.get("location") or a.get("name", ""),
                     "to": b.get("iata") or b.get("icao", ""),
                     "to_city": b.get("location") or b.get("name", ""),
                     "from_pos": coords(a), "to_pos": coords(b)}
        ROUTE_CACHE[cs] = (now + ROUTE_TTL, route)
    # anything adsb.lol couldn't place: try adsbdb.com one at a time (max 5 per poll)
    misses = [p for p in need
              if not (ROUTE_CACHE.get(p["callsign"]) or (0, None))[1]] if src == "both" else []
    for p in misses[:8]:
        ROUTE_CACHE[p["callsign"]] = (now + 1800, adsbdb_route(p["callsign"]))
    for p in misses[8:]:        # the rest get another go on a later pass
        ROUTE_CACHE.pop(p["callsign"], None)
    found = sum(1 for p in need if (ROUTE_CACHE.get(p["callsign"]) or (0, None))[1])
    ROUTE_STATS["looked_up"] += len(need); ROUTE_STATS["found"] += found


def coords(a):
    """[lat, lon] of an airport record from either route service, or None."""
    lat = a.get("lat", a.get("latitude"))
    lon = a.get("lon", a.get("lng", a.get("longitude")))
    try:
        return [round(float(lat), 4), round(float(lon), 4)]
    except (TypeError, ValueError):
        return None


def journey(p):
    """How far along its route a plane is: {"pct", "left_nm", "eta_min"}, or None if we can't tell.
    Skipped when the plane is well off the line between the two airports (probably a wrong route)."""
    r = p.get("route") or {}
    a, b = r.get("from_pos"), r.get("to_pos")
    if not a or not b:
        return None
    done = haversine_nm(a[0], a[1], p["lat"], p["lon"])
    left = haversine_nm(p["lat"], p["lon"], b[0], b[1])
    total = haversine_nm(a[0], a[1], b[0], b[1])
    if total < 20 or done + left > total * 1.35 + 30:
        return None
    pct = max(0, min(100, round(100 * done / (done + left))))
    gs = p.get("speed_kt") or 0
    eta = round(left / gs * 60) if gs > 60 else None
    return {"pct": pct, "left_nm": round(left), "eta_min": eta}


def add_journeys(planes):
    for p in planes:
        p["journey"] = journey(p)
    return planes


def adsbdb_route(cs):
    try:
        d = http_json("https://api.adsbdb.com/v0/callsign/" + cs, timeout=5)
        ROUTE_STATS["adsbdb_ok"] += 1
        fr = (d.get("response") or {}).get("flightroute") or {}
        o, t = fr.get("origin") or {}, fr.get("destination") or {}
        if not o or not t:
            return None
        return {"from": o.get("iata") or o.get("icao_code") or o.get("icao", ""),
                "from_city": o.get("municipality") or o.get("name", ""),
                "to": t.get("iata") or t.get("iata_code") or t.get("icao", ""),
                "to_city": t.get("municipality") or t.get("name", ""),
                "airline": (fr.get("airline") or {}).get("name", ""),
                "from_pos": coords(o), "to_pos": coords(t)}
    except urllib.error.HTTPError as e:
        if e.code != 404:            # 404 just means adsbdb doesn't know this flight
            ROUTE_STATS["adsbdb_err"] = f"{time.strftime('%H:%M:%S')} {e}"
        return None
    except Exception as e:
        ROUTE_STATS["adsbdb_err"] = f"{time.strftime('%H:%M:%S')} {e}"
        return None


# ---------------------------------------------------------------- build

def normalise(raw, cfg, radius, keep=()):
    out = []
    fetched = time.time()
    for a in raw:
        lat, lon = a.get("lat"), a.get("lon")
        if lat is None or lon is None:
            continue
        if (a.get("t") or "").upper() in GROUND_TYPES or str(a.get("category") or "").upper() in ("C1", "C2", "C3", "C4", "C5"):
            continue                        # airport cars, fire trucks and towers: not planes
        alt = a.get("alt_baro")
        if alt == "ground":
            alt = 0
        if not isinstance(alt, (int, float)):
            alt = a.get("alt_geom") or 0
        fol = (bool(cfg.get("follow")) and (a.get("hex") or "").lower() == cfg["follow"]["hex"]) \
            or (a.get("hex") or "").lower() in keep
        if cfg.get("military_only") and not fol and (not ((a.get("dbFlags") or 0) & 1)
                                                     or service_of(a.get("flight"), a.get("ownOp"))):
            continue
        dist = haversine_nm(cfg["lat"], cfg["lon"], lat, lon)
        if dist > radius and not fol:
            continue
        out.append({
            "hex": a.get("hex", ""),
            "callsign": (a.get("flight") or "").strip(),
            "squawk": str(a.get("squawk") or ""),
            "reg": a.get("r", ""),
            "type": a.get("t", ""),
            "category": a.get("category", ""),          # A1 light .. A5 heavy, A7 helicopter, B1 glider
            "mil": bool((a.get("dbFlags") or 0) & 1),   # military, from the aircraft database
            "operator": a.get("ownOp", ""),
            "lat": lat, "lon": lon,
            # when this position was measured (feeds report how many seconds old it is)
            "pos_time": round(fetched - float(a.get("seen_pos") or a.get("seen") or 0), 2),
            "alt_ft": int(alt),
            "speed_kt": int(a.get("gs") or 0),
            "track": a.get("track"),
            "climb": a.get("baro_rate") or a.get("geom_rate") or 0,
            "dist_nm": round(dist, 1),
            "bearing": round(bearing(cfg["lat"], cfg["lon"], lat, lon)),
        })
    for p in out:
        svc = service_of(p["callsign"], p["operator"])
        if svc:
            p["service"] = svc
            p["mil"] = False
            p["operator"] = p["operator"] or svc
        k = kind_of(p)
        if k:
            p["kind"] = k
    out.sort(key=lambda p: p["dist_nm"])
    return out


# Police, air ambulance, coastguard and border aircraft are often listed as "military" in the aircraft database
# (it marks many government aircraft) - they're emergency services, so show them as what they are.
SERVICE_CALLSIGNS = {"UKP": "Police", "HLE": "Air ambulance", "SRD": "Coastguard"}   # UK CAA designators
SERVICE_WORDS = [
    ("Police", r"police|polizei|politi|polic[ií]a|polizia|gendarmer|constabulary|sheriff|\bnpas\b"),
    ("Air ambulance", r"air ambulance|ambulance|\bhems\b|medevac|rettung|helimed|air medical|careflight"),
    ("Coastguard", r"coast ?guard|search and rescue|kustwacht|garde.?c[oô]tes"),
    ("Border force", r"border|customs|grenzschutz|douane"),
    ("Fire service", r"fire (service|department|brigade)|cal ?fire|forest fire"),
]


# business / private jets (by ICAO type) - these operators get our own "Private jet" badge, never a company logo
BIZJET = re.compile(r"^(GLF\d|GLEX|GL5T|GL7T|GL8T|G150|G280|CL30|CL35|CL60|CRJX|C25[A-C]|C25M|C500|C501|C510|C525|C526|C550|C551|"
                    r"C55B|C560|C56X|C650|C680|C68A|C700|C750|LJ\d\d|LJ\d\d\d|FA\d\w|F2TH|F900|FA7X|FA8X|FA6X|E50P|E55P|E545|E550|"
                    r"PC24|H25[A-C]|HDJT|PRM1|BE40|EA50|SF50|ASTR|GALX|WW24|E135L|E35L|A318CJ|BBJ\d?|ACJ\d*)$")
SERVICE_KIND = {"Police": "police", "Air ambulance": "ambulance", "Coastguard": "coastguard",
                "Border force": "border", "Fire service": "fire"}


def kind_of(p):
    """What sort of operator this is, for the badge shown when there's no airline logo."""
    if p.get("service"):
        return SERVICE_KIND.get(p["service"], "")
    if p.get("mil"):
        return "military"
    if BIZJET.match((p.get("type") or "").upper()):
        return "private"
    return ""


def service_of(callsign, operator):
    cs = (callsign or "").strip().upper()
    if cs[:3] in SERVICE_CALLSIGNS and cs[3:4].isdigit():
        return SERVICE_CALLSIGNS[cs[:3]]
    op = operator or ""
    for name, rx in SERVICE_WORDS:
        if re.search(rx, op, re.I):
            return name
    return ""


def get_all():
    """Fetch once per poll at the widest radius; board and ceiling both read this."""
    cfg = load_config()
    with LOCK:
        f = cfg.get("follow")
        key = (("follow", f["hex"]) if f else (round(cfg["lat"], 4), round(cfg["lon"], 4)), cfg.get("source"),
               bool(cfg.get("military_only")))
        if key != LAST["key"]:
            LAST.update(data=None, key=key)
            if not f and not LAST.get("was_follow"): DEMO.clear()
            LAST["was_follow"] = bool(f)
        src = cfg.get("source", "adsblol")
        every = cfg.get("poll_seconds", 5)
        if src == "adsblol":
            n = max(1, len([x for x in (cfg.get("data_pool") or ["adsblol"]) if x in PROVIDERS]))
            every = max(every, 5 if n == 1 else 3)     # each provider still only asked every ~6-9 s
        if LAST["data"] and time.time() - LAST["t"] < every:
            return LAST["data"]
        if not cfg["home_set"] and not cfg.get("away"):    # no home yet: nothing to look at, so don't ask the internet
            return {"ok": True, "source": src, "time": time.time(), "planes": [], "provider": "", "needs_home": True}
        try:
            if src == "adsblol":
                raw = with_aerial(cfg, fetch_adsblol)
            else:
                raw = {"local": fetch_local, "demo": fetch_demo}[src](cfg)
            if f:
                raw = track_followed(raw, cfg, src)
            raw, keep, tracked, areas = merge_extras(raw, cfg, src)
            planes = normalise(raw, cfg, fetch_radius(cfg), keep)
            for p in planes:
                hx = p["hex"].lower()
                if hx in tracked:
                    p["tracked"] = True
                elif hx in areas and p["dist_nm"] > cfg["radius_nm"]:
                    p["area"] = areas[hx]
            queue_routes(planes[:40], cfg)
            for p in planes:
                c = ROUTE_CACHE.get(p["callsign"])
                p["route"] = c[1] if c else None
                mark_ground(p)
            data = {"ok": True, "source": src, "time": time.time(), "planes": planes,
                    "provider": PROVIDERS[POOL["last"]]["name"] if src == "adsblol" else ""}
            HEALTH["last_ok"] = time.time()
            try:
                observe(planes, cfg)
            except Exception as e:
                print("logbook:", e, flush=True)
        except Exception as e:
            HEALTH["last_error"] = str(e)
            print("fetch failed:", e)
            data = dict(LAST["data"] or {"planes": []})
            data.update({"ok": False, "error": str(e), "busy": isinstance(e, RateLimited)})
        LAST.update(t=time.time(), data=data)
        return data


# ---------------------------------------------------------------- health, alerts, logbook
HEALTH = {"last_ok": time.time(), "last_error": ""}
ALERT = {"id": 0, "text": "", "kind": "", "time": 0}
ALERTED = {}                       # hex -> time last alerted (so each plane alerts once)
SPECIAL = {                        # aircraft spotters get excited about
    "A388": "Airbus A380 superjumbo", "A124": "Antonov An-124", "A225": "Antonov An-225", "A3ST": "Airbus Beluga",
    "B741": "Boeing 747", "B742": "Boeing 747", "B743": "Boeing 747", "B744": "Boeing 747", "B748": "Boeing 747-8",
    "B74S": "Boeing 747SP", "B52": "B-52 bomber", "C17": "C-17 Globemaster", "A400": "A400M Atlas", "C5M": "C-5 Galaxy",
    "E3TF": "E-3 AWACS", "E3CF": "E-3 AWACS", "K35R": "KC-135 tanker", "RC35": "RC-135 Rivet Joint", "U2": "U-2 spy plane",
    "B1": "B-1 bomber", "B2": "B-2 stealth bomber", "IL76": "Ilyushin Il-76", "CONC": "Concorde", "LANC": "Avro Lancaster",
    "SPIT": "Supermarine Spitfire", "HURI": "Hawker Hurricane", "B17": "B-17 Flying Fortress", "DC3": "Douglas DC-3",
    "V22": "V-22 Osprey", "EUFI": "Eurofighter Typhoon", "F35": "F-35 Lightning", "A10": "A-10 Warthog",
}
EMERGENCY = {"7700": "EMERGENCY (squawk 7700)", "7600": "radio failure (squawk 7600)", "7500": "hijack code (squawk 7500)"}
LOGBOOK_PATH = os.path.join(HERE, "logbook.json")
LOGBOOK = {"loaded": False, "dirty": False, "saved": 0}


HELI_TYPES = re.compile(r"^(EC\d\d|H1[2-6]\d|H160|AS\d\d\w?|R22|R44|R66|A109|A119|A139|A169|A189|AW\d+|EH10|S76|S92|B06|B407|B429|"
                        r"B412|NH90|H47|H60|H64|PUMA|LYNX|WILD|MRLN|EXPL|MD52|MD60|G2CA|CABR|BK17|EC2\d)$")


# piston singles/twins and light turboprops: a "758 mph Piper Cherokee" is bad data
LIGHT_TYPES = re.compile(r"^(C1[0-9]{2}|C2[0-9]{2}|C3[0-9]{2}|C4[0-9]{2}|P28[A-Z]?|P32R|PA\d\d|P46T|SR2[02]|DA[24]\d|DA62|DR40|AA5|"
                         r"BE(3[356]|5[58]|76|9L|20)|M20[PT]|TB[0-9]{1,2}|RV\d+|C42|EV97|AR15|TOBA|SIRA|GLAS|PC12|TBM\d|F406|BN2P|DHC2|DHC6|"
                         r"C208|P68|EUPA|ULAC|GLID|DG\d+|ASK\d+|LS\d|JAB\d|PIVI|CRUZ)$")


def record_ok(e):
    """Is this a believable record? Feeds sometimes send nonsense (a helicopter at 2,000+ mph)."""
    t = (e.get("type") or "").upper()
    heli = bool(HELI_TYPES.match(t))
    fast = t in SPECIAL or bool(re.match(r"^(F\d|EUFI|TOR|RFAL|A10|B1|B2|B52|K35R|U2|SR71|T38|HAWK|M2000|GRIP)", t))
    spd, alt = e.get("speed_kt") or 0, e.get("alt_ft") or 0
    light = e.get("cat") in ("A1", "B1", "B4") or bool(LIGHT_TYPES.match(t))
    if light and (spd > 260 or alt > 30000):
        return False
    if spd > (180 if heli else 1400 if fast else 700):
        return False
    if alt > (25000 if heli else 75000 if fast else 51000):
        return False
    return True


GROUND_TYPES = {"GND", "TWR", "SERV", "EMER", "GRND", "SRV", "VEH", "TUG", "OBST"}
def is_ground(p):
    return (p.get("type") or "").upper() in GROUND_TYPES or str(p.get("category") or "").upper() in ("C1", "C2", "C3", "C4", "C5")


def logbook():
    if not LOGBOOK["loaded"]:
        try:
            LOGBOOK.update(json.load(open(LOGBOOK_PATH)))
        except (OSError, ValueError):
            pass
        LOGBOOK.setdefault("days", {}); LOGBOOK.setdefault("airlines", {}); LOGBOOK.setdefault("types", {})
        LOGBOOK.setdefault("type_counts", {}); LOGBOOK.setdefault("seen", []); LOGBOOK.setdefault("recent", [])
        LOGBOOK.setdefault("airline_counts", {}); LOGBOOK.setdefault("records", {}); LOGBOOK.setdefault("specials", {})
        LOGBOOK.setdefault("mil", 0)
        # throw out records made by bad data (a "2,486 mph" R44 helicopter) - from before the check below
        for book in [LOGBOOK["records"]] + [d.get("rec", {}) for d in LOGBOOK["days"].values()]:
            for key in [k for k, e in book.items() if isinstance(e, dict) and not record_ok(e)]:
                book.pop(key, None)
        # airport vehicles and towers send ADS-B too ("GND", "TWR", "SERV", "EMER") - they aren't aircraft
        for k in ("types", "type_counts", "type_pic", "mil_types"):
            for t in [t for t in LOGBOOK.get(k, {}) if t in GROUND_TYPES]:
                LOGBOOK[k].pop(t, None)
        for d in LOGBOOK["days"].values():
            for t in [t for t in d.get("types", {}) if t in GROUND_TYPES]:
                d["types"].pop(t, None)
        LOGBOOK["loaded"] = True
    return LOGBOOK


ALERT_Q = []                       # waiting alerts - shown one at a time, ~20 s each


def raise_alert(text, kind):
    print("ALERT:", text, flush=True)
    if kind == "emergency":
        ALERT_Q.insert(0, (text, kind))
    elif len(ALERT_Q) < 5:
        ALERT_Q.append((text, kind))
    current_alert()


def current_alert():
    """The alert the screens should be showing now (None when nothing new in the last 90 s)."""
    if ALERT_Q and time.time() - ALERT["time"] > 22:
        text, kind = ALERT_Q.pop(0)
        ALERT.update(id=ALERT["id"] + 1, text=text, kind=kind, time=time.time())
    return ALERT if time.time() - ALERT["time"] < 90 else None


def observe(planes, cfg):
    """Called on every fresh fetch: fills the spotter logbook (home sky only) and raises alerts."""
    now = time.time()
    home = not cfg.get("away") and not cfg.get("follow")
    lb = logbook()
    today = time.strftime("%Y-%m-%d")
    day = lb["days"].setdefault(today, {"count": 0, "hex": []})
    seen = set(lb["seen"])
    lb.setdefault("started", today)
    new_alert = False                  # at most one logbook pop-up per update
    roll_specials(lb, today)
    if (lb.get("sp_today") or {}).get("day") != today:
        lb["sp_today"] = {"day": today, "hex": {}}
    for p in planes:
        hx, cs = p.get("hex", ""), p.get("callsign", "")
        p["special"] = live_special(p) or lb["sp_today"]["hex"].get(hx)
        near = p["dist_nm"] <= cfg.get("radius_nm", 25)
        # ---- logbook
        if home and near and hx and not is_ground(p):
            t = (p.get("type") or "").upper()
            m0 = re.match(r"^([A-Z]{3})\d", cs)
            al = m0.group(1) if m0 else ""
            if hx not in day["hex"]:
                day["hex"].append(hx); day["count"] += 1; lb["dirty"] = True
                hrs = day.setdefault("hours", [0] * 24); hrs[time.localtime(now).tm_hour] += 1
                if t:
                    lb["type_counts"][t] = lb["type_counts"].get(t, 0) + 1
                    day.setdefault("types", {})[t] = day.get("types", {}).get(t, 0) + 1
                nm = (p.get("route") or {}).get("airline") or p.get("operator") or ""
                if al and nm:
                    lb.setdefault("names", {})[al] = nm[:40]
                if al and p.get("kind"):
                    lb.setdefault("kinds", {})[al] = p["kind"]
                if al:
                    lb["airline_counts"][al] = lb["airline_counts"].get(al, 0) + 1
                    if t:   # airline + type pairs seen: tells the livery studio which pictures matter
                        pr = lb.setdefault("pairs", {}); pr[f"{al}-{t}"] = pr.get(f"{al}-{t}", 0) + 1
                    day.setdefault("air", {})[al] = day.get("air", {}).get(al, 0) + 1
                if not p["special"]:
                    p["special"] = claim_special(lb, p, al, t)
                    if p["special"]:
                        lb["sp_today"]["hex"][hx] = p["special"]
                sk = p["special"]
                if sk:                       # a special livery flew over - the book's secret collection
                    e = lb.setdefault("specials_seen", {}).setdefault(sk, {"first": today, "count": 0})
                    e["count"] += 1; e["last"] = today; lb["dirty"] = True
                    if cfg.get("alerts", True):
                        spx = specials().get(sk, {})
                        if spx.get("ghost"):
                            raise_alert(f"👻 Ghost flight! {spx.get('name', sk)} is haunting {cs or p.get('reg', '')} - a jet that no longer flies in these colours", "logbook")
                        else:
                            raise_alert(f"✨ Secret special overhead: {spx.get('name', sk)}! ({cs or p.get('reg', '')})", "logbook")
                if p.get("mil") and t:      # military types for the Spotter's Book collection
                    lb.setdefault("mil_types", {}).setdefault(t, today)
                if p.get("mil"):
                    lb["mil"] += 1; day["mil"] = day.get("mil", 0) + 1
                note_feats(lb, p, cs, t, today, now, day)
                if t and t not in lb.setdefault("type_pic", {}) and len(lb["type_pic"]) < 600:
                    # first one of each type: kept for the book's picture gallery (photo lookup + colours)
                    lb["type_pic"][t] = {"hex": hx, "al": al, "reg": p.get("reg", ""), "cat": p.get("category", ""),
                                         "mil": bool(p.get("mil")), "date": today}
                if t in SPECIAL and t not in lb["specials"]:
                    lb["specials"][t] = today
            # records: today's and all-time (highest, fastest, closest, lowest flying)
            rec_day = day.setdefault("rec", {})
            entry = {"callsign": cs or p.get("reg", ""), "type": t, "airline": al, "date": today,
                     "alt_ft": p["alt_ft"], "speed_kt": p.get("speed_kt") or 0, "dist_nm": round(p["dist_nm"], 1),
                     "cat": p.get("category", "")}
            ok = record_ok(entry)
            for key, val, better in (("highest", p["alt_ft"] if ok else None, lambda a, b: a > b),
                                     ("fastest", (p.get("speed_kt") or 0) if ok else None, lambda a, b: a > b),
                                     ("closest", p["dist_nm"], lambda a, b: a < b),
                                     ("lowest", p["alt_ft"] if p["alt_ft"] > 300 else None, lambda a, b: a < b)):
                if val is None:
                    continue
                field = {"highest": "alt_ft", "fastest": "speed_kt", "closest": "dist_nm", "lowest": "alt_ft"}[key]
                for book in (rec_day, lb["records"]):
                    cur = book.get(key)
                    if cur is None or better(val, cur[field]):
                        book[key] = entry; lb["dirty"] = True
            if hx not in seen:
                seen.add(hx); lb["seen"].append(hx)
            m = re.match(r"^([A-Z]{3})\d", cs)
            for kind, code in (("airline", m.group(1) if m else ""), ("type", (p.get("type") or "").upper())):
                book = lb["airlines" if kind == "airline" else "types"]
                if code and code not in book:
                    book[code] = today; lb["dirty"] = True
                    lb["recent"] = ([{"kind": kind, "code": code, "callsign": cs, "date": today}] + lb["recent"])[:30]
                    # only once the book is a few days old - otherwise week one is nothing but alerts
                    if cfg.get("alerts", True) and lb.get("started", today) <= time.strftime("%Y-%m-%d", time.localtime(now - 3 * 86400)) and not new_alert:
                        new_alert = True
                        what = "new airline" if kind == "airline" else "new aircraft type"
                        raise_alert(f"📒 {what} for your logbook: {code} ({cs or p.get('reg', '')})", "logbook")
        # ---- alerts (once per plane every 6 hours)
        if not cfg.get("alerts", True) or not hx or now - ALERTED.get(hx, 0) < 6 * 3600:
            continue
        sq = p.get("squawk") or ""
        reason = None
        if (cs or "").upper() == "AF1":     # only used with the US president on board - about as rare as it gets
            reason, kind = "🇺🇸 Air Force One! The US President's plane is on your board - callsign AF1", "special"
        elif sq in EMERGENCY:
            reason, kind = f"⚠️ {cs or hx.upper()} – {EMERGENCY[sq]}", "emergency"
        elif near and (p.get("type") or "").upper() in SPECIAL:
            reason, kind = f"✈️ {SPECIAL[p['type'].upper()]} overhead – {cs or p.get('reg', '')}", "special"
        elif near and p.get("mil"):
            reason, kind = f"🎖️ Military aircraft overhead – {cs or p.get('reg', '')}", "military"
        if reason:
            ALERTED[hx] = now
            raise_alert(reason, kind)
    # keep the file small: 60 days of daily counts, the last 50,000 different aircraft
    for d in sorted(lb["days"])[:-60]:
        lb["days"].pop(d)
    for d in sorted(lb["days"])[:-1]:
        for k in ("hex", "types", "hours"):
            lb["days"][d].pop(k, None)
    lb["seen"] = lb["seen"][-50000:]
    if lb["dirty"] and now - lb["saved"] > 300:
        save_logbook()


# ---- badge moments (1.29): things that only count at the moment they happen, kept as {feat: first date}
FEAT_TYPES = {"warbird": {"SPIT", "LANC", "HURI", "P51", "DC3", "DAKO", "B17", "MOSQ"}, "beluga": {"A3ST", "A337"},
              "dreamlifter": {"BLCF"}, "antonov": {"A124", "A225", "AN12", "A148"}, "osprey": {"V22"}, "chinook": {"H47", "CH47"},
              "spyplane": {"U2", "E3TF", "E3CF", "RC135", "R135", "P8", "E7WT"}, "warthog": {"A10"}, "buff": {"B52"}}
# airlines and air forces with famous radio callsigns (the name ATC says instead of the code) - "Say again?" badge
RADIO_NAMES = {"BAW": "Speedbird", "SHT": "Shuttle", "EIN": "Shamrock", "SAA": "Springbok", "CAL": "Dynasty",
               "EXS": "Channex", "TOM": "Tomjet", "LOG": "Logan", "RCH": "Reach", "RRR": "Ascot", "GTI": "Giant",
               "CLX": "Cargolux", "BOX": "German Cargo", "DHK": "World Express", "AFR": "Airfrans", "EZS": "Topswiss",
               "EJU": "Alpine", "AUR": "Ayline", "JAL": "Japanair", "QTR": "Qatari", "ICE": "Iceair", "KAL": "Koreanair",
               "SWA": "Southwest", "ASA": "Alaska", "UAE": "Emirates", "ANZ": "New Zealand"}
NIGHT_FREIGHT = {"FDX", "UPS", "DHK", "BCS", "BOX", "CLX", "GTI", "ABW", "CKS", "MPH", "TAY", "CAO", "CKK", "ABR"}


def note_feats(lb, p, cs, t, today, now, day):
    f = lb.setdefault("feats", {})
    def got(k):
        if k not in f:
            f[k] = today; lb["dirty"] = True
    hr = time.localtime(now).tm_hour
    if hr < 4: got("night_owl")
    if hr == 5: got("early_bird")
    alt, spd, dist = p.get("alt_ft") or 0, p.get("speed_kt") or 0, p.get("dist_nm") or 99
    ok = record_ok({"alt_ft": alt, "speed_kt": spd, "type": t, "cat": p.get("category", "")})
    if ok and spd >= 610: got("jet_stream")                 # ~700 mph over the ground: riding a winter jet stream
    if ok and alt >= 45000: got("edge_of_space")
    if ok and alt >= 50000: got("fl500")                     # flight level 500 - bizjets and spy planes only
    if 300 < alt <= 1500 and dist <= 2: got("buzzed")
    sq = p.get("squawk") or ""
    if sq == "7700": got("mayday")
    if sq == "7600": got("radio_silence")
    if sq == "7000" and 0 < alt < 6000: got("sq7000")          # UK conspicuity code: a light aircraft flying VFR
    al3 = cs[:3] if len(cs) > 3 and cs[:3].isalpha() and cs[3:4].isdigit() else ""
    if al3 in RADIO_NAMES: got("rn_" + al3)
    if cs.upper() == "AF1": got("af1")
    if al3 == "RCH": got("reach")
    if al3 == "RRR": got("ascot")
    if al3 in NIGHT_FREIGHT and hr < 4: got("night_freight")
    if cs.startswith("KRF"): got("royal")
    if len(cs) >= 4 and cs.isalnum() and cs == cs[::-1]: got("palindrome")
    for k, types in FEAT_TYPES.items():
        if t in types: got(k)
    dt = day.get("types", {})
    if "A388" in dt and any(x.startswith("B74") for x in dt): got("double_decker")
    md = time.strftime("%m-%d", time.localtime(now))
    if (md == "12-24" and hr >= 17) or md == "12-25": got("santa")
    w = (WEATHER.get("data") or {}).get("symbol") or ""
    if "thunder" in w: got("storm_chaser")
    if day.get("count", 0) >= 100: got("rush_hour")
    reg = re.sub(r"[^A-Z0-9]", "", (p.get("reg") or "").upper())
    if reg:
        rd = lb.setdefault("reg_days", {})
        e = rd.get(reg)
        if not e or e[1] != today:
            rd[reg] = [(e[0] if e else 0) + 1, today]
            if rd[reg][0] >= 5: got("old_friend")
        if len(rd) > 4000:                  # keep the busiest regulars only
            for k in sorted(rd, key=lambda k: (rd[k][0], rd[k][1]))[:1000]:
                rd.pop(k)
    st = day_streak(lb["days"])
    if st >= 7: got("streak7")
    if st >= 30: got("streak30")


def day_streak(days):
    """Days in a row (ending today or yesterday) with at least one plane logged."""
    n, d = 0, time.time()
    if not days.get(time.strftime("%Y-%m-%d", time.localtime(d)), {}).get("count"):
        d -= 86400
    while days.get(time.strftime("%Y-%m-%d", time.localtime(d)), {}).get("count"):
        n += 1; d -= 86400
    return n


def save_logbook():
    lb = logbook()
    data = {k: lb[k] for k in ("days", "airlines", "types", "type_counts", "seen", "recent", "started",
                               "airline_counts", "records", "specials", "mil", "names", "kinds", "type_pic", "pairs", "mil_types", "specials_seen", "sp_pending", "sp_roll", "sp_today", "feats", "reg_days") if k in lb}
    tmp = LOGBOOK_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, separators=(",", ":"))
    os.replace(tmp, LOGBOOK_PATH)
    lb.update(dirty=False, saved=time.time())


def logbook_summary():
    lb = logbook()
    today = time.strftime("%Y-%m-%d")
    days = lb["days"]
    week = sorted(days)[-7:]
    rare = sorted(((n, t) for t, n in lb["type_counts"].items()), key=lambda x: x[0])[:5]
    td = days.get(today, {})
    best = max(days.items(), key=lambda kv: kv[1].get("count", 0)) if days else (today, {"count": 0})
    return {"today": td.get("count", 0),
            "today_airlines": sorted(td.get("air", {}).items(), key=lambda kv: -kv[1]),
            "today_types": sorted(td.get("types", {}).items(), key=lambda kv: -kv[1]),
            "today_records": td.get("rec", {}), "today_hours": td.get("hours", [0] * 24), "today_mil": td.get("mil", 0),
            "records": lb.get("records", {}), "specials": lb.get("specials", {}), "mil_total": lb.get("mil", 0),
            "airline_counts": lb.get("airline_counts", {}), "type_counts": lb.get("type_counts", {}), "pairs": lb.get("pairs", {}), "mil_types": lb.get("mil_types", {}), "specials_seen": lb.get("specials_seen", {}),
            "feats": lb.get("feats", {}), "streak": day_streak(days),
            "names": lb.get("names", {}), "kinds": lb.get("kinds", {}), "type_pic": lb.get("type_pic", {}), "started": lb.get("started"), "best_day": {"date": best[0], "count": best[1].get("count", 0)},
            "week": sum(days[d].get("count", 0) for d in week),
            "all_time": len(lb["seen"]),
            "airlines": len(lb["airlines"]), "types": len(lb["types"]),
            "airline_list": sorted(lb["airlines"].items(), key=lambda kv: kv[1], reverse=True)[:200],
            "type_list": sorted(lb["types"].items(), key=lambda kv: kv[1], reverse=True)[:200],
            "rarest": [{"type": t, "seen": n} for n, t in rare],
            "recent": lb["recent"][:15],
            "by_day": [{"date": d, "count": days[d].get("count", 0)} for d in sorted(days)[-14:]]}


# ---------------------------------------------------------------- weather (optional, for the idle clock)
WEATHER = {"t": 0, "data": None}
WMO = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy", 45: "Fog", 48: "Fog", 51: "Drizzle", 53: "Drizzle",
       55: "Drizzle", 61: "Rain", 63: "Rain", 65: "Heavy rain", 71: "Snow", 73: "Snow", 75: "Heavy snow",
       80: "Showers", 81: "Showers", 82: "Heavy showers", 95: "Thunderstorm", 96: "Thunderstorm", 99: "Thunderstorm"}


def weather_now(cfg):
    """Current weather from Open-Meteo (free for personal use; needs their paid plan for a product)."""
    if not cfg.get("weather"):
        return None
    if time.time() - WEATHER["t"] >= 1800:
        WEATHER["t"] = time.time()
        threading.Thread(target=fetch_weather, args=(cfg,), daemon=True).start()
    return WEATHER["data"]


MET_SYMBOLS = {"clearsky": "Clear", "fair": "Fair", "partlycloudy": "Partly cloudy", "cloudy": "Cloudy", "fog": "Fog",
               "lightrain": "Light rain", "rain": "Rain", "heavyrain": "Heavy rain", "lightrainshowers": "Light showers",
               "rainshowers": "Showers", "heavyrainshowers": "Heavy showers", "lightsleet": "Light sleet", "sleet": "Sleet",
               "heavysleet": "Heavy sleet", "sleetshowers": "Sleet showers", "lightsnow": "Light snow", "snow": "Snow",
               "heavysnow": "Heavy snow", "snowshowers": "Snow showers", "rainandthunder": "Thunderstorm",
               "heavyrainandthunder": "Thunderstorm", "rainshowersandthunder": "Thunder showers"}


def datetime_utc(iso):
    """'2026-11-20T21:00:00Z' -> unix time"""
    import calendar
    return calendar.timegm(time.strptime(iso, "%Y-%m-%dT%H:%M:%SZ"))


def fetch_weather(cfg):
    """Current weather from MET Norway (api.met.no) - free for any use, CC BY 4.0, credit MET Norway.
    Their terms ask for an identifying User-Agent and no more than 4 decimals in coordinates."""
    try:
        url = (f"https://api.met.no/weatherapi/locationforecast/2.0/compact?lat={cfg['home_lat']:.3f}"
               f"&lon={cfg['home_lon']:.3f}")
        req = urllib.request.Request(url, headers={"User-Agent": f"SkyBoard/{version()} https://www.studiostrata.uk/flight_deck/board"})
        with urllib.request.urlopen(req, timeout=10) as r:
            d = json.loads(r.read().decode())
        ts = d["properties"]["timeseries"]
        now = ts[0]["data"]
        sym = (now.get("next_1_hours") or now.get("next_6_hours") or {}).get("summary", {}).get("symbol_code", "")
        base = sym.split("_")[0]
        nice = lambda c: MET_SYMBOLS.get(c.split("_")[0], c.split("_")[0].replace("and", " & ").capitalize())
        # next 12 hours, hour by hour
        hours = []
        for t in ts[:13]:
            dd = t["data"]; n1 = dd.get("next_1_hours") or {}
            hours.append({"t": t["time"], "temp": round(dd["instant"]["details"]["air_temperature"]),
                          "symbol": n1.get("summary", {}).get("symbol_code", ""),
                          "rain": n1.get("details", {}).get("precipitation_amount", 0)})
        # the week: high/low, rain and the midday picture for each local day
        days = {}
        for t in ts:
            lt = time.localtime(datetime_utc(t["time"]))
            key = time.strftime("%Y-%m-%d", lt)
            dd = t["data"]; tmp = dd["instant"]["details"]["air_temperature"]
            day = days.setdefault(key, {"date": key, "hi": tmp, "lo": tmp, "rain": 0.0, "symbol": "", "best": 99})
            day["hi"] = max(day["hi"], tmp); day["lo"] = min(day["lo"], tmp)
            n = dd.get("next_1_hours") or dd.get("next_6_hours") or {}
            if "next_1_hours" in dd:
                day["rain"] += n.get("details", {}).get("precipitation_amount", 0)
            elif "next_6_hours" in dd:              # 6-hourly part of the forecast: steps don't overlap
                day["rain"] += n.get("details", {}).get("precipitation_amount", 0)
            score = abs(lt.tm_hour - 13)
            if n.get("summary") and score < day["best"]:
                day["best"] = score; day["symbol"] = n["summary"]["symbol_code"]
        week = [{"date": v["date"], "hi": round(v["hi"]), "lo": round(v["lo"]), "rain": round(v["rain"], 1),
                 "symbol": v["symbol"], "desc": nice(v["symbol"]) if v["symbol"] else ""}
                for v in sorted(days.values(), key=lambda x: x["date"])][:7]
        det = now["instant"]["details"]
        WEATHER["data"] = {"temp": round(now["instant"]["details"]["air_temperature"]),
                           "cloud": round(det.get("cloud_area_fraction", 30) / 100, 2),
                           "wind_dir": det.get("wind_from_direction", 240), "wind_ms": det.get("wind_speed", 5),
                           "wind_mph": round(now["instant"]["details"].get("wind_speed", 0) * 2.237),
                           "desc": MET_SYMBOLS.get(base, base.replace("and", " & ").capitalize()), "symbol": sym,
                           "hours": hours, "week": week, "updated": int(time.time())}
    except Exception as e:
        print("weather:", e, flush=True)


def summary():
    """Small JSON for Home Assistant and other smart-home systems."""
    cfg = load_config()
    d = get_overhead()
    near = (d.get("planes") or [None])[0]
    r = (near or {}).get("route") or {}
    return {"count": d.get("count", 0), "nearest_callsign": (near or {}).get("callsign"),
            "nearest_type": (near or {}).get("type"), "nearest_alt_ft": (near or {}).get("alt_ft"),
            "nearest_dist_nm": (near or {}).get("dist_nm"), "nearest_from": r.get("from"), "nearest_to": r.get("to"),
            "alert": ALERT["text"] if time.time() - ALERT["time"] < 300 else "",
            "today": logbook_summary()["today"], "asleep": is_asleep(cfg)}


def track_followed(raw, cfg, src):
    """Keep the followed plane's live position, fetching it directly if it isn't in the area list."""
    f = cfg["follow"]
    hit = next((a for a in raw if (a.get("hex") or "").lower() == f["hex"]), None)
    if hit is None and src == "adsblol":
        try:
            ac = http_json("https://api.adsb.lol/v2/hex/" + f["hex"]).get("ac") or []
            if ac:
                hit = ac[0]; raw = raw + [hit]
        except Exception as e:
            print("follow lookup failed:", e, flush=True)
    now = time.time()
    if hit is not None and hit.get("lat") is not None:
        FOLLOW_POS[f["hex"]] = {"lat": hit["lat"], "lon": hit["lon"], "t": now}
    else:
        last = FOLLOW_POS.get(f["hex"], {}).get("t") or f.get("t", now)
        if now - last > 15 * 60:          # landed or out of coverage for 15 min: go home
            print("lost", f["callsign"], "- stopping follow", flush=True)
            threading.Thread(target=apply_settings, args=({"follow": None},), daemon=True).start()
    return raw


def get_overhead():
    cfg = load_config()
    d = get_all()
    if cfg.get("follow"):
        # lock onto the followed plane; distance and direction are measured from home
        hx = cfg["follow"]["hex"]
        planes = [dict(p) for p in d["planes"] if p["hex"].lower() == hx][:1]
        add_journeys(planes)
        for p in planes:
            p["dist_nm"] = round(haversine_nm(cfg["home_lat"], cfg["home_lon"], p["lat"], p["lon"]), 1)
            p["bearing"] = round(bearing(cfg["home_lat"], cfg["home_lon"], p["lat"], p["lon"]))
            p["followed"] = True
        return {"ok": d["ok"], "error": d.get("error"), "source": d.get("source"),
                "time": int(d.get("time", time.time())), "count": len(planes),
                "following": cfg["following"], "planes": planes}
    reach = max(cfg["radius_nm"], cfg.get("ceiling_radius_nm", 0)) if cfg.get("military_only") else cfg["radius_nm"]
    near = board_filter([p for p in d["planes"] if p["dist_nm"] <= reach or p.get("area")], cfg)
    pinned = [p for p in d["planes"] if p.get("tracked")]
    planes = add_journeys(pinned + limit_planes([p for p in near if not p.get("tracked")], cfg))
    return {"ok": d["ok"], "error": d.get("error"), "source": d.get("source"),
            "time": int(d.get("time", time.time())), "count": len(planes),
            "planes": planes[:cfg.get("max_rows", 12)]}


# ---------------------------------------------------------------- filters (what kinds of plane to show)
TYPE_GROUPS = ("commercial", "small_jets", "light", "heli", "other")


def plane_group(p):
    """ADS-B emitter category -> the five groups on the Filters screen."""
    c = (p.get("category") or "").upper()
    if c in ("A3", "A4", "A5", "A6"):
        return "commercial"
    if c == "A2":
        return "small_jets"
    if c == "A1":
        return "light"
    if c == "A7":
        return "heli"
    if c:
        return "other"
    # no category broadcast (some feeds/aircraft) - guess from the ICAO type code
    t = (p.get("type") or "").upper()
    if re.match(r"^(A3\d\d|A2\d\w|BCS\d|B7\d\w|B3\dM|E1[79]\d|E2\d\d|E75\w|CRJ\w|AT[47]\d|DH8\w|MD\d\d|A3\d\w)$", t):
        return "commercial"
    if re.match(r"^(C25\w|C5\d\w|C68A|C700|CL[36]\d|GL[FE]\w|GLEX|F900|F2TH|FA[78]X|LJ\d\d|E5[05]P|PC24|HDJT|PRM1|SF50)$", t):
        return "small_jets"
    if re.match(r"^(C1\d\d|C2\d\d|PA\d\d|P28\w|SR2\d|DA4\d|DA62|BE\d\d|PC12|TBM\w|M20P|AA5|RV\d+)$", t):
        return "light"
    if re.match(r"^(EC\d\d|H1[2-6]\d|H160|AS\d\d|R22|R44|R66|A109|A119|A139|A169|AW\d+|EH10|S76|S92|B06|B407|B429|NH90|H47|H60|MRLN)$", t):
        return "heli"
    return "other"


def board_filter(planes, cfg):
    """Aircraft types, airlines, altitude band and unknown routes. Followed and tracked planes always pass."""
    show = cfg.get("show_types") or {}
    airlines = set(cfg.get("airlines") or [])
    lo, hi = cfg.get("min_altitude_ft", 0) or 0, cfg.get("max_altitude_ft", 0) or 0
    unknown = cfg.get("show_unknown_routes", True)
    f = cfg.get("follow")
    out = []
    for p in planes:
        if p.get("tracked") or (f and p["hex"].lower() == f["hex"]):
            out.append(p); continue
        if show.get(plane_group(p), True) is False:
            continue
        if airlines and p.get("callsign", "")[:3].upper() not in airlines:
            continue
        if p["alt_ft"] < lo or (hi and p["alt_ft"] > hi):
            continue
        if not unknown and not p.get("route"):
            continue
        out.append(p)
    return out


# ---------------------------------------------------------------- tracked flights (up to 5) and extra areas
TRACK = {}            # query -> {"hex","callsign","seen","resolved","ever","raw"}
AREA_RAW = {}         # area name -> (time, [aircraft])
TRACK_HISTORY_PATH = os.path.join(HERE, "tracking.json")
TRACK_HISTORY = []
try:
    TRACK_HISTORY = json.load(open(TRACK_HISTORY_PATH))
except (OSError, ValueError):
    pass


def note_history(entry):
    TRACK_HISTORY.insert(0, entry)
    del TRACK_HISTORY[50:]
    try:
        with open(TRACK_HISTORY_PATH + ".tmp", "w") as fh:
            json.dump(TRACK_HISTORY, fh)
        os.replace(TRACK_HISTORY_PATH + ".tmp", TRACK_HISTORY_PATH)
    except OSError:
        pass


def extras_loop():
    """Every ~10 s: refresh tracked flights and extra areas in the background so the main fetch stays fast."""
    while True:
        try:
            cfg = load_config()
            src = cfg.get("source", "adsblol")
            now = time.time()
            wanted = {t["q"]: t for t in cfg.get("tracked") or []}
            for q in list(TRACK):
                if q not in wanted:
                    TRACK.pop(q)
            for q, t in wanted.items():
                st = TRACK.setdefault(q, {"hex": None, "callsign": q, "seen": 0, "resolved": 0, "ever": False, "raw": None})
                a = None
                # already in our own sky? then no extra request is needed
                if st["hex"]:
                    mine = next((p for p in (LAST.get("data") or {}).get("planes", []) if p["hex"].lower() == st["hex"]), None)
                    if mine and time.time() - (LAST.get("t") or 0) < 30:
                        st.update(seen=now, ever=True)
                        continue
                if st.get("checked") and now - st["checked"] < 30 and src != "demo":
                    continue                                 # each tracked flight: every 30 s is plenty
                st["checked"] = now
                if st["hex"] and src != "demo":
                    try:
                        ac = pool_get(cfg, "hex", hex=st["hex"])
                        a = next((x for x in ac if x.get("lat") is not None), None)
                    except Exception as e:
                        print("track:", e, flush=True)
                elif st["hex"]:
                    a = next((x for x in DEMO if x["hex"] == st["hex"]), None)
                if a is None and now - st["resolved"] > (20 if not st["hex"] else 300):
                    st["resolved"] = now                    # look it up again (new day = new airframe)
                    try:
                        hit = find_flight(q)
                        st.update(hex=hit["hex"], callsign=hit["callsign"] or q)
                        a = next((x for x in DEMO if x["hex"] == hit["hex"]), None) if src == "demo" else None
                    except Exception:
                        pass
                if a is not None:
                    st.update(seen=now, ever=True, raw=a, callsign=(a.get("flight") or st["callsign"]).strip())
                elif st["raw"] and now - st["seen"] > 120:
                    st["raw"] = None
                # landed / gone for 15 min after being seen: log it and (optionally) drop it
                if st["ever"] and now - st["seen"] > 15 * 60:
                    r = (ROUTE_CACHE.get(st["callsign"]) or (0, None))[1] or {}
                    note_history({"callsign": st["callsign"], "q": q, "from": r.get("from"), "to": r.get("to"),
                                  "added": t.get("added"), "ended": int(now)})
                    st.update(ever=False, hex=None, raw=None)
                    if t.get("auto_remove", True):
                        apply_settings({"tracked": [x for x in cfg.get("tracked") or [] if x["q"] != q]})
            # extra areas (not in demo mode - demo planes only fly around home)
            names = set()
            for ar in cfg.get("areas") or []:
                names.add(ar["name"])
                last = AREA_RAW.get(ar["name"], (0, []))[0]
                if src == "adsblol" and now - last > 30:
                    try:
                        url = "https://api.adsb.lol/v2/point/{:.4f}/{:.4f}/{}".format(ar["lat"], ar["lon"], int(ar["r_nm"]))
                        AREA_RAW[ar["name"]] = (now, http_json(url).get("ac", []) or [])
                    except Exception as e:
                        print("area:", e, flush=True)
            for n in list(AREA_RAW):
                if n not in names:
                    AREA_RAW.pop(n)
        except Exception as e:
            print("extras:", e, flush=True)
        time.sleep(10)


def merge_extras(raw, cfg, src):
    """Add tracked flights and extra-area planes to a fetch. Returns raw, keep-hexes, tracked-hexes, {hex: area}."""
    have = {(a.get("hex") or "").lower() for a in raw}
    tracked, areas = set(), {}
    raw = list(raw)
    for st in TRACK.values():
        if st["hex"]:
            tracked.add(st["hex"])
            if st["raw"] is not None and st["hex"] not in have:
                raw.append(st["raw"]); have.add(st["hex"])
    for ar in cfg.get("areas") or []:
        for a in AREA_RAW.get(ar["name"], (0, []))[1]:
            hx = (a.get("hex") or "").lower()
            if a.get("lat") is None:
                continue
            if haversine_nm(ar["lat"], ar["lon"], a["lat"], a["lon"]) <= ar["r_nm"]:
                areas.setdefault(hx, ar["name"])
                if hx not in have:
                    raw.append(a); have.add(hx)
    return raw, tracked | set(areas), tracked, areas


def tracking_status():
    cfg = load_config()
    out = []
    for t in cfg.get("tracked") or []:
        st = TRACK.get(t["q"]) or {}
        r = (ROUTE_CACHE.get(st.get("callsign") or "") or (0, None))[1] or {}
        p = st.get("raw")
        live = None
        if p:
            live = {"alt_ft": p.get("alt_baro") if isinstance(p.get("alt_baro"), (int, float)) else 0,
                    "dist_nm": round(haversine_nm(cfg["home_lat"], cfg["home_lon"], p["lat"], p["lon"])),
                    "speed_kt": int(p.get("gs") or 0)}
        out.append({"q": t["q"], "callsign": st.get("callsign") or t["q"], "auto_remove": t.get("auto_remove", True),
                    "hex": st.get("hex"), "live": live, "from": r.get("from"), "to": r.get("to"),
                    "status": "flying" if live else ("searching" if not st.get("hex") else "not seen right now")})
    return {"tracked": out, "history": TRACK_HISTORY[:36]}


# ---------------------------------------------------------------- place search: airports & airbases (offline) + addresses
PLACES_DB = []          # [name, icao, iata, lat, lon, city, country, kind]  kind: L large, M medium, S small, X military
KIND_NAME = {"L": "Airport", "M": "Airport", "S": "Airfield", "X": "Military airfield"}
NOMINATIM = {"t": 0, "cache": {}}


def places_db():
    if not PLACES_DB:
        try:
            PLACES_DB.extend(json.load(open(os.path.join(HERE, "data", "places.json"), encoding="utf-8")))
        except (OSError, ValueError) as e:
            print("places db:", e, flush=True)
    return PLACES_DB


_AP_GRID = {}


def nearest_airport(lat, lon, max_nm=3.0):
    """The airport/airfield a plane is sitting at (within max_nm), from data/places.json. Grid-indexed, built once."""
    if not _AP_GRID:
        for r in places_db():
            try:
                _AP_GRID.setdefault((int(r[3] // 0.5), int(r[4] // 0.5)), []).append(r)
            except (TypeError, IndexError):
                pass
    best, bd = None, max_nm
    gy, gx = int(lat // 0.5), int(lon // 0.5)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            for r in _AP_GRID.get((gy + dy, gx + dx), ()):
                d = haversine_nm(lat, lon, r[3], r[4])
                if d < bd:
                    best, bd = r, d
    return best


def mark_ground(p):
    """A plane on the ground: say which airport it's at. With no known route, that airport becomes where it's
    leaving from (destination stays unknown - free flight data has no timetables)."""
    if p.get("alt_ft", 1) > 0 or (p.get("speed_kt") or 0) > 80:
        return
    r = nearest_airport(p["lat"], p["lon"])
    if not r:
        return
    name = r[0]
    p["ground_at"] = {"name": name, "icao": r[1] or "", "iata": r[2] or "", "city": r[5] or ""}
    if not p.get("route"):
        p["route"] = {"from": r[2] or r[1] or "", "from_city": re.sub(r"\s+(International\s+)?Airport$", "", name) or r[5] or "",
                      "to": "", "to_city": "", "airline": "", "ground": True}


def airport_search(q, limit=8):
    """Airports, airfields and military bases worldwide from OurAirports (public domain) - works offline."""
    q = q.strip()
    up = q.upper()
    words = [w for w in re.split(r"[\s,]+", q.lower()) if w]
    if not words:
        return []
    scored = []
    rank = {"L": 0, "X": 1, "M": 2, "S": 3}
    for row in places_db():
        name, icao, iata, lat, lon, city, country, kind = row
        if up in (iata, icao):
            score = -10
        else:
            hay = re.split(r"[\s,()/-]+", f"{name} {city} {country} {icao} {iata}".lower())
            if not all(any(h.startswith(w) for h in hay) for w in words):
                continue
            score = (0 if name.lower().startswith(words[0]) else 2) + (0 if (city or "").lower().startswith(words[0]) else 1)
        scored.append((score, rank.get(kind, 4), row))
    scored.sort(key=lambda x: (x[0], x[1]))
    out = []
    for _, _, (name, icao, iata, lat, lon, city, country, kind) in scored[:limit]:
        codes = "/".join(c for c in (iata, icao) if c)
        out.append({"name": name, "lat": lat, "lon": lon, "kind": "military" if kind == "X" else "airport",
                    "sub": f"{KIND_NAME.get(kind, 'Airfield')} · {codes} · {', '.join(x for x in (city, country) if x)}"})
    return out


def nominatim_search(q):
    """Addresses, postcodes and towns anywhere in the world from OpenStreetMap's Nominatim.
    Only ever called when someone types a search, cached, and kept under their 1 request/second limit."""
    key = q.lower()
    if key in NOMINATIM["cache"]:
        return NOMINATIM["cache"][key]
    wait = 1.1 - (time.time() - NOMINATIM["t"])
    if wait > 0:
        time.sleep(wait)
    NOMINATIM["t"] = time.time()
    url = "https://nominatim.openstreetmap.org/search?format=jsonv2&limit=6&q=" + urllib.parse.quote(q)
    req = urllib.request.Request(url, headers={"User-Agent": f"SkyBoard/{version()} (home flight display; https://www.studiostrata.uk/flight_deck/board)",
                                               "Accept-Language": "en"})
    out = []
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            for x in json.loads(r.read().decode()):
                parts = [t.strip() for t in x.get("display_name", "").split(",")]
                out.append({"name": parts[0], "sub": ", ".join(parts[1:4]), "lat": float(x["lat"]), "lon": float(x["lon"]),
                            "kind": "place"})
    except Exception as e:
        print("nominatim:", e, flush=True)
    NOMINATIM["cache"][key] = out
    if len(NOMINATIM["cache"]) > 300:
        NOMINATIM["cache"].pop(next(iter(NOMINATIM["cache"])))
    return out


def geocode(q):
    """Anything a person might type: airport/airbase name or code, UK postcode, any address or town worldwide,
    or plain coordinates. Returns [{name, sub, lat, lon, kind}]."""
    q = (q or "").strip()[:80]
    if not q:
        return []
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*[, ]\s*(-?\d+(?:\.\d+)?)", q)
    if m and abs(float(m.group(1))) <= 90 and abs(float(m.group(2))) <= 180:
        return [{"name": "Dropped pin", "sub": q, "lat": float(m.group(1)), "lon": float(m.group(2)), "kind": "place"}]
    out = airport_search(q, 6)
    # a code or an airfield-ish word means they want the airport; otherwise towns/addresses come first
    airporty = re.fullmatch(r"[A-Za-z]{3,4}", q) and any(q.upper() in (x["sub"].split(" · ")[1].split("/")) for x in out[:1]) \
        or re.search(r"airport|airfield|air ?base|raf|afb|field|international|aerodrome|heliport|nas\b|base", q, re.I)
    if re.fullmatch(r"[A-Za-z]{1,2}\d[A-Za-z\d]?\s*\d[A-Za-z]{2}", q):
        out = uk_postcode(q) + out
    elif len(out) < 6 or not airporty:
        seen = {(round(x["lat"], 2), round(x["lon"], 2)) for x in out}
        nom = [x for x in nominatim_search(q) if (round(x["lat"], 2), round(x["lon"], 2)) not in seen]
        out = out + nom[:6 - len(out)] if airporty else nom[:4] + out
    return out[:8]


def uk_postcode(q):
    """UK postcode -> location using postcodes.io (free, Open Government Licence)."""
    out = []
    try:
        r = http_json("https://api.postcodes.io/postcodes/" + urllib.parse.quote(q)).get("result") or {}
        if r:
            out.append({"name": r["postcode"], "sub": ", ".join(x for x in (r.get("admin_district"), r.get("country")) if x),
                        "lat": r["latitude"], "lon": r["longitude"], "kind": "place"})
    except Exception:
        pass
    if not out:
        out = nominatim_search(q)
    return out


# ---------------------------------------------------------------- plane search by every identifier
REG_PREFIXES = ["G", "EI", "D", "F", "I", "OO", "PH", "HB", "OE", "SE", "LN", "OY", "OH", "TF", "EC", "CS", "SP", "OK", "OM",
                "HA", "YR", "LZ", "SX", "TC", "4X", "9H", "5B", "LX", "ES", "YL", "LY", "UR", "RA", "A6", "A7", "A9C", "HZ",
                "VH", "ZK", "C", "B", "JA", "HL", "9V", "9M", "HS", "VT", "ZS", "PR", "PP", "PT", "LV", "CC", "XA", "M", "2"]


def reg_variants(q):
    """G-EZTH / GEZTH / gezth -> registrations to try. US N-numbers and Japanese JA have no dash."""
    q = re.sub(r"[^A-Z0-9-]", "", q.upper())
    out = [q]
    if "-" in q:
        out.append(q.replace("-", ""))
    else:
        for pre in sorted(REG_PREFIXES, key=len, reverse=True):
            if q.startswith(pre) and len(q) - len(pre) >= 3:
                out.append(pre + "-" + q[len(pre):])
                break
    return list(dict.fromkeys(out))


def plane_search(q):
    """Search live aircraft by flight number, callsign, registration, ICAO hex, squawk or aircraft type.
    Returns up to 12 matches, nearest first, saying which identifier matched."""
    cfg = load_config()
    raw_q = (q or "").strip()
    up = re.sub(r"\s+", "", raw_q.upper())
    if not up or len(up) > 12:
        raise ValueError("Type a flight number, callsign, registration, hex code, squawk or aircraft type")
    found = {}
    try:
        get_all()                     # make sure our own sky is fresh (and demo planes exist)
    except Exception:
        pass

    def add(a, how):
        hx = (a.get("hex") or "").lower()
        if a.get("lat") is None or not hx or hx in found:
            return
        alt = a.get("alt_baro")
        found[hx] = {"hex": hx, "callsign": (a.get("flight") or "").strip(), "reg": a.get("r", ""), "type": a.get("t", ""),
                     "desc": a.get("desc", ""), "alt_ft": alt if isinstance(alt, (int, float)) else 0,
                     "lat": a["lat"], "lon": a["lon"], "squawk": a.get("squawk", ""), "match": how,
                     "dist_nm": round(haversine_nm(cfg["home_lat"], cfg["home_lon"], a["lat"], a["lon"]))}

    # 1. anything already in our own sky (instant, and catches partial typing like "EZY")
    for a in (DEMO if cfg.get("source") == "demo" else []):
        hay = " ".join([a.get("flight", ""), a.get("r", ""), a.get("r", "").replace("-", ""), a.get("t", ""), a.get("hex", "")]).upper()
        if up in hay or any(c in hay for c in follow_candidates(up)):
            add(a, "nearby")
    for p in (LAST.get("data") or {}).get("planes", []):
        hay = " ".join([p["callsign"], p["reg"], p["reg"].replace("-", ""), p["type"], p["hex"].upper()]).upper()
        if up in hay.split() or (len(up) >= 3 and any(w.startswith(up) for w in hay.split())):
            add({"hex": p["hex"], "flight": p["callsign"], "r": p["reg"], "t": p["type"], "lat": p["lat"], "lon": p["lon"],
                 "alt_baro": p["alt_ft"], "squawk": p.get("squawk")}, "nearby")
    if cfg.get("source") != "demo":
        jobs = [("callsign", c) for c in follow_candidates(up)]
        jobs += [("reg", r) for r in reg_variants(up)]
        if re.fullmatch(r"[0-9A-F]{6}", up):
            jobs.append(("hex", up.lower()))
        if re.fullmatch(r"[0-7]{4}", up):
            jobs.append(("sqk", up))
        if re.fullmatch(r"[A-Z][A-Z0-9]{1,3}", up) and re.search(r"\d", up) or up in ("EUFI", "CONC", "LANC", "SPIT", "HURI", "TEX2", "HAWK"):
            jobs.append(("type", up))
        label = {"callsign": "flight number", "reg": "registration", "hex": "hex code", "sqk": "squawk", "type": "aircraft type"}

        def run(job):
            kind, val = job
            try:
                return kind, http_json(f"https://api.adsb.lol/v2/{kind}/{urllib.parse.quote(val)}", timeout=7).get("ac") or []
            except Exception as e:
                print("search", kind, e, flush=True)
                return kind, []
        threads, results = [], []
        for j in jobs[:8]:
            t = threading.Thread(target=lambda j=j: results.append(run(j)), daemon=True)
            t.start(); threads.append(t)
        for t in threads:
            t.join(9)
        for kind, ac in sorted(results, key=lambda r: ["callsign", "reg", "hex", "sqk", "type"].index(r[0])):
            for a in ac:
                add(a, label[kind])
    out = sorted(found.values(), key=lambda x: (x["match"] == "aircraft type", x["dist_nm"]))[:12]
    for x in out:
        r = (ROUTE_CACHE.get(x["callsign"]) or (0, None))[1] or {}
        x["from"], x["to"] = r.get("from"), r.get("to")
    return out


def limit_planes(planes, cfg):
    """Keep the nearest N planes (the "Most planes at once" setting) - keeps slower boxes smooth."""
    n = int(cfg.get("max_planes") or 0)
    if not n or len(planes) <= n:
        return planes
    f = cfg.get("follow")
    keep = planes[:n]
    if f and not any(p["hex"].lower() == f["hex"] for p in keep):
        keep += [p for p in planes if p["hex"].lower() == f["hex"]]
    return keep


def get_sky():
    cfg = load_config()
    d = get_all()
    r = cfg.get("ceiling_radius_nm", 60)
    f = cfg.get("follow")
    planes = [p for p in d["planes"] if p["dist_nm"] <= r or (f and p["hex"].lower() == f["hex"])]
    planes = limit_planes(sorted(board_filter(planes, cfg), key=lambda p: p["dist_nm"]), cfg)
    return {"ok": d["ok"], "source": d.get("source"), "time": d.get("time"),
            "now": time.time(), "planes": planes,
            "follow": {"hex": f["hex"], "callsign": cfg["following"]} if f else None,
            "centre": [cfg["lat"], cfg["lon"]]}


COAST = {"key": None, "lines": []}


COAST_ALL = []


def get_coast(lat=None, lon=None, r_nm=None):
    """Coastline cut to a box around home, or any given centre (Natural Earth 1:10m, public domain)."""
    cfg = load_config()
    lat = cfg["lat"] if lat is None else max(-89.0, min(89.0, lat))
    lon = cfg["lon"] if lon is None else lon
    r_nm = min(900, r_nm or cfg.get("ceiling_radius_nm", 60) * 1.6)
    dlat = r_nm / 60.0
    dlon = dlat / max(0.2, math.cos(math.radians(lat)))
    key = (round(lat, 3), round(lon, 3), round(r_nm))
    if COAST["key"] == key:
        return COAST["lines"]
    if not COAST_ALL:
        with open(os.path.join(HERE, "data", "coastline.json")) as f:
            COAST_ALL.extend(json.load(f))
    allc = COAST_ALL
    la0, la1 = lat - dlat, lat + dlat
    lo0, lo1 = lon - dlon, lon + dlon
    out = []
    for line in allc:
        cur = []
        for x, y in line:
            if lo0 <= x <= lo1 and la0 <= y <= la1:
                cur.append([x, y])
            elif cur:
                cur.append([x, y]); out.append(cur); cur = []
        if len(cur) > 1:
            out.append(cur)
    COAST.update(key=key, lines=out)
    return out


# ---------------------------------------------------------------- follow a flight

# airline flight numbers (BA117) -> radio callsigns (BAW117), which is what planes actually broadcast
IATA_ICAO = {
    "BA": "BAW", "U2": "EZY", "EC": "EJU", "DS": "EZS", "FR": "RYR", "RK": "RUK", "LS": "EXS", "BY": "TOM",
    "VS": "VIR", "LM": "LOG", "EI": "EIN", "KL": "KLM", "AF": "AFR", "LH": "DLH", "EK": "UAE", "QR": "QTR",
    "EY": "ETD", "W6": "WZZ", "W9": "WUK", "SK": "SAS", "IB": "IBE", "VY": "VLG", "TP": "TAP", "LX": "SWR",
    "OS": "AUA", "AY": "FIN", "FI": "ICE", "TK": "THY", "UA": "UAL", "AA": "AAL", "DL": "DAL", "AC": "ACA",
    "SQ": "SIA", "CX": "CPA", "EW": "EWG", "DY": "NOZ", "D8": "NSZ", "SN": "BEL", "A3": "AEE", "LY": "ELY",
    "PC": "PGT", "XQ": "SXS", "AZ": "ITY", "LO": "LOT", "OK": "CSA", "RO": "ROT", "JU": "ASL", "MS": "MSR",
    "AI": "AIC", "ET": "ETH", "SA": "SAA", "QF": "QFA", "NZ": "ANZ", "JL": "JAL", "NH": "ANA", "KE": "KAL",
    "CA": "CCA", "MU": "CES", "CZ": "CSN", "B6": "JBU", "WS": "WJA", "TS": "TSC", "G9": "ABY", "FZ": "FDB",
    "MT": "TCX", "T3": "EZE", "BE": "BEE", "2L": "OAW", "HV": "TRA", "TO": "TVF", "X3": "TUI", "6B": "BLX",
    "OR": "TFL", "DE": "CFG", "4U": "GWI", "V7": "VOE", "NT": "IBB", "A9": "TGZ", "BT": "BTI", "PS": "AUI",
}


def follow_candidates(q):
    q = re.sub(r"[\s]", "", q.upper())
    out = [q.replace("-", "")]
    m = re.match(r"^([A-Z0-9]{2})(\d{1,4}[A-Z]{0,2})$", q)
    if m and m.group(1) in IATA_ICAO:
        num = m.group(2).lstrip("0") or "0"
        out.insert(0, IATA_ICAO[m.group(1)] + num)
    return list(dict.fromkeys(out))


def find_flight(query):
    """Find a flight anywhere in the world by flight number, callsign, registration or hex code."""
    q = (query or "").strip()
    if not q or len(q) > 12:
        raise ValueError("Type a flight number like BA117 or EZY45KP")
    cfg = load_config()
    cands = follow_candidates(q)
    if cfg.get("source") == "demo":
        for a in DEMO:
            if a["flight"] in cands or a.get("r", "").replace("-", "") in cands:
                return {"hex": a["hex"], "callsign": a["flight"], "lat": a["lat"], "lon": a["lon"]}
        raise ValueError("Not in the demo planes - try BAW117")
    plain = re.sub(r"[\s]", "", q.upper())
    regs = reg_variants(plain)
    # 1) already on our own board or in a tracking area? no request needed
    seen = [{"hex": p.get("hex", ""), "flight": p.get("callsign"), "r": p.get("reg"), "lat": p.get("lat"), "lon": p.get("lon")}
            for p in (LAST.get("data") or {}).get("planes") or []] + [x for _, ac in AREA_RAW.values() for x in ac]
    for a in seen:
        cs = (a.get("flight") or "").strip().upper()
        rg = (a.get("r") or "").replace("-", "").upper()
        if a.get("lat") is not None and (cs in cands or rg in [r.replace("-", "") for r in regs]):
            return {"hex": a["hex"].lower(), "callsign": cs, "lat": a["lat"], "lon": a["lon"]}
    # 2) ask the flight-data services, each in turn - if one is busy or rate-limited the next one answers
    tries = [("callsign", c) for c in cands] + [("reg", r) for r in regs]
    if re.fullmatch(r"[0-9A-Fa-f]{6}", plain):
        tries.append(("hex", plain.lower()))
    busy = 0
    for kind, val in tries:
        try:
            ac = pool_get(cfg, kind, v=urllib.parse.quote(val), hex=val)
        except Exception as e:
            busy += 1
            print("follow search failed:", e, flush=True)
            continue
        ac = [a for a in ac if a.get("lat") is not None]
        if ac:
            a = ac[0]
            return {"hex": a["hex"].lower(), "callsign": (a.get("flight") or "").strip(),
                    "lat": a["lat"], "lon": a["lon"]}
    if busy == len(tries):
        raise ValueError("The flight data services are busy right now - SkyBoard will keep trying.")
    raise ValueError(f"Can't find {q.upper()} in the air right now. It may not have taken off yet, "
                     "be out of range of the free feed (mid-ocean), or use a different radio callsign.")


# ---------------------------------------------------------------- diagnostics

LOGO_DIR = os.path.join(STATIC, "logos")
LOGO_EXT = (".png", ".svg", ".webp", ".jpg", ".jpeg", ".gif")


def logo_files():
    """{"BAW": "BAW.png", ...} for every logo image in static/logos (named by ICAO airline code)."""
    out = {}
    try:
        for f in sorted(os.listdir(LOGO_DIR)):
            code, ext = os.path.splitext(f)
            if ext.lower() in LOGO_EXT and re.fullmatch(r"[A-Za-z0-9]{2,4}", code):
                out.setdefault(code.upper(), f)
    except OSError:
        pass
    return out


COMMUNITY_LOGOS = "https://codeload.github.com/bchoubert/airline-logos/zip/refs/heads/master"


def download_community_logos():
    """Fetch the community airline-logo collection (github.com/bchoubert/airline-logos, ~880 airlines,
    named by ICAO code). Its own terms: personal and open-source use only, not commercial."""
    req = urllib.request.Request(COMMUNITY_LOGOS, headers={"User-Agent": "SkyBoard"})
    with urllib.request.urlopen(req, timeout=180) as r:
        blob = r.read(150 * 1024 * 1024)
    return install_logos(blob, only="/processed/")


EXTRA_LOGOS = "https://codeload.github.com/Jxck-S/airline-logos/zip/refs/heads/main"
# best first: wide name banners suit the board's logo slots better than square icons
EXTRA_ORDER = ["custom_banners", "avcodes_banners", "fr24_banners", "radarbox_banners", "flightaware_logos", "radarbox_logos"]


def download_extra_logos():
    """Fill the gaps from a bigger collection (github.com/Jxck-S/airline-logos, ~4,000 airlines and operators,
    gathered from flight-tracking sites; identification / personal use only). Never replaces a logo
    that's already here - the owner's own logos and the first pack always win."""
    have = set(logo_files())
    os.makedirs(LOGO_DIR, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        zpath = os.path.join(tmp, "x.zip")
        req = urllib.request.Request(EXTRA_LOGOS, headers={"User-Agent": "SkyBoard"})
        size = 0
        with urllib.request.urlopen(req, timeout=300) as r, open(zpath, "wb") as f:   # to disk, not memory (Pi RAM)
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                size += len(chunk)
                if size > 400 * 1024 * 1024:
                    raise ValueError("the download was far bigger than expected")
                f.write(chunk)
        try:
            z = zipfile.ZipFile(zpath)
        except zipfile.BadZipFile:
            raise ValueError("the download wasn't a zip file")
        best = {}                                    # code -> (rank, name in zip)
        for name in z.namelist():
            parts = name.split("/")
            if len(parts) < 3 or parts[-2] not in EXTRA_ORDER:
                continue
            code, ext = os.path.splitext(parts[-1])
            if ext.lower() not in LOGO_EXT or not re.fullmatch(r"[A-Z0-9]{3}", code) or code in have:
                continue
            if z.getinfo(name).file_size > 2 * 1024 * 1024:
                continue
            rank = EXTRA_ORDER.index(parts[-2])
            if code not in best or rank < best[code][0]:
                best[code] = (rank, name)
        for code, (_, name) in best.items():
            ext = os.path.splitext(name)[1].lower()
            with z.open(name) as src, open(os.path.join(LOGO_DIR, code + ext), "wb") as dst:
                shutil.copyfileobj(src, dst)
        return len(best)


LIVERY_DIR = os.path.join(STATIC, "liveries")
LIVERY_NAME = r"[A-Za-z0-9]{2,4}(-[A-Za-z0-9]{2,6})?"   # SPX-<registration> = special livery


LIVERY_PACK_DIR = os.path.join(LIVERY_DIR, "pack")       # official pack from the SkyBoard update server
LIVERY_STATE = os.path.join(HERE, "liveries_state.json")


def livery_state():
    try:
        return json.load(open(LIVERY_STATE))
    except Exception:
        return {"version": "", "off": False, "blocked": [], "checked": 0}


SPECIALS_FILE = os.path.join(HERE, "static", "specials.json")


_SP = {"m": 0, "d": {}}


def specials():
    """Special liveries (static/specials.json): {"EIDVM": {"name":..., "reg": "EI-DVM", ...}} - matched by registration
    (or "callsign" prefix + "type"). They only count once their picture SPX-<key> is installed."""
    try:
        m = os.path.getmtime(SPECIALS_FILE)
        if m != _SP["m"]:
            _SP.update(m=m, d=json.load(open(SPECIALS_FILE, encoding="utf-8")))
    except Exception:
        pass
    return _SP["d"]


# rarity tiers for retired special liveries: on average one lucky day in N for each special
TIER_DAYS = {"uncommon": 30, "rare": 75, "legendary": 200}


def live_special(p):
    """A special paint job that is still flying: only the real jet counts (registration or callsign)."""
    sp = specials()
    reg = re.sub(r"[^A-Z0-9]", "", (p.get("reg") or "").upper())
    if reg and reg in sp and sp[reg].get("tier", "live") == "live":
        return reg
    cs, t = (p.get("callsign") or "").upper(), (p.get("type") or "").upper()
    for k, v in sp.items():
        if v.get("tier", "live") == "live" and v.get("callsign") and cs.startswith(v["callsign"]) \
                and (not v.get("type") or v["type"] == t):
            return k
    return None


def roll_specials(lb, today):
    """Once a day the board rolls a lucky ticket for every retired special (only those with a picture
    installed). A won ticket waits until a matching plane flies over home. Rolling per DAY, not per
    plane, means sitting the board next to an airport doesn't make specials any more common."""
    if lb.get("sp_roll") == today:
        return
    lb["sp_roll"] = today; lb["dirty"] = True
    have, pend = livery_files(), lb.setdefault("sp_pending", {})
    for k, v in specials().items():
        days = int(v.get("odds") or TIER_DAYS.get(v.get("tier", "live"), 0))
        if days and k not in pend and f"SPX-{k}" in have and random.randrange(days) == 0:
            pend[k] = today


def claim_special(lb, p, al, t):
    """A plane over home that matches a waiting ticket (same airline, one of the types) wears the special."""
    sp = specials()
    for k in list(lb.get("sp_pending", {})):
        m = (sp.get(k) or {}).get("match") or {}
        if k in sp and t in m.get("types", []) and (not m.get("airline") or m["airline"] == al):
            del lb["sp_pending"][k]
            return k
    return None


def undrawn_types():
    """Aircraft types spotted from home that have no drawing in the livery pack (they show the "not drawn yet" UFO).
    A list for the Livery Studio: GET /api/undrawn."""
    keys = {os.path.basename(k).upper() for k in livery_files()}
    have = {k.split("-", 1)[1] for k in keys if "-" in k}
    lb = logbook()
    pics = lb.get("type_pic", {})
    out = []
    for t, n in sorted(lb.get("type_counts", {}).items(), key=lambda kv: -kv[1]):
        if t in GROUND_TYPES or t in have or re.sub(r"\d$", "", t) in have:
            continue
        p = pics.get(t, {})
        out.append({"type": t, "seen": n, "reg": p.get("reg", ""), "airline": p.get("al", ""), "mil": p.get("mil", False)})
    return {"count": len(out), "types": out, "pack_installed": bool(keys)}


def livery_files():
    """Side-view livery pictures: {"BAW": "pack/BAW.png", "BAW-A320": "BAW-A320.png"}.
    The owner's own pictures (static/liveries) win over the official pack (static/liveries/pack).
    The pack obeys the server's switch: "off" hides all of it, "blocked" hides single airlines."""
    out = {}
    st = livery_state()
    blocked = {b.upper() for b in st.get("blocked") or []}
    for folder, prefix in ((LIVERY_DIR, ""), (LIVERY_PACK_DIR, "pack/")):
        if prefix and st.get("off"):
            continue
        try:
            for f in sorted(os.listdir(folder)):
                code, ext = os.path.splitext(f)
                if ext.lower() not in LOGO_EXT or not re.fullmatch(LIVERY_NAME, code):
                    continue
                if prefix and code.upper().split("-")[0] in blocked:
                    continue
                out.setdefault(code.upper(), prefix + f)
        except OSError:
            pass
    return out


def liveries_manifest_url(cfg):
    if cfg.get("liveries_url"):
        return cfg["liveries_url"]
    u = cfg.get("update_url") or DEFAULT_UPDATE_URL
    if u.endswith("/manifest.json"):
        return u[:-len("manifest.json")] + "liveries.json"
    if u.rstrip("/").endswith("/manifest"):
        return u.rstrip("/")[:-len("manifest")] + "liveries"
    return ""


# What a download from the phone is doing right now, so the remote can show a progress bar (GET /api/progress).
PROGRESS = {"what": "", "state": "idle", "got": 0, "total": 0, "msg": "", "t": 0}


def progress(**kw):
    PROGRESS.update(kw, t=time.time())


def fetch_with_progress(url, limit, what, total=0):
    """Download in chunks, keeping PROGRESS up to date (bytes so far and the expected size)."""
    progress(what=what, state="downloading", got=0, total=total, msg="")
    with urllib.request.urlopen(urllib.request.Request(url, headers=update_headers()), timeout=300) as r:
        total = int(r.headers.get("Content-Length") or 0) or total
        progress(total=total)
        parts, got = [], 0
        while True:
            chunk = r.read(256 * 1024)
            if not chunk:
                break
            parts.append(chunk); got += len(chunk)
            if got > limit:
                raise ValueError("Download is bigger than expected")
            PROGRESS["got"] = got
    return b"".join(parts)


def sync_liveries(cfg=None, force=False, download=True):
    """Ask the SkyBoard server about the livery pack. Applies the on/off switch and blocked airlines at
    once (that's the takedown route), and downloads a newer signed pack when there is one."""
    cfg = cfg or load_config(raw=True)
    url = liveries_manifest_url(cfg)
    if not url:
        return {"ok": False, "error": "No update address set"}
    st = livery_state()
    with urllib.request.urlopen(urllib.request.Request(url, headers=update_headers()), timeout=20) as r:
        m = json.loads(r.read().decode())
    st.update(off=bool(m.get("off")), photos_off=bool(m.get("photos_off")), checked=time.time(),
              blocked=[re.sub(r"[^A-Z0-9]", "", str(b).upper())[:4] for b in (m.get("blocked") or [])][:500])
    if st["off"]:
        shutil.rmtree(LIVERY_PACK_DIR, ignore_errors=True)
        st["version"] = ""
    for code in st["blocked"]:
        for f in glob.glob(os.path.join(LIVERY_PACK_DIR, code + ".*")) + glob.glob(os.path.join(LIVERY_PACK_DIR, code + "-*")):
            try:
                os.remove(f)
            except OSError:
                pass
    def save():
        tmp = LIVERY_STATE + ".tmp"
        json.dump(st, open(tmp, "w"))
        os.replace(tmp, LIVERY_STATE)
    save()                              # the switch and blocks count even if the download below fails
    added = 0
    if download and not st["off"] and m.get("url") and (force or m.get("version") != st.get("version")):
        blob = fetch_with_progress(m["url"], 200 * 1024 * 1024, "liveries", int(m.get("size") or 0))
        progress(state="installing", msg="Checking and unpacking the pictures")
        verify_release(blob, m, what="livery pack")
        tmp_dir = LIVERY_PACK_DIR + ".new"
        shutil.rmtree(tmp_dir, ignore_errors=True)
        added = install_logos(blob, dest=tmp_dir, pattern=LIVERY_NAME, what="livery", example="BAW.png")
        shutil.rmtree(LIVERY_PACK_DIR, ignore_errors=True)
        os.replace(tmp_dir, LIVERY_PACK_DIR)
        st["version"] = m.get("version", "")
        for code in st["blocked"]:
            for f in glob.glob(os.path.join(LIVERY_PACK_DIR, code + ".*")) + glob.glob(os.path.join(LIVERY_PACK_DIR, code + "-*")):
                os.remove(f)
    save()
    touch_config()                      # screens reload and pick up the change
    return {"ok": True, "version": st["version"], "off": st["off"], "blocked": len(st["blocked"]),
            "added": added, "total": len(livery_files())}


def check_liveries(cfg=None):
    """What's new in the official pack, without downloading it: count of pictures this box hasn't got, and their
    names. Secret specials (SPX-) are listed without saying what they are."""
    cfg = cfg or load_config(raw=True)
    url = liveries_manifest_url(cfg)
    if not url:
        return {"ok": False, "error": "No update address set"}
    with urllib.request.urlopen(urllib.request.Request(url, headers=update_headers()), timeout=20) as r:
        m = json.loads(r.read().decode())
    st, have = livery_state(), livery_files()
    items = [x for x in (m.get("items") or []) if isinstance(x, dict) and x.get("key")]
    new = [x for x in items if str(x["key"]).upper() not in have]
    sp = specials()
    def label(x):
        k = str(x["key"]).upper()
        if k.startswith("SPX-"):
            return {"secret": True, "name": "??? - New secret special", "tier": (sp.get(k[4:]) or {}).get("tier", "")}
        return {"secret": False, "name": x.get("name") or k}
    newer = bool(m.get("version")) and m.get("version") != st.get("version")
    return {"ok": True, "current": st.get("version", ""), "latest": m.get("version", ""), "off": bool(m.get("off")),
            "available": newer and not m.get("off"), "new_count": len(new) if items else None,
            "new": [label(x) for x in new][:300], "notes": m.get("notes") or [], "total": len(items) or None,
            "size_mb": round((m.get("size") or 0) / 1e6, 1)}


def liveries_loop():
    """2 minutes after start and then every 6 hours: apply the pack's on/off switch and blocked airlines (so a
    takedown reaches every box within a day). New pictures are NOT downloaded here - the phone shows what's new."""
    time.sleep(120)
    while True:
        try:
            cfg = load_config(raw=True)
            if liveries_manifest_url(cfg):
                print("liveries:", sync_liveries(cfg, download=False), flush=True)
        except Exception as e:
            print("liveries check:", e, flush=True)
        time.sleep(6 * 3600)


def install_liveries(blob):
    return install_logos(blob, dest=LIVERY_DIR, pattern=LIVERY_NAME, what="livery",
                         example="BAW.png or BAW-A320.png")


def install_logos(blob, only=None, dest=None, pattern=r"[A-Za-z0-9]{2,4}", what="logo", example="BAW.png"):
    """Unpack a zip of logo images into static/logos. Only image files, flattened, named by code."""
    dest = dest or LOGO_DIR
    with tempfile.TemporaryDirectory() as tmp:
        zpath = os.path.join(tmp, "l.zip")
        open(zpath, "wb").write(blob)
        try:
            z = zipfile.ZipFile(zpath)
        except zipfile.BadZipFile:
            raise ValueError("That isn't a zip file")
        os.makedirs(dest, exist_ok=True)
        n = 0
        for name in z.namelist():
            base = os.path.basename(name)
            code, ext = os.path.splitext(base)
            if name.endswith("/") or ext.lower() not in LOGO_EXT or not re.fullmatch(pattern, code):
                continue
            if only and only not in "/" + name:
                continue
            info = z.getinfo(name)
            if info.file_size > 4 * 1024 * 1024:
                continue
            with z.open(name) as src, open(os.path.join(dest, code.upper() + ext.lower()), "wb") as dst:
                shutil.copyfileobj(src, dst)
            n += 1
        if not n:
            raise ValueError(f"No {what} images found - name them by airline code, e.g. {example}")
        return n


def diagnose():
    """Open http://<pi>:8090/api/diag to see whether route lookups work from this Pi."""
    out = {"version": version(), "route_stats": dict(ROUTE_STATS),
           "routes_cached": sum(1 for v in ROUTE_CACHE.values() if v[1]),
           "routes_unknown": sum(1 for v in ROUTE_CACHE.values() if not v[1])}
    data = LAST.get("data") or {}
    sample = [p["callsign"] for p in data.get("planes", []) if p.get("callsign")][:3] or ["BAW1"]
    cfg = load_config()
    t = time.time()
    try:
        r = http_json("https://api.adsb.lol/api/0/routeset",
                      {"planes": [{"callsign": c, "lat": cfg["lat"], "lng": cfg["lon"]} for c in sample]})
        out["adsblol_test"] = {"ok": True, "ms": int((time.time() - t) * 1000), "answer": r}
    except Exception as e:
        out["adsblol_test"] = {"ok": False, "error": str(e)}
    t = time.time()
    try:
        r = http_json("https://api.adsbdb.com/v0/callsign/" + sample[0], timeout=6)
        out["adsbdb_test"] = {"ok": True, "ms": int((time.time() - t) * 1000),
                              "answer": (r.get("response") or {}).get("flightroute") or r.get("response")}
    except Exception as e:
        out["adsbdb_test"] = {"ok": False, "error": str(e)}
    out["tested_callsigns"] = sample
    return out


# ---------------------------------------------------------------- software updates

KEEP = {"config.json"}          # never overwritten by an update


def install_update(blob):
    """Install a SkyBoard zip uploaded from the phone remote. Keeps this unit's settings."""
    with tempfile.TemporaryDirectory() as tmp:
        zpath = os.path.join(tmp, "u.zip")
        open(zpath, "wb").write(blob)
        try:
            z = zipfile.ZipFile(zpath)
        except zipfile.BadZipFile:
            raise ValueError("That isn't a SkyBoard zip file")
        names = z.namelist()
        roots = [n[:-len("server.py")] for n in names if (n == "server.py" or n.endswith("/server.py")) and n.count("/") <= 1]
        if not roots:
            raise ValueError("No server.py in that zip - is it a SkyBoard update?")
        root = roots[0]
        new = os.path.join(tmp, "new")
        for n in names:
            if not n.startswith(root) or n.endswith("/") or "__pycache__" in n:
                continue
            rel = os.path.normpath(n[len(root):])
            if rel.startswith("..") or os.path.isabs(rel):
                raise ValueError("Unsafe path in zip")
            dest = os.path.join(new, rel)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with z.open(n) as src, open(dest, "wb") as dst:
                shutil.copyfileobj(src, dst)
        # quick sanity check before touching the running copy
        subprocess.check_call(["python3", "-m", "py_compile", os.path.join(new, "server.py")])
        # merge settings: keep everything this unit has, add any new options from the update
        newcfg = os.path.join(new, "config.json")
        if not os.path.exists(newcfg):
            newcfg = os.path.join(new, "config.default.json")      # release zips carry no config.json
        if os.path.exists(newcfg):
            defaults = json.load(open(newcfg))
            mine = load_config(raw=True)
            defaults.update(mine)
            json.dump(defaults, open(CONFIG_PATH + ".tmp", "w"), indent=2)
        # back up the current version, then copy the new files in
        bak = HERE + ".backup"
        shutil.rmtree(bak, ignore_errors=True)
        shutil.copytree(HERE, bak, ignore=shutil.ignore_patterns("__pycache__", "*.backup", "liveries"),
                        copy_function=shutil.copyfile)
        for dirpath, _, files in os.walk(new):
            for f in files:
                srcf = os.path.join(dirpath, f)
                rel = os.path.relpath(srcf, new)
                if rel in KEEP:
                    continue
                dest = os.path.join(HERE, rel)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.copyfile(srcf, dest)
                if f.endswith(".sh") or f.endswith(".py") or f in ("skyboard-lock", "server.bin") or ".so" in f:
                    try:
                        os.chmod(dest, 0o755)
                    except OSError:
                        pass                     # FAT: everything is already executable
        if os.path.exists(CONFIG_PATH + ".tmp"):
            os.replace(CONFIG_PATH + ".tmp", CONFIG_PATH)
    print("updated to", version(), flush=True)
    return version()


def postcode_loop():
    """Appliance setup saves a UK postcode; turn it into a location once we're online (postcodes.io, free)."""
    while True:
        cfg = load_config(raw=True)
        pc = cfg.get("postcode")
        if not pc or cfg.get("postcode_done"):
            time.sleep(60)
            continue
        try:
            r = http_json("https://api.postcodes.io/postcodes/" + urllib.parse.quote(pc)).get("result") or {}
            apply_settings({"_postcode_result": {"lat": r["latitude"], "lon": r["longitude"],
                                                 "place": r.get("admin_district") or r.get("parish") or pc}})
            print("postcode", pc, "->", r["latitude"], r["longitude"], flush=True)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                apply_settings({"_postcode_result": {"bad": True}})
                print("postcode not found:", pc, flush=True)
            time.sleep(30)
        except Exception as e:
            time.sleep(30)


# ---------------------------------------------------------------- screens & TV power

SCREENS_FILE = "/tmp/skyboard-screens/outputs.json"
ROLES = ("board", "ceiling", "off")


def screen_list():
    """Connected screens as the kiosk last saw them, e.g. ["HDMI-1", "HDMI-2"]."""
    try:
        return json.load(open(SCREENS_FILE))
    except (OSError, ValueError):
        return []


def restart_screens():
    """Close the browsers; kiosk.sh starts them again straight away with the new screen roles."""
    subprocess.call(["pkill", "-f", "skyboard-profile"])


def cec_devices():
    return sorted(glob.glob("/dev/cec*"))


def tv_power(on):
    """Turn the TV / projector on or off over HDMI-CEC. Works with most TVs and many projectors
    (Samsung Anynet+, LG SimpLink, Sony Bravia Sync... must be switched on in the TV's menu).
    With "power_control": "ir" it presses the projector remote's learned power button instead."""
    cfg = load_config()
    if cfg.get("power_control") == "ir":
        return ir_power(on, cfg)
    if not shutil.which("cec-ctl"):
        return {"ok": False, "error": "cec-ctl not installed (sudo apt install v4l-utils)"}
    done, errs = 0, []
    for dev in cec_devices():
        try:
            subprocess.run(["cec-ctl", "-d", dev, "--playback", "--osd-name", "SkyBoard"],
                           capture_output=True, timeout=10)
            r = subprocess.run(["cec-ctl", "-d", dev, "--to", "0", "--image-view-on" if on else "--standby"],
                               capture_output=True, text=True, timeout=10)
            if r.returncode == 0:
                done += 1
            else:
                errs.append(f"{dev}: {(r.stderr or r.stdout).strip()[:80]}")
        except Exception as e:
            errs.append(f"{dev}: {e}")
    if not cec_devices():
        return {"ok": False, "error": "No HDMI-CEC ports found"}
    return {"ok": done > 0, "screens": done, "error": "; ".join(errs)}


# ---------------------------------------------------------------- infrared (projectors with no HDMI-CEC power off)
# An IR transmitter + receiver on the Pi (e.g. the ANAVI Infrared pHAT) learns the projector remote's power button and
# presses it for SkyBoard. Needs in /boot/firmware/config.txt (install.sh adds them):
#   dtoverlay=gpio-ir,gpio_pin=18      (receiver - for learning)
#   dtoverlay=gpio-ir-tx,gpio_pin=17   (transmitter)
IR_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "ir_codes.json")


def ir_devices():
    """/dev/lirc* split into the one that can send and the one that can receive."""
    out = {"send": None, "receive": None}
    if not shutil.which("ir-ctl"):
        return out
    for dev in sorted(glob.glob("/dev/lirc*")):
        try:
            f = subprocess.run(["ir-ctl", "-d", dev, "--features"], capture_output=True, text=True, timeout=5).stdout
        except Exception:
            continue
        if "can send" in f.lower() and not out["send"]:
            out["send"] = dev
        if "can receive" in f.lower() and not out["receive"]:
            out["receive"] = dev
    return out


def ir_codes():
    try:
        return json.load(open(IR_FILE))
    except (OSError, ValueError):
        return {}


def ir_learn(name):
    """Wait (up to 15 s) for one button press on the projector's remote and keep it under this name."""
    if not re.fullmatch(r"[a-z_]{1,20}", name or ""):
        return {"ok": False, "error": "bad button name"}
    dev = ir_devices()["receive"]
    if not dev:
        return {"ok": False, "error": "No IR receiver found - is the IR board fitted and the Pi rebooted after install?"}
    try:
        r = subprocess.run(["ir-ctl", "-d", dev, "-r", "-1"], capture_output=True, text=True, timeout=15)
        raw = r.stdout
    except subprocess.TimeoutExpired as e:
        raw = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
    vals = [int(t) for t in re.findall(r"[+-]?\d+", " ".join(l for l in raw.splitlines() if not l.startswith("#")))]
    vals = [abs(v) for v in vals if abs(v) < 200000]
    if len(vals) < 8:
        return {"ok": False, "error": "Didn't catch a button press - point the remote at the IR board and try again"}
    if len(vals) % 2 == 0:
        vals = vals[:-1]                         # a message ends on a pulse
    codes = ir_codes()
    codes[name] = vals
    os.makedirs(os.path.dirname(IR_FILE), exist_ok=True)
    json.dump(codes, open(IR_FILE, "w"))
    return {"ok": True, "name": name, "length": len(vals)}


def ir_send(name):
    code = ir_codes().get(name)
    if not code:
        return {"ok": False, "error": f"The '{name}' button hasn't been learned yet"}
    dev = ir_devices()["send"]
    if not dev:
        return {"ok": False, "error": "No IR transmitter found - is the IR board fitted and the Pi rebooted after install?"}
    with tempfile.NamedTemporaryFile("w", suffix=".ir", delete=False) as f:
        f.write("\n".join(("pulse " if i % 2 == 0 else "space ") + str(v) for i, v in enumerate(code)) + "\n")
        path = f.name
    try:
        r = subprocess.run(["ir-ctl", "-d", dev, "--send=" + path], capture_output=True, text=True, timeout=10)
        return {"ok": r.returncode == 0, "error": (r.stderr or "").strip()[:120]}
    finally:
        os.unlink(path)


def ir_power(on, cfg):
    """Most cheap projectors have ONE power button that toggles, and many ask 'Power off?' first - so off is
    power, then (if set) OK to confirm."""
    r = ir_send("power")
    if r["ok"] and not on and cfg.get("ir_confirm", True) and ir_codes().get("ok"):
        time.sleep(1.5)
        r = ir_send("ok")
    return {**r, "screens": 1 if r["ok"] else 0, "via": "infrared"}


def tv_loop():
    """Follow the sleep timer / bedtime: TV off when the board goes to sleep, on when it wakes."""
    last = None
    while True:
        try:
            cfg = load_config()
            asleep = is_asleep(cfg) or (cfg.get("night_off") and is_night_time(cfg))
            if cfg.get("tv_control") and last is not None and asleep != last:
                print("TV", "off" if asleep else "on", tv_power(not asleep), flush=True)
            last = asleep
        except Exception as e:
            print("tv loop:", e, flush=True)
        time.sleep(20)


def wifi_reset():
    """Forget the home Wi-Fi and restart into the SkyBoard-Setup hotspot (for a new router or a move)."""
    if not os.path.exists("/etc/systemd/system/skyboard-setup.service"):
        # a plain Raspberry Pi OS install has no setup hotspot - forgetting the Wi-Fi would
        # leave it unreachable, so only the finished appliance does this
        return {"ok": False, "error": "Wi-Fi reset needs the SkyBoard appliance setup (appliance/make-appliance.sh)"}
    boot = "/boot/firmware" if os.path.isdir("/boot/firmware") else "/boot"
    for p in (os.path.join(boot, "skyboard", "wifi.json"),):
        try:
            os.remove(p)
        except OSError:
            subprocess.call(["sudo", "-n", "rm", "-f", p])
    gone = []
    try:
        out = subprocess.run(["nmcli", "-t", "-f", "NAME,TYPE", "connection"], capture_output=True, text=True, timeout=10).stdout
        for line in out.splitlines():
            name, _, typ = line.rpartition(":")
            if typ == "802-11-wireless" and name and name != "skyboard-setup":
                if subprocess.call(["sudo", "-n", "nmcli", "connection", "delete", name]) == 0:
                    gone.append(name)
    except Exception as e:
        return {"ok": False, "error": f"Couldn't change Wi-Fi: {e}"}
    threading.Timer(3.0, lambda: subprocess.call(["sudo", "-n", "reboot"])).start()
    return {"ok": True, "forgot": gone,
            "next": "Restarting - join the 'SkyBoard-Setup' Wi-Fi on your phone in about a minute"}


# ---------------------------------------------------------------- online updates (signed)
# A release is a zip + manifest.json on any web host you control:
#   {"version": "1.15.0", "url": "https://.../skyboard-1.15.0.zip", "sha256": "...", "sig": "<base64>", "notes": "..."}
# "sig" is an Ed25519 signature of the zip made with YOUR private key (tools/make-release.sh).
# Each SkyBoard only installs zips that verify against update_key.pem, so nobody else can push code.
UPDATE_KEY = os.path.join(HERE, "update_key.pem")
# Licences (unlock keys) are signed with a separate key that lives on the website, so the website never holds the
# release key. Licences made by tools/provision.sh with the release key still count.
LICENCE_KEY = os.path.join(HERE, "licence_key.pem")
SITE = "https://www.studiostrata.uk/flight_deck/board"
UPDATE_STATE = {"checked": 0, "latest": None, "error": ""}


def vtuple(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:4])


# ---------------------------------------------------------------- per-device licence
# tools/provision.sh signs {"id","serial",...} with the release key and puts licence.json on the box.
# The licence only matches this Pi's CPU serial, so a copied SD card in another Pi shows as unlicensed
# and gets no updates. Source (development) builds don't need one; the compiled release build does.
LICENCE = {"checked": 0, "state": None}


def cpu_serial():
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("Serial"):
                    return line.split(":")[1].strip().lower().lstrip("0") or "0"
    except OSError:
        pass
    try:
        return open("/sys/firmware/devicetree/base/serial-number").read().strip("\x00\n ").lower().lstrip("0")
    except OSError:
        return ""


def licence_paths():
    boot = "/boot/firmware" if os.path.isdir("/boot/firmware") else "/boot"
    return [os.path.join(boot, "skyboard", "licence.json"), os.path.join(HERE, "licence.json")]


def licence_required():
    return COMPILED or os.environ.get("SKYBOARD_REQUIRE_LICENCE") == "1"


def licence_signed(doc):
    """True when the licence text was signed by the licence key or the release key."""
    body = doc["body"].encode()
    with tempfile.TemporaryDirectory() as tmp:
        b, sg = os.path.join(tmp, "l.json"), os.path.join(tmp, "l.sig")
        open(b, "wb").write(body)
        open(sg, "wb").write(base64.b64decode(doc["sig"]))
        for key in (LICENCE_KEY, UPDATE_KEY):
            if not os.path.exists(key):
                continue
            r = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", key, "-rawin",
                                "-in", b, "-sigfile", sg], capture_output=True, text=True)
            if r.returncode == 0 and "Success" in (r.stdout + r.stderr):
                return True
    return False


def edition():
    """'full' when the paid parts are installed, 'free' for the public GitHub edition."""
    return "full" if os.path.exists(os.path.join(HERE, "static", "ceiling.html")) else "free"


def save_licence(doc):
    """Check a licence for THIS Pi and keep it. Returns the licence id or raises with a plain reason."""
    if not isinstance(doc, dict) or not {"body", "sig"} <= set(doc):
        raise ValueError("That isn't a SkyBoard licence")
    lic = json.loads(doc["body"])
    if not licence_signed(doc):
        raise ValueError("That licence isn't signed by SkyBoard")
    if str(lic.get("serial", "")).lower().lstrip("0") != cpu_serial():
        raise ValueError("That licence is for a different SkyBoard")
    path = os.path.join(HERE, "licence.json")
    with open(path + ".tmp", "w") as f:
        json.dump({"body": doc["body"], "sig": doc["sig"]}, f, indent=1)
    os.replace(path + ".tmp", path)
    LICENCE.update(checked=0, state=None)
    return lic.get("id")


def activate(code):
    """Unlock with the code from the receipt: the website checks it, ties it to this Pi's serial and sends back a
    signed licence. A whole licence pasted in (from support, or for a box with no internet) is accepted too."""
    code = (code or "").strip()
    if not code:
        raise ValueError("Type the unlock code from your receipt")
    if code.startswith("{") or len(code) > 120:                  # a pasted licence, plain or base64
        try:
            doc = json.loads(code if code.startswith("{") else base64.b64decode(code).decode())
        except Exception:
            raise ValueError("That licence text is damaged - copy it again in full")
    else:
        if not cpu_serial():
            raise ValueError("Unlocking only works on a Raspberry Pi")
        url = load_config(raw=True).get("activate_url") or SITE + "/api/activate"
        body = json.dumps({"code": code.upper(), "serial": cpu_serial(), "unit": UNIT_ID, "version": version()}).encode()
        req = urllib.request.Request(url, data=body, headers={**update_headers(), "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                res = json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            try:
                res = json.loads(e.read().decode())
            except Exception:
                res = {"error": f"The unlock server said {e.code}"}
        except OSError:
            raise ValueError("Couldn't reach the unlock server - is the SkyBoard online?")
        if res.get("error") or not res.get("licence"):
            raise ValueError(res.get("error") or "The unlock server sent nothing back")
        doc = res["licence"]
    lic_id = save_licence(doc)
    if edition() == "free":                 # fetch the full SkyBoard straight away (signed, like any update)
        threading.Thread(target=_unlock_install, daemon=True).start()
        return {"ok": True, "id": lic_id, "note": "Unlocked! Downloading the full SkyBoard - it restarts by itself in a few minutes."}
    return {"ok": True, "id": lic_id, "note": "Unlocked."}


def _unlock_install():
    try:
        res = install_online(force=True)
        # now a full SkyBoard that updates itself: stop it being a git checkout of the free edition
        for leftover in (".git", "EDITION"):
            p = os.path.join(HERE, leftover)
            if os.path.exists(p):
                os.rename(p, p + "-free")
        print("unlock:", res, flush=True)
    except Exception as e:
        UPDATE_STATE.update(error="Unlocked, but the download failed: " + str(e))
        print("unlock download:", e, flush=True)


def licence_state(force=False):
    if not force and LICENCE["state"] and time.time() - LICENCE["checked"] < 3600:
        return LICENCE["state"]
    st = {"ok": False, "required": licence_required(), "id": None, "reason": "No licence on this SkyBoard", "raw": None}
    for path in licence_paths():
        try:
            raw = open(path, "rb").read()
            doc = json.loads(raw)
            body = doc["body"].encode()          # the exact text that was signed
            lic = json.loads(body)
            if not licence_signed(doc):
                st.update(reason="Licence signature is not valid", id=lic.get("id"))
            elif str(lic.get("serial", "")).lower().lstrip("0") != cpu_serial():
                st.update(reason="Licence belongs to a different SkyBoard", id=lic.get("id"))
            else:
                st.update(ok=True, id=lic.get("id"), reason="", raw=base64.b64encode(raw).decode())
            break
        except FileNotFoundError:
            continue
        except Exception as e:
            st.update(reason="Licence file is damaged: " + str(e)[:60])
            break
    LICENCE.update(checked=time.time(), state=st)
    return st


def update_headers():
    st = licence_state()
    h = {"User-Agent": "SkyBoard/" + version(), "X-SkyBoard-Version": version(), "X-SkyBoard-Unit": UNIT_ID}
    if st["raw"]:
        h["X-SkyBoard-Licence"] = st["raw"]
    return h


DEFAULT_UPDATE_URL = SITE + "/api/manifest"   # boards with no update_url of their own


def fetch_manifest(cfg):
    url = cfg.get("update_url") or DEFAULT_UPDATE_URL
    if not url:
        raise ValueError("No update address set (update_url in config.json)")
    st = licence_state()
    if st["required"] and not st["ok"]:
        raise ValueError("Updates need a licensed SkyBoard: " + st["reason"])
    with urllib.request.urlopen(urllib.request.Request(url, headers=update_headers()), timeout=20) as r:
        m = json.loads(r.read().decode())
    if not {"version", "url", "sha256", "sig"} <= set(m):
        raise ValueError("Update manifest is missing fields")
    if str(m.get("moved") or "").startswith("https://") and m["moved"] != url:   # hosting moved: follow it from now on
        apply_settings({"_update_url": m["moved"]})
    return m


def verify_release(blob, manifest, what="release"):
    if hashlib.sha256(blob).hexdigest() != manifest["sha256"].lower():
        raise ValueError("Download is damaged (checksum mismatch)")
    if not os.path.exists(UPDATE_KEY):
        raise ValueError("No update_key.pem on this SkyBoard - can't check the signature")
    with tempfile.TemporaryDirectory() as tmp:
        z, sg = os.path.join(tmp, "u.zip"), os.path.join(tmp, "u.sig")
        open(z, "wb").write(blob)
        open(sg, "wb").write(base64.b64decode(manifest["sig"]))
        r = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", UPDATE_KEY,
                            "-rawin", "-in", z, "-sigfile", sg], capture_output=True, text=True)
        if r.returncode != 0 or "Success" not in (r.stdout + r.stderr):
            raise ValueError(f"Signature check failed - not an official SkyBoard {what}")


def check_online(cfg=None):
    cfg = cfg or load_config(raw=True)
    try:
        m = fetch_manifest(cfg)
        UPDATE_STATE.update(checked=time.time(), latest=m, error="")
        notes = m.get("notes") or []
        return {"ok": True, "current": version(), "latest": m["version"],
                "notes": notes if isinstance(notes, list) else [str(notes)], "date": m.get("date", ""),
                "available": vtuple(m["version"]) > vtuple(version())}
    except Exception as e:
        UPDATE_STATE.update(checked=time.time(), error=str(e))
        return {"ok": False, "current": version(), "error": str(e)}


def install_online(force=False):
    m = fetch_manifest(load_config(raw=True))
    if vtuple(m["version"]) <= vtuple(version()) and not (force and edition() == "free"):
        return {"ok": True, "version": version(), "note": "Already up to date"}
    blob = fetch_with_progress(m["url"], 60 * 1024 * 1024, "update")
    progress(state="installing", msg="Checking and installing")
    verify_release(blob, m)
    v = install_update(blob)
    progress(state="done", msg=f"Installed v{v} - restarting")
    restart_soon()
    return {"ok": True, "version": v}


def update_loop():
    """Overnight (03:00-04:00 local) check only. 1.28: a SkyBoard never installs by itself - the phone shows
    the new version and its notes, and someone taps Install."""
    while True:
        time.sleep(600)
        try:
            cfg = load_config(raw=True)
            if not cfg.get("update_url") or time.localtime().tm_hour != 3:
                continue
            if time.time() - UPDATE_STATE["checked"] < 3 * 3600:
                continue
            res = check_online(cfg)
            if res.get("available"):
                print("update available:", res.get("latest"), flush=True)
        except Exception as e:
            print("update check:", e, flush=True)


# ---------------------------------------------------------------- factory reset
def factory_reset(keep_wifi=False):
    """Back to how it left the factory: default settings, empty logbook, and (unless keep_wifi)
    forget the home Wi-Fi so it opens the SkyBoard-Setup hotspot."""
    default = os.path.join(HERE, "config.default.json")
    if not os.path.exists(default):
        return {"ok": False, "error": "config.default.json is missing"}
    with SETTINGS_LOCK:
        shutil.copyfile(default, CONFIG_PATH + ".tmp")
        os.replace(CONFIG_PATH + ".tmp", CONFIG_PATH)
    for f in ("logbook.json",):
        try:
            os.remove(os.path.join(HERE, f))
        except OSError:
            pass
    for k in ("days", "airlines", "types", "type_counts", "seen", "recent", "started", "airline_counts", "records",
              "specials", "mil", "names", "kinds", "type_pic", "pairs", "mil_types", "specials_seen", "sp_pending", "sp_roll", "sp_today"):
        LOGBOOK.pop(k, None)
    LOGBOOK.update(loaded=False, dirty=False)
    if not os.path.exists("/etc/systemd/system/skyboard-setup.service"):
        keep_wifi = True                     # plain Pi OS: keep the Wi-Fi or it can't be reached again
    if keep_wifi:
        threading.Timer(2.0, lambda: subprocess.call(["sudo", "-n", "reboot"])).start()
        return {"ok": True, "next": "Restarting with default settings"}
    return wifi_reset()


def restart_soon():
    """systemd (Restart=always) brings the server straight back with the new code;
    the screens notice the new start time on /api/rev and reload themselves."""
    def go():
        time.sleep(1.5)
        os._exit(0)
    threading.Thread(target=go, daemon=True).start()


# ---------------------------------------------------------------- aircraft photos (optional)
# Real photos from planespotters.net's public API, looked up by the aircraft's hex code. Their terms:
# show the photographer's name and link back to the photo page; personal / non-commercial use.
# Products ship with drawn pictures ("plane_pictures": "drawn") which need no internet and no licence.
PHOTOS = {}             # hex -> (expires, info or None)
PHOTO_LOCK = threading.Lock()


def plane_photo(hx):
    hx = re.sub(r"[^0-9a-f]", "", (hx or "").lower())[:6]
    if len(hx) != 6:
        return None
    now = time.time()
    with PHOTO_LOCK:
        c = PHOTOS.get(hx)
        if c and c[0] > now:
            return c[1]
    info = None
    try:
        d = http_json(f"https://api.planespotters.net/pub/photos/hex/{hx}", timeout=8)
        ph = (d.get("photos") or [None])[0]
        if ph:
            big = ph.get("thumbnail_large") or ph.get("thumbnail") or {}
            info = {"src": big.get("src", ""), "small": (ph.get("thumbnail") or {}).get("src", ""),
                    "by": ph.get("photographer", ""), "link": ph.get("link", "")}
            if not info["src"].startswith("https://"):
                info = None
        ttl = 7 * 86400
    except RateLimited:
        return None
    except Exception:
        ttl = 1800
    with PHOTO_LOCK:
        if len(PHOTOS) > 3000:
            PHOTOS.clear()
        PHOTOS[hx] = (now + ttl, info)
    return info


# ---------------------------------------------------------------- remote settings
CHOICES = {"route_source": ["adsblol", "both", "off"], "aerial": ["auto", "off", "only"],
    "board_style": ["classic", "modern", "splitflap", "led", "spotter", "rotate"],
    "plane_pictures": ["liveries", "drawn", "photos"],
    "ceiling_theme": ["glow", "radar", "stars", "real"],
    "ceiling_view": ["looking_up", "map"],
    "power_control": ["cec", "ir"],
    "units": ["uk", "metric"],
    "board_view": ["list", "one"],
    "kid_lock": ["bedtime", "always"],
    "default_profile": ["kids", "teens", "grown"],
}
NUMBERS = {  # key: (min, max)
    "brightness": (0.1, 1.0), "ceiling_brightness": (0.1, 1.0),
    "night_brightness": (0.05, 1.0), "ceiling_night_brightness": (0.05, 1.0),
    "ceiling_radius_nm": (10, 150), "sky_fov_deg": (90, 170), "sky_plane_scale": (1, 15), "radius_nm": (5, 60), "ceiling_rotate_deg": (-180, 180),
    "rotate_minutes": (1, 120), "poll_seconds": (1, 30), "radar_seconds": (3, 20), "max_planes": (1, 60), "board_scale": (80, 100), "off_after_min": (0, 300), "led_seconds_per_plane": (3, 60), "max_rows": (3, 12),
    "min_altitude_ft": (0, 40000), "max_altitude_ft": (0, 60000),
}
INTS = {"min_altitude_ft", "max_altitude_ft", "max_rows", "rotate_minutes", "led_seconds_per_plane", "max_planes", "board_scale", "off_after_min"}
SCREENS_CHANGED = [False]
BOOLS = ["welcome_done", "ir_confirm", "show_unknown_routes", "auto_update", "ceiling_grid", "alerts", "alert_sound", "idle_clock", "weather", "tv_control", "night_off", "ceiling_labels", "ceiling_trails", "flap_sound", "ceiling_airline_colours", "military_only", "show_logos"]
TIMES = ["night_start", "night_end"]


def touch_config():
    try:
        os.utime(CONFIG_PATH)
    except OSError:
        pass


def config_rev():
    try:
        return int(os.path.getmtime(CONFIG_PATH) * 1000)
    except OSError:
        return 0


SETTINGS_LOCK = threading.Lock()


def next_time(hhmm, after):
    """Epoch seconds of the next HH:MM after the given time (local clock)."""
    h, m = map(int, hhmm.split(":"))
    t = time.localtime(after)
    cand = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, h, m, 0, 0, 0, -1))
    return cand if cand > after else cand + 86400


def pin_hash(pin):
    return hashlib.sha256(("skyboard:" + str(pin)).encode()).hexdigest()


def kid_locked(cfg):
    """Kid mode: settings need the PIN - all the time, or only from bedtime until wake-up."""
    if not cfg.get("kid_mode") or not cfg.get("kid_pin"):
        return False
    return cfg.get("kid_lock", "bedtime") == "always" or is_night_time(cfg)


# things a child may still do while locked: only make it go to sleep sooner
KID_ALLOWED = {"sleep_now", "sleep_minutes", "show_book"}


def is_night_time(cfg):
    """Inside the bedtime dimming hours (night_start..night_end, may wrap past midnight)."""
    a, b = cfg.get("night_start"), cfg.get("night_end")
    if not a or not b:
        return False
    now = time.strftime("%H:%M")
    return (a <= now < b) if a < b else (now >= a or now < b)


def minutes_of(hhmm):
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def bedtime_off(cfg):
    """True between (bedtime + off_after_min) and wake-up time - the 'kids are asleep' window."""
    n = int(cfg.get("off_after_min") or 0)
    a, b = cfg.get("night_start"), cfg.get("night_end")
    if not n or not a or not b:
        return False
    start = (minutes_of(a) + n) % 1440
    end = minutes_of(b)
    t = time.localtime(); now = t.tm_hour * 60 + t.tm_min
    return (start <= now < end) if start < end else (now >= start or now < end)


def is_asleep(cfg):
    if bedtime_off(cfg) and not cfg.get("awake_override_until", 0) > time.time():
        return True
    now = time.time()
    sleeping = bool(cfg.get("asleep")) or bool(cfg.get("sleep_at") and now > cfg["sleep_at"])
    if sleeping and cfg.get("wake_at") and now >= cfg["wake_at"]:
        return False        # morning: screens wake by themselves
    return sleeping


def save_config(cfg):
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp, CONFIG_PATH)


def public(cfg):
    """Settings as sent to phones: never the PIN (even hashed)."""
    c = dict(cfg); c.pop("kid_pin", None); c["kid_pin_set"] = bool(cfg.get("kid_pin"))
    c["flyitaly_key_set"] = bool(c.pop("flyitaly_key", ""))
    c["kid_locked_now"] = kid_locked(cfg)
    c["home_set"] = not home_unset(cfg)
    lst = licence_state()
    c["licence"] = {"ok": lst["ok"], "required": lst["required"], "id": lst["id"], "reason": lst["reason"]}
    return c


def apply_settings(changes):
    with SETTINGS_LOCK:
        return _apply_settings(changes)


def _apply_settings(changes):
    cfg = load_config(raw=True)
    for k, v in changes.items():
        if k in CHOICES and v in CHOICES[k]:
            cfg[k] = v
        elif k in NUMBERS:
            lo, hi = NUMBERS[k]
            cfg[k] = max(lo, min(hi, float(v)))
            if k in INTS:
                cfg[k] = int(round(cfg[k]))
        elif k in BOOLS:
            cfg[k] = bool(v)
        elif k in TIMES and isinstance(v, str) and len(v) == 5 and v[2] == ":":
            cfg[k] = v
        elif k == "sleep_minutes" and not v:
            cfg["awake_override_until"] = time.time() + 3600
            cfg.update(sleep_at=None, asleep=False)
        elif k == "sleep_minutes":          # 0 = wake now
            m = max(0, min(600, float(v)))
            cfg["sleep_at"] = time.time() + m * 60 if m else 0
            cfg["asleep"] = False
            cfg["wake_at"] = next_time(cfg.get("night_end", "07:00"), cfg["sleep_at"]) if m else 0
        elif k == "ceiling_label_fields" and isinstance(v, list):    # extra lines under each plane's name on the ceiling
            cfg[k] = [x for x in ("alt", "speed", "route", "type") if x in v]
        elif k == "data_pool" and isinstance(v, list):
            pool = [x for x in v if x in PROVIDERS]
            cfg["data_pool"] = pool or ["adsblol"]
        elif k == "flyitaly_key":
            cfg["flyitaly_key"] = re.sub(r"[^A-Za-z0-9_-]", "", str(v))[:80]
        elif k == "show_book":
            cfg["book_until"] = int(time.time()) + (90 if v else 0)
        elif k == "show_types" and isinstance(v, dict):
            st = {g: bool(v.get(g, True)) for g in TYPE_GROUPS}
            if not any(st.values()):
                raise ValueError("At least one aircraft type must be switched on")
            cfg["show_types"] = st
        elif k == "airlines" and isinstance(v, list):
            codes = []
            for c in v:
                c = re.sub(r"[^A-Z0-9]", "", str(c).upper())
                c = IATA_ICAO.get(c, c) if len(c) == 2 else c
                if len(c) == 3 and c not in codes:
                    codes.append(c)
            cfg["airlines"] = codes[:10]
        elif k == "tracked" and isinstance(v, list):
            out = []
            for t in v[:5]:
                q = re.sub(r"[^A-Z0-9-]", "", str((t or {}).get("q", "")).upper())[:10]
                if q and q not in [x["q"] for x in out]:
                    out.append({"q": q, "auto_remove": bool(t.get("auto_remove", True)),
                                "added": int(t.get("added") or time.time())})
            cfg["tracked"] = out
        elif k == "areas" and isinstance(v, list):
            out = []
            for ar in v[:3]:
                lat, lon = float(ar["lat"]), float(ar["lon"])
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    raise ValueError("location out of range")
                name = str(ar.get("name") or "Area").strip()[:20] or "Area"
                if name not in [x["name"] for x in out]:
                    out.append({"name": name, "lat": round(lat, 4), "lon": round(lon, 4),
                                "r_nm": max(1, min(60, float(ar.get("r_nm", 10))))})
            cfg["areas"] = out
        elif k == "ceiling_corners" and isinstance(v, list) and len(v) == 8:
            cfg["ceiling_corners"] = [max(0.0, min(30.0, float(x))) for x in v]
        elif k == "screen_roles" and isinstance(v, dict):
            cfg["screen_roles"] = {str(o)[:16]: r for o, r in v.items()
                                   if re.fullmatch(r"[A-Za-z0-9-]{1,16}", str(o)) and r in ROLES}
            SCREENS_CHANGED[0] = True
        elif k == "follow":                  # set by /api/follow; null = stop following
            cfg["follow"] = v if isinstance(v, dict) and v.get("hex") else None
            if cfg["follow"]:
                cfg["view"] = None
        elif k == "view":                    # {"lat","lon","name"} or null for home
            cfg["follow"] = None
            if not v:
                cfg["view"] = None
            else:
                lat, lon = float(v["lat"]), float(v["lon"])
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    raise ValueError("location out of range")
                cfg["view"] = {"lat": lat, "lon": lon, "name": str(v.get("name", "Away"))[:24]}
        elif k == "_postcode_result":        # internal, from postcode_loop
            cfg["postcode_done"] = True
            if not v.get("bad"):
                cfg["lat"], cfg["lon"] = float(v["lat"]), float(v["lon"])
                cfg["place_name"] = str(v.get("place", "Home"))[:24]
        elif k == "home" and isinstance(v, dict):     # the welcome steps: set where home is
            lat, lon = float(v["lat"]), float(v["lon"])
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError("location out of range")
            cfg["lat"], cfg["lon"] = round(lat, 4), round(lon, 4)
            cfg["place_name"] = str(v.get("place") or "Home")[:24]
            cfg["view"] = None
            cfg["postcode_done"] = True
            if cfg["place_name"] == "My location":     # from the phone's GPS: look up the town name in the background
                threading.Thread(target=name_home, args=(cfg["lat"], cfg["lon"]), daemon=True).start()
        elif k == "_update_url":                 # set by a manifest's "moved" (server side only, never from phones)
            cfg["update_url"] = str(v)[:300]
        elif k == "unit_name":
            cfg["unit_name"] = str(v).strip()[:24] or cfg.get("unit_name", "SkyBoard")
        elif k == "sleep_now":
            cfg["asleep"] = bool(v)
            cfg["sleep_at"] = 0
            cfg["wake_at"] = next_time(cfg.get("night_end", "07:00"), time.time()) if v else 0
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp, CONFIG_PATH)
    return cfg


# ---------------------------------------------------------------- finding other SkyBoards
# Every unit shouts "I'm here" on the home network every 15 s and listens for the others,
# so the phone remote can list every screen in the house.
DISCOVERY_PORT = 8091
PEERS = {}                    # id -> {"id","name","ip","port","seen"}


def unit_id():
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("Serial"):
                    return "sb-" + line.split(":")[1].strip()[-6:]
    except OSError:
        pass
    return "sb-" + socket.gethostname()


UNIT_ID = os.environ.get("SKYBOARD_ID") or unit_id()


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))     # no packet is sent; just picks the LAN interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def me():
    cfg = load_config(raw=True)
    return {"id": UNIT_ID, "name": cfg.get("unit_name") or socket.gethostname(),
            "ip": lan_ip(), "port": cfg.get("port", 8090)}


def announce_loop():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    while True:
        try:
            s.sendto(json.dumps({"skyboard": 1, **me()}).encode(), ("255.255.255.255", DISCOVERY_PORT))
        except OSError:
            pass
        time.sleep(15)


def listen_loop():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("", DISCOVERY_PORT))
    except OSError as e:
        print("discovery disabled:", e); return
    while True:
        try:
            data, addr = s.recvfrom(2048)
            m = json.loads(data.decode())
            if m.get("skyboard") and m.get("id"):
                PEERS[m["id"]] = {"id": m["id"], "name": m.get("name", "SkyBoard"),
                                  "ip": addr[0], "port": int(m.get("port", 8090)), "seen": time.time()}
        except Exception:
            pass


def peer_list():
    now = time.time()
    mine = me()
    out = {mine["id"]: {**mine, "self": True}}
    for pid, p in list(PEERS.items()):
        if now - p["seen"] > 60:
            PEERS.pop(pid, None)
        elif pid != mine["id"]:
            out[pid] = {**p, "self": False}
    return sorted(out.values(), key=lambda p: (not p["self"], p["name"].lower()))


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=STATIC, **kw)

    def log_message(self, *a):
        pass

    def send_json(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-SkyBoard-PIN")
        self.end_headers()

    def origin_ok(self):
        o = self.headers.get("Origin")
        if not o:
            return True
        host = o.split("://", 1)[-1].split(":")[0].split("/")[0]
        if host in ("localhost", "127.0.0.1") or host.endswith(".local"):
            return True
        parts = host.split(".")
        if len(parts) == 4 and all(p.isdigit() for p in parts):
            a, b = int(parts[0]), int(parts[1])
            return a == 10 or (a == 192 and b == 168) or (a == 172 and 16 <= b <= 31)
        return False

    def pin_ok(self, cfg):
        return pin_hash(self.headers.get("X-SkyBoard-PIN", "")) == cfg.get("kid_pin")

    def do_POST(self):
        if not self.origin_ok():
            self.send_error(403, "Only devices on your home network can change settings")
            return
        cfg0 = load_config(raw=True)
        if self.path.startswith("/api/pin-check"):      # phone profiles: moving up to Teens / Grown-ups asks for the PIN
            n = int(self.headers.get("Content-Length", 0) or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            ok = not cfg0.get("kid_pin") or pin_hash(str(body.get("pin") or "")) == cfg0.get("kid_pin")
            return self.send_json({"ok": ok, "pin_set": bool(cfg0.get("kid_pin"))})
        if self.path.startswith("/api/kidmode"):
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}")
            if cfg0.get("kid_pin") and not self.pin_ok(cfg0):
                return self.send_json({"ok": False, "locked": True, "error": "Wrong PIN"})
            new = str(body.get("new_pin") or "")
            if body.get("enable") and not (new or cfg0.get("kid_pin")):
                return self.send_json({"ok": False, "error": "Choose a 4-8 digit PIN first"})
            if new and not re.fullmatch(r"\d{4,8}", new):
                return self.send_json({"ok": False, "error": "The PIN must be 4 to 8 digits"})
            with SETTINGS_LOCK:
                c = load_config(raw=True)
                if new:
                    c["kid_pin"] = pin_hash(new)
                if "enable" in body:
                    c["kid_mode"] = bool(body["enable"])
                if body.get("lock") in ("bedtime", "always"):
                    c["kid_lock"] = body["lock"]
                if body.get("remove"):
                    c.pop("kid_pin", None); c["kid_mode"] = False
                save_config(c)
            return self.send_json({"ok": True, "kid_mode": c.get("kid_mode", False), "kid_lock": c.get("kid_lock", "bedtime")})
        if kid_locked(cfg0) and not self.pin_ok(cfg0):
            n = int(self.headers.get("Content-Length", 0) or 0)
            raw = self.rfile.read(n) if n else b"{}"
            try:
                body = json.loads(raw or b"{}")
            except ValueError:
                body = {}
            allowed = self.path.startswith("/api/settings") and isinstance(body, dict) and body \
                and set(body) <= KID_ALLOWED and not (body.get("sleep_minutes") == 0 or body.get("sleep_now") is False)
            if not allowed:
                return self.send_json({"ok": False, "locked": True, "error": "Kid mode is on - enter the PIN"})
            self.rfile = io.BytesIO(raw)
            self.headers.replace_header("Content-Length", str(len(raw))) if "Content-Length" in self.headers else None
        if self.path.startswith("/api/settings"):
            n = int(self.headers.get("Content-Length", 0))
            try:
                changes = json.loads(self.rfile.read(n) or b"{}")
                if isinstance(changes, dict):     # "_..." keys are internal (postcode lookups, update moves) - never from phones
                    changes = {k: v for k, v in changes.items() if not str(k).startswith("_")}
                cfg = apply_settings(changes)
                if SCREENS_CHANGED[0]:            # new screen roles: restart the browsers to apply them
                    SCREENS_CHANGED[0] = False
                    threading.Timer(1.0, restart_screens).start()
                return self.send_json({"ok": True, "settings": public(cfg), "rev": config_rev()})
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)})
        if self.path.startswith("/api/follow"):
            n = int(self.headers.get("Content-Length", 0))
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
                if not body.get("query"):
                    apply_settings({"follow": None})
                    return self.send_json({"ok": True, "following": None})
                hit = find_flight(body["query"])
                hit.update(label=body["query"].strip().upper()[:12], t=time.time())
                FOLLOW_POS[hit["hex"]] = {"lat": hit["lat"], "lon": hit["lon"], "t": time.time()}
                apply_settings({"follow": hit})
                return self.send_json({"ok": True, "following": hit})
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)})
        if self.path.startswith("/api/logos/extra"):
            try:
                count = download_extra_logos()
            except Exception as e:
                return self.send_json({"ok": False, "error": f"Couldn't download the bigger logo pack: {e}"})
            touch_config()
            return self.send_json({"ok": True, "added": count, "total": len(logo_files())})
        if self.path.startswith("/api/logos/download"):
            try:
                count = download_community_logos()
            except Exception as e:
                return self.send_json({"ok": False, "error": f"Couldn't download the logo pack: {e}"})
            touch_config()
            return self.send_json({"ok": True, "added": count, "total": len(logo_files())})
        if self.path.startswith("/api/liveries/check"):
            try:
                return self.send_json(check_liveries())
            except Exception as e:
                return self.send_json({"ok": False, "error": f"Couldn't check for new liveries: {e}"})
        if self.path.startswith("/api/liveries/sync"):
            try:
                res = sync_liveries(force=False)
                progress(what="liveries", state="done", msg=f"{res.get('total', 0)} livery pictures")
                return self.send_json(res)
            except Exception as e:
                progress(what="liveries", state="error", msg=str(e))
                return self.send_json({"ok": False, "error": f"Livery pack check failed: {e}"})
        if self.path.startswith("/api/liveries"):
            n = int(self.headers.get("Content-Length", 0))
            if not 0 < n <= 120 * 1024 * 1024:
                return self.send_json({"ok": False, "error": "Livery pack missing or too big"})
            try:
                count = install_liveries(self.rfile.read(n))
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)})
            touch_config()
            return self.send_json({"ok": True, "added": count, "total": len(livery_files())})
        if self.path.startswith("/api/logos"):
            n = int(self.headers.get("Content-Length", 0))
            if not 0 < n <= 60 * 1024 * 1024:
                return self.send_json({"ok": False, "error": "Logo pack missing or too big"})
            try:
                count = install_logos(self.rfile.read(n))
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)})
            touch_config()           # screens reload and pick the logos up
            return self.send_json({"ok": True, "added": count, "total": len(logo_files())})
        if self.path.startswith("/api/unlock"):
            n = int(self.headers.get("Content-Length", 0) or 0)
            try:
                body = json.loads(self.rfile.read(min(n, 8192)) or b"{}")
                return self.send_json(activate(str(body.get("code", ""))))
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)})
        if self.path.startswith("/api/update/check"):
            return self.send_json(check_online())
        if self.path.startswith("/api/update/online"):
            try:
                return self.send_json(install_online())
            except Exception as e:
                progress(what="update", state="error", msg=str(e))
                return self.send_json({"ok": False, "error": str(e)})
        if self.path.startswith("/api/update"):
            n = int(self.headers.get("Content-Length", 0))
            if not 0 < n <= 50 * 1024 * 1024:
                left = n                     # read the upload away first, or the phone only sees a dropped connection
                while 0 < left:
                    chunk = self.rfile.read(min(left, 1 << 20))
                    if not chunk:
                        break
                    left -= len(chunk)
                return self.send_json({"ok": False, "error": "That file is too big for a SkyBoard update (%d MB) - is it the livery pack? Use Add livery pack for that." % (n >> 20)})
            try:
                ver = install_update(self.rfile.read(n))
            except Exception as e:
                return self.send_json({"ok": False, "error": str(e)})
            self.send_json({"ok": True, "version": ver})
            restart_soon()
            return
        if self.path.startswith("/api/screens/restart"):
            restart_screens()
            return self.send_json({"ok": True})
        if self.path.startswith("/api/ir/learn") or self.path.startswith("/api/ir/send"):
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}")
            fn = ir_learn if "learn" in self.path else ir_send
            return self.send_json(fn(str(body.get("name", ""))))
        if self.path.startswith("/api/tv"):
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}")
            return self.send_json(tv_power(body.get("power") != "off"))
        if self.path.startswith("/api/factory-reset"):
            n = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(n) or b"{}")
            return self.send_json(factory_reset(keep_wifi=bool(body.get("keep_wifi"))))
        if self.path.startswith("/api/wifi/reset"):
            return self.send_json(wifi_reset())
        if self.path.startswith("/api/reboot"):
            self.send_json({"ok": True})
            threading.Timer(1.0, lambda: subprocess.call(["sudo", "-n", "reboot"])).start()
            return
        self.send_error(404)

    def end_headers(self):
        if not self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def send_page(self, name):
        """HTML pages get ?v=<version> on their scripts and styles, so a reload always picks up new code."""
        try:
            html = open(os.path.join(STATIC, name), encoding="utf-8").read()
        except OSError:
            return self.send_error(404)
        tag = f"{version()}-{BOOT}"
        html = re.sub(r'((?:src|href)="(?!https?:)[\w./-]+\.(?:js|css))"', rf'\1?v={tag}"', html)
        body = html.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if urllib.parse.urlparse(self.path).path.rstrip("/") == "/remote":
            q = urllib.parse.urlparse(self.path).query
            self.path = "/remote.html" + ("?" + q if q else "")
        page = urllib.parse.urlparse(self.path).path
        if page == "/":
            page = "/index.html"
        if page.endswith(".html") and "/" not in page[1:]:
            return self.send_page(page[1:])
        if self.path.startswith("/api/rev"):
            cfg = load_config()
            asleep = is_asleep(cfg)
            setup = os.path.exists("/run/skyboard/setup")
            err = ""
            if setup:
                try:
                    err = open("/run/skyboard/error").read()
                except OSError:
                    pass
            lst = licence_state()
            dd = LAST.get("data") or {}
            stale = time.time() - HEALTH["last_ok"]
            tday = logbook()["days"].get(time.strftime("%Y-%m-%d"), {})
            extra = {"today": tday.get("count", 0), "today_airlines": len(tday.get("air", {})), "unlicensed": lst["required"] and not lst["ok"], "data_ok": stale < 120, "data_stale_s": int(stale), "data_error": HEALTH["last_error"] if stale >= 120 else "",
                     "count": len([p for p in dd.get("planes", []) if p.get("dist_nm", 999) <= (
                         max(cfg["radius_nm"], cfg.get("ceiling_radius_nm", 0)) if cfg.get("military_only") else cfg["radius_nm"])]),
                     "weather": weather_now(cfg) if cfg.get("idle_clock", True) else None}
            a = current_alert()
            if a:
                extra["alert"] = {"id": a["id"], "text": a["text"], "kind": a["kind"]}
            if not setup and (cfg.get("welcome_done") is False or not cfg["home_set"]):   # new box, or no home yet
                extra["welcome"] = True
                extra["needs_home"] = not cfg["home_set"]
                extra["home_only"] = cfg.get("welcome_done") is not False
                extra["remote_url"] = f"http://{lan_ip()}:{cfg.get('port', 8090)}/remote.html?welcome=1"
            return self.send_json({**extra, "setup": setup, "setup_error": err,
                                   "rev": f"{config_rev()}-{BOOT}", "asleep": bool(asleep),
                                   "sleep_at": cfg.get("sleep_at", 0)})
        if self.path.startswith("/api/settings"):
            cfg = load_config(raw=True)
            cfg.update(rev=config_rev(), id=UNIT_ID, version=version(), unit_name=cfg.get("unit_name") or socket.gethostname())
            return self.send_json(public(cfg))
        if self.path.startswith("/api/tracking"):
            return self.send_json(tracking_status())
        if self.path.startswith("/api/search"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            try:
                return self.send_json({"ok": True, "results": plane_search((qs.get("q") or [""])[0])})
            except ValueError as e:
                return self.send_json({"ok": False, "error": str(e), "results": []})
        if self.path.startswith("/api/geocode"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            return self.send_json({"results": geocode((qs.get("q") or [""])[0])})
        if self.path.startswith("/api/iplocate"):
            return self.send_json(ip_locate())
        if self.path.startswith("/api/photo"):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if load_config().get("plane_pictures") != "photos" or livery_state().get("photos_off"):
                return self.send_json({"photo": None, "off": True})
            return self.send_json({"photo": plane_photo((qs.get("hex") or [""])[0])})
        if urllib.parse.urlparse(self.path).path in ("/book", "/book/"):
            return self.send_page("book.html")
        if self.path.startswith("/api/logbook"):
            return self.send_json(logbook_summary())
        if self.path.startswith("/api/undrawn"):
            return self.send_json(undrawn_types())
        if self.path.startswith("/api/summary"):
            return self.send_json(summary())
        if self.path.startswith("/api/diag"):
            return self.send_json(diagnose())
        if self.path.startswith("/api/progress"):
            return self.send_json(PROGRESS)
        if self.path.startswith("/api/aerial"):
            AERIAL["t"] = 0
            return self.send_json(aerial_state())
        if self.path.startswith("/api/version"):
            lst = licence_state()
            return self.send_json({"version": version(), "id": UNIT_ID, "edition": edition(), "licence": lst["id"] if lst["ok"] else None})
        if self.path.startswith("/api/screens"):
            return self.send_json({"screens": screen_list(), "roles": load_config(raw=True).get("screen_roles") or {},
                                   "cec": [os.path.basename(d) for d in cec_devices()],
                                   "cec_tool": bool(shutil.which("cec-ctl")),
                                   "ip": lan_ip(), "port": load_config(raw=True).get("port", 8090),
                                   "host": socket.gethostname()})
        if self.path.startswith("/api/peers"):
            return self.send_json(peer_list())
        if self.path.startswith("/api/ir"):
            d = ir_devices()
            return self.send_json({"tool": bool(shutil.which("ir-ctl")), "can_send": bool(d["send"]),
                                   "can_receive": bool(d["receive"]), "learned": sorted(ir_codes())})
        if self.path.startswith("/api/overhead"):
            return self.send_json(get_overhead())
        if self.path.startswith("/api/skyweather"):      # cloud cover and wind for the real-sky ceiling
            cfg = load_config()
            if time.time() - WEATHER["t"] >= 1800:
                WEATHER["t"] = time.time()
                threading.Thread(target=fetch_weather, args=(cfg,), daemon=True).start()
            w = WEATHER["data"] or {}
            return self.send_json({k: w.get(k) for k in ("cloud", "wind_dir", "wind_ms", "desc")})
        if self.path.startswith("/api/sky"):
            return self.send_json(get_sky())
        if self.path.startswith("/api/coast"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            num = lambda k: float(q[k][0]) if k in q else None
            return self.send_json(get_coast(num("lat"), num("lon"), num("r")))
        if self.path.startswith("/api/config"):
            cfg = load_config()
            return self.send_json({"logos": logo_files(), "liveries": livery_files(),
                                   "liveries_pack": livery_state().get("version", ""), **{k: cfg.get(k) for k in
                                   ("place_name", "units", "night_start", "night_end",
                                    "night_brightness", "title", "lat", "lon",
                                    "ceiling_radius_nm", "ceiling_view",
                                    "ceiling_rotate_deg", "ceiling_labels", "ceiling_label_fields",
                                    "ceiling_night_brightness", "board_style",
                                    "rotate_minutes", "flap_sound",
                                    "splitflap_refresh_seconds", "max_rows",
                                    "led_seconds_per_plane", "led_max_planes",
                                    "brightness", "ceiling_brightness", "ceiling_theme", "sky_fov_deg", "sky_plane_scale",
                                    "ceiling_trails", "plane_pictures", "away", "board_view", "poll_seconds", "source", "ceiling_airline_colours", "radar_seconds", "following", "home_lat", "home_lon", "military_only", "show_logos", "logo_url", "max_planes", "tv_control", "power_control", "ir_confirm", "board_scale", "ceiling_corners", "ceiling_grid", "off_after_min",
                                    "night_off", "kid_mode", "kid_lock", "default_profile", "welcome_done", "unit_name", "alerts", "alert_sound", "idle_clock", "weather", "route_source", "show_types", "airlines", "min_altitude_ft", "max_altitude_ft", "show_unknown_routes", "tracked", "areas", "book_until")}})
        return super().do_GET()


SETUP_PORTAL = "http://10.42.0.1:8092/"


class PhoneHandler(Handler):
    """Port 80. The front page is the phone remote, and while the box is in Wi-Fi setup mode
    every request goes to the setup page (that's what makes phones pop it up)."""
    def redirect(self, where):
        self.send_response(302)
        self.send_header("Location", where)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        if os.path.exists("/run/skyboard/setup"):
            return self.redirect(SETUP_PORTAL)
        if urllib.parse.urlparse(self.path).path in ("/", "/index.html"):
            return self.redirect("/remote")
        return super().do_GET()


if __name__ == "__main__":
    cfg = load_config()
    port = cfg.get("port", 8090)
    print(f"SkyBoard on http://localhost:{port}  (source: {cfg.get('source')}, id: {UNIT_ID})")
    threading.Thread(target=listen_loop, daemon=True).start()
    threading.Thread(target=route_worker, daemon=True).start()
    threading.Thread(target=announce_loop, daemon=True).start()
    threading.Thread(target=postcode_loop, daemon=True).start()
    threading.Thread(target=extras_loop, daemon=True).start()
    threading.Thread(target=liveries_loop, daemon=True).start()
    threading.Thread(target=tv_loop, daemon=True).start()
    threading.Thread(target=update_loop, daemon=True).start()
    # the easy address for phones: http://skyboard.local (port 80) opens the remote
    web = cfg.get("web_port", 80)
    if web and web != port:
        try:
            srv = ThreadingHTTPServer(("0.0.0.0", web), PhoneHandler)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            print(f"Phone remote on http://{socket.gethostname()}.local" + ("" if web == 80 else f":{web}"), flush=True)
        except OSError as e:
            print(f"Couldn't open port {web} ({e}) - re-run install.sh to allow it. Remote still on :{port}/remote", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
