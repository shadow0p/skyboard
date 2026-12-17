// Friendly names for the board. Add to these as you spot new ones.

// Airline by ICAO callsign prefix (first 3 letters of the flight)
const AIRLINES = {
  BAW:"British Airways", SHT:"British Airways", CFE:"BA CityFlyer", EZY:"easyJet", EJU:"easyJet Europe",
  EZS:"easyJet Switzerland", RYR:"Ryanair", RUK:"Ryanair UK", EXS:"Jet2", TOM:"TUI", VIR:"Virgin Atlantic",
  LOG:"Loganair", EIN:"Aer Lingus", EAI:"Emerald Airlines", KLM:"KLM", KLC:"KLM Cityhopper", AFR:"Air France",
  DLH:"Lufthansa", CLH:"Lufthansa CityLine", UAE:"Emirates", QTR:"Qatar Airways", ETD:"Etihad",
  AAL:"American Airlines", UAL:"United", DAL:"Delta", ACA:"Air Canada", WJA:"WestJet", SAS:"SAS",
  NAX:"Norwegian", NSZ:"Norwegian", FIN:"Finnair", ICE:"Icelandair", IBE:"Iberia", VLG:"Vueling",
  TAP:"TAP Portugal", SWR:"Swiss", AUA:"Austrian", THY:"Turkish Airlines", PGT:"Pegasus", WZZ:"Wizz Air",
  WUK:"Wizz Air UK", SIA:"Singapore Airlines", CPA:"Cathay Pacific", ANA:"ANA", JAL:"Japan Airlines",
  AIC:"Air India", PIA:"PIA", SVA:"Saudia", ELY:"El Al", BEL:"Brussels Airlines", LOT:"LOT Polish",
  AEA:"Air Europa", BCS:"DHL (EAT)", DHK:"DHL Air UK", BOX:"AeroLogic", FDX:"FedEx", UPS:"UPS",
  GTI:"Atlas Air", CLX:"Cargolux", TAY:"ASL Airlines", RRR:"Royal Air Force", RFR:"Royal Air Force", SHF:"Royal Air Force", UAU:"Royal Air Force", UAO:"Royal Air Force", UAS:"Royal Air Force", UAX:"Royal Air Force", UAD:"Royal Air Force", KRF:"Royal Air Force", ASCOT:"RAF",
  UKP:"Police", HLE:"Air ambulance", SRD:"Coastguard",
  NPT:"West Atlantic", BLUE:"Blue Islands", AUR:"Aurigny", TCX:"Thomas Cook", MON:"Monarch",
  EFW:"BA Euroflyer", ITY:"ITA Airways", CSA:"Czech Airlines", TVS:"Smartwings", SXS:"SunExpress",
  CAI:"Corendon", MAC:"Air Arabia Maroc", RAM:"Royal Air Maroc", MSR:"EgyptAir", KQA:"Kenya Airways",
  ETH:"Ethiopian", CCA:"Air China", CES:"China Eastern", CSN:"China Southern", KAL:"Korean Air",
  AAR:"Asiana", QFA:"Qantas", ANZ:"Air New Zealand", HBN:"Hibernian", MLT:"Maleth Aero"
};

