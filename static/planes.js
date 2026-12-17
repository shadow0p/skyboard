// Side-view aircraft pictures, drawn in code: the right shape for each aircraft type (doors, windows,
// cockpit, swept wing with winglet, engines with fans, tail) painted in a scheme made from the airline's
// colour. No logos, no copied liveries, so it's safe on boxes we sell.
// If the owner has installed their own livery pictures (static/liveries/BAW.png or BAW-A320.png, home use)
// those are shown instead.
// Every picture faces LEFT, like Gemini/aviation-profile livery art.
// PlanePic.svg(type, airlineCode, category, isMilitary, reg, hex)  -> HTML string (svg or img)
// Military liveries are per country: MUK-<type> (UK), MUS-<type> (USA) ... picked from the aircraft's ICAO address block.
(function () {
  const HELI = /^(EC\d\d|H1[2-9]\d|H160|A1[0-9]9|AS\d\d|AS3\d|S76|S92|R22|R44|R66|B06|B407|B429|EH10|H47|CH47|H60|PUMA|LYNX|WILD|MERL|NH90|A169|A189|AW\d+)$/;
  const RULES = [
    ["glider", /^(GLID|ASK\d*|DG\d*|LS\d|DUO|ARCS)$/],
    ["fighter", /^(EUFI|F35|F15|F16|F18|F18S|F22|TOR|RFAL|M2K|HAWK|T38|A10|GRIF|JS39|F5)$/],
    ["miljet", /^(C17|KC2|C5M|IL76)$/],
    ["transport", /^(A400|C130|C30J|C27J|C160|C295|CN35)$/],
    ["a380", /^A38\w$/], ["b747", /^(B74\w)$/],
    ["quad", /^(A34\w|K35R|RC35|E3TF|E3CF|B52)$/],
    ["wide", /^(A306|A30B|A310|A33\w|A35\w|B76\w|B77\w|B78\w|MD11|DC10|A3ST|KC46|B703)$/],
    ["rearjet", /^(CRJ\w|E45X|E135|E145|F100|F70|MD8\d|B712|DC9\w)$/],
    ["regional", /^(E1\d\d|E2\d\d|E75\w|E7\d|RJ\d+|B46\w|J328|BCS\d)$/],
    ["turboprop", /^(AT\d\w|DH8\w|DHC\d|SF34|SB20|D328|J31|J32|J41|F50|B190|BE20|BE30|BE9L|PC12|C208|BN2\w|L410|C212|P8)$/],
    ["bizjet", /^(C25\w|C5\d\w|C6\d\w|C700|C750|CL\d\d|GLF\d|GL5T|GL7T|GLEX|F2TH|F900|FA\d\w|LJ\d\d|E55P|E50P|E35L|PC24|H25\w|PRM1|HDJT|SF50)$/],
    ["light", /^(C1[5-9]\d|C2[01]\d|PA\d\d|P28\w|P32\w|SR2\d|DA\d\d|BE3\d|BE58|M20\w|TB\d+|DR40|G115|TEX2|PC21|PC9|PC7|AA5|RV\d+|C42|EV97)$/],
  ];
  const CAT = { A1: "light", A2: "bizjet", A3: "narrow", A4: "narrow", A5: "wide", A6: "fighter", A7: "heli", B1: "glider" };
  function kind(type, cat) {
    const t = (type || "").toUpperCase();
    if (cat === "A7" || HELI.test(t)) return "heli";
    for (const [k, re] of RULES) if (re.test(t)) return k;
    return CAT[cat] || "narrow";
  }
  // winglet style by type: sharklet (A320 family, A350), blended (737NG/MAX, 757), raked (787, 777X, 747-8), none
  function winglet(t, k) {
    if (/^(A3[12]\w|A2\dN|A35\w|A33\w)$/.test(t)) return "sharklet";
    if (/^(B73\d|B3\wM|B38M|B39M|B75\d|B76\d)$/.test(t)) return "blended";
    if (/^(B78\w|B77\w|B748|B74\w)$/.test(t)) return "raked";
    if (k === "a380" || k === "regional") return "sharklet";
    return k === "bizjet" || k === "rearjet" ? "sharklet" : "none";
  }
  // fuselage length L, diameter D, engines, wing position, tail, number of doors per side
  const SHAPE = {
    narrow:    { L: 270, D: 28, eng: "wing2", wing: "low", tail: "low", doors: [0.11, 0.84] , exits: 2 },
    regional:  { L: 232, D: 25, eng: "wing2", wing: "low", tail: "low", doors: [0.12, 0.85] },
    rearjet:   { L: 230, D: 23, eng: "rear", wing: "low", tail: "T", doors: [0.12, 0.86] },
    wide:      { L: 325, D: 36, eng: "wing2", wing: "low", tail: "low", doors: [0.1, 0.33, 0.62, 0.86], big: 1 },
    quad:      { L: 325, D: 36, eng: "wing4", wing: "low", tail: "low", doors: [0.1, 0.33, 0.62, 0.86], big: 1 },
    b747:      { L: 335, D: 38, eng: "wing4", wing: "low", tail: "low", doors: [0.1, 0.3, 0.55, 0.7, 0.86], big: 1, hump: 1 },
    a380:      { L: 330, D: 46, eng: "wing4", wing: "low", tail: "low", doors: [0.1, 0.3, 0.55, 0.85], big: 1, deck: 1 },
    turboprop: { L: 225, D: 25, eng: "prop2", wing: "high", tail: "T", doors: [0.14, 0.82] },
    transport: { L: 270, D: 44, eng: "prop4", wing: "high", tail: "T", mil: 1, doors: [0.2] },
    miljet:    { L: 280, D: 46, eng: "jet4", wing: "high", tail: "T", mil: 1, doors: [0.2] },
    bizjet:    { L: 175, D: 20, eng: "rear", wing: "low", tail: "T", doors: [0.14], oval: 1 },
    light:     { L: 140, D: 22, eng: "nose", wing: "high", tail: "low", doors: [0.4], light: 1 },
    glider:    { L: 160, D: 15, eng: "none", wing: "high", tail: "T", doors: [], light: 1 },
  };
  function rgb(hex) { const n = parseInt((hex || "#8a99ad").replace("#", "").padEnd(6, "0").slice(0, 6), 16); return [n >> 16, (n >> 8) & 255, n & 255]; }
  function shade(hex, f) {
    return "#" + rgb(hex).map(v => Math.max(0, Math.min(255, Math.round(f < 0 ? v * (1 + f) : v + (255 - v) * f))))
      .map(v => v.toString(16).padStart(2, "0")).join("");
  }
  function hash(s) { let h = 7; for (const c of s || "") h = (h * 31 + c.charCodeAt(0)) >>> 0; return h; }
  const f1 = n => +n.toFixed(1);
  let UID = 0;

  // ---------------------------------------------------------------- airliners and other fixed-wing
  function airliner(k, t, col, mil, reg, code) {
    const S = SHAPE[k] || SHAPE.narrow, L = S.L, D = S.D, id = "pp" + (UID++);
    const cy = 100, x0 = 200 - L / 2, x1 = 200 + L / 2, top = cy - D / 2, bot = cy + D / 2;
    const isMil = mil || S.mil, h = hash(code);
    // airline scheme from its colour: tail always; belly, engines, cheatline vary by airline (stable per airline)
    const base = isMil ? "#8d99a6" : "#ffffff", base2 = isMil ? "#6f7b88" : "#c7cfda";
    const brand = isMil ? "#6f7c8b" : col, dark = shade(brand, -0.38), light = shade(brand, 0.35);
    const belly = isMil ? null : (h % 3 === 0 ? dark : h % 3 === 1 ? "#b9c2ce" : null);
    const cowl = isMil ? "#7b8794" : (h % 2 ? brand : "#e9edf3");
    const cheat = !isMil && !S.light && h % 4 === 3;
    const finH = Math.min(D * (S.light ? 1.25 : 1.55), 62), finTop = top - finH;
    const xm = x0 + L * (S.wing === "high" ? 0.5 : S.eng === "rear" ? 0.56 : 0.47);           // wing root
    let g = `<defs>
      <linearGradient id="${id}b" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${shade(base, isMil ? 0.15 : 0)}"/><stop offset=".55" stop-color="${shade(base, -0.04)}"/><stop offset="1" stop-color="${base2}"/></linearGradient>
      <linearGradient id="${id}t" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${light}"/><stop offset=".55" stop-color="${brand}"/><stop offset="1" stop-color="${dark}"/></linearGradient>
      <linearGradient id="${id}w" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${isMil ? "#7d8996" : "#dfe4eb"}"/><stop offset="1" stop-color="${isMil ? "#5f6b78" : "#a9b3c1"}"/></linearGradient>
      <linearGradient id="${id}e" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${shade(cowl, 0.25)}"/><stop offset=".6" stop-color="${cowl}"/><stop offset="1" stop-color="${shade(cowl, -0.3)}"/></linearGradient>
      <radialGradient id="${id}f"><stop offset="0" stop-color="#5b6575"/><stop offset=".55" stop-color="#2a313c"/><stop offset="1" stop-color="#11151b"/></radialGradient>
    </defs>`;
    // fuselage outline (nose right, tail cone sweeping up to the APU)
    const noseLen = S.light ? D * 0.9 : D * 1.25;
    const body = `M${f1(x0 + L * 0.02)},${f1(top + D * 0.08)} L${f1(x1 - noseLen)},${f1(top)}
      C${f1(x1 - noseLen * 0.35)},${f1(top)} ${f1(x1)},${f1(top + D * 0.3)} ${f1(x1)},${f1(cy + D * 0.08)}
      C${f1(x1)},${f1(bot - D * 0.08)} ${f1(x1 - noseLen * 0.4)},${f1(bot)} ${f1(x1 - noseLen * 1.05)},${f1(bot)}
      L${f1(x0 + L * 0.3)},${f1(bot)} C${f1(x0 + L * 0.15)},${f1(bot)} ${f1(x0 + L * 0.06)},${f1(top + D * 0.45)} ${f1(x0)},${f1(top + D * 0.2)}
      L${f1(x0)},${f1(top + D * 0.1)} Z`;
    // horizontal stabiliser (drawn behind the fuselage when low, on the fin when T-tail)
    const stab = (sx, sy, s) => `<path d="M${f1(sx + L * 0.1 * s)},${f1(sy)} L${f1(sx - L * 0.015 * s)},${f1(sy - D * 0.32 * s)} L${f1(sx - L * 0.045 * s)},${f1(sy - D * 0.32 * s)} L${f1(sx - L * 0.02 * s)},${f1(sy + D * 0.06)} Z" fill="url(#${id}w)" stroke="${isMil ? "#56606b" : "#9aa5b4"}" stroke-width=".6"/>`;
    // vertical fin with a dorsal fillet, airline colour and an abstract light swoosh (not any real livery)
    const fin = `<path d="M${f1(x0 + L * 0.27)},${f1(top + 0.5)} Q${f1(x0 + L * 0.2)},${f1(top - 0.5)} ${f1(x0 + L * 0.185)},${f1(top - finH * 0.12)}
        L${f1(x0 + L * 0.095)},${f1(finTop)} L${f1(x0 + L * 0.04)},${f1(finTop)} L${f1(x0 + L * 0.008)},${f1(top + D * 0.1)} Z" fill="url(#${id}t)"/>
      ${isMil ? "" : `<path d="M${f1(x0 + L * 0.012)},${f1(top - finH * 0.1)} Q${f1(x0 + L * 0.1)},${f1(top - finH * 0.35)} ${f1(x0 + L * 0.115)},${f1(top - finH * 0.78)} L${f1(x0 + L * 0.1)},${f1(top - finH * 0.85)} Q${f1(x0 + L * 0.075)},${f1(top - finH * 0.42)} ${f1(x0 + L * 0.01)},${f1(top - finH * 0.25)} Z" fill="${light}" opacity=".5"/>`}
      <path d="M${f1(x0 + L * 0.055)},${f1(finTop + 2)} L${f1(x0 + L * 0.03)},${f1(top + D * 0.02)}" stroke="${dark}" stroke-width=".7" opacity=".5"/>`;
    g += `<ellipse cx="${f1(x0 + L * 0.5)}" cy="${f1(bot + D * 0.85 + 4)}" rx="${f1(L * 0.42)}" ry="${f1(D * 0.16 + 2)}" fill="#000" opacity=".22"/>`;
    if (S.tail !== "T") g += stab(x0 + L * 0.03, top + D * 0.12, 1);
    g += fin;
    if (S.tail === "T") g += stab(x0 + L * 0.03, finTop + 3, 0.85);
    // 747 hump
    if (S.hump) g += `<path d="M${f1(x1 - L * 0.42)},${f1(top + 1)} C${f1(x1 - L * 0.36)},${f1(top - D * 0.4)} ${f1(x1 - L * 0.2)},${f1(top - D * 0.42)} ${f1(x1 - L * 0.1)},${f1(top - D * 0.1)} L${f1(x1 - L * 0.09)},${f1(top + 3)} Z" fill="url(#${id}b)" stroke="${base2}" stroke-width=".6"/>`;
    // the far-side engine of a quad peeks out below the body
    if (S.eng === "wing4" || S.eng === "jet4") g += engine(xm + L * 0.02, cy + D * 0.42, L * 0.105, D * 0.42, id, 0.85);
    // high wing: drawn before the body so the root sits behind it
    if (S.wing === "high") g += `<path d="M${f1(xm + L * 0.07)},${f1(top + D * 0.15)} L${f1(xm - L * 0.07)},${f1(top + D * 0.2)} L${f1(xm - L * 0.2)},${f1(top - D * 0.42)} L${f1(xm - L * 0.15)},${f1(top - D * 0.46)} Z" fill="url(#${id}w)" stroke="${isMil ? "#56606b" : "#9aa5b4"}" stroke-width=".6"/>`;
    g += `<path d="${body}" fill="url(#${id}b)" stroke="${isMil ? "#5f6b78" : "#b3bcc8"}" stroke-width=".8"/>`;
    g += `<clipPath id="${id}c"><path d="${body}"/></clipPath><g clip-path="url(#${id}c)">`;
    if (belly) g += `<rect x="${x0}" y="${f1(cy + D * 0.24)}" width="${L}" height="${D}" fill="${belly}"/>`;
    if (cheat) g += `<rect x="${x0}" y="${f1(cy + D * 0.08)}" width="${L}" height="${f1(D * 0.07)}" fill="${brand}"/>`;
    if (S.deck) g += `<path d="M${x0},${f1(cy)} L${x1},${f1(cy)}" stroke="${base2}" stroke-width=".5" opacity=".7"/>`;
    // panel line under the windows + belly fairing
    g += `<path d="M${f1(x0 + L * 0.12)},${f1(cy + D * 0.2)} L${f1(x1 - noseLen * 0.6)},${f1(cy + D * 0.2)}" stroke="#8d97a6" stroke-width=".4" opacity=".5"/>`;
    g += `</g>`;
    // nose cone seam
    g += `<path d="M${f1(x1 - D * 0.22)},${f1(top + D * 0.2)} Q${f1(x1 - D * 0.32)},${f1(cy + D * 0.15)} ${f1(x1 - D * 0.2)},${f1(bot - D * 0.08)}" fill="none" stroke="#9aa4b2" stroke-width=".5" opacity=".7"/>`;
    // cockpit windows: three slanted panes
    if (!isMil || true) {
      const cx = x1 - noseLen * 0.72, cy0 = top + D * 0.24, ch = D * 0.15, cw = D * 0.17;
      for (let i = 0; i < 3; i++) {
        const x = cx + i * cw * 1.08;
        g += `<path d="M${f1(x)},${f1(cy0 + ch)} L${f1(x + cw * 0.12)},${f1(cy0 + i * ch * 0.08)} L${f1(x + cw)},${f1(cy0 + i * ch * 0.14 + ch * 0.05)} L${f1(x + cw * 0.95)},${f1(cy0 + ch)} Z" fill="#1b2433"/>`;
      }
    }
    // doors and windows
    if (!isMil && !S.light) {
      const doors = (S.doors || []).map(f => x1 - L * f);
      const dw = D * (S.big ? 0.15 : 0.18), dh = D * 0.55, dy = top + D * 0.14;
      const winRow = (y, from, to, sz) => {
        let w = "";
        const step = sz * 1.9;
        for (let x = from; x < to; x += step) {
          if (doors.some(d => Math.abs(x - d) < dw)) continue;
          if (S.exits && Math.abs(x - (xm - L * 0.01)) < sz * 1.2) { w += `<rect x="${f1(x - sz * 0.6)}" y="${f1(y - sz * 0.9)}" width="${f1(sz * 1.3)}" height="${f1(sz * 2.3)}" rx="${f1(sz * 0.3)}" fill="none" stroke="#aab3c0" stroke-width=".5"/>`; }
          w += `<rect x="${f1(x)}" y="${f1(y)}" width="${f1(sz * 0.85)}" height="${f1(sz * 1.25)}" rx="${f1(sz * 0.38)}" fill="#26324a"/>`;
        }
        return w;
      };
      const sz = S.oval ? D * 0.13 : D * (S.big ? 0.075 : 0.085);
      const wy = top + D * (S.deck ? 0.56 : 0.33);
      g += winRow(wy, x0 + L * 0.22, x1 - noseLen * 0.95, sz);
      if (S.deck) g += winRow(top + D * 0.2, x0 + L * 0.25, x1 - noseLen * 1.1, sz);
      if (S.hump) g += winRow(top - D * 0.14, x1 - L * 0.36, x1 - L * 0.15, sz);
      doors.forEach(d => { g += `<rect x="${f1(d - dw / 2)}" y="${f1(dy)}" width="${f1(dw)}" height="${f1(dh)}" rx="${f1(D * 0.04)}" fill="none" stroke="#a3adba" stroke-width=".7"/>
        <rect x="${f1(d - dw * 0.18)}" y="${f1(dy + dh * 0.22)}" width="${f1(dw * 0.36)}" height="${f1(dh * 0.18)}" rx="1" fill="#26324a" opacity=".8"/>`; });
    }
    // registration on the rear fuselage (real reg, plain text)
    if (reg && !S.light) g += `<text x="${f1(x0 + L * 0.21)}" y="${f1(cy + D * 0.12)}" font-family="DejaVu Sans,Arial,sans-serif" font-size="${f1(Math.max(4, D * 0.13))}" fill="${isMil ? "#e8ecf1" : "#5f6a79"}" font-weight="700">${String(reg).replace(/[<&]/g, "")}</text>`;
    // low wing seen slightly from above: from the belly, swept back and up, with its winglet
    if (S.wing === "low") {
      const wl = winglet(t, k), sp = S.big ? 0.62 : S.eng === "rear" ? 0.35 : 0.55;
      const rLE = [xm + L * 0.085, cy + D * 0.38], rTE = [xm - L * 0.075, cy + D * 0.44];
      const tTE = [xm - L * 0.24, top - D * sp], tLE = [xm - L * 0.19, top - D * (sp + 0.04)];
      g += `<path d="M${f1(rLE[0])},${f1(rLE[1])} L${f1(tLE[0])},${f1(tLE[1])} L${f1(tTE[0])},${f1(tTE[1])} L${f1(rTE[0])},${f1(rTE[1])} Z" fill="url(#${id}w)" stroke="#8e99a8" stroke-width=".7"/>
        <path d="M${f1(rTE[0] + L * 0.012)},${f1(rTE[1] - D * 0.05)} L${f1(tTE[0] + L * 0.01)},${f1(tTE[1] + D * 0.03)}" stroke="#8e99a8" stroke-width=".5"/>
        <path d="M${f1(xm - L * 0.03)},${f1(cy + D * 0.43)} L${f1(xm - L * 0.11)},${f1(cy - D * 0.02)}" stroke="#8e99a8" stroke-width=".4" opacity=".7"/>`;
      if (wl === "sharklet") g += `<path d="M${f1(tLE[0])},${f1(tLE[1])} Q${f1(tLE[0] - L * 0.012)},${f1(tLE[1] - D * 0.25)} ${f1(tLE[0] - L * 0.03)},${f1(tLE[1] - D * 0.5)} L${f1(tLE[0] - L * 0.05)},${f1(tLE[1] - D * 0.5)} Q${f1(tTE[0] + L * 0.005)},${f1(tTE[1] - D * 0.2)} ${f1(tTE[0])},${f1(tTE[1])} Z" fill="${isMil ? "#6f7c8b" : brand}"/>`;
      if (wl === "blended") g += `<path d="M${f1(tLE[0])},${f1(tLE[1])} C${f1(tLE[0] - L * 0.005)},${f1(tLE[1] - D * 0.3)} ${f1(tLE[0] - L * 0.02)},${f1(tLE[1] - D * 0.45)} ${f1(tLE[0] - L * 0.035)},${f1(tLE[1] - D * 0.6)} L${f1(tLE[0] - L * 0.05)},${f1(tLE[1] - D * 0.6)} L${f1(tTE[0])},${f1(tTE[1])} Z" fill="${isMil ? "#6f7c8b" : brand}"/>`;
      if (wl === "raked") g += `<path d="M${f1(tLE[0])},${f1(tLE[1])} L${f1(tLE[0] - L * 0.07)},${f1(tLE[1] - D * 0.22)} L${f1(tTE[0])},${f1(tTE[1])} Z" fill="url(#${id}w)" stroke="#8e99a8" stroke-width=".6"/>`;
    }
    // engines in front
    const pyl = (x, y, w) => `<path d="M${f1(x - w * 0.15)},${f1(y)} L${f1(x + w * 0.35)},${f1(y)} L${f1(x + w * 0.1)},${f1(y - D * 0.35)} L${f1(x - w * 0.3)},${f1(y - D * 0.35)} Z" fill="#b5bfcc"/>`;
    if (S.eng === "wing2" || S.eng === "wing4") {
      const w = L * (S.big ? 0.13 : 0.14), hh = D * (S.big ? 0.55 : 0.62), ex = xm + L * 0.08, ey = cy + D * 0.66;
      g += pyl(ex - w * 0.2, ey - hh * 0.35, w) + engine(ex, ey, w, hh, id, 1);
    }
    if (S.eng === "jet4") { const w = L * 0.12, hh = D * 0.45; g += engine(xm - L * 0.02, top - D * 0.05, w, hh, id, 1); }
    if (S.eng === "rear") { const w = L * 0.17, hh = D * 0.55; g += pyl(x0 + L * 0.27, top + D * 0.35, w * 0.6) + engine(x0 + L * 0.27, top + D * 0.08, w, hh, id, 1); }
    if (S.eng === "prop2" || S.eng === "prop4") {
      const n = S.eng === "prop4" ? 2 : 1;
      for (let i = 0; i < n; i++) {
        const ex = xm + L * (0.075 - i * 0.075), ey = top - D * (0.05 + i * 0.2), w = L * 0.13, hh = D * 0.38;
        g += `<path d="M${f1(ex - w * 0.6)},${f1(ey - hh * 0.35)} Q${f1(ex - w * 0.65)},${f1(ey + hh * 0.5)} ${f1(ex - w * 0.3)},${f1(ey + hh * 0.55)} L${f1(ex + w * 0.4)},${f1(ey + hh * 0.5)} Q${f1(ex + w * 0.55)},${f1(ey)} ${f1(ex + w * 0.4)},${f1(ey - hh * 0.5)} Z" fill="url(#${id}e)" stroke="#8e99a8" stroke-width=".6"/>
          <ellipse cx="${f1(ex + w * 0.55)}" cy="${f1(ey)}" rx="${f1(D * 0.12)}" ry="${f1(D * 0.95)}" fill="#c9d3e0" opacity=".18" stroke="#c9d3e0" stroke-opacity=".35" stroke-width=".6"/>
          <path d="M${f1(ex + w * 0.55)},${f1(ey - D * 0.9)} L${f1(ex + w * 0.55)},${f1(ey + D * 0.9)}" stroke="#2a313c" stroke-width="${f1(D * 0.05)}" opacity=".55"/>
          <path d="M${f1(ex + w * 0.42)},${f1(ey - hh * 0.25)} Q${f1(ex + w * 0.62)},${f1(ey)} ${f1(ex + w * 0.42)},${f1(ey + hh * 0.25)} Z" fill="#2a313c"/>`;
      }
    }
    if (S.eng === "nose") g += `<ellipse cx="${f1(x1 + 2)}" cy="${f1(cy + D * 0.05)}" rx="2.5" ry="${f1(D * 1.05)}" fill="#3a4556" opacity=".3"/><path d="M${f1(x1 - 2)},${f1(cy - D * 0.15)} Q${f1(x1 + 4)},${f1(cy + D * 0.05)} ${f1(x1 - 2)},${f1(cy + D * 0.25)} Z" fill="#2a313c"/>`;
    // light aircraft: strut and fixed wheels
    if (S.light && k === "light") g += `<path d="M${f1(xm - L * 0.02)},${f1(cy + D * 0.3)} L${f1(xm - L * 0.12)},${f1(top - D * 0.25)}" stroke="#9aa5b4" stroke-width="1.6"/>
      <path d="M${f1(xm)},${f1(bot)} L${f1(xm + L * 0.03)},${f1(bot + D * 0.6)} M${f1(x1 - L * 0.12)},${f1(bot - 2)} L${f1(x1 - L * 0.12)},${f1(bot + D * 0.6)}" stroke="#55606e" stroke-width="1.6"/>
      <ellipse cx="${f1(xm + L * 0.03)}" cy="${f1(bot + D * 0.65)}" rx="${f1(D * 0.3)}" ry="${f1(D * 0.22)}" fill="${brand}"/><ellipse cx="${f1(x1 - L * 0.12)}" cy="${f1(bot + D * 0.65)}" rx="${f1(D * 0.25)}" ry="${f1(D * 0.2)}" fill="${brand}"/>
      <path d="M${f1(x0 + L * 0.3)},${f1(cy)} L${f1(x1 - noseLen)},${f1(cy)}" stroke="${brand}" stroke-width="${f1(D * 0.12)}"/>`;
    const bb = { x: x0 - 8, y: Math.min(finTop, top - D * 1.15) - 6, w: L + 16, h: bot + D * 1.05 + 8 - (Math.min(finTop, top - D * 1.15) - 6) };
    return { g, bb };
  }
  // a turbofan seen from the side: cowling, intake lip with the fan, exhaust cone
  function engine(x, y, w, hh, id, op) {
    const x0 = x - w / 2, x1 = x + w / 2;
    return `<g opacity="${op}"><path d="M${f1(x0)},${f1(y - hh * 0.32)} Q${f1(x0 + w * 0.15)},${f1(y - hh * 0.5)} ${f1(x1 - w * 0.08)},${f1(y - hh * 0.5)} L${f1(x1)},${f1(y - hh * 0.46)} L${f1(x1)},${f1(y + hh * 0.46)} L${f1(x1 - w * 0.08)},${f1(y + hh * 0.5)} Q${f1(x0 + w * 0.15)},${f1(y + hh * 0.5)} ${f1(x0)},${f1(y + hh * 0.3)} Z" fill="url(#${id}e)" stroke="#7f8a99" stroke-width=".6"/>
      <path d="M${f1(x0 + w * 0.08)},${f1(y - hh * 0.4)} L${f1(x0 + w * 0.08)},${f1(y + hh * 0.38)}" stroke="#00000022" stroke-width=".8"/>
      <ellipse cx="${f1(x1)}" cy="${f1(y)}" rx="${f1(w * 0.09)}" ry="${f1(hh * 0.46)}" fill="url(#${id}f)" stroke="#c7cfda" stroke-width="1"/>
      <path d="M${f1(x0)},${f1(y - hh * 0.2)} L${f1(x0 - w * 0.13)},${f1(y)} L${f1(x0)},${f1(y + hh * 0.18)} Z" fill="#7a8492"/></g>`;
  }
  function heli(col, mil, reg) {
    const b = mil ? "#7f8b78" : col, d = shade(b, -0.35), l = shade(b, 0.3);
    const g = `<defs><linearGradient id="hg${UID}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${l}"/><stop offset=".6" stop-color="${b}"/><stop offset="1" stop-color="${d}"/></linearGradient></defs>
      <ellipse cx="200" cy="168" rx="80" ry="5" fill="#000" opacity=".22"/>
      <rect x="92" y="62" width="216" height="3.5" rx="1.75" fill="#2f3845"/><rect x="194" y="64" width="12" height="14" rx="2" fill="#4b5563"/>
      <path d="M185,78 L215,78 L222,88 L178,88 Z" fill="${d}"/>
      <path d="M140,112 L60,104 L60,112 L140,124 Z" fill="url(#hg${UID})"/>
      <path d="M62,104 L50,80 L62,80 L72,106 Z" fill="${d}"/><path d="M54,112 L76,112" stroke="${d}" stroke-width="3"/>
      <circle cx="52" cy="98" r="13" fill="none" stroke="#2f3845" stroke-width="1.5" opacity=".5"/>
      <path d="M140,108 Q146,86 182,86 L222,86 Q252,88 258,112 Q256,134 226,138 L160,138 Q140,136 140,108 Z" fill="url(#hg${UID++})" stroke="${d}" stroke-width=".8"/>
      <path d="M226,92 Q250,94 254,112 L224,112 Z" fill="#1b2433"/><path d="M196,94 L218,94 L218,112 L196,112 Z" fill="#26324a" opacity=".85"/>
      <rect x="168" y="96" width="22" height="30" rx="3" fill="none" stroke="${d}" stroke-width=".8"/>
      <path d="M160,140 L156,152 M224,140 L228,152 M140,152 L248,152" stroke="#2f3845" stroke-width="3.2" stroke-linecap="round" fill="none"/>
      ${reg ? `<text x="96" y="111" font-family="DejaVu Sans,Arial" font-size="6" font-weight="700" fill="#fff" opacity=".8">${String(reg).replace(/[<&]/g, "")}</text>` : ""}`;
    return { g, bb: { x: 30, y: 52, w: 290, h: 124 } };
  }
  function fighter(reg) {
    const g = `<defs><linearGradient id="fg${UID}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#a6b0bb"/><stop offset=".6" stop-color="#8b96a2"/><stop offset="1" stop-color="#66717d"/></linearGradient></defs>
      <ellipse cx="200" cy="150" rx="110" ry="5" fill="#000" opacity=".22"/>
      <path d="M118,104 L108,62 L126,62 L156,100 Z" fill="#76828f" stroke="#5c6773"/>
      <path d="M100,104 L120,94 L250,92 Q300,96 330,104 Q300,112 250,114 L120,114 Z" fill="url(#fg${UID++})" stroke="#5c6773"/>
      <path d="M232,93 Q250,78 276,94 Z" fill="#2b3a52" opacity=".9"/><path d="M240,92 Q252,82 268,92" stroke="#c9d6e6" stroke-width=".8" fill="none" opacity=".6"/>
      <path d="M150,110 L232,104 L168,134 L146,134 Z" fill="#7a8694" stroke="#5c6773"/>
      <path d="M118,108 L100,120 L132,116 Z" fill="#76828f"/>
      <path d="M96,100 L100,98 L100,110 L96,108 Z" fill="#4b5563"/><path d="M90,104 L96,100 L96,108 Z" fill="#ff9a3c" opacity=".8"/>
      <path d="M186,114 L190,124 L206,124 L200,114 Z" fill="#5c6773"/>
      ${reg ? `<text x="160" y="108" font-family="DejaVu Sans,Arial" font-size="6" font-weight="700" fill="#e8ecf1" opacity=".75">${String(reg).replace(/[<&]/g, "")}</text>` : ""}`;
    return { g, bb: { x: 80, y: 52, w: 260, h: 104 } };
  }

  // owner-installed livery pictures (home use): set by setLiveries(cfg) from /api/config
  let LIVERIES = {};
  // 1.26.3: installed livery pictures are always used (Drawn and Real photos alike); without one the plane is drawn in code
  function setLiveries(cfg) { LIVERIES = (cfg && cfg.liveries) || {}; }
  // ICAO 24-bit address blocks -> country code for military liveries (MUK-EUFI.png, MUS-K35R.png). Add countries here.
  const MIL_BLOCKS = [[0x400000, 0x43FFFF, "MUK"], [0xA00000, 0xAFFFFF, "MUS"]];
  const MIL_CALLSIGN = { RRR: "MUK", RFR: "MUK", SHF: "MUK", UAU: "MUK", UAO: "MUK", UAS: "MUK", UAX: "MUK", UAD: "MUK",
    KRF: "MUK", TTN: "MUK", RCH: "MUS", CNV: "MUS", PAT: "MUS", SAM: "MUS" };
  function milCountry(hex, al, reg) {
    const n = parseInt(hex || "", 16);
    if (!isNaN(n)) for (const [a, b, c] of MIL_BLOCKS) if (n >= a && n <= b) return c;
    if (MIL_CALLSIGN[al]) return MIL_CALLSIGN[al];
    if (/^Z[A-Z]\d{3}$|^[A-Z]{2}\d{3}$/.test(reg || "")) return "MUK";     // UK military serials: ZM411, WG486
    return "";
  }
  // special liveries (specials.json): picture SPX-<registration without dashes>, or matched by callsign (Red Arrows)
  let SPECIALS = {};
  try { fetch("specials.json").then(r => r.ok ? r.json() : {}).then(j => { SPECIALS = j || {}; }).catch(() => {}); } catch (e) {}
  // which special this plane wears: the server decides (p.special - it holds the daily lucky tickets);
  // otherwise only the real jet, by registration or callsign
  function specialKey(airline, reg, type, special) {
    if (special && SPECIALS[special]) return special;
    const r = (reg || "").toUpperCase().replace(/[^A-Z0-9]/g, ""), al = (airline || "").toUpperCase(), t = (type || "").toUpperCase();
    if (r && SPECIALS[r]) return r;
    for (const [k, v] of Object.entries(SPECIALS))
      if (v.callsign && al === v.callsign.slice(0, 3) && (!v.type || v.type === t)) return k;
    return "";
  }
  let ghostDone = false;
  function ghostCSS() {
    if (ghostDone || typeof document === "undefined") return; ghostDone = true;
    const st = document.createElement("style");
    st.textContent = `img.livery.ghost{opacity:.55;filter:grayscale(.7) brightness(1.25) drop-shadow(0 0 8px #9ffcff) drop-shadow(0 0 2px #e6ffff);
      animation:sbGhost 3.2s ease-in-out infinite;mix-blend-mode:screen}
      @keyframes sbGhost{0%,100%{opacity:.38;transform:translateY(0) skewX(0)}45%{opacity:.68;transform:translateY(-3px) skewX(-1deg)}
      50%{opacity:.3}55%{opacity:.62}}`;
    document.head.appendChild(st);
  }
  // the "sorry, not drawn yet" picture: img/ufo.png once it's drawn, this little saucer until then
  const UFO_SVG = `<svg viewBox="0 0 250 100" class="planepic ufo"><defs><radialGradient id="ufoD" cx=".45" cy=".35" r=".7"><stop offset="0" stop-color="#e8fbff"/><stop offset=".55" stop-color="#7fe3ff" stop-opacity=".85"/><stop offset="1" stop-color="#2a8fb8" stop-opacity=".7"/></radialGradient>
    <linearGradient id="ufoH" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#dfe6ef"/><stop offset=".5" stop-color="#9aa8ba"/><stop offset="1" stop-color="#55627a"/></linearGradient>
    <linearGradient id="ufoB" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#9dff8a" stop-opacity=".55"/><stop offset="1" stop-color="#9dff8a" stop-opacity="0"/></linearGradient></defs>
    <path d="M104 52 L82 100 H168 L146 52Z" fill="url(#ufoB)"/>
    <ellipse cx="125" cy="40" rx="26" ry="20" fill="url(#ufoD)"/><circle cx="119" cy="37" r="5" fill="#7dff6a"/><circle cx="117.5" cy="35.5" r="1.6" fill="#173"/><circle cx="131" cy="37" r="5" fill="#7dff6a"/><circle cx="129.5" cy="35.5" r="1.6" fill="#173"/>
    <ellipse cx="125" cy="50" rx="62" ry="13" fill="url(#ufoH)"/><ellipse cx="125" cy="46" rx="44" ry="5" fill="#eef3f8" opacity=".6"/>
    <g class="ufoL"><circle cx="80" cy="51" r="3" fill="#ffd34d"/><circle cx="102" cy="55" r="3" fill="#ff6ad5"/><circle cx="125" cy="57" r="3" fill="#6affd2"/><circle cx="148" cy="55" r="3" fill="#ffd34d"/><circle cx="170" cy="51" r="3" fill="#ff6ad5"/></g></svg>`;
  function ufo(t) {
    if (typeof document !== "undefined" && !document.getElementById("ufoCSS")) {
      const st = document.createElement("style"); st.id = "ufoCSS";
      st.textContent = `.ufo{animation:ufoBob 3s ease-in-out infinite}@keyframes ufoBob{50%{transform:translateY(-4%)}}
        .ufoL circle{animation:ufoBlink 1.2s steps(2) infinite}.ufoL circle:nth-child(2n){animation-delay:.6s}@keyframes ufoBlink{50%{opacity:.25}}`;
      document.head.appendChild(st);
    }
    return `<img class="livery ufo" src="img/ufo.png" alt="" title="${t ? t + " - " : ""}sorry, this plane isn't drawn yet" onerror="this.outerHTML=PlanePic.UFO_SVG">`;
  }
  const cache = {};
  function svg(type, airline, cat, mil, reg, hex, special) {
    const t = (type || "").toUpperCase(), k = kind(t, cat);
    const A = typeof LOGO_ALIAS !== "undefined" ? LOGO_ALIAS : {};
    const al = airline || "", parent = A[al] || al;
    const fam = t.replace(/\d$/, "");
    const sk = specialKey(al, reg, t, special);
    const liv = (sk && LIVERIES["SPX-" + sk]) || LIVERIES[`${al}-${t}`] || LIVERIES[`${parent}-${t}`] || LIVERIES[`${al}-${fam}`] || LIVERIES[`${parent}-${fam}`]
      || (!mil && (k === "narrow" || k === "regional") && (LIVERIES[al] || LIVERIES[parent]))   // a plain BAW.png is a narrow-body picture
      || (mil && ((c) => c && (LIVERIES[`${c}-${t}`] || LIVERIES[`${c}-${fam}`]))(milCountry(hex, al, reg)));
    const G = LIVERIES[`GEN-${t}`] || LIVERIES[`GEN-${fam}`], M = LIVERIES[`MIL-${t}`] || LIVERIES[`MIL-${fam}`];
    const plain = mil ? (M || G) : (G || M);   // a military plane with no grey drawing uses the plain one, and back
    if (!liv && plain) return `<img class="livery" src="liveries/${plain.split("/").map(encodeURIComponent).join("/")}" alt="">`;
    // a ghost: a special from an airline that no longer flies, haunting another airline's jet - drawn see-through and glowing
    const ghost = sk && SPECIALS[sk] && SPECIALS[sk].ghost && liv === LIVERIES["SPX-" + sk];
    if (ghost) ghostCSS();
    if (liv) return `<img class="livery${ghost ? " ghost" : ""}" src="liveries/${liv.split("/").map(encodeURIComponent).join("/")}" alt=""${ghost ? ' title="A ghost flight - these colours no longer fly"' : ""}>`;
    // 1.29.9: no drawing of this type yet - once a livery pack is installed, show the "not drawn yet" UFO
    // instead of the old built-in outline (the outline is only used on a board with no pictures at all)
    if (Object.keys(LIVERIES).length) return ufo(t);
    const B = typeof BRAND !== "undefined" ? BRAND : {};
    const col = B[al] || B[parent] || (typeof airlineColour === "function" && al ? airlineColour(al + "1") : "#7f8ea3");
    const key = [t, k, col, al, mil ? 1 : 0, reg || ""].join("|");
    if (!cache[key]) {
      const r = k === "heli" ? heli(col, mil, reg) : k === "fighter" ? fighter(reg) : airliner(k, t, col, mil, reg, al);
      // frame the picture so every aircraft fills the same 5:2 box
      let { x, y, w, h } = r.bb;
      const W = Math.max(w, h * 2.5), H = W / 2.5;
      x -= (W - w) / 2; y -= (H - h) / 2;
      // all pictures face LEFT (as livery artwork does): mirror the drawing, but keep its lettering readable
      const cx2 = f1(2 * (x + W / 2));
      const g = r.g.replace(/<text x="([\d.-]+)"/g, (m, tx) => `<text transform="scale(-1,1)" text-anchor="end" x="${f1(-tx)}"`);
      cache[key] = `<svg viewBox="${f1(x)} ${f1(y)} ${f1(W)} ${f1(H)}" class="planepic"><g transform="translate(${cx2},0) scale(-1,1)">${g}</g></svg>`;
    }
    return cache[key];
  }
  // real lengths in metres, for "real sizes" in the Spotter's Book (Gemini can't draw to scale, so we scale here)
  const LEN = { A318: 31.4, A319: 33.8, A320: 37.6, A20N: 37.6, A321: 44.5, A21N: 44.5, A19N: 33.8, BCS1: 35, BCS3: 38.7,
    A332: 58.8, A333: 63.7, A338: 58.8, A339: 63.7, A359: 66.8, A35K: 73.8, A388: 72.7, A400: 45.1,
    B737: 33.6, B738: 39.5, B739: 42.1, B37M: 35.6, B38M: 39.5, B39M: 42.2, B752: 47.3, B753: 54.4, B763: 54.9, B764: 61.4,
    B772: 63.7, B77L: 63.7, B77W: 73.9, B788: 56.7, B789: 62.8, B78X: 68.3, B744: 70.7, B748: 76.3, C17: 53, C130: 29.8, C30J: 34.4,
    E135: 26.3, E145: 29.9, E170: 29.9, E175: 31.7, E190: 36.2, E195: 38.7, E290: 36.2, E295: 41.5, CRJ7: 32.5, CRJ9: 36.2, CRJX: 39.1,
    AT45: 22.7, AT46: 22.7, AT72: 27.2, AT76: 27.2, DH8A: 22.3, DH8D: 32.8, SF34: 19.7, B190: 17.6, D328: 21.3,
    GLEX: 30.3, GL7T: 33.8, GLF6: 30.4, C68A: 19.4, C56X: 15.8, E55P: 15.6, PC12: 14.4, C208: 11.5, C172: 8.3, PA28: 7.3, SR22: 7.9, DA40: 8,
    EUFI: 16, F35: 15.7, HAWK: 11.2, EC35: 12.2, EC45: 13, A139: 16.7, H47: 30.1, AS65: 13.7, R44: 8.9 };
  const KIND_LEN = { narrow: 38, regional: 32, rearjet: 32, wide: 63, quad: 65, b747: 71, a380: 73, turboprop: 26, transport: 30,
    miljet: 50, bizjet: 20, light: 8.5, glider: 7, heli: 13, fighter: 16 };
  function length(type, cat) { const t = (type || "").toUpperCase(); return LEN[t] || KIND_LEN[kind(t, cat)] || 38; }
  window.PlanePic = { svg, kind, setLiveries, length, specialKey, UFO_SVG, drawn: t => !/class="livery ufo"|planepic/.test(svg(t)) };
})();
