// Ground station display: listens to /stream (Server-Sent Events) and draws everything.
// No external libraries, so it works on a ground-station network without internet.
"use strict";

const SENSORS = [
  ["rpm", "RPM", "", 0], ["map_inhg", "Manifold pressure", "inHg", 1], ["boost_bar", "Boost", "bar", 2],
  ["fuel_flow_lph", "Fuel flow", "L/h", 1], ["egt_c", "EGT", "°C", 0], ["cht_c", "CHT", "°C", 0],
  ["oil_temp_c", "Oil temperature", "°C", 0], ["oil_press_bar", "Oil pressure", "bar", 2],
  ["vib_rms_g", "Vibration", "g rms", 2],
];
const FACTORS = [["h_turbo", "Turbo"], ["h_injector", "Injectors"], ["h_cooling", "Radiator"],
                 ["h_friction", "Friction"], ["h_oil_pump", "Oil pump"]];
const CHARTS = [["c-cht", "cht_c", 135], ["c-oil", "oil_temp_c", 130], ["c-egt", "egt_c", 950],
                ["c-oilp", "oil_press_bar", 1.5]];
const $ = id => document.getElementById(id);
const fmtTime = s => { s = Math.round(s); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60);
  return `${h}:${String(m).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`; };

// ---------------------------------------------------------------- tiles and factor bars (built once)
$("tiles").innerHTML = SENSORS.map(([k, n, u]) =>
  `<div class="tile" id="t-${k}"><div class="name">${n}</div><span class="val" id="v-${k}">–</span><span class="unit">${u}</span></div>`).join("");
$("factors").innerHTML = FACTORS.map(([k, n]) =>
  `<div class="factor"><span class="lbl">${n}</span><div class="bar"><div class="fill" id="f-${k}"></div></div><span class="num" id="n-${k}">–</span></div>`).join("");

// ---------------------------------------------------------------- tiny line chart on a canvas
function lineChart(canvas, xs, ys, opts = {}) {
  const dpr = window.devicePixelRatio || 1, w = canvas.clientWidth, h = canvas.height / (canvas._dpr || 1);
  if (canvas.width !== w * dpr) { canvas.width = w * dpr; canvas.height = h * dpr; canvas._dpr = dpr; }
  const c = canvas.getContext("2d");
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  c.clearRect(0, 0, w, h);
  const pts = xs.map((x, i) => [x, ys[i]]).filter(p => p[1] !== null);
  if (pts.length < 2) return;
  let lo = Math.min(...pts.map(p => p[1])), hi = Math.max(...pts.map(p => p[1]));
  if (opts.limit !== undefined) { lo = Math.min(lo, opts.limit); hi = Math.max(hi, opts.limit); }
  if (opts.min !== undefined) lo = opts.min;
  if (opts.max !== undefined) hi = opts.max;
  const pad = (hi - lo) * 0.08 || 1; lo -= pad; hi += pad;
  const x0 = xs[0], x1 = xs[xs.length - 1] || x0 + 1, L = 34, B = 14;
  const X = x => L + (x - x0) / Math.max(x1 - x0, 1) * (w - L - 4), Y = y => (h - B) - (y - lo) / (hi - lo) * (h - B - 4);
  c.strokeStyle = "#2a3744"; c.fillStyle = "#8b9bab"; c.font = "10px system-ui"; c.lineWidth = 1;
  [lo + pad, (lo + hi) / 2, hi - pad].forEach(v => {
    c.beginPath(); c.moveTo(L, Y(v)); c.lineTo(w, Y(v)); c.stroke();
    c.fillText(v.toFixed(Math.abs(v) < 10 ? 1 : 0), 2, Y(v) + 3);
  });
  c.fillText(`T+${fmtTime(x0).slice(0, -3)}`, L, h - 2);
  c.fillText(`T+${fmtTime(x1).slice(0, -3)}`, w - 50, h - 2);
  if (opts.limit !== undefined) {
    c.strokeStyle = "#f85149"; c.setLineDash([4, 3]); c.beginPath();
    c.moveTo(L, Y(opts.limit)); c.lineTo(w, Y(opts.limit)); c.stroke(); c.setLineDash([]);
  }
  c.strokeStyle = opts.color || "#58a6ff"; c.lineWidth = 1.6; c.beginPath();
  pts.forEach(([x, y], i) => i ? c.lineTo(X(x), Y(y)) : c.moveTo(X(x), Y(y)));
  c.stroke();
}