// Aircraft type codes -> names kids recognise
const TYPES = {"SUBA":"Fuji FA-200 Aero Subaru",
  EUFI:"Eurofighter Typhoon", F35:"F-35 Lightning II", F15:"F-15 Eagle", F16:"F-16 Falcon", F18S:"F/A-18 Super Hornet",
  F22:"F-22 Raptor", HAWK:"BAE Hawk", K35R:"KC-135 Stratotanker", RC35:"RC-135 Rivet Joint", E3TF:"E-3 Sentry AWACS",
  E3CF:"E-3 Sentry AWACS", P8:"P-8 Poseidon", H47:"Chinook helicopter", PUMA:"Puma helicopter", LYNX:"Lynx helicopter",
  WILD:"Wildcat helicopter", TEX2:"Texan II trainer", G115:"Grob Tutor", PC21:"Pilatus PC-21", C27J:"C-27J Spartan",
  KC2:"Kawasaki C-2", A3ST:"Airbus Beluga", B52:"B-52 Stratofortress", V22:"V-22 Osprey", MQ9:"MQ-9 Reaper drone",
  RQ4:"RQ-4 Global Hawk drone", Q4:"RQ-4 Global Hawk drone", GLID:"Glider",
  A19N:"Airbus A319neo", A20N:"Airbus A320neo", A21N:"Airbus A321neo", A318:"Airbus A318",
  A319:"Airbus A319", A320:"Airbus A320", A321:"Airbus A321", A332:"Airbus A330-200",
  A333:"Airbus A330-300", A338:"Airbus A330-800neo", A339:"Airbus A330-900neo", A343:"Airbus A340-300",
  A346:"Airbus A340-600", A359:"Airbus A350-900", A35K:"Airbus A350-1000", A388:"Airbus A380 Superjumbo",
  BCS1:"Airbus A220-100", BCS3:"Airbus A220-300", A400:"Airbus A400M Atlas",
  B712:"Boeing 717", B733:"Boeing 737-300", B734:"Boeing 737-400", B737:"Boeing 737-700",
  B738:"Boeing 737-800", B739:"Boeing 737-900", B38M:"Boeing 737 MAX 8", B39M:"Boeing 737 MAX 9",
  B3XM:"Boeing 737 MAX 10", B744:"Boeing 747 Jumbo", B748:"Boeing 747-8 Jumbo", B752:"Boeing 757",
  B753:"Boeing 757-300", B762:"Boeing 767-200", B763:"Boeing 767-300", B764:"Boeing 767-400",
  B772:"Boeing 777-200", B77L:"Boeing 777-200LR", B77W:"Boeing 777-300ER", B778:"Boeing 777-8",
  B779:"Boeing 777-9", B788:"Boeing 787-8 Dreamliner", B789:"Boeing 787-9 Dreamliner",
  B78X:"Boeing 787-10 Dreamliner", E170:"Embraer 170", E175:"Embraer 175", E190:"Embraer 190",
  E195:"Embraer 195", E290:"Embraer E190-E2", E295:"Embraer E195-E2", E35L:"Embraer Legacy 600",
  E55P:"Embraer Phenom 300", AT45:"ATR 42", AT72:"ATR 72", AT75:"ATR 72-500", AT76:"ATR 72-600",
  DH8D:"Dash 8 Q400", DH8C:"Dash 8-300", SF34:"Saab 340", SB20:"Saab 2000", CRJ9:"Bombardier CRJ900",
  CRJ7:"Bombardier CRJ700", CRJX:"Bombardier CRJ1000", J328:"Dornier 328 Jet", D328:"Dornier 328",
  BN2P:"Britten-Norman Islander", DHC6:"Twin Otter", C172:"Cessna 172", C152:"Cessna 152",
  C182:"Cessna 182", C208:"Cessna Caravan", C25A:"Cessna Citation CJ2", C56X:"Cessna Citation Excel",
  C68A:"Cessna Citation Latitude", C700:"Cessna Citation Longitude", PC12:"Pilatus PC-12",
  PC24:"Pilatus PC-24", P28A:"Piper Cherokee", PA34:"Piper Seneca", SR22:"Cirrus SR22",
  DA40:"Diamond DA40", DA42:"Diamond DA42", GLF5:"Gulfstream G550", GLF6:"Gulfstream G650",
  GL7T:"Bombardier Global 7500", GLEX:"Bombardier Global Express", CL35:"Challenger 350",
  CL60:"Challenger 650", F2TH:"Falcon 2000", FA7X:"Falcon 7X", LJ45:"Learjet 45",
  EC35:"Airbus H135 helicopter", EC45:"Airbus H145 helicopter", EC75:"Airbus H175 helicopter",
  EC30:"Airbus H130 helicopter", A109:"AW109 helicopter", A139:"AW139 helicopter",
  A169:"AW169 helicopter", A189:"AW189 helicopter", S92:"Sikorsky S-92 helicopter",
  H60:"Black Hawk helicopter", EH10:"Merlin helicopter", CH47:"Chinook helicopter",
  R44:"Robinson R44 helicopter", R22:"Robinson R22 helicopter",
  C17:"Boeing C-17 Globemaster", C130:"C-130 Hercules", C30J:"C-130J Hercules",
  A332M:"Voyager tanker", K35R:"KC-135 tanker", P8:"P-8 Poseidon", E3TF:"E-3 Sentry AWACS",
  EUFI:"Eurofighter Typhoon", F35:"F-35 Lightning", HAWK:"BAE Hawk (Red Arrows?)",
  TEX2:"Texan T1", GROB:"Grob Tutor", G115:"Grob Tutor", PRES:"Prefect T1"
};


