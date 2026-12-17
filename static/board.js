// SkyBoard front end - polls /api/overhead and paints a split-flap board.
const FLAP_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789";
let CFG = { units: "uk", night_start: "19:30", night_end: "07:00", night_brightness: 0.35 };
let prevRows = new Set();

const $ = id => document.getElementById(id);

function airlineOf(cs, p) {
  if (p && p.route && p.route.airline) return p.route.airline;
  const fromCs = cs ? (AIRLINES[cs.slice(0, 3)] || AIRLINES[cs.slice(0, 4)] || AIRLINES[cs.slice(0, 5)]) : "";
  return fromCs || (p && (p.operator || KIND_NAMES[kindOf(p, airlineCode(p))])) || "";
}
function typeOf(t) { return TYPES[t] || t || ""; }

function fmtAlt(ft) {
  if (!ft) return "GROUND";
  return ft >= 10000 ? (Math.round(ft / 100) * 100).toLocaleString("en-GB") + "FT"
                     : ft.toLocaleString("en-GB") + "FT";
}
function fmtSpd(kt) {
  if (CFG.units === "metric") return Math.round(kt * 1.852) + "KMH";
  return Math.round(kt * 1.15078) + "MPH";
}
function fmtDist(nm) {
  if (CFG.units === "metric") return (nm * 1.852).toFixed(1) + "KM";
  return (nm * 1.15078).toFixed(1) + "MI";
}
function compass(deg) {
  return ["N","NE","E","SE","S","SW","W","NW"][Math.round(deg / 45) % 8];
}
function climb(rate) {
  if (rate > 300) return '<span class="up">▲</span>';
  if (rate < -300) return '<span class="down">▼</span>';
  return "";
}

// ---- split-flap renderer
function flapSet(el, text, width) {
  text = (text || "").toUpperCase();
  if (width) text = text.padEnd(width).slice(0, width);
  if (el.dataset.v === text) return;
  const old = el.dataset.v || "";
  el.dataset.v = text;
  while (el.children.length < text.length) {
    const s = document.createElement("span"); s.className = "c"; el.appendChild(s);
  }
  while (el.children.length > text.length) el.lastChild.remove();
  [...text].forEach((ch, i) => {
    const cell = el.children[i];
    if (old[i] === ch) { cell.textContent = ch === " " ? " " : ch; return; }
    let n = 3 + Math.floor(Math.random() * 6) + i;   // ripple left to right
    const tick = () => {
      cell.classList.remove("flip"); void cell.offsetWidth; cell.classList.add("flip");
      if (n-- <= 0) { cell.textContent = ch === " " ? " " : ch; return; }
      cell.textContent = FLAP_CHARS[Math.floor(Math.random() * FLAP_CHARS.length)];
      setTimeout(tick, 70);
    };
    tick();
  });
}

// shrink a flap row until it fits its box (long distances like "14.2MI SW" on smaller screens)
function fitFlap(el) {
  if (!el) return;
  el.style.fontSize = "";
  const box = el.parentElement.clientWidth;
  if (box && el.scrollWidth > box) {
    const base = parseFloat(getComputedStyle(el).fontSize);
    el.style.fontSize = Math.floor(base * box / el.scrollWidth * 0.97) + "px";
  }
}
function fitHero() { ["h-flight", "h-alt", "h-spd", "h-dist"].forEach(id => fitFlap($(id))); }
addEventListener("resize", fitHero);

function paintHero(p) {
  if (!p) {
    flapSet($("h-flight"), "NO PLANES", 9);
    ["h-from", "h-to"].forEach(id => flapSet($(id), "---", 3));
    ["h-alt", "h-spd", "h-dist"].forEach(id => flapSet($(id), "-", 9));
    $("h-airline").textContent = "The sky is quiet right now";
    $("h-logo").innerHTML = ""; $("h-logo").dataset.k = "";
    $("h-fromcity").textContent = $("h-tocity").textContent = $("h-type").textContent = "";
    fitHero();
    return;
  }
  const r = p.route || {};
  flapSet($("h-flight"), p.callsign || p.reg || p.hex, 8);
  flapSet($("h-from"), r.from || "???", 3);
  flapSet($("h-to"), r.to || "???", 3);
  flapSet($("h-alt"), fmtAlt(p.alt_ft), 8);
  flapSet($("h-spd"), fmtSpd(p.speed_kt), 8);
  flapSet($("h-dist"), p.track == null ? "-" : Math.round(((p.track % 360) + 360) % 360) + "° " + compass(p.track), 9);
  const rc = typeof radioCall === "function" ? radioCall(p.callsign, p.type) : "";
  $("h-airline").textContent = (airlineOf(p.callsign, p) || p.reg || "") + (rc ? ` · "${rc}"` : "");
  const lk = airlineCode(p) + (p.mil ? "M" : "");
  if ($("h-logo").dataset.k !== lk) { $("h-logo").innerHTML = logoHTML(p, "hero"); $("h-logo").dataset.k = lk; }
  $("h-fromcity").textContent = r.from_city || "Unknown";
  $("h-tocity").textContent = r.to_city || (r.ground ? "On the ground here" : "Unknown");
  $("h-type").innerHTML = (typeOf(p.type) || "Mystery aircraft") + " " + climb(p.climb);
  fitHero();
}