// ---------------------------------------------------------------- state -> screen
let last = null;
function render(s) {
  last = s;
  updateBanner(s);
  drawMission(s.time_s);
  $("flight").textContent = s.flight;
  $("phase").textContent = s.phase || "–";
  $("alt").textContent = s.altitude_m === null ? "–" : Math.round(s.altitude_m);
  $("ias").textContent = s.ias_ms === null ? "–" : s.ias_ms.toFixed(0);
  $("clock").textContent = fmtTime(s.time_s);
  $("pause").textContent = s.paused ? "Play" : "Pause";
  document.querySelectorAll("[data-speed]").forEach(b => b.classList.toggle("on", +b.dataset.speed === s.speed));

  const hi = s.health_index;
  $("hi").textContent = hi === null ? "–" : Math.round(hi);
  $("hi").className = "hi " + (hi === null ? "" : hi >= 70 ? "ok" : hi >= 50 ? "warn" : "bad");
  $("hi-state").textContent = s.alarm ? "ALARM" : hi === null ? "warming up" : "normal";
  $("hi-state").className = s.alarm ? "bad" : "ok";
  $("top").textContent = s.alarm && s.top_contributor ? s.top_contributor : "–";

  SENSORS.forEach(([k, , , d]) => {
    const v = s.sensors[k];
    $("v-" + k).textContent = v === null || v === undefined ? "–" : v.toFixed(d);
    $("t-" + k).classList.toggle("over", s.limits_exceeded.includes(k));
  });
  FACTORS.forEach(([k]) => {
    const v = s.factors[k];
    if (v === undefined || v === null) return;
    const dev = Math.abs(v - 1), col = dev < 0.05 ? "#3fb950" : dev < 0.1 ? "#d29922" : "#f85149";
    const f = $("f-" + k);
    f.style.width = Math.min(100, Math.max(0, v / 1.5 * 100)) + "%";
    f.style.background = col;
    $("n-" + k).textContent = v.toFixed(2);
  });

  $("fault").textContent = s.fault ? s.fault.fault.replace(/_/g, " ") : "none";
  $("fault").className = s.fault ? "bad" : "ok";
  $("conf").textContent = s.fault ? Math.round(s.fault.confidence * 100) + " %" : "–";
  $("source").textContent = s.fault ? s.fault.source : "–";
  const r = s.rul, max = Math.max(1500, Math.ceil(r.q90 / 500) * 500);
  $("rul").textContent = `${Math.round(r.q50)} h (${Math.round(r.q10)}–${Math.round(r.q90)})`;
  $("rul-band").style.left = r.q10 / max * 100 + "%";
  $("rul-band").style.width = (r.q90 - r.q10) / max * 100 + "%";
  $("rul-mid").style.left = r.q50 / max * 100 + "%";
  $("rul-max").textContent = max + " h";

  const a = s.advice;
  $("advice").textContent = a.best;
  $("advice").className = "advice-best " + (a.best === "continue" ? "ok" : a.best.startsWith("return") ? "bad" : "warn");
  $("why").textContent = a.why;
  $("options").innerHTML = a.options ? "<tr><th>Option</th><th>Safe landing</th><th>Loiter h</th><th>Max CHT</th></tr>" +
    a.options.map(o => `<tr class="${o.option === a.best ? "best" : ""}"><td>${o.option}</td><td>${(o.p_safe * 100).toFixed(1)} %</td>` +
      `<td>${o.loiter_h.toFixed(1)}</td><td>${Math.round(o.max_cht)} °C</td></tr>`).join("") : "";
}

// ---------------------------------------------------------------- alerts: banner, acknowledge, sound
const seen = [];                     // events received, newest last
let soundOn = false, audio = null, mission = null;
function beep(level) {
  if (!soundOn) return;
  audio = audio || new (window.AudioContext || window.webkitAudioContext)();
  const o = audio.createOscillator(), g = audio.createGain();
  o.frequency.value = level === "critical" ? 880 : 660; g.gain.value = 0.08;
  o.connect(g); g.connect(audio.destination); o.start(); o.stop(audio.currentTime + (level === "critical" ? 0.6 : 0.25));
}
function updateBanner(s) {
  const open = (s.unacked || []).map(u => seen.find(e => e.time_s === u.time_s && e.kind === u.kind)).filter(Boolean);
  const b = $("banner");
  document.querySelectorAll("#events li").forEach(li =>
    li.classList.toggle("unacked", open.some(e => e.time_s === +li.dataset.t && e.kind === li.dataset.k)));
  if (!open.length) { b.className = "banner hidden"; document.title = "Engine Digital Twin – Ground Station"; return; }
  const top = open.find(e => e.level === "critical") || open[open.length - 1];
  b.className = "banner " + top.level;
  $("banner-text").textContent = `${open.length} unacknowledged alert${open.length > 1 ? "s" : ""} · ${top.text}`;
  document.title = `(${open.length}) ALERT – Engine Digital Twin`;
}
$("ack").onclick = async () => {
  for (const u of (last && last.unacked) || [])
    await fetch("/api/ack", { method: "POST", body: JSON.stringify(u) });
};
$("sound").onclick = () => { soundOn = !soundOn; $("sound").textContent = soundOn ? "Sound off" : "Sound on"; beep("warning"); };

