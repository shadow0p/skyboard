// The empty-sky screen: a big clock with today's weather picture, then the next 12 hours,
// then the week ahead - cycling every ~20 s. Pictures are drawn here (no image files or licences).
(function () {
  const C = { sun: "#ffc93c", ray: "#ffb000", moon: "#e9eef9", cloud: "#e8eef6", dark: "#9aa8bb", rain: "#4fb3ff", snow: "#ffffff", bolt: "#ffd23f" };

  function cloud(x, y, s, col) {
    return `<g transform="translate(${x} ${y}) scale(${s})" fill="${col}">
      <circle cx="30" cy="52" r="15"/><circle cx="50" cy="42" r="21"/><circle cx="70" cy="54" r="13"/>
      <rect x="16" y="50" width="66" height="18" rx="9"/></g>`;
  }
  const sun = (x, y, r) => `<g class="wxspin" style="transform-origin:${x}px ${y}px">
      ${[...Array(8)].map((_, i) => `<rect x="${x - 2.5}" y="${y - r - 12}" width="5" height="9" rx="2.5" fill="${C.ray}" transform="rotate(${i * 45} ${x} ${y})"/>`).join("")}
    </g><circle cx="${x}" cy="${y}" r="${r}" fill="${C.sun}"/>`;
  let MID = 0;   // the crescent is cut with a mask, so it looks right over any background picture
  const moon = (x, y, r) => { const id = "sbm" + (++MID);
    return `<mask id="${id}"><rect x="-50" y="-50" width="200" height="200" fill="#fff"/><circle cx="${x + r * .45}" cy="${y - r * .3}" r="${r * .85}" fill="#000"/></mask>
      <circle cx="${x}" cy="${y}" r="${r}" fill="${C.moon}" mask="url(#${id})"/>`; };
  const drops = (n, col, flake) => [...Array(n)].map((_, i) => {
    const x = 30 + i * (44 / Math.max(1, n - 1)), d = (i % 3) * .35;
    return flake
      ? `<text x="${x}" y="88" font-size="14" fill="${C.snow}" text-anchor="middle" class="wxfall" style="animation-delay:${d}s">✻</text>`
      : `<line x1="${x}" y1="76" x2="${x - 4}" y2="88" stroke="${col}" stroke-width="4" stroke-linecap="round" class="wxfall" style="animation-delay:${d}s"/>`;
  }).join("");

  // MET Norway symbol code (e.g. "lightrainshowers_day") -> picture
  function icon(code) {
    code = code || "";
    const night = /_night|_polartwilight/.test(code), base = code.split("_")[0];
    const sky = (r = 18) => night ? moon(34, 34, r) : sun(34, 34, r);
    let g;
    if (base === "clearsky") g = night ? moon(50, 48, 26) : sun(50, 50, 24);
    else if (base === "fair") g = sky(20) + cloud(30, 30, .7, C.cloud);
    else if (base === "partlycloudy") g = sky(18) + cloud(18, 14, .9, C.cloud);
    else if (base === "cloudy") g = cloud(-2, -10, .75, C.dark) + cloud(10, 4, .9, C.cloud);
    else if (base === "fog") g = cloud(5, -8, .9, C.dark) + [70, 80, 90].map(y => `<rect x="18" y="${y}" width="64" height="5" rx="2.5" fill="${C.dark}"/>`).join("");
    else if (/thunder/.test(base)) g = cloud(5, -14, .9, C.dark) + `<path d="M52 58 L40 80 L50 80 L44 96 L64 70 L53 70 L60 58 Z" fill="${C.bolt}" class="wxflash"/>` + drops(2, C.rain);
    else if (/snow/.test(base)) g = (/showers/.test(base) ? sky(16) : "") + cloud(5, -14, .9, C.cloud) + drops(4, C.snow, true);
    else if (/sleet/.test(base)) g = cloud(5, -14, .9, C.cloud) + drops(2, C.rain) + `<text x="62" y="92" font-size="14" fill="#fff" class="wxfall">✻</text>`;
    else if (/rain/.test(base)) g = (/showers/.test(base) ? sky(16) : "") + cloud(5, -14, .9, /heavy/.test(base) ? C.dark : C.cloud) + drops(/heavy/.test(base) ? 5 : /light/.test(base) ? 2 : 3, C.rain);
    else g = cloud(5, 0, .9, C.cloud);
    return `<svg viewBox="0 0 100 100" class="wxi">${g}</svg>`;
  }

  const css = `
  .sbidle{position:fixed;inset:0;z-index:990;background:#060a12 var(--img,none) center/cover no-repeat;--wxbg:#0b1222;color:#f4f1ea;display:none;
    font-family:Inter,"DejaVu Sans",Arial,sans-serif;text-align:center;overflow:hidden}
  .sbidle::before{content:"";position:absolute;inset:0;background:
    radial-gradient(1.5px 1.5px at 12% 18%,#fff9,transparent),radial-gradient(1px 1px at 30% 42%,#fff7,transparent),
    radial-gradient(1.5px 1.5px at 58% 12%,#fffb,transparent),radial-gradient(1px 1px at 77% 30%,#fff8,transparent),
    radial-gradient(1px 1px at 88% 8%,#fff9,transparent),radial-gradient(120% 70% at 70% 120%,rgba(255,160,60,.35),transparent 60%),
    linear-gradient(180deg,#07101f,#0d1a33 60%,#1a2440)}
  .sbidle.img::before{background:linear-gradient(180deg,rgba(4,7,14,.55),rgba(4,7,14,.35) 40%,rgba(4,7,14,.75))}
  .sbidle .pn{position:absolute;z-index:1;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;
    opacity:0;transition:opacity 1.2s}
  .sbidle .pn.on{opacity:1}
  .sbidle .wxi{overflow:visible}
  .wxspin{animation:wxspin 24s linear infinite}
  .wxfall{animation:wxfall 1.4s ease-in infinite}
  .wxflash{animation:wxflash 3s infinite}
  @keyframes wxspin{to{transform:rotate(360deg)}}
  @keyframes wxfall{0%{transform:translateY(-6px);opacity:0}30%{opacity:1}100%{transform:translateY(8px);opacity:0}}
  @keyframes wxflash{0%,86%,100%{opacity:1}90%{opacity:.2}94%{opacity:1}96%{opacity:.3}}
  .sbidle .row1{display:flex;align-items:center;gap:4vw}
  .sbidle .clk{font:200 min(28vh,18vw)/1 Outfit,Inter,sans-serif;letter-spacing:-.03em;font-variant-numeric:tabular-nums}
  .sbidle .now .wxi{width:min(30vh,20vw);height:min(30vh,20vw)}
  .sbidle .tmp{font:300 min(10vh,6.6vw)/1 Outfit,Inter,sans-serif;color:#ffc35a}
  .sbidle .dsc{font-size:min(3.4vh,2.3vw);color:#d9dde6;margin-top:1vh}
  .sbidle .dt{font-size:min(3.8vh,2.6vw);color:#c9cfdb;margin-top:2.4vh;letter-spacing:.02em}
  .sbidle .tdy{display:inline-flex;align-items:center;gap:1vw;font-size:min(2.6vh,1.8vw);color:#dfe3ea;margin-top:5vh;padding:1.2vh 1.6vw;border-radius:99px;background:rgba(255,255,255,.07);border:1px solid rgba(255,255,255,.12);backdrop-filter:blur(14px)} .sbidle .tdy:empty{display:none} .sbidle .tdy b{color:#ffc35a;font-weight:600}
  .sbidle .ft{position:absolute;bottom:3.5vh;left:0;right:0;font-size:min(2.2vh,1.5vw);color:#8a93a5;display:flex;align-items:center;justify-content:center;gap:.8vw} .sbidle svg.ic{width:1.2em;height:1.2em;stroke:#ffc35a;fill:none;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
  .sbidle h3{font:500 min(2.4vh,1.6vw) Inter,sans-serif;color:#ffc35a;margin-bottom:4vh;letter-spacing:.4em}
  .sbidle .strip{display:flex;gap:1.2vw;justify-content:center;flex-wrap:nowrap}
  .sbidle .hr{width:6.4vw;min-width:60px;background:rgba(255,255,255,.05);border:1px solid rgba(255,255,255,.1);border-radius:2vh;padding:1.8vh .4vw;backdrop-filter:blur(14px)}
  .sbidle .hr .wxi{width:100%;height:auto;aspect-ratio:1}
  .sbidle .hr b{display:block;font:400 min(3.6vh,2.4vw) Outfit,Inter,sans-serif;margin-top:.6vh}
  .sbidle .hr small{display:block;font-size:min(2vh,1.4vw);color:#a9b1c1}
  .sbidle .hr i{display:block;font-style:normal;font-size:min(2vh,1.4vw);color:#4fb3ff;margin-top:.4vh;min-height:1.2em}
  .sbidle .wk{display:grid;grid-template-columns:repeat(7,1fr);gap:1.4vw;width:90vw}
  .sbidle .dy{background:rgba(255,255,255,.05);border:1px solid rgba(255,255,255,.1);border-radius:2.4vh;padding:2.4vh 1vw;backdrop-filter:blur(14px)}
  .sbidle .dy .n{font:500 min(3vh,2vw) Outfit,Inter,sans-serif}
  .sbidle .dy .wxi{width:70%;height:auto;aspect-ratio:1;margin:1.4vh 0}
  .sbidle .dy .hi{font:400 min(4.4vh,3vw) Outfit,Inter,sans-serif;color:#ffc35a}
  .sbidle .dy .lo{font-size:min(2.6vh,1.8vw);color:#a9b1c1}
  .sbidle .dy .ds{font-size:min(2.2vh,1.5vw);color:#cdd8e8;margin-top:1vh;min-height:2.6em}
  .sbidle .dy .rn{font-size:min(2.1vh,1.4vw);color:#4fb3ff}`;

  const PLANE = `<svg class="ic" viewBox="0 0 24 24"><path d="M17.8 19.2 16 11l3.5-3.5C21 6 21.5 4 21 3c-1-.5-3 0-4.5 1.5L13 8 4.8 6.2c-.5-.1-.9.1-1.1.5l-.3.5c-.2.5-.1 1 .3 1.3L9 12l-2 3H4l-1 1 3 2 2 3 1-1v-3l3-2 3.5 5.3c.3.4.8.5 1.3.3l.5-.2c.4-.3.6-.7.5-1.2"/></svg>`;
  const BOOK = `<svg class="ic" viewBox="0 0 24 24"><path d="M12 7v14"/><path d="M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z"/></svg>`;
  // backdrop picture by time of day: static/img/idle/i-day|i-dusk|i-night.jpg (Livery Studio scenes.py)
  function backdrop(el) {
    const h = new Date().getHours(), k = h >= 7 && h < 16 ? "i-day" : h >= 16 && h < 20 ? "i-dusk" : "i-night";
    if (el.dataset.bg === k) return; el.dataset.bg = k;
    const pic = new Image(); pic.onload = () => { el.style.setProperty("--img", `url(${pic.src})`); el.classList.add("img"); };
    pic.onerror = () => { el.style.removeProperty("--img"); el.classList.remove("img"); };
    pic.src = `/img/idle/${k}.jpg`;
  }
  window.SBIdle = function (parent) {
    const st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);
    const el = document.createElement("div"); el.className = "sbidle";
    el.innerHTML = `<div class="pn now on"><div class="row1"><div><div class="clk"></div><div class="dt"></div></div>
        <div class="wxn"></div></div><div class="tdy"></div></div>
      <div class="pn day"><h3>NEXT 12 HOURS</h3><div class="strip"></div></div>
      <div class="pn week"><h3>THE WEEK AHEAD</h3><div class="wk"></div></div>
      <div class="ft">${PLANE}Clear skies - the board wakes up when a plane comes in range</div>`;
    parent.appendChild(el);
    const q = s => el.querySelector(s);
    let W = null, page = 0, shown = false, timer = null, wxKey = "";
    const tick = () => { const d = new Date();
      q(".clk").textContent = d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
      q(".dt").textContent = d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" }); };
    setInterval(tick, 5000); tick();
    const pages = () => W && W.hours && W.week ? ["now", "day", "week"] : ["now"];
    const go = () => {
      const ps = pages(); page = (page + 1) % ps.length;
      el.querySelectorAll(".pn").forEach(p => p.classList.toggle("on", p.classList.contains(ps[page])));
      timer = setTimeout(go, ps[page] === "now" ? 25000 : 15000);
    };
    function paintWeather(w) {
      W = w;
      const key = w ? w.updated + ":" + w.symbol : "";
      if (key === wxKey) return; wxKey = key;
      q(".wxn").innerHTML = w ? `${icon(w.symbol)}<div class="tmp">${w.temp}°C</div><div class="dsc">${w.desc}${w.wind_mph ? " · wind " + w.wind_mph + " mph" : ""}</div>` : "";
      if (!w || !w.hours) return;
      q(".strip").innerHTML = w.hours.slice(0, 12).map((h, i) => {
        const t = new Date(h.t);
        return `<div class="hr"><small>${i === 0 ? "Now" : (t.getHours() % 12 || 12) + (t.getHours() < 12 ? "am" : "pm")}</small>${icon(h.symbol)}
          <b>${h.temp}°</b><i>${h.rain >= 0.1 ? h.rain.toFixed(1) + " mm" : ""}</i></div>`;
      }).join("");
      q(".wk").innerHTML = (w.week || []).slice(0, 7).map((d, i) => {
        const dt = new Date(d.date + "T12:00");
        return `<div class="dy"><div class="n">${i === 0 ? "Today" : dt.toLocaleDateString("en-GB", { weekday: "short" })}</div>${icon(d.symbol)}
          <div class="hi">${d.hi}°</div><div class="lo">${d.lo}°</div><div class="ds">${d.desc}</div><div class="rn">${d.rain >= 0.5 ? d.rain + " mm" : ""}</div></div>`;
      }).join("");
    }
    return {
      update(r) {
        paintWeather(r.weather);
        q(".tdy").innerHTML = r.today ? `${BOOK}Today <b>${r.today}</b> planes · <b>${r.today_airlines}</b> airlines spotted` : "";
      },
      show(on) {
        if (on === shown) return; shown = on;
        el.style.display = on ? "block" : "none";
        clearTimeout(timer);
        if (on) { page = -1; backdrop(el); go(); }
      },
      icon
    };
  };
})();