function paintRows(planes) {
  const now = new Set();
  $("rows").innerHTML = planes.slice(1).map(p => {
    const r = p.route || {};
    const key = p.hex || p.callsign;
    now.add(key);
    const isNew = !prevRows.has(key) ? ' class="new"' : "";
    return `<tr${isNew}>
      <td class="cs">${p.callsign || p.reg || p.hex}</td>
      <td class="air">${logoHTML(p, "sm")}${airlineOf(p.callsign, p) || p.reg || ""}</td>
      <td class="ap">${r.from || "—"}</td>
      <td class="ap">${r.to || "—"}</td>
      <td class="ac">${typeOf(p.type)}</td>
      <td class="r">${fmtAlt(p.alt_ft)} ${climb(p.climb)}</td>
      <td class="r">${fmtSpd(p.speed_kt)}</td>
      <td class="r">${fmtDist(p.dist_nm)} ${compass(p.bearing)}</td>
    </tr>`;
  }).join("");
  prevRows = now;
}

// ---- "one plane at a time" mode: the hero panel fills the screen and steps through the planes
const ONE = { planes: [], idx: 0, key: null };
function showOne() {
  const list = ONE.planes;
  if (!list.length) { $("h-label").textContent = CFG.following ? "LOOKING FOR " + CFG.following : "NO PLANES"; paintHero(null); paintJourney(null); return; }
  // stay on the same plane across polls, by its id, so it isn't cut short when the list reshuffles
  let i = list.findIndex(p => (p.hex || p.callsign) === ONE.key);
  if (i < 0) i = Math.min(ONE.idx, list.length - 1);
  ONE.idx = i; ONE.key = list[i].hex || list[i].callsign;
  $("h-label").textContent = CFG.following ? "FOLLOWING " + CFG.following + " · DISTANCE FROM HOME"
    : "NEAREST PLANE";
  paintHero(list[i]);
  paintJourney(list[i]);
}
function paintJourney(p) {
  let bar = document.getElementById("h-prog"), eta = document.getElementById("h-eta");
  if (!bar) {
    bar = document.createElement("div"); bar.id = "h-prog";
    eta = document.createElement("div"); eta.id = "h-eta";
    document.getElementById("hero").append(bar, eta);
  }
  const j = p && p.journey, r = (p && p.route) || {};
  bar.classList.toggle("on", !!j); eta.classList.toggle("on", !!j);
  if (!j) return;
  const N = 24, lit = Math.round(j.pct / 100 * N);
  bar.innerHTML = `<b>${r.from || ""}</b><span class="seg">${Array.from({ length: N }, (_, k) =>
    `<i class="${k < lit ? "on" : ""}${k === Math.min(lit, N - 1) ? " at" : ""}"></i>`).join("")}</span><b>${r.to || ""}</b>`;
  eta.textContent = journeyText(j, CFG.units === "metric").toUpperCase();
}

function nextOne() {
  if (!ONE.planes.length) return;
  ONE.idx = (ONE.idx + 1) % ONE.planes.length;
  ONE.key = ONE.planes[ONE.idx].hex || ONE.planes[ONE.idx].callsign;
  showOne();
}

async function poll() {
  try {
    const res = await fetch("/api/overhead", { cache: "no-store" });
    const d = await res.json();
    $("status").className = "dot " + (d.ok ? "ok" : "bad");
    $("count").textContent = `${d.count || 0} PLANES`;
    if (CFG.board_view === "one") {
      ONE.planes = nearestPlane(d.planes || []);
      showOne();
    } else {
      paintHero((d.planes || [])[0]);
      paintRows(d.planes || []);
    }
    $("foot").textContent = d.ok
      ? `LIVE · ${d.source === "local" ? "OWN RECEIVER" : d.source === "demo" ? "DEMO DATA" : (d.provider || "ADSB.LOL")} · UPDATED ${new Date(d.time * 1000).toLocaleTimeString("en-GB")}`
      : d.busy ? `FLIGHT DATA BUSY — SHOWING LAST UPDATE ${d.time ? new Date(d.time * 1000).toLocaleTimeString("en-GB") : ""} · REFRESHING SOON`
      : `CONNECTION PROBLEM — RETRYING`;
  } catch (e) {
    $("status").className = "dot bad";
    $("foot").textContent = "Board server not reachable — retrying";
  }
}

function minutes(hhmm) { const [h, m] = hhmm.split(":").map(Number); return h * 60 + m; }
function tickClock() {
  const d = new Date();
  $("clock").textContent = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
  const n = d.getHours() * 60 + d.getMinutes(), s = minutes(CFG.night_start), e = minutes(CFG.night_end);
  const night = s > e ? (n >= s || n < e) : (n >= s && n < e);
  $("dim").style.opacity = night ? (1 - CFG.night_brightness) : 0;
}

(async () => {
  try { Object.assign(CFG, await (await fetch("/api/config")).json()); } catch (e) {}
  if (sbRoute("classic", CFG)) return;
  document.documentElement.style.setProperty("--rows", CFG.max_rows || 10);
  sbWatch(CFG);
  if (CFG.board_view === "one") {
    document.body.classList.add("one");
    setInterval(nextOne, (CFG.led_seconds_per_plane || 8) * 1000);
  }
  if (CFG.title) $("title").textContent = CFG.title.toUpperCase();
  tickClock(); setInterval(tickClock, 10000);
  poll(); setInterval(poll, Math.max(1, CFG.poll_seconds || 2) * 1000);
})();