// ---------------------------------------------------------------- airline logos
// Logo images are NOT shipped with SkyBoard (they're the airlines' trademarks). Drop your own into
// static/logos/ named by ICAO airline code - BAW.png, EZY.svg, RYR.webp... - or upload a logo pack
// from the remote (More -> Airline logos). Airlines without a logo get a tidy colour badge instead.
const BRAND = {
  BAW: "#2f6fd6", SHT: "#2f6fd6", CFE: "#2f6fd6", VIR: "#e10a0a", EZY: "#ff6600", EJU: "#ff6600", EZS: "#ff6600",
  RYR: "#f1c933", RUK: "#f1c933", EXS: "#e2231a", TOM: "#70cbf4", LOG: "#e1251b", EIN: "#2fbf7f",
  KLM: "#00a1de", AFR: "#e4002b", DLH: "#ffad00", UAE: "#d71921", QTR: "#b0306a", ETD: "#c9a227",
  WZZ: "#e2007a", WUK: "#e2007a", WMT: "#e2007a", SAS: "#3b5bdb", IBE: "#e30613", VLG: "#ffcc00",
  TAP: "#2fd27f", SWR: "#e30613", AUA: "#e30613", FIN: "#3d6fd9", ICE: "#f7c600", THY: "#e81932",
  UAL: "#2f6fd6", AAL: "#4aa3df", DAL: "#e01933", ACA: "#f01428", SIA: "#f99f1c", CPA: "#00b2a9",
  EWG: "#c2187a", NOZ: "#d81939", NSZ: "#d81939", BEL: "#2b62c0", AEE: "#3f7fd8", ELY: "#3f7fd8",
  PGT: "#ffcc00", SXS: "#ffcc00", CAI: "#e2231a", AUR: "#ffd000", BCY: "#1fb6b2", EFW: "#c8102e"
};
const IATA_OF = {"BAW":"BA","EZY":"U2","EJU":"EC","EZS":"DS","RYR":"FR","RUK":"RK","EXS":"LS","TOM":"BY","VIR":"VS","LOG":"LM","EIN":"EI","KLM":"KL","AFR":"AF","DLH":"LH","UAE":"EK","QTR":"QR","ETD":"EY","WZZ":"W6","WUK":"W9","SAS":"SK","IBE":"IB","VLG":"VY","TAP":"TP","SWR":"LX","AUA":"OS","FIN":"AY","ICE":"FI","THY":"TK","UAL":"UA","AAL":"AA","DAL":"DL","ACA":"AC","SIA":"SQ","CPA":"CX","EWG":"EW","NOZ":"DY","NSZ":"D8","BEL":"SN","AEE":"A3","ELY":"LY","PGT":"PC","SXS":"XQ","ITY":"AZ","LOT":"LO","CSA":"OK","ROT":"RO","ASL":"JU","MSR":"MS","AIC":"AI","ETH":"ET","SAA":"SA","QFA":"QF","ANZ":"NZ","JAL":"JL","ANA":"NH","KAL":"KE","CCA":"CA","CES":"MU","CSN":"CZ","JBU":"B6","WJA":"WS","TSC":"TS","ABY":"G9","FDB":"FZ","TCX":"MT","EZE":"T3","BEE":"BE","OAW":"2L","TRA":"HV","TVF":"TO","TUI":"X3","BLX":"6B","TFL":"OR","CFG":"DE","GWI":"4U","VOE":"V7","IBB":"NT","TGZ":"A9","BTI":"BT","AUI":"PS"};
let LOGOS = {}, LOGO_URL = "", SHOW_LOGOS = true;
function setLogos(cfg) {
  LOGOS = cfg.logos || {}; LOGO_URL = cfg.logo_url || ""; SHOW_LOGOS = cfg.show_logos !== false;
}
function airlineCode(p) {
  const m = /^([A-Z]{3})\d/.exec((p && p.callsign) || "");
  return m ? m[1] : "";
}
// {code, src (image url or ""), label (2-letter code for the badge), colour}
// sister airlines / sub-brands that fly under the parent's logo (BA Shuttle, easyJet Europe, Ryanair UK...)
const LOGO_ALIAS = {SHT:"BAW", CFE:"BAW", EFW:"BAW", BAW:"BAW", EJU:"EZY", EZS:"EZY", RUK:"RYR", MAY:"RYR",
  WUK:"WZZ", WMT:"WZZ", WAZ:"WZZ", KLC:"KLM", CLH:"DLH", LHX:"DLH", HOP:"AFR", IBS:"IBE", NSZ:"NOZ", NAX:"NOZ",
  QTR:"QTR", BCS:"DHK", UAU:"RRR", UAO:"RRR", UAS:"RRR", UAX:"RRR", UAD:"RRR", KRF:"RRR", SHF:"RRR", RFR:"RRR", TFL:"TOM", TUI:"TOM", BLX:"TOM", JAF:"TOM", ENT:"ENT", AWC:"EZY"};