// ---------------------------------------------------------------- mission view
const PHASE_COL = { warmup: "#4b5563", taxi: "#4b5563", takeoff: "#a371f7", climb: "#d2a8ff", cruise: "#1f6feb",
                    loiter: "#388bfd", descent: "#79c0ff", approach: "#a5d6ff", landing: "#6e7681" };
function drawMission(t) {
  if (!mission) return;
  const cv = $("mission"), dpr = window.devicePixelRatio || 1, w = cv.clientWidth, h = 64;
  if (cv.width !== w * dpr) { cv.width = w * dpr; cv.height = h * dpr; }
  const c = cv.getContext("2d"), D = mission.duration_s, X = s => 8 + s / D * (w - 16);
  c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, w, h);
  c.font = "11px system-ui";
  mission.segments.forEach(sg => {
    c.fillStyle = PHASE_COL[sg.phase] || "#30363d";
    c.globalAlpha = sg.start_s <= t ? 1 : 0.35;
    c.fillRect(X(sg.start_s), 22, Math.max(1, X(sg.end_s) - X(sg.start_s)), 16);
    c.globalAlpha = 1;
    if (X(sg.end_s) - X(sg.start_s) > 50) { c.fillStyle = "#e6edf3"; c.fillText(sg.phase, X(sg.start_s) + 4, 34); }
  });
  mission.events.filter(e => e.kind !== "info" && e.time_s <= t).forEach(e => {
    c.fillStyle = e.level === "critical" ? "#f85149" : "#d29922";
    c.beginPath(); c.moveTo(X(e.time_s), 40); c.lineTo(X(e.time_s) - 5, 50); c.lineTo(X(e.time_s) + 5, 50); c.fill();
  });
  c.strokeStyle = "#ffffff"; c.lineWidth = 2; c.beginPath(); c.moveTo(X(t), 14); c.lineTo(X(t), 42); c.stroke();
  c.fillStyle = "#8b9bab"; c.fillText("T+0", 8, 62); c.fillText(`T+${fmtTime(D).slice(0, -3)}`, w - 50, 62);
  c.fillText(`now T+${fmtTime(t).slice(0, -3)}`, Math.min(Math.max(X(t) - 30, 8), w - 90), 11);
}
fetch("/api/mission").then(r => r.json()).then(m => { mission = m; if (last) drawMission(last.time_s); });

function addEvent(e) {
  seen.push(e);
  if (e.level !== "info") beep(e.level);
  const li = document.createElement("li");
  li.dataset.t = e.time_s; li.dataset.k = e.kind;
  li.innerHTML = `<span class="t">T+${fmtTime(e.time_s)}</span><span class="${e.level}"></span>`;
  li.lastChild.textContent = e.text;
  $("events").prepend(li);
}

// ---------------------------------------------------------------- charts refresh (every 5 s of wall time)
async function refreshCharts() {
  try {
    const q = CHARTS.map(c => "signal=" + c[1]).join("&") + "&signal=health_index&minutes=30";
    const h = await (await fetch("/api/history?" + q)).json();
    CHARTS.forEach(([id, sig, limit]) => lineChart($(id), h.time_s, h[sig], { limit }));
    if (h.health_index) lineChart($("hi-chart"), h.health_index.time_s, h.health_index.values,
                                  { limit: 50, min: 0, max: 100, color: "#3fb950" });
  } catch (err) { /* next round */ }
}

// ---------------------------------------------------------------- live connection
function connect() {
  const es = new EventSource("/stream");
  es.onopen = () => { $("conn").textContent = "live"; $("conn").className = "conn on"; $("events").innerHTML = ""; seen.length = 0; };
  es.onerror = () => { $("conn").textContent = "reconnecting"; $("conn").className = "conn off"; };
  es.addEventListener("state", m => render(JSON.parse(m.data)));
  es.addEventListener("event", m => addEvent(JSON.parse(m.data)));
}

async function control(body) {
  await fetch("/api/control", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}
document.querySelectorAll("[data-speed]").forEach(b => b.onclick = () => control({ speed: +b.dataset.speed, pause: false }));
$("pause").onclick = () => control({ pause: !(last && last.paused) });

connect();
refreshCharts();
setInterval(refreshCharts, 5000);
window.addEventListener("resize", refreshCharts);
