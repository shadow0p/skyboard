// Shared helpers for the Modern and Split-flap boards.
const SB = {
  CFG: { units: "uk", night_start: "19:30", night_end: "07:00", night_brightness: 0.35, title: "OVERHEAD NOW" },

  async loadConfig() {
    try { Object.assign(SB.CFG, await (await fetch("/api/config")).json()); } catch (e) {}
    return SB.CFG;
  },
  async overhead() {
    const r = await fetch("/api/overhead", { cache: "no-store" });
    return r.json();
  },
  airline(p) {
    if (p.route && p.route.airline) return p.route.airline;
    const cs = p.callsign || "";
    return AIRLINES[cs.slice(0, 3)] || AIRLINES[cs.slice(0, 4)] || p.operator || KIND_NAMES[kindOf(p, airlineCode(p))] || "";
  },
  typeName(t) { return TYPES[t] || t || ""; },
  alt(ft) { return ft ? ft.toLocaleString("en-GB") + " ft" : "Ground"; },
  speed(kt) { return SB.CFG.units === "metric" ? Math.round(kt * 1.852) + " km/h" : Math.round(kt * 1.15078) + " mph"; },
  dist(nm) { return SB.CFG.units === "metric" ? (nm * 1.852).toFixed(1) + " km" : (nm * 1.15078).toFixed(1) + " mi"; },
  compass(d) { return ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][Math.round(d / 45) % 8]; },
  // which way the plane is flying, e.g. "275° W"
  heading(t) { return t == null || isNaN(t) ? "—" : Math.round(((+t % 360) + 360) % 360) + "° " + SB.compass(+t); },
  status(p) {
    if (p.dist_nm < 3) return "OVERHEAD";
    if (p.climb > 500) return "CLIMBING";
    if (p.climb < -500 && p.alt_ft < 6000) return "LANDING";
    if (p.climb < -500) return "DESCENT";
    return "CRUISING";
  },
  night() {
    const m = s => { const [h, mm] = s.split(":").map(Number); return h * 60 + mm; };
    const d = new Date(), n = d.getHours() * 60 + d.getMinutes();
    const a = m(SB.CFG.night_start), b = m(SB.CFG.night_end);
    return a > b ? (n >= a || n < b) : (n >= a && n < b);
  },
  applyDim(el) { el.style.opacity = SB.night() ? 1 - SB.CFG.night_brightness : 0; },
  sourceLabel(d) {
    return d.source === "local" ? "OWN RECEIVER" : d.source === "demo" ? "DEMO DATA"
         : d.provider || "ADSB.LOL";
  }
};

// Airline colours for the modern board chips (others get a colour from their code)
const AIRLINE_COLOURS = {
  BAW: "#2b5aa6", EZY: "#ff6600", RYR: "#073590", EXS: "#d2142b", TOM: "#1b9ad6", VIR: "#d6001c",
  LOG: "#1d3c78", EIN: "#00845b", KLM: "#00a1de", AFR: "#002157", DLH: "#05164d", UAE: "#c8102e",
  QTR: "#5c0632", WZZ: "#c6007e", UAL: "#005daa", AAL: "#0078d2", DAL: "#c01933", SAS: "#000f9f"
};
function airlineColour(cs) {
  const k = (cs || "").slice(0, 3);
  if (AIRLINE_COLOURS[k]) return AIRLINE_COLOURS[k];
  let h = 0; for (const c of k) h = (h * 31 + c.charCodeAt(0)) % 360;
  return `hsl(${h},55%,40%)`;
}