// Our own badges (no trademarks) for operators that have no airline logo: police, air ambulance, coastguard,
// fire, border, military and private/business jets. The kind comes from the plane (server sets p.kind), from
// what the logbook remembered for that code (KINDS), or from a few well-known codes below.
const KIND_NAMES = {police: "Police", ambulance: "Air ambulance", coastguard: "Coastguard", fire: "Fire service",
  border: "Border force", military: "Military", private: "Private jet"};
const KNOWN_KIND = {UKP: "police", HLE: "ambulance", SRD: "coastguard", NJE: "private", EJA: "private", VJT: "private",
  VJH: "private", LXJ: "private", SXN: "private", LDX: "private", RRR: "military", RFR: "military", SHF: "military", UAU: "military", UAO: "military", UAS: "military", UAX: "military", UAD: "military", KRF: "military"};
let KINDS = {};
function kindOf(p, code) {
  return (p && p.kind) || KINDS[code] || KNOWN_KIND[code] || (p && p.mil ? "military" : "");
}
function badgeSrc(kind) { return kind && KIND_NAMES[kind] ? "badges/" + kind + ".svg" : ""; }
function logoInfo(p) {
  const code = airlineCode(p);
  let src = "";
  const file = code && (LOGOS[code] || LOGOS[LOGO_ALIAS[code]]);
  const kind = kindOf(p, code);
  if (file) src = "logos/" + file;
  else if (kind) src = badgeSrc(kind);
  else if (code && LOGO_URL) src = LOGO_URL.replace("{icao}", code).replace("{iata}", IATA_OF[code] || code);
  const colour = BRAND[code] || (typeof airlineColour === "function" ? airlineColour((p && p.callsign) || "") : "#345");
  const label = p && p.mil ? "MIL" : IATA_OF[code] || code || "✈";
  return { code, src: SHOW_LOGOS ? src : "", label, colour, kind, badge: badgeSrc(kind) };
}
// HTML for a logo in a given slot; falls back to the badge if the image is missing
function logoHTML(p, cls = "") {
  if (!SHOW_LOGOS) return "";
  const L = logoInfo(p);
  const badge = L.badge && L.src !== L.badge ? `<span class="lg kb ${cls}"><img src="${L.badge}" alt="${KIND_NAMES[L.kind]}"></span>`
    : `<span class="lg lgb ${cls}" style="--c:${L.colour}">${L.label}</span>`;
  if (!L.src) return badge;
  return `<span class="lg ${cls}${L.src === L.badge ? " kb" : ""}"><img src="${L.src}" alt="" onerror="this.parentNode.outerHTML=this.parentNode.dataset.b"></span>`
    .replace('<span class="lg', `<span data-b='${badge.replace(/'/g, "&#39;")}' class="lg`);
}

