const SB_LOADED = Date.now();

// ---- style switching: config "board_style" = classic | modern | splitflap | led | spotter | rotate
// Override for testing with ?style=modern etc. in the address bar.
const SB_PAGES = { classic: "/", modern: "/modern.html", splitflap: "/splitflap.html", led: "/led.html", spotter: "/" };
function sbRoute(current, cfg) {
  const q = new URLSearchParams(location.search).get("style");
  const want = q || cfg.board_style || "classic";
  if (want === "rotate") {
    const order = ["classic", "modern", "splitflap", "led"];
    const next = order[(order.indexOf(current) + 1) % order.length];
    setTimeout(() => location.replace(SB_PAGES[next] + location.search), (cfg.rotate_minutes || 10) * 60000);
    return false;
  }
  if (want !== current && SB_PAGES[want]) { location.replace(SB_PAGES[want] + location.search); return true; }
  return false;
}

// ---- live settings from the phone remote: reload when settings change, black out when asleep,
// and apply the overall brightness. Called once by every screen.
function sbWatch(cfg, isCeiling) {
  if (typeof setLogos === "function") setLogos(cfg);
  if (!isCeiling && cfg.board_scale && cfg.board_scale < 100) { SB_SCALE = cfg.board_scale / 100; sbApplyFit(); }
  const mk = (z) => { const d = document.createElement("div");
    d.style.cssText = `position:fixed;inset:0;background:#000;pointer-events:none;transition:opacity 1.5s;z-index:${z}`;
    document.body.appendChild(d); return d; };
  const bright = mk(998), sleep = mk(999);
  // ---- first-time setup / lost Wi-Fi, and "You're online!" (only on the box's own screens). 1.25: full-bleed
  // pictures (static/img/setup/*.jpg, drawn by Livery Studio's scenes.py) with a dusk-sky fallback when one is missing.
  if (!document.getElementById("sb-fonts")) {
    const l = document.createElement("link"); l.id = "sb-fonts"; l.rel = "stylesheet"; l.href = "/fonts/fonts.css"; document.head.appendChild(l);
  }
  if (!document.getElementById("sb-ov-css")) {
    const st = document.createElement("style"); st.id = "sb-ov-css";
    st.textContent = `
.sb-ov{position:fixed;inset:0;z-index:1000;display:none;color:#f4f1ea;font-family:Inter,"DejaVu Sans",Arial,sans-serif;overflow:hidden;
  background:#050911 var(--img,none) center/cover no-repeat}
.sb-ov::before{content:"";position:absolute;inset:0;background:
  radial-gradient(120% 90% at 85% 110%,rgba(255,170,70,.32),transparent 55%),
  radial-gradient(90% 70% at 70% -10%,rgba(60,110,200,.35),transparent 60%),
  linear-gradient(180deg,#07101f 0%,#0b1830 55%,#1c2436 100%);z-index:-2}
.sb-ov.has-img::before{display:none}
.sb-ov::after{content:"";position:absolute;inset:0;z-index:0;background:
  linear-gradient(90deg,rgba(4,7,14,.94) 0%,rgba(4,7,14,.82) 34%,rgba(4,7,14,.25) 62%,rgba(4,7,14,.05) 100%),
  linear-gradient(0deg,rgba(4,7,14,.7),transparent 30%)}
.sb-ov .stars{position:absolute;inset:0;z-index:-1;background-image:
  radial-gradient(1.5px 1.5px at 12% 18%,#fff9,transparent),radial-gradient(1px 1px at 30% 42%,#fff7,transparent),
  radial-gradient(1.5px 1.5px at 58% 12%,#fffb,transparent),radial-gradient(1px 1px at 77% 30%,#fff8,transparent),
  radial-gradient(1px 1px at 88% 8%,#fff9,transparent),radial-gradient(1.2px 1.2px at 46% 26%,#fff6,transparent),
  radial-gradient(1px 1px at 66% 48%,#fff5,transparent),radial-gradient(1.4px 1.4px at 92% 44%,#fff8,transparent)}
.sb-ov.has-img .stars{display:none}
.sb-ov .in{position:relative;z-index:1;height:100%;display:flex;align-items:center;justify-content:space-between;padding:0 7vw 0 7vw;gap:5vw}
.sb-ov .l{max-width:52vw}
.sb-ov .brand{display:flex;align-items:center;gap:.9vw;font:600 min(2.1vh,1.4vw) Outfit,Inter,sans-serif;letter-spacing:.42em;color:#ffc35a;text-transform:uppercase}
.sb-ov .brand svg{width:min(3vh,2vw);height:min(3vh,2vw);fill:#ffc35a}
.sb-ov h1{font:500 min(9vh,6vw)/1.02 Outfit,Inter,sans-serif;letter-spacing:-.02em;margin:3.2vh 0 2vh}
.sb-ov h1 em{font-style:normal;color:#ffc35a}
.sb-ov .sub{font-size:min(2.9vh,1.95vw);line-height:1.5;color:#c9cfdb;max-width:40vw}
.sb-ov ol{list-style:none;margin:5vh 0 0;padding:0;display:grid;gap:2.6vh}
.sb-ov li{display:flex;gap:1.4vw;align-items:flex-start}
.sb-ov li i{flex:none;font:500 min(2.2vh,1.5vw)/1 Outfit,sans-serif;font-style:normal;width:min(4.6vh,3.1vw);height:min(4.6vh,3.1vw);
  border-radius:50%;border:1.5px solid #ffc35a88;color:#ffc35a;display:grid;place-items:center}
.sb-ov li b{display:block;font-weight:600;font-size:min(2.7vh,1.8vw);color:#f4f1ea}
.sb-ov li span{display:block;font-size:min(2.2vh,1.5vw);color:#9aa3b5;margin-top:.5vh}
.sb-ov li em{font-style:normal;color:#ffc35a;font-weight:600}
.sb-ov .card{flex:none;padding:min(2.6vh,1.8vw);border-radius:min(3.6vh,2.4vw);background:rgba(16,22,36,.42);
  border:1px solid rgba(255,255,255,.14);backdrop-filter:blur(18px) saturate(1.2);-webkit-backdrop-filter:blur(18px);
  box-shadow:0 3vh 8vh rgba(0,0,0,.45);text-align:center}
.sb-ov .qr{background:#fff;border-radius:min(2.2vh,1.5vw);padding:min(2vh,1.4vw);width:min(32vh,21vw);height:min(32vh,21vw);box-sizing:content-box}
.sb-ov .qr svg{display:block;width:100%;height:100%}
.sb-ov .cap{margin-top:2vh;font-size:min(2.2vh,1.5vw);color:#dfe3ea;display:flex;align-items:center;justify-content:center;gap:.6vw}
.sb-ov .cap svg{width:min(2.4vh,1.6vw);height:min(2.4vh,1.6vw);stroke:#ffc35a;fill:none;stroke-width:2}
.sb-ov .url{margin-top:4.5vh;display:inline-flex;align-items:center;gap:1vw;padding:1.3vh 1.4vw;border-radius:99px;
  background:rgba(255,255,255,.07);border:1px solid rgba(255,255,255,.12);font-size:min(2.2vh,1.5vw);color:#9aa3b5}
.sb-ov .url b{color:#f4f1ea;font-weight:600;letter-spacing:.01em}
.sb-ov .err{margin-top:3vh;display:inline-block;padding:1.1vh 1.4vw;border-radius:99px;background:rgba(255,90,100,.16);
  border:1px solid rgba(255,120,130,.4);color:#ffc2c7;font-size:min(2.2vh,1.5vw)}
.sb-ov .err:empty{display:none}
.sb-ov .note{position:absolute;left:7vw;bottom:5vh;z-index:1;font-size:min(1.9vh,1.3vw);color:#7f889a}`;
    document.head.appendChild(st);
  }
  const PLANE = `<svg viewBox="0 0 24 24"><path d="M21 16v-2l-8-5V3.5a1.5 1.5 0 0 0-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5z"/></svg>`;
  const CAM = `<svg viewBox="0 0 24 24"><path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/></svg>`;
  const overlay = (img, html) => {
    const d = document.createElement("div"); d.className = "sb-ov";
    d.innerHTML = `<div class="stars"></div>${html}`;
    const pic = new Image(); pic.onload = () => { d.style.setProperty("--img", `url(${pic.src})`); d.classList.add("has-img"); };
    pic.src = `/img/setup/${img}.jpg`;
    document.body.appendChild(d); return d;
  };
  const setup = overlay("setup", `<div class="in"><div class="l">
      <div class="brand">${PLANE}SkyBoard</div>
      <h1>Let's get you<br><em>online.</em></h1>
      <div class="sub">Three quick steps on your phone and the sky above your home comes to life.</div>
      <ol>
        <li><i>1</i><div><b>Scan the code</b><span>or join the Wi-Fi network <em>SkyBoard-Setup</em></span></div></li>
        <li><i>2</i><div><b>The setup page opens by itself</b><span>if it doesn't, visit <em>10.42.0.1</em></span></div></li>
        <li><i>3</i><div><b>Choose your home Wi-Fi</b><span>SkyBoard joins it and this screen moves on</span></div></li>
      </ol>
      <div class="err" id="sb-setup-err"></div></div>
    <div class="card"><div class="qr" id="sb-qr-wifi"></div><div class="cap">${CAM}Point your phone's camera here</div></div></div>`);
  const welcome = overlay("online", `<div class="in"><div class="l">
      <div class="brand">${PLANE}SkyBoard</div>
      <h1 id="sb-wh1">You're<br><em>online.</em></h1>
      <div class="sub" id="sb-wsub">Scan the code to finish on your phone - your room, your home, your look. It takes about a minute.</div>
      <div class="url">or visit&nbsp;<b id="sb-remote-url"></b></div></div>
    <div class="card"><div class="qr" id="sb-qr-remote"></div><div class="cap">${CAM}Point your phone's camera here</div></div></div>
    <div class="note">Your phone needs to be on the same Wi-Fi as SkyBoard.</div>`);
  let qrDone = {};
  const putQR = (id, text) => {
    if (qrDone[id] === text) return;
    const draw = () => { const el = document.getElementById(id); if (el && window.QR) { el.innerHTML = QR.svg(text, { margin: 0 }); qrDone[id] = text; } };
    if (window.QR) return draw();
    if (!document.getElementById("sb-qrjs")) {
      const sc = document.createElement("script"); sc.id = "sb-qrjs"; sc.src = "/qr.js"; document.head.appendChild(sc);
    }
    document.getElementById("sb-qrjs").addEventListener("load", draw);
  };
  const local = ["localhost", "127.0.0.1"].includes(location.hostname);
  const b = isCeiling ? cfg.ceiling_brightness : cfg.brightness;
  bright.style.opacity = 1 - (b ?? 1);
  sleep.style.opacity = 0;
  const panel = isCeiling ? null : sbPanel();
  // no-data banner, alert toast and the idle clock (shown when the sky is empty)
  const bar = document.createElement("div");
  bar.style.cssText = "position:fixed;left:50%;top:2vh;transform:translateX(-50%);z-index:997;display:none;" +
    "padding:1.2vh 2.4vw;border-radius:1.4vh;font:600 min(3.2vh,2.2vw) DejaVu Sans,Arial,sans-serif;color:#fff;" +
    "box-shadow:0 1vh 4vh #0008;max-width:90vw;text-align:center;transition:opacity .6s";
  document.body.appendChild(bar);
  // empty-sky screen: clock + weather now, the next 12 hours, the week ahead (static/idle.js)
  const idle = !isCeiling && window.SBIdle ? SBIdle(document.body) : { update() {}, show() {} };
  let emptyFor = 0, lastAlert = null, alertTimer = null;
  const chime = (urgent) => { try {
    const ac = new (window.AudioContext || window.webkitAudioContext)();
    (urgent ? [880, 660, 880, 660] : [660, 990]).forEach((f, i) => {
      const o = ac.createOscillator(), g = ac.createGain(); o.frequency.value = f; o.connect(g); g.connect(ac.destination);
      const t = ac.currentTime + i * 0.22; g.gain.setValueAtTime(0.0001, t);
      g.gain.exponentialRampToValueAtTime(0.25, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.2);
      o.start(t); o.stop(t + 0.22); });
  } catch (e) {} };
  const show = (text, colour, ms) => {
    bar.textContent = text; bar.style.background = colour; bar.style.display = "block"; bar.style.opacity = 1;
    clearTimeout(alertTimer); if (ms) alertTimer = setTimeout(() => { bar.style.opacity = 0; setTimeout(() => bar.style.display = "none", 700); }, ms);
  };
  if (!isCeiling && false) {
    // the Spotter's Book takes over the screen for up to 90 s. It goes away by itself, when the remote
    // says "Take it off the board" (settings change -> reload), or with a tap/click on the screen.
    const left = Math.min(95000, cfg.book_until * 1000 - Date.now());     // never longer, even if clocks disagree
    const wrap = document.createElement("div");
    wrap.style.cssText = "position:fixed;inset:0;z-index:995;background:#0b1530;cursor:pointer";
    wrap.innerHTML = `<iframe src="/book?board=1" style="width:100%;height:100%;border:0;pointer-events:none"></iframe>
      <div style="position:absolute;right:1.5vw;bottom:1.5vh;padding:.7vh 1.2vw;border-radius:2vh;background:#000a;color:#c7d3e6;
        font:600 min(1.9vh,1.4vw) DejaVu Sans,Arial,sans-serif"><span>✕</span> Back to the planes in <b></b></div>`;
    document.body.appendChild(wrap);
    const end = Date.now() + left, cd = wrap.querySelector("b");
    const close = () => { clearInterval(tick); wrap.remove(); };
    const tick = setInterval(() => { const s = Math.ceil((end - Date.now()) / 1000); if (s <= 0) close(); else cd.textContent = s + "s"; }, 500);
    cd.textContent = Math.ceil(left / 1000) + "s";
    wrap.onclick = close;
  }
  let rev = null;
  const check = async () => {
    try {
      const r = await (await fetch("/api/rev", { cache: "no-store" })).json();
      if (rev === null) rev = r.rev;
      else if (r.rev !== rev) {
        // settings changed: reload to apply - but not under someone using the on-screen settings
        if (panel && panel.isOpen()) panel.reloadOnClose(); else { location.reload(); return; }
      }
      sleep.style.opacity = r.asleep ? 1 : 0;
      setup.style.display = r.setup && local ? "block" : "none";
      if (r.setup && local) putQR("sb-qr-wifi", "WIFI:T:nopass;S:SkyBoard-Setup;;");
      welcome.style.display = r.welcome && local && !r.setup && !isCeiling ? "block" : "none";
    if (r.welcome) {    // an old box that only lacks a home asks just that
      welcome.querySelector("#sb-wh1").innerHTML = r.needs_home && r.home_only ? "Where's<br><em>home?</em>" : "You're<br><em>online.</em>";
      welcome.querySelector("#sb-wsub").textContent = r.needs_home && r.home_only
        ? "SkyBoard needs to know where you live to show the planes flying over you. Scan the code with your phone."
        : "Scan the code to finish on your phone - your room, your home, your look. It takes about a minute.";
    }
      if (r.welcome && local && r.remote_url) {
        putQR("sb-qr-remote", r.remote_url);
        welcome.querySelector("#sb-remote-url").textContent = r.remote_url.replace("?welcome=1", "").replace(/^https?:\/\//, "");
      }
      setup.querySelector("#sb-setup-err").textContent = r.setup_error || "";
      // a copied SD card in a different Pi: keep working, but say so (and it gets no updates)
      let ul = document.getElementById("sb-unlic");
      if (r.unlicensed && !ul) {
        ul = document.createElement("div"); ul.id = "sb-unlic";
        ul.style.cssText = "position:fixed;right:1.2vw;bottom:1.2vh;z-index:996;padding:.6vh 1vw;border-radius:1vh;background:#000c;" +
          "color:#ff8a80;font:600 min(1.8vh,1.3vw) DejaVu Sans,Arial,sans-serif;pointer-events:none";
        ul.textContent = "Unlicensed copy · studiostrata.uk/flight_deck/board"; document.body.appendChild(ul);
      } else if (!r.unlicensed && ul) ul.remove();
      // alerts first (they're rarer and more interesting), then the data-health warning
      if (r.alert && r.alert.id !== lastAlert) {
        if (lastAlert !== null || Date.now() - SB_LOADED < 10000) {
          const urgent = r.alert.kind === "emergency";
          show(r.alert.text, urgent ? "#c62835" : r.alert.kind === "military" ? "#4f6b2e" : "#1f5fbf", 20000);
          if (cfg.alert_sound && !r.asleep) chime(urgent);
        }
        lastAlert = r.alert.id;
      } else if (r.data_ok === false) {
        show("📡 No flight data for " + Math.round(r.data_stale_s / 60) + " min – check the Wi-Fi / internet", "#8a5a00", 0);
      } else if (bar.textContent.startsWith("📡")) { bar.style.display = "none"; bar.textContent = ""; }
      if (lastAlert === null && !r.alert) lastAlert = 0;
      // idle clock: as soon as the sky has been empty for a few checks (9 s), so a plane flickering at the
      // edge of the area doesn't bounce the screen back and forth
      emptyFor = r.count === 0 ? emptyFor + 3 : 0;
      const showIdle = cfg.idle_clock !== false && emptyFor >= 9 && !cfg.follow && r.data_ok !== false;
      idle.update(r);
      idle.show(showIdle);
    } catch (e) {
      if (!bar.textContent.startsWith("📡")) show("📡 Can't reach the SkyBoard – reconnecting…", "#8a5a00", 0);
    }
  };
  check(); setInterval(check, 3000);
}

// ---- screen care: nudge the whole picture by a couple of pixels every 10 minutes so fixed
// labels and borders never sit on exactly the same pixels for days (helps any LCD/LED panel).
// ---- fit to screen: shrink the board a little for TVs that cut off the edges (overscan),
// combined with the slow anti burn-in pixel shift
let SB_SHIFT = [0, 0], SB_SCALE = 1;
function sbApplyFit() {
  const t = `translate(${SB_SHIFT[0]}px, ${SB_SHIFT[1]}px)` + (SB_SCALE !== 1 ? ` scale(${SB_SCALE})` : "");
  document.documentElement.style.transformOrigin = "50% 50%";
  document.documentElement.style.transform = t;
  if (SB_SCALE !== 1) document.documentElement.style.background = "#000";
}
(function pixelShift() {
  if (location.pathname.includes("remote")) return;
  const steps = [[0, 0], [2, 0], [2, 2], [0, 2], [-2, 2], [-2, 0], [-2, -2], [0, -2], [2, -2]];
  let i = 0;
  setInterval(() => {
    i = (i + 1) % steps.length;
    SB_SHIFT = steps[i]; sbApplyFit();
  }, 10 * 60 * 1000);
})();

// ---- on-screen settings for a touch screen or mouse: swipe (or drag) down to show, swipe up to hide.
// It's the same page as the phone remote, opened in a sliding panel.
function sbPanel() {
  const css = document.createElement("style");
  css.textContent = `
    #sbp{position:fixed;inset:0;z-index:1001;background:#05080d;transform:translateY(-102%);
      transition:transform .35s cubic-bezier(.2,.8,.2,1);display:flex;flex-direction:column;align-items:center}
    #sbp.open{transform:none}
    #sbp iframe{flex:1;width:min(820px,96vw);border:0;background:#0b1422;border-radius:0 0 18px 18px}
    #sbp .bar{flex:none;height:9vh;min-height:56px;width:100%;display:flex;align-items:center;justify-content:center;
      gap:14px;color:#8ea2c0;font:600 min(2.6vh,18px) DejaVu Sans,Arial,sans-serif;touch-action:none;cursor:pointer}
    #sbp .bar i{width:70px;height:6px;border-radius:3px;background:#3a4c6a}
    #sbh{position:fixed;top:0;left:50%;transform:translate(-50%,-110%);z-index:1001;transition:transform .25s;
      background:#132036;color:#eef3fa;border:1px solid #24385a;border-top:0;border-radius:0 0 14px 14px;
      padding:10px 22px;font:600 16px DejaVu Sans,Arial,sans-serif;cursor:pointer}
    #sbh.show{transform:translate(-50%,0)}
    html,body{touch-action:none}`;
  document.head.appendChild(css);
  const p = document.createElement("div"); p.id = "sbp";
  p.innerHTML = `<iframe title="Settings"></iframe><div class="bar"><i></i>Swipe up or tap here to close<i></i></div>`;
  const handle = document.createElement("div"); handle.id = "sbh"; handle.textContent = "⌄  Settings";
  document.body.append(p, handle);
  const frame = p.querySelector("iframe"), bar = p.querySelector(".bar");
  let open = false, pending = false, idle = null, handleT = null;

  const touchIdle = () => { clearTimeout(idle); idle = setTimeout(hide, 120000); };   // closes itself after 2 min
  function show() {
    if (open) return;
    if (!frame.src) frame.src = "/remote?embedded=1";
    open = true; p.classList.add("open"); handle.classList.remove("show"); touchIdle();
  }
  function hide() {
    if (!open) return;
    open = false; p.classList.remove("open"); clearTimeout(idle);
    if (pending) setTimeout(() => location.reload(), 400);
  }
  // the embedded remote tells us when it's being used, so it doesn't close mid-change
  addEventListener("message", e => { if (e.data === "sb-active") touchIdle(); if (e.data === "sb-close") hide(); });

  // swipe / drag down anywhere on the board opens; swipe / drag up on the bar closes
  let start = null;
  const down = e => { start = { x: e.clientX, y: e.clientY, t: Date.now() }; };
  const move = e => {
    if (!start) return;
    const dy = e.clientY - start.y, dx = Math.abs(e.clientX - start.x), need = innerHeight * 0.12;
    if (!open && dy > need && dy > dx) { start = null; show(); }
    else if (open && -dy > need * 0.5 && -dy > dx) { start = null; hide(); }
  };
  const up = () => { start = null; };
  addEventListener("pointerdown", e => { if (!open) down(e); });
  addEventListener("pointermove", move);
  addEventListener("pointerup", up); addEventListener("pointercancel", up);
  bar.addEventListener("pointerdown", e => { e.stopPropagation(); down(e); bar.setPointerCapture(e.pointerId); });
  bar.addEventListener("pointermove", e => { e.stopPropagation(); move(e); });
  bar.addEventListener("click", () => hide());
  addEventListener("keydown", e => { if (e.key === "Escape") hide(); });

  // mouse: show the pointer and a "Settings" tab while it's moving, hide both when it stops
  addEventListener("mousemove", () => {
    document.documentElement.style.cursor = document.body.style.cursor = "default";
    if (!open) handle.classList.add("show");
    clearTimeout(handleT);
    handleT = setTimeout(() => {
      document.documentElement.style.cursor = document.body.style.cursor = "none";
      handle.classList.remove("show");
    }, 3000);
  });
  handle.addEventListener("click", show);
  return { isOpen: () => open, reloadOnClose: () => { pending = true; }, show, hide };
}