// "1h 20m to go" style text for a plane's journey (or "" if unknown)
function journeyText(j, metric) {
  if (!j) return "";
  const left = metric ? Math.round(j.left_nm * 1.852).toLocaleString("en-GB") + " km" : Math.round(j.left_nm * 1.15078).toLocaleString("en-GB") + " mi";
  let eta = "";
  if (j.eta_min != null) eta = j.eta_min < 8 ? "landing soon" : j.eta_min < 60 ? `${j.eta_min}m to go` : `${Math.floor(j.eta_min / 60)}h ${String(j.eta_min % 60).padStart(2, "0")}m to go`;
  return [`${j.pct}%`, eta, `${left} left`].filter(Boolean).join(" · ");
}

// One-plane mode: always the nearest plane. It only switches when another plane is clearly closer
// (0.3 nm), so two planes at almost the same distance don't make it flick back and forth.
let NEAR_KEY = null;
function nearestPlane(list) {
  if (!list || !list.length) { NEAR_KEY = null; return []; }
  const best = list.reduce((a, b) => (b.dist_nm < a.dist_nm ? b : a));
  const cur = list.find(p => (p.hex || p.callsign) === NEAR_KEY);
  const pick = cur && cur.dist_nm <= best.dist_nm + 0.3 ? cur : best;
  NEAR_KEY = pick.hex || pick.callsign;
  return [pick];
}

// second line under a plane's name on the ceiling: the extras picked in Settings (ceiling_label_fields)
// route is airport codes only (LHR→JFK) so it stays short on a ceiling
function ceilingInfo(s, fields, metric) {
  const out = [], r = s.route || {};
  for (const f of fields || []) {
    if (f === "route" && (r.from || r.to)) out.push((r.from || "?") + (r.to ? "→" + r.to : r.ground ? " (ground)" : "→?"));
    else if (f === "alt" && s.alt != null) out.push(s.alt <= 0 ? "ground" : metric ? Math.round(s.alt * .3048).toLocaleString("en-GB") + " m" : Math.round(s.alt).toLocaleString("en-GB") + " ft");
    else if (f === "speed" && s.gs) out.push(metric ? Math.round(s.gs * 1.852) + " km/h" : Math.round(s.gs * 1.15078) + " mph");
    else if (f === "type" && s.type) out.push(s.type);
  }
  return out.join(" · ");
}

// ---- 1.29.3: what air traffic control actually calls the plane - "Speedbird 117 Heavy", "Shamrock 4LT", "Emirates 1 Super"
const RADIO_NAMES = {BAW: "Speedbird", SHT: "Shuttle", EIN: "Shamrock", SAA: "Springbok", CAL: "Dynasty", EXS: "Channex",
  TOM: "Tomjet", LOG: "Logan", RCH: "Reach", RRR: "Ascot", GTI: "Giant", CLX: "Cargolux", BOX: "German Cargo",
  DHK: "World Express", AFR: "Airfrans", EZS: "Topswiss", EJU: "Alpine", AUR: "Ayline", JAL: "Japanair", QTR: "Qatari",
  ICE: "Iceair", KAL: "Koreanair", SWA: "Southwest", ASA: "Alaska", UAE: "Emirates", ANZ: "New Zealand"};
const WAKE_HEAVY = /^(A30[0-9B]|A31\d|A33\d|A34\d|A35[9K]|B74\d|B74S|B76\d|B77\d|B77[LW]|B78[89X]|MD11|DC10|IL76|IL96|A124|A225|C17|C5M|K35R|E3TF|E3CF|R135|A400|B52|BLCF|A3ST|A337)$/;
function radioCall(cs, type) {
  const m = /^([A-Z]{3})(\d[A-Z0-9]*)$/.exec((cs || "").toUpperCase().trim());
  if (!m || !RADIO_NAMES[m[1]]) return "";
  const t = (type || "").toUpperCase();
  return RADIO_NAMES[m[1]] + " " + m[2] + (t === "A388" || t === "A225" ? " Super" : WAKE_HEAVY.test(t) ? " Heavy" : "");
}
