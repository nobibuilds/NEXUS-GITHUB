/* NEXUS Remote — phone companion. Vanilla JS, no build step, no third-party code.
   Security notes:
   - The device key is an ECDSA P-256 key made by WebCrypto with extractable=false and
     kept in IndexedDB: script can USE it to sign, nobody can copy it out.
   - The session token lives only in memory/sessionStorage; signing a fresh challenge
     gets a new one, so nothing long-lived and replayable is stored.
   - Every POST carries a one-time nonce + timestamp; every WebSocket message a rising seq.
   - All server text is inserted with textContent (never innerHTML). */
"use strict";
const $ = (s, r = document) => r.querySelector(s);
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style") el.style.cssText = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "html") throw new Error("no innerHTML");
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return el;
}
const fmtBytes = (n) => { n = +n || 0; for (const u of ["B", "KB", "MB", "GB"]) { if (n < 1024) return `${n.toFixed(n < 10 && u !== "B" ? 1 : 0)} ${u}`; n /= 1024; } return `${n.toFixed(1)} TB`; };
const fmtTime = (t) => t ? new Date(t * 1000).toLocaleTimeString("en-US", {hour: "numeric", minute: "2-digit", hour12: true}) : "";
const fmtDur = (s) => { s = Math.round(s); const d = Math.floor(s / 86400), hh = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60); return d ? `${d}d ${hh}h` : hh ? `${hh}h ${m}m` : `${m}m`; };
const b64 = (buf) => btoa(String.fromCharCode(...new Uint8Array(buf)));
const randId = () => b64(crypto.getRandomValues(new Uint8Array(18))).replace(/[+/=]/g, "x");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function toast(text, level = "info", ms = 3500) {
  const t = h("div", {class: "toast " + level}, text);
  $("#toasts").append(t);
  setTimeout(() => t.remove(), ms);
}

/* ── persistent storage (IndexedDB holds the non-extractable CryptoKey) ── */
const DB = {
  db: null,
  async open() {
    if (this.db) return this.db;
    this.db = await new Promise((res, rej) => {
      const r = indexedDB.open("nexus-remote", 1);
      r.onupgradeneeded = () => r.result.createObjectStore("kv");
      r.onsuccess = () => res(r.result);
      r.onerror = () => rej(r.error);
    });
    return this.db;
  },
  async get(k) { const db = await this.open(); return new Promise((res, rej) => { const r = db.transaction("kv").objectStore("kv").get(k); r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); }); },
  async set(k, v) { const db = await this.open(); return new Promise((res, rej) => { const t = db.transaction("kv", "readwrite"); t.objectStore("kv").put(v, k); t.oncomplete = res; t.onerror = () => rej(t.error); }); },
  async del(k) { const db = await this.open(); return new Promise((res) => { const t = db.transaction("kv", "readwrite"); t.objectStore("kv").delete(k); t.oncomplete = res; }); },
};
const prefs = Object.assign({voice: "stream", sens: 1.6, quality: 55, fps: 8, maxw: 1280, autoclip: false, notify: true},
  JSON.parse(localStorage.getItem("nexus-prefs") || "{}"));
const savePrefs = () => localStorage.setItem("nexus-prefs", JSON.stringify(prefs));

/* ── state ── */
const S = {device: null, key: null, token: sessionStorage.getItem("nexus-token") || "", state: null,
  perms: {}, page: "home", notes: [], unread: 0, chat: [], stream: "", latency: null, connected: false,
  telemetry: null, telemetryHist: [], tasks: [], speaking: false};

/* ── auth ── */
async function fingerprint(spki) {
  const d = new Uint8Array(await crypto.subtle.digest("SHA-256", spki));
  const hex = [...d].map((x) => x.toString(16).padStart(2, "0")).join("").toUpperCase().slice(0, 24);
  return hex.match(/.{4}/g).join(":");
}
async function signIn() {
  if (!S.device || !S.key) throw new Error("not paired");
  const c = await fetch("/api/auth/challenge", {method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({device_id: S.device.id})}).then((r) => r.json());
  const msg = new TextEncoder().encode(`NEXUS-REMOTE-AUTH|v1|${S.device.id}|${c.nonce}`);
  const sig = await crypto.subtle.sign({name: "ECDSA", hash: "SHA-256"}, S.key, msg);
  const r = await fetch("/api/auth/session", {method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({device_id: S.device.id, nonce: c.nonce, signature: b64(sig)})});
  const j = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(j.error || "sign-in failed"); e.status = r.status; throw e; }
  S.token = j.token;
  sessionStorage.setItem("nexus-token", S.token);
  return j;
}

/* ── HTTP API: auth, replay headers, confirmations, auto re-sign-in ── */
async function api(path, {method = "GET", body, raw, retry = true, headers = {}} = {}) {
  const hd = Object.assign({Authorization: `Bearer ${S.token}`}, headers);
  if (method !== "GET") { hd["X-Nexus-Nonce"] = randId(); hd["X-Nexus-Time"] = String(Date.now()); }
  if (body !== undefined && !raw) hd["Content-Type"] = "application/json";
  const r = await fetch(path, {method, headers: hd, body: raw ? body : body !== undefined ? JSON.stringify(body) : undefined});
  if (r.status === 401 && retry) {
    try { await signIn(); } catch (e) { if (e.status === 401) { unpaired(); throw notPaired(); } throw e; }
    return api(path, {method, body, raw, retry: false, headers});
  }
  const j = await r.json().catch(() => ({}));
  if (r.status === 428 && j.confirm_required) {
    if (await confirmBox(j.summary || "Are you sure?")) return api(path, {method, body: Object.assign({}, body, {confirm_id: j.confirm_id}), retry});
    const e = new Error("cancelled"); e.cancelled = true; throw e;
  }
  if (r.status === 403 && j.error === "permission") { const e = new Error(j.message); e.permission = j.capability; throw e; }
  if (!r.ok) { const e = new Error(j.error || j.message || `error ${r.status}`); e.status = r.status; e.data = j; throw e; }
  return j;
}
const post = (path, body) => api(path, {method: "POST", body: body || {}});
function report(e) { if (!e || e.cancelled) return; toast(e.message || String(e), e.permission ? "warn" : "error"); }

function confirmBox(text, okLabel = "Confirm") {
  return new Promise((res) => {
    const m = $("#modal");
    m.replaceChildren(h("div", {class: "card"}, h("h2", {}, "Confirm"), h("p", {}, text),
      h("div", {class: "row"}, h("button", {class: "btn dim grow", onclick: () => { m.classList.add("hidden"); res(false); }}, "Cancel"),
        h("button", {class: "btn red grow", onclick: () => { m.classList.add("hidden"); res(true); }}, okLabel))));
    m.classList.remove("hidden");
  });
}
function promptBox(title, value = "") {
  return new Promise((res) => {
    const m = $("#modal");
    const inp = h("input", {value});
    m.replaceChildren(h("div", {class: "card"}, h("h2", {}, title), inp,
      h("div", {class: "row", style: "margin-top:10px"}, h("button", {class: "btn dim grow", onclick: () => { m.classList.add("hidden"); res(null); }}, "Cancel"),
        h("button", {class: "btn grow", onclick: () => { m.classList.add("hidden"); res(inp.value.trim()); }}, "OK"))));
    m.classList.remove("hidden");
    inp.focus();
  });
}

/* ── realtime WebSocket with auto-reconnect ── */
const WS = {
  ws: null, seq: 0, tries: 0, topics: {}, timer: null, pingAt: 0, handlers: {}, closedByUs: false,
  on(t, fn) { (this.handlers[t] ||= []).push(fn); },
  emit(t, m) { for (const fn of this.handlers[t] || []) try { fn(m); } catch (e) { console.error(e); } },
  send(m) { if (this.ws && this.ws.readyState === 1) { this.ws.send(JSON.stringify(Object.assign({seq: ++this.seq}, m))); return true; } return false; },
  sendBin(b) { if (this.ws && this.ws.readyState === 1 && this.ws.bufferedAmount < 256000) this.ws.send(b); },
  want(topic, on) { this.topics[topic] = on; this.send({type: "subscribe", topics: {[topic]: on}}); },
  connect() {
    if (!S.token || (this.ws && this.ws.readyState <= 1)) return;
    clearTimeout(this.timer);
    this.closedByUs = false;
    const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
    ws.binaryType = "arraybuffer";
    this.ws = ws; this.seq = 0;
    ws.onopen = () => {
      if (this.ws !== ws || !S.token || this.closedByUs) return ws.close();
      ws.send(JSON.stringify({type: "auth", token: S.token}));
    };
    ws.onmessage = (ev) => {
      if (this.ws !== ws || this.closedByUs) return;
      if (typeof ev.data !== "string") { const b = new Uint8Array(ev.data); this.emit(b[0] === 1 ? "audio" : "screen", b); return; }
      const m = JSON.parse(ev.data);
      if (m.type === "hello") {
        this.tries = 0; setConn(true);
        const t = Object.entries(this.topics).filter(([, v]) => v);
        if (t.length) this.send({type: "subscribe", topics: Object.fromEntries(t)});
        S.perms = m.permissions || S.perms;
      }
      if (m.type === "pong" && m.t) { S.latency = Math.round(performance.now() - m.t); setConn(true); }
      this.emit(m.type, m);
    };
    ws.onclose = async (ev) => {
      if (this.ws !== ws) return;
      setConn(false);
      this.emit("closed", ev);
      if (this.closedByUs) return;
      if (ev.code === 4001) { try { await signIn(); } catch (e) { if (e.status === 401) return unpaired(); } }
      if (this.ws !== ws || this.closedByUs || !S.token) return;
      this.tries++;
      $("#reconnect").classList.remove("hidden");
      $("#reconnect-n").textContent = this.tries > 1 ? ` (attempt ${this.tries})` : "";
      clearTimeout(this.timer);
      this.timer = setTimeout(() => this.connect(), Math.min(15000, 500 * 2 ** Math.min(this.tries, 5)));
    };
  },
  close() { clearTimeout(this.timer); this.closedByUs = true; try { this.ws && this.ws.close(); } catch (e) {} },
};
setInterval(() => { if (WS.send({type: "ping", t: performance.now(), rtt: S.latency})) {} }, 5000);
window.addEventListener("online", () => WS.connect());
document.addEventListener("visibilitychange", () => { if (!document.hidden) WS.connect(); });

function setConn(ok) {
  S.connected = ok;
  const c = $("#conn");
  c.classList.toggle("ok", ok && (S.latency == null || S.latency < 300));
  c.classList.toggle("warn", ok && S.latency >= 300);
  $("#conn-text").textContent = ok ? (S.latency != null ? `${S.latency} ms` : "online") : "offline";
  if (ok) $("#reconnect").classList.add("hidden");
}

/* ── audio: mic capture (16 kHz PCM16) and NEXUS voice playback (24 kHz) ── */
const Audio = {
  ctx: null, mic: null, node: null, stream: null, mode: null, level: 0, outLevel: 0, playhead: 0, sources: [],
  async context() {
    if (!this.ctx) this.ctx = new (window.AudioContext || window.webkitAudioContext)();
    if (this.ctx.state === "suspended") await this.ctx.resume();
    return this.ctx;
  },
  busy() {
    return S.speaking || S.voicePhase === "processing" || this.sources.length || window.speechSynthesis?.speaking;
  },
  async start() {
    if (this.mode || this.busy()) return;
    const id = this.pending = Symbol();
    const ctx = await this.context();
    await ctx.audioWorklet.addModule("/static/mic-worklet.js");
    const stream = await navigator.mediaDevices.getUserMedia({audio: {channelCount: 1}});
    if (this.pending !== id || this.busy()) {
      stream.getTracks().forEach(t => t.stop());
      return;
    }
    this.stream = stream;
    this.mode = "ptt";
    try {
      this.mic = ctx.createMediaStreamSource(stream);
      this.node = new AudioWorkletNode(ctx, "nexus-mic");
    } catch (err) { this.stop(); throw err; }
    const tag = 0x11;
    this.node.port.onmessage = (e) => {
      if (this.pending !== id || this.busy()) return;
      this.level = e.data.level;
      const pcm = new Uint8Array(e.data.pcm), out = new Uint8Array(pcm.length + 1);
      out[0] = tag; out.set(pcm, 1);
      WS.sendBin(out.buffer);
    };
    this.mic.connect(this.node);
  },
  stop() {
    this.pending = null;
    if (!this.mode) return;
    try { this.mic.disconnect(); this.node.disconnect(); } catch (e) {}
    this.stream.getTracks().forEach((t) => t.stop());
    this.mode = null; this.level = 0;
    document.querySelector("button.mic.live")?.classList.remove("live");
    WS.send({type: "audio_end"});
  },
  async play(bytes) {          // bytes: Uint8Array, [0]=0x01 then PCM16 LE 24 kHz
    this.stop();
    const ctx = await this.context();
    const n = (bytes.length - 1) >> 1;
    const dv = new DataView(bytes.buffer, bytes.byteOffset + 1, n * 2);
    const buf = ctx.createBuffer(1, n, 24000), ch = buf.getChannelData(0);
    let peak = 0;
    for (let i = 0; i < n; i++) { const v = dv.getInt16(i * 2, true) / 32768; ch[i] = v; if (Math.abs(v) > peak) peak = Math.abs(v); }
    this.outLevel = peak;
    const src = ctx.createBufferSource();
    src.buffer = buf; src.connect(ctx.destination);
    const now = ctx.currentTime;
    if (this.playhead < now + 0.05) this.playhead = now + 0.12;       // small jitter buffer
    src.start(this.playhead);
    this.playhead += buf.duration;
    this.sources.push(src);
    src.onended = () => { this.sources = this.sources.filter((s) => s !== src); };
  },
  flush() { for (const s of this.sources) try { s.stop(); } catch (e) {} this.sources = []; this.playhead = 0; this.outLevel = 0; },
};
WS.on("audio", (b) => { if (prefs.voice === "stream") Audio.play(b); });
WS.on("interrupt", () => { Audio.flush(); if (window.speechSynthesis) speechSynthesis.cancel(); });
function wantAudio() { WS.want("audio", prefs.voice === "stream" && (S.page === "chat" || S.page === "home" || !!Audio.mode)); }

/* ── global events ── */
WS.on("chat", (m) => {
  S.chat.push(m); S.stream = "";
  if (m.role === "assistant" && prefs.voice === "tts" && window.speechSynthesis) { Audio.stop(); speechSynthesis.speak(new SpeechSynthesisUtterance(m.text)); }
  if (S.page === "chat") Pages.chat.add(m);
});
WS.on("stream", (m) => { S.stream = m.text; if (S.page === "chat") Pages.chat.streaming(m.text); });
WS.on("state", m => {
  S.speaking = m.state === "speaking";
  S.voicePhase = m.state;
  if (S.speaking || m.state === "processing") Audio.stop();
});
WS.on("permissions", (m) => { S.perms = m.permissions; toast("Permissions changed on the desktop", "warn"); if (Pages[S.page].perm && !S.perms[Pages[S.page].perm]) go(S.page); });
WS.on("notification", (m) => {
  S.notes.unshift(m);
  if (S.page !== "notifications") { S.unread++; badge(); }
  if (!m.push || m.category === "connection") return;
  toast(`${m.title}${m.body ? " — " + m.body : ""}`, m.level === "error" ? "error" : m.level === "warn" ? "warn" : "info");
  if (document.hidden && prefs.notify && "Notification" in window && Notification.permission === "granted") {
    const opts = {body: m.body, icon: "/static/icons/icon-192.png", tag: "nexus-" + m.id};
    navigator.serviceWorker?.getRegistration().then((reg) => reg ? reg.showNotification(m.title, opts) : new Notification(m.title, opts)).catch(() => {});
  }
});
WS.on("task", (m) => { if (S.page === "agents") Pages.agents.refresh(); });
WS.on("screen_stopped", () => { if (S.page === "screen") { toast("Screen view stopped on the desktop", "warn"); Pages.screen.stopped(); } });
WS.on("error", (m) => { toast(m.capability ? `“${m.capability}” is switched off on the desktop` : m.error, "warn"); });
function badge() { const b = $("#badge"); b.textContent = S.unread; b.classList.toggle("hidden", !S.unread); }

/* ── neural reactor (canvas) ── */
function reactor(canvas, getLevel) {
  const ctx = canvas.getContext("2d");
  const dpr = devicePixelRatio || 1;
  let raf, t = 0;
  const pts = Array.from({length: 46}, (_, i) => ({a: Math.random() * 6.28, r: 40 + Math.random() * 55, s: (Math.random() - .5) * .01}));
  function frame() {
    const w = canvas.clientWidth, hh = canvas.clientHeight;
    if (canvas.width !== w * dpr) { canvas.width = w * dpr; canvas.height = hh * dpr; }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, hh);
    const cx = w / 2, cy = hh / 2, lv = Math.min(1, getLevel() * 2.2);
    t += 0.016;
    // nodes + links
    for (const p of pts) p.a += p.s + 0.002;
    ctx.lineWidth = 0.6;
    for (let i = 0; i < pts.length; i++) {
      const a = pts[i], ax = cx + Math.cos(a.a) * a.r * (1 + lv * .15), ay = cy + Math.sin(a.a) * a.r * (1 + lv * .15);
      for (let j = i + 1; j < pts.length; j++) {
        const b = pts[j], bx = cx + Math.cos(b.a) * b.r, by = cy + Math.sin(b.a) * b.r, d = Math.hypot(ax - bx, ay - by);
        if (d < 34) { ctx.strokeStyle = `rgba(80,234,255,${(1 - d / 34) * .35})`; ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke(); }
      }
      ctx.fillStyle = "rgba(80,234,255,.8)"; ctx.beginPath(); ctx.arc(ax, ay, 1.4, 0, 6.28); ctx.fill();
    }
    // rings
    for (let k = 0; k < 3; k++) {
      const r = 70 + k * 16 + Math.sin(t * 2 + k) * 2 + lv * 10;
      ctx.strokeStyle = `rgba(80,234,255,${.5 - k * .13})`; ctx.lineWidth = 1.5;
      ctx.setLineDash([8 + k * 6, 6]); ctx.lineDashOffset = (k % 2 ? 1 : -1) * t * 30;
      ctx.beginPath(); ctx.arc(cx, cy, r, 0, 6.28); ctx.stroke();
    }
    ctx.setLineDash([]);
    // core
    const g = ctx.createRadialGradient(cx, cy, 2, cx, cy, 34 + lv * 22);
    g.addColorStop(0, "rgba(220,252,255,1)"); g.addColorStop(.35, "rgba(80,234,255,.85)"); g.addColorStop(1, "rgba(80,234,255,0)");
    ctx.fillStyle = g; ctx.beginPath(); ctx.arc(cx, cy, 34 + lv * 22, 0, 6.28); ctx.fill();
    raf = requestAnimationFrame(frame);
  }
  frame();
  return () => cancelAnimationFrame(raf);
}
function waveform(canvas, getLevel) {
  const ctx = canvas.getContext("2d"), hist = new Array(64).fill(0);
  let raf;
  function frame() {
    const dpr = devicePixelRatio || 1, w = canvas.clientWidth, hh = canvas.clientHeight;
    if (canvas.width !== w * dpr) { canvas.width = w * dpr; canvas.height = hh * dpr; }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, w, hh);
    hist.push(Math.min(1, getLevel() * 2.5)); hist.shift();
    const bw = w / hist.length;
    hist.forEach((v, i) => {
      const bh = Math.max(2, v * hh);
      ctx.fillStyle = `rgba(80,234,255,${.35 + v * .65})`;
      ctx.fillRect(i * bw + 1, (hh - bh) / 2, bw - 2, bh);
    });
    raf = requestAnimationFrame(frame);
  }
  frame();
  return () => cancelAnimationFrame(raf);
}

/* ── router ── */
const Pages = {};
let cleanup = [];
function go(page, arg) {
  if (!Pages[page]) page = "home";
  for (const fn of cleanup) try { fn(); } catch (e) {}
  cleanup = [];
  S.page = page;
  document.querySelectorAll("#nav button").forEach((b) => b.classList.toggle("on", b.dataset.page === page ||
    (b.dataset.page === "more" && !["home", "chat", "screen", "pad"].includes(page))));
  $("#sheet").classList.add("hidden");
  const v = $("#view");
  v.className = Pages[page].full ? "full" : "";
  v.replaceChildren();
  const p = Pages[page];
  if (p.perm && !S.perms[p.perm]) {
    v.append(h("div", {class: "card"}, h("h2", {}, p.title), h("p", {}, `“${p.title}” is switched off.`),
      h("p", {class: "muted"}, "Turn it on in NEXUS on your computer: Setup → NEXUS REMOTE → Permissions.")));
  } else {
    try { p.render(v, arg); } catch (e) { console.error(e); v.append(h("p", {}, "Something went wrong: " + e.message)); }
  }
  wantAudio();
  if (location.hash !== "#" + page) history.replaceState(null, "", "#" + page);
}
function moreSheet() {
  const sh = $("#sheet");
  const items = [["apps", "▦", "Applications"], ["files", "🗀", "Files"], ["agents", "✦", "AI Agents"],
    ["monitor", "◔", "System"], ["notifications", "🔔", "Notifications"], ["settings", "⚙", "Settings"]];
  sh.replaceChildren(h("div", {class: "grid"}, items.map(([p, i, t]) => h("button", {class: "tile", onclick: () => go(p)}, h("i", {}, i), t,
    p === "notifications" && S.unread ? h("b", {class: "pill failed"}, S.unread) : null))));
  sh.classList.toggle("hidden");
}
document.querySelectorAll("#nav button").forEach((b) => b.addEventListener("click", () => b.dataset.page === "more" ? moreSheet() : go(b.dataset.page)));
$("#conn").addEventListener("click", () => go("settings"));
document.addEventListener("click", (e) => { const sh = $("#sheet"); if (!sh.classList.contains("hidden") && !sh.contains(e.target) && !e.target.closest("#nav")) sh.classList.add("hidden"); }, true);

/* ── pairing ── */
function unpaired() {
  WS.close();
  S.device = null; S.key = null; S.token = "";
  sessionStorage.removeItem("nexus-token");
  DB.del("device"); DB.del("key");
  showPairing("This phone is not (or no longer) paired with NEXUS.");
}
const notPaired = () => Object.assign(new Error("not paired"), {cancelled: true});
function showPairing(note) {
  $("#nav").classList.add("hidden");
  const v = $("#view"); v.className = "";
  const code = (location.hash.match(/pair=([A-Za-z0-9-]+)/) || [])[1] || "";
  const inCode = h("input", {class: "code mono", value: code, maxlength: 9, placeholder: "XXXX-XXXX", autocomplete: "off"});
  const ua = navigator.userAgent;
  const guess = /iPhone/.test(ua) ? "iPhone" : /iPad/.test(ua) ? "iPad" : /Android/.test(ua) ? ((ua.match(/Android[^;]*;\s*([^;)]+)/) || [])[1] || "Android phone").trim() : "Phone";
  const inName = h("input", {value: guess.slice(0, 40), maxlength: 40});
  const status = h("div", {class: "muted", style: "min-height:60px;margin-top:12px"}, note || "");
  const btn = h("button", {class: "btn", style: "width:100%;margin-top:12px", onclick: () => pair(inCode.value, inName.value, status, btn)}, "PAIR WITH NEXUS");
  v.replaceChildren(h("div", {class: "pair"},
    h("div", {class: "reactor-wrap"}, h("canvas", {class: "reactor", id: "pair-reactor"})),
    h("div", {class: "card"}, h("h2", {}, "Pair this phone"),
      h("p", {class: "muted"}, "On your computer open NEXUS → Setup → NEXUS REMOTE → PAIR NEW DEVICE, then scan the QR code or type the code."),
      inCode, h("div", {style: "height:8px"}), inName, btn, status),
    window.isSecureContext && crypto.subtle ? null : h("p", {class: "toast error"}, "This page is not in a secure (HTTPS) context, so pairing cannot work. Use the https:// address shown on the computer.")));
  cleanup.push(reactor($("#pair-reactor"), () => .1 + .05 * Math.sin(Date.now() / 400)));
  if (code) setTimeout(() => btn.click(), 300);
}
async function pair(code, name, status, btn) {
  btn.disabled = true;
  try {
    const kp = await crypto.subtle.generateKey({name: "ECDSA", namedCurve: "P-256"}, false, ["sign", "verify"]);
    const spki = await crypto.subtle.exportKey("spki", kp.publicKey);
    const r = await fetch("/api/pair/request", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({code: code.replace(/[^A-Za-z0-9]/g, "").toUpperCase(), name, public_key: b64(spki)})});
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || "pairing failed");
    const fp = await fingerprint(spki);
    status.replaceChildren(h("p", {}, "Waiting for approval on your computer…"), h("p", {class: "muted"}, "Check that the computer shows this fingerprint:"), h("p", {class: "fp"}, fp));
    history.replaceState(null, "", "#");
    for (let i = 0; i < 120; i++) {
      await sleep(1500);
      const st = await fetch(`/api/pair/status?id=${encodeURIComponent(j.request_id)}`).then((x) => x.json());
      if (st.state === "approved") {
        S.device = {id: st.device_id, name}; S.key = kp.privateKey;
        await DB.set("key", kp.privateKey); await DB.set("device", S.device);
        toast("Paired with NEXUS"); return boot();
      }
      if (st.state !== "pending") throw new Error(st.state === "denied" ? "The computer denied this phone." : "The request expired. Make a new code on the computer.");
    }
    throw new Error("No approval arrived. Make a new code and try again.");
  } catch (e) {
    status.replaceChildren(h("p", {style: "color:var(--red)"}, e.message));
    btn.disabled = false;
  }
}

/* ── boot ── */
async function boot() {
  try {
    S.device = await DB.get("device"); S.key = await DB.get("key");
  } catch (e) { S.device = null; }
  if (!S.device || !S.key) return showPairing();
  try {
    if (!S.token) await signIn();
    S.state = await api("/api/state");
  } catch (e) {
    if (e.status === 401 || (e.message || "").includes("not paired")) return unpaired();
    $("#view").replaceChildren(h("div", {class: "card"}, h("h2", {}, "Cannot reach NEXUS"), h("p", {}, e.message),
      h("p", {class: "muted"}, "Is the computer on, NEXUS running and remote access enabled? On mobile data you need Tailscale on."),
      h("button", {class: "btn", onclick: boot}, "TRY AGAIN")));
    setTimeout(boot, 5000);
    return;
  }
  S.perms = S.state.permissions;
  prefs.sens = prefs.sens || S.state.pointer_sensitivity;
  $("#pc-name").textContent = S.state.computer;
  $("#nav").classList.remove("hidden");
  WS.connect();
  if ("serviceWorker" in navigator && window.isSecureContext) navigator.serviceWorker.register("/sw.js").catch(() => {});
  const want = (location.hash || "").slice(1);
  go(Pages[want] ? want : "home");
}

/* ── 1. Command Center ── */
Pages.home = {
  title: "Command Center",
  render(v) {
    const state = h("div", {class: "reactor-state"}, "online");
    v.append(h("div", {class: "reactor-wrap"}, h("canvas", {class: "reactor", id: "home-reactor"}), state));
    cleanup.push(reactor($("#home-reactor"), () => Math.max(Audio.level, Audio.outLevel, S.speaking ? .25 : .05)));
    const tick = setInterval(() => { state.textContent = !S.connected ? "offline" : Audio.mode ? "listening" : S.voicePhase || "idle"; }, 300);
    cleanup.push(() => clearInterval(tick));
    const stats = h("div", {class: "grid2"});
    v.append(h("div", {class: "card"}, stats));
    const tiles = [["chat", "◉", "Talk to NEXUS"], ["screen", "▣", "Live desktop"], ["pad", "☐", "Touchpad"], ["apps", "▦", "Apps"],
      ["files", "🗀", "Files"], ["agents", "✦", "Agents"], ["monitor", "◔", "System"], ["settings", "⚙", "Settings"]];
    v.append(h("h2", {}, "Control"), h("div", {class: "grid"}, tiles.map(([p, i, t]) => h("button", {class: "tile", onclick: () => go(p)}, h("i", {}, i), t))));
    if (S.perms.apps) {
      const vol = h("input", {type: "range", min: 0, max: 100});
      vol.addEventListener("change", () => post("/api/apps/volume", {value: +vol.value}).then((r) => toast(r.message)).catch(report));
      v.append(h("h2", {}, "Media"), h("div", {class: "card"},
        h("div", {class: "row"}, ...[["previous", "⏮"], ["play_pause", "⏯"], ["next", "⏭"]].map(([a, i]) =>
          h("button", {class: "btn dim grow", onclick: () => post("/api/apps/media", {action: a}).catch(report)}, i)),
          h("button", {class: "btn dim", onclick: () => post("/api/apps/volume", {mute: true}).then((r) => toast(r.message)).catch(report)}, "🔇")),
        h("div", {class: "row", style: "margin-top:6px"}, h("span", {class: "muted"}, "Volume"), vol)));
      api("/api/apps/audio").then((a) => { if (a.volume != null) vol.value = a.volume; }).catch(() => {});
    }
    const recent = h("div", {class: "list"});
    v.append(h("h2", {}, "Recent"), h("div", {class: "card"}, recent));
    const showRecent = () => recent.replaceChildren(...(S.notes.slice(0, 4).map((n) => h("div", {class: "item"}, h("div", {class: "ico"}, "•"),
      h("div", {class: "t"}, n.title, h("div", {class: "s"}, n.body)), h("span", {class: "s"}, fmtTime(n.ts))))), S.notes.length ? "" : h("p", {class: "muted"}, "Nothing yet."));
    api("/api/notifications").then((r) => { S.notes = r.notifications; showRecent(); }).catch(() => {});
    if (S.perms.monitor) {
      const load = () => api("/api/monitor").then((m) => {
        stats.replaceChildren(gaugeEl("CPU", m.cpu.percent), gaugeEl("RAM", m.ram.percent),
          h("div", {class: "muted small"}, `Up ${fmtDur(m.uptime_s)}`), h("div", {class: "muted small"}, m.battery ? `Battery ${m.battery.percent}%${m.battery.plugged ? " ⚡" : ""}` : "Mains power"));
      }).catch(() => {});
      load(); const iv = setInterval(load, 5000); cleanup.push(() => clearInterval(iv));
    }
  },
};
function gaugeEl(label, pct, sub) {
  const p = pct == null ? null : Math.max(0, Math.min(100, pct)), r = 38, c = 2 * Math.PI * r;
  const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 92 92");
  const mk = (stroke, dash) => { const e = document.createElementNS(ns, "circle"); e.setAttribute("cx", 46); e.setAttribute("cy", 46); e.setAttribute("r", r);
    e.setAttribute("fill", "none"); e.setAttribute("stroke", stroke); e.setAttribute("stroke-width", 7); e.setAttribute("transform", "rotate(-90 46 46)");
    if (dash != null) { e.setAttribute("stroke-dasharray", `${dash} ${c}`); e.setAttribute("stroke-linecap", "round"); } return e; };
  svg.append(mk("rgba(255,255,255,.07)"), mk(p > 85 ? "#ff3355" : "#50eaff", p == null ? 0 : c * p / 100));
  return h("div", {class: "gauge"}, svg, h("div", {class: "v"}, p == null ? "n/a" : `${Math.round(p)}%`), h("div", {class: "l"}, label), sub ? h("div", {class: "muted small"}, sub) : null);
}

/* ── 2. AI conversations ── */
Pages.chat = {
  title: "AI conversations", perm: "chat", full: true,
  render(v) {
    this.list = h("div", {class: "msgs"});
    this.live = null;
    const text = h("textarea", {rows: 1, placeholder: "Message NEXUS…", enterkeyhint: "send"});
    const send = async () => {
      const t = text.value.trim(); if (!t) return;
      text.value = "";
      try { await post("/api/chat/send", {text: t}); } catch (e) { report(e); text.value = t; }
    };
    text.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } });
    const mic = h("button", {class: "mic", "aria-label": "Hold to talk"}, "🎙");
    let holding = false;
    const down = async (e) => { e.preventDefault(); if (holding || Audio.busy()) return; holding = true;
      try { await Audio.start(); if (Audio.mode) mic.classList.add("live"); wantAudio(); } catch (err) { toast("Microphone unavailable: " + err.message, "error"); } };
    const up = () => { if (!holding) return; holding = false; Audio.stop(); mic.classList.remove("live"); };
    mic.addEventListener("pointerdown", down); mic.addEventListener("pointerup", up); mic.addEventListener("pointercancel", up); mic.addEventListener("pointerleave", up);
    const voiceSel = h("select", {style: "width:auto;min-height:32px;padding:4px"},
      ...[["stream", "NEXUS voice"], ["tts", "Phone voice"], ["off", "Silent"]].map(([k, l]) => h("option", {value: k, selected: prefs.voice === k}, l)));
    voiceSel.addEventListener("change", () => { prefs.voice = voiceSel.value; savePrefs(); wantAudio(); });
    const stop = h("button", {class: "btn small red", onclick: () => { Audio.flush(); post("/api/chat/interrupt").catch(report); }}, "STOP");
    const wave = h("canvas", {class: "wave"});
    v.append(h("div", {class: "chat"},
      h("div", {class: "row", style: "padding:8px 10px;border-bottom:1px solid var(--line)"}, voiceSel, h("div", {class: "grow"}), stop,
        h("button", {class: "btn small dim", onclick: () => this.memory()}, "MEMORY")),
      this.list, h("div", {class: "composer"}, wave, h("div", {class: "row"}, text, mic,
        h("button", {class: "btn", onclick: send}, "➤")))));
    cleanup.push(waveform(wave, () => Math.max(Audio.level, Audio.outLevel)));
    cleanup.push(() => { Audio.stop(); });
    this.list.append(h("p", {class: "muted", style: "text-align:center"}, "Loading conversation…"));
    api("/api/chat/history").then((r) => {
      this.list.replaceChildren();
      const live = r.live.length ? r.live : r.stored.slice().reverse().map((x) => ({role: x.role, text: x.text, ts: Date.parse(x.ts) / 1000}));
      for (const m of live.slice(-80)) this.add(m, true);
      if (!live.length) this.list.append(h("p", {class: "muted", style: "text-align:center"}, "Say or type anything — this is the same NEXUS as on your desktop, with its memory, tools, research and agents."));
      if (S.stream) this.streaming(S.stream);
      this.list.scrollTop = 1e9;
    }).catch(report);
  },
  add(m, quiet) {
    if (!this.list || !this.list.isConnected) return;
    if (this.live && m.role === "assistant") { this.live.remove(); this.live = null; }
    const origin = m.origin === "phone" ? "📱 phone" : m.origin === "desktop" ? "🖥 desktop" : m.origin === "voice" ? "🎙 voice" : "";
    this.list.append(h("div", {class: "msg " + m.role}, m.text, h("span", {class: "o"}, [origin, fmtTime(m.ts)].filter(Boolean).join(" · "))));
    this.list.scrollTop = 1e9;
  },
  streaming(t) {
    if (!this.list || !this.list.isConnected) return;
    if (!this.live) { this.live = h("div", {class: "msg assistant stream"}); this.list.append(this.live); }
    this.live.textContent = t;
    this.list.scrollTop = 1e9;
  },
  async memory() {
    const sh = $("#sheet");
    const q = h("input", {placeholder: "Search what NEXUS remembers"}), out = h("div", {class: "list"});
    const load = () => api(`/api/memory?q=${encodeURIComponent(q.value)}`).then((r) => out.replaceChildren(...r.entries.slice(0, 80).map((e) =>
      h("div", {class: "item"}, h("div", {class: "t"}, e.key, h("div", {class: "s"}, e.value)), h("span", {class: "pill"}, e.category))))).catch(report);
    q.addEventListener("input", () => { clearTimeout(q.t); q.t = setTimeout(load, 300); });
    sh.replaceChildren(h("h2", {}, "Persistent memory"), q, out);
    sh.classList.remove("hidden"); load();
  },
};

/* ── 3. Remote desktop ── */
Pages.screen = {
  title: "Remote desktop", perm: "screen", full: true,
  render(v) {
    const wrap = h("div", {class: "desk"});
    const cv = h("canvas"), ctx = cv.getContext("2d");
    const cur = h("div", {class: "cursor-dot hidden"});
    const empty = h("div", {class: "empty"}, "Starting screen view…");
    const stats = h("div", {class: "stats"}, "");
    let control = false, zoom = 1, ox = 0, oy = 0, frame = null, fps = 0, frames = 0, bytes = 0, lastStat = performance.now();
    const modeBtn = h("button", {class: "btn small", onclick: () => { control = !control; modeBtn.textContent = control ? "✋ CONTROL" : "👁 VIEW"; modeBtn.classList.toggle("on", control); }}, "👁 VIEW");
    const monSel = h("select", {style: "width:auto;min-height:32px;padding:4px"});
    const q = h("select", {style: "width:auto;min-height:32px;padding:4px"}, ...[[30, "Low"], [55, "Medium"], [75, "High"]].map(([k, l]) => h("option", {value: k, selected: +prefs.quality === k}, l)));
    const f = h("select", {style: "width:auto;min-height:32px;padding:4px"}, ...[[4, "4 fps"], [8, "8 fps"], [15, "15 fps"], [24, "24 fps"]].map(([k, l]) => h("option", {value: k, selected: +prefs.fps === k}, l)));
    const cfg = () => WS.send({type: "screen_config", monitor: +monSel.value || 1, fps: +f.value, quality: +q.value, max_width: Math.min(2560, Math.round(screen.width * devicePixelRatio * 1.2))});
    [q, f].forEach((s) => s.addEventListener("change", () => { prefs.quality = +q.value; prefs.fps = +f.value; savePrefs(); cfg(); }));
    monSel.addEventListener("change", cfg);
    const full = h("button", {class: "btn small dim", onclick: () => (document.fullscreenElement ? document.exitFullscreen() : wrap.requestFullscreen?.()).catch?.(() => {})}, "⛶");
    const kbd = h("input", {style: "position:absolute;opacity:0;width:1px;height:1px;left:-10px", autocapitalize: "off", autocomplete: "off"});
    kbd.addEventListener("input", () => { if (kbd.value) { WS.send({type: "text", text: kbd.value}); kbd.value = ""; } });
    kbd.addEventListener("keydown", (e) => { const k = {Backspace: "backspace", Enter: "enter", Tab: "tab", Escape: "esc"}[e.key]; if (k) { e.preventDefault(); WS.send({type: "key", key: k}); } });
    const inspect = h("button", {class: "btn small", onclick: async () => {
      const sh = $("#sheet"), output = h("pre", {style:"white-space:pre-wrap;overflow-wrap:anywhere"});
      const label = h("input", {placeholder:"Exact control name"});
      const query = (action, caption) => h("button", {class:"btn dim small", onclick: async () => {
        output.textContent = "Checking…";
        try {
          const r = await post("/api/screen/observe", {action, label:label.value});
          output.textContent = r.status + "\n" + r.text;
        } catch (err) { output.textContent = err.message; }
      }}, caption);
      sh.replaceChildren(h("h2", {}, "Omnivision"), label, h("div", {class:"row"},
        query("read","Read"),query("point","What is this?"),query("ocr","OCR"),query("highlight","Highlight")), output);
      sh.classList.remove("hidden");
    }}, "◉");
    inspect.title = "Omnivision";
    wrap.append(cv, cur, empty, stats, kbd, h("div", {class: "hud"}, modeBtn, inspect, monSel, q, f,
      h("button", {class: "btn small dim", onclick: () => kbd.focus()}, "⌨"), full,
      h("button", {class: "btn small dim", onclick: () => { zoom = 1; layout(); }}, "1:1")));
    v.append(wrap);
    const layout = () => {
      if (!frame) return;
      const W = wrap.clientWidth, H = wrap.clientHeight, base = Math.min(W / frame.iw, H / frame.ih);
      const s = base * zoom;
      const maxX = Math.max(0, frame.iw * s - W), maxY = Math.max(0, frame.ih * s - H);
      ox = Math.min(Math.max(ox, -maxX), 0); oy = Math.min(Math.max(oy, -maxY), 0);
      const cx = frame.iw * s < W ? (W - frame.iw * s) / 2 : ox, cy = frame.ih * s < H ? (H - frame.ih * s) / 2 : oy;
      cv.style.transform = `translate(${cx}px,${cy}px) scale(${s})`;
      this.geom = {cx, cy, s};
      if (frame.cx != null) { cur.classList.remove("hidden"); cur.style.left = `${cx + (frame.cx - frame.left) / frame.w * frame.iw * s}px`; cur.style.top = `${cy + (frame.cy - frame.top) / frame.h * frame.ih * s}px`; }
    };
    const onScreen = async (b) => {
      const hl = (b[1] << 8) | b[2];
      const hdr = JSON.parse(new TextDecoder().decode(b.subarray(3, 3 + hl)));
      if (hdr.kind === "cursor") { if (frame) { frame.cx = hdr.cx; frame.cy = hdr.cy; layout(); } return; }
      const img = await createImageBitmap(new Blob([b.subarray(3 + hl)], {type: "image/jpeg"}));
      WS.send({type: "screen_ack", frame: hdr.seq});
      if (cv.width !== img.width || cv.height !== img.height) { cv.width = img.width; cv.height = img.height; }
      ctx.drawImage(img, 0, 0); img.close?.();
      frame = hdr; empty.classList.add("hidden"); layout();
      frames++; bytes += b.length;
      const now = performance.now();
      if (now - lastStat > 1000) { fps = frames * 1000 / (now - lastStat); stats.textContent = `${fps.toFixed(1)} fps · ${fmtBytes(bytes * 1000 / (now - lastStat))}/s · q${hdr.q} · ${S.latency ?? "–"} ms`; frames = 0; bytes = 0; lastStat = now; }
    };
    WS.on("screen", onScreen);
    cleanup.push(() => { WS.handlers.screen = (WS.handlers.screen || []).filter((x) => x !== onScreen); WS.want("screen", false); });
    // gestures: pinch zoom + pan (view), tap/drag to click (control)
    const pts = new Map(); let pinch = null, panStart = null, moved = false, downAt = 0, lp = null, dragging = false;
    const norm = (x, y) => { const r = wrap.getBoundingClientRect(), g = this.geom; return [(x - r.left - g.cx) / (frame.iw * g.s), (y - r.top - g.cy) / (frame.ih * g.s)]; };
    wrap.addEventListener("pointerdown", (e) => {
      if (e.target.closest(".hud")) return;
      wrap.setPointerCapture(e.pointerId); pts.set(e.pointerId, [e.clientX, e.clientY]); moved = false; downAt = Date.now();
      if (pts.size === 2) { const [a, b] = [...pts.values()]; pinch = {d: Math.hypot(a[0] - b[0], a[1] - b[1]), z: zoom}; clearTimeout(lp); }
      else { panStart = [e.clientX, e.clientY, ox, oy];
        if (control && frame) lp = setTimeout(() => { const [nx, ny] = norm(e.clientX, e.clientY); WS.send({type: "mouse", op: "abs", nx, ny, button: "right", action: "click"}); navigator.vibrate?.(20); moved = true; }, 550); }
    });
    wrap.addEventListener("pointermove", (e) => {
      if (!pts.has(e.pointerId)) return;
      pts.set(e.pointerId, [e.clientX, e.clientY]);
      if (pinch && pts.size === 2) { const [a, b] = [...pts.values()]; zoom = Math.max(1, Math.min(6, pinch.z * Math.hypot(a[0] - b[0], a[1] - b[1]) / pinch.d)); layout(); moved = true; return; }
      if (!panStart) return;
      const dx = e.clientX - panStart[0], dy = e.clientY - panStart[1];
      if (Math.hypot(dx, dy) > 8) { moved = true; clearTimeout(lp); }
      if (control && frame && moved && zoom === 1) {       // drag on the desktop
        const [nx, ny] = norm(e.clientX, e.clientY);
        if (!dragging) { const [sx, sy] = norm(panStart[0], panStart[1]); WS.send({type: "mouse", op: "abs", nx: sx, ny: sy, button: "left", action: "down"}); dragging = true; }
        WS.send({type: "mouse", op: "abs", nx, ny});
      } else { ox = panStart[2] + dx; oy = panStart[3] + dy; layout(); }
    });
    const end = (e) => {
      clearTimeout(lp);
      if (dragging) { WS.send({type: "mouse", op: "button", button: "left", action: "up"}); dragging = false; }
      else if (control && frame && !moved && pts.size === 1 && Date.now() - downAt < 500) { const [nx, ny] = norm(e.clientX, e.clientY); WS.send({type: "mouse", op: "abs", nx, ny, button: "left", action: "click"}); }
      pts.delete(e.pointerId); if (pts.size < 2) pinch = null; if (!pts.size) panStart = null;
    };
    wrap.addEventListener("pointerup", end); wrap.addEventListener("pointercancel", end);
    wrap.addEventListener("dblclick", (e) => { if (control && frame) { const [nx, ny] = norm(e.clientX, e.clientY); WS.send({type: "mouse", op: "abs", nx, ny, button: "left", action: "double"}); } });
    window.addEventListener("resize", layout); cleanup.push(() => window.removeEventListener("resize", layout));
    api("/api/screen/monitors").then((r) => {
      monSel.replaceChildren(...r.monitors.map((m) => h("option", {value: m.index}, `Screen ${m.index}${m.primary ? " ★" : ""} ${m.width}×${m.height}`)));
      if (!r.monitors.length) monSel.append(h("option", {value: 1}, "Screen 1"));
      cfg(); WS.want("screen", true);
    }).catch((e) => { empty.textContent = e.message; });
    this.stopped = () => { empty.textContent = "Screen view was stopped on the computer."; empty.classList.remove("hidden"); WS.topics.screen = false; };
  },
};

/* ── 4. Wireless touchpad & keyboard ── */
Pages.pad = {
  title: "Touchpad", perm: "input",
  render(v) {
    const pad = h("div", {class: "pad"}, "1 finger: move · tap: click · 2-finger tap: right-click · 2 fingers: scroll · double-tap & hold: drag");
    const pts = new Map(); let last = null, t0 = 0, maxPts = 0, moved = 0, lastTap = 0, dragging = false, acc = [0, 0], scrollAcc = [0, 0], raf = null;
    const flush = () => { raf = null; if (acc[0] || acc[1]) { WS.send({type: "mouse", op: "move", dx: acc[0], dy: acc[1], sens: prefs.sens}); acc = [0, 0]; }
      if (Math.abs(scrollAcc[1]) >= 1 || Math.abs(scrollAcc[0]) >= 1) { WS.send({type: "mouse", op: "scroll", dy: Math.round(scrollAcc[1]), dx: Math.round(scrollAcc[0])}); scrollAcc = [0, 0]; } };
    const queue = () => { if (!raf) raf = requestAnimationFrame(flush); };
    pad.addEventListener("pointerdown", (e) => {
      pad.setPointerCapture(e.pointerId); pad.classList.add("active");
      pts.set(e.pointerId, [e.clientX, e.clientY]);
      if (pts.size === 1) { t0 = Date.now(); maxPts = 1; moved = 0;
        if (t0 - lastTap < 300) { dragging = true; WS.send({type: "mouse", op: "button", button: "left", action: "down"}); navigator.vibrate?.(15); } }
      maxPts = Math.max(maxPts, pts.size); last = centroid();
    });
    const centroid = () => { let x = 0, y = 0; for (const [a, b] of pts.values()) { x += a; y += b; } return [x / pts.size, y / pts.size]; };
    pad.addEventListener("pointermove", (e) => {
      if (!pts.has(e.pointerId)) return;
      pts.set(e.pointerId, [e.clientX, e.clientY]);
      const c = centroid(), dx = c[0] - last[0], dy = c[1] - last[1]; last = c;
      moved += Math.abs(dx) + Math.abs(dy);
      if (pts.size >= 2) { scrollAcc[1] += -dy * 4; scrollAcc[0] += dx * 4; }
      else { acc[0] += dx; acc[1] += dy; }
      queue();
    });
    const up = (e) => {
      if (!pts.has(e.pointerId)) return;
      pts.delete(e.pointerId);
      if (pts.size) { last = centroid(); return; }
      pad.classList.remove("active");
      const quick = Date.now() - t0 < 250 && moved < 12;
      if (dragging) { WS.send({type: "mouse", op: "button", button: "left", action: "up"}); dragging = false; }
      else if (quick && maxPts >= 2) WS.send({type: "mouse", op: "button", button: "right", action: "click"});
      else if (quick) { WS.send({type: "mouse", op: "button", button: "left", action: "click"}); lastTap = Date.now(); }
    };
    pad.addEventListener("pointerup", up); pad.addEventListener("pointercancel", up);
    cleanup.push(() => { if (dragging) WS.send({type: "mouse", op: "button", button: "left", action: "up"}); WS.send({type: "release"}); });
    const btn = (label, fn, cls = "btn dim") => h("button", {class: cls, onclick: fn}, label);
    const key = (k, label) => btn(label || k.toUpperCase(), () => WS.send({type: "key", key: k}));
    const mods = {ctrl: false, alt: false, shift: false, win: false};
    const modBtns = Object.keys(mods).map((m) => { const b = btn(m.toUpperCase(), () => { mods[m] = !mods[m]; b.classList.toggle("on", mods[m]); }); return b; });
    const combo = (keys) => { WS.send({type: "combo", keys}); };
    const sendKey = (k) => { const held = Object.keys(mods).filter((m) => mods[m]);
      if (held.length) { combo([...held, k]); Object.keys(mods).forEach((m) => (mods[m] = false)); modBtns.forEach((b) => b.classList.remove("on")); } else WS.send({type: "key", key: k}); };
    const text = h("input", {placeholder: "Type here — goes straight to the computer", autocapitalize: "off", autocomplete: "off", spellcheck: "false"});
    text.addEventListener("input", () => { const t = text.value; if (!t) return;
      if (Object.values(mods).some(Boolean) && t.length === 1 && /[a-z0-9]/i.test(t)) sendKey(t.toLowerCase()); else WS.send({type: "text", text: t}); text.value = ""; });
    text.addEventListener("keydown", (e) => { const k = {Backspace: "backspace", Enter: "enter", Tab: "tab", Escape: "esc", ArrowLeft: "left", ArrowRight: "right", ArrowUp: "up", ArrowDown: "down", Delete: "delete"}[e.key];
      if (k) { e.preventDefault(); sendKey(k); } });
    const sens = h("input", {type: "range", min: .4, max: 5, step: .1, value: prefs.sens});
    sens.addEventListener("input", () => { prefs.sens = +sens.value; savePrefs(); });
    v.append(pad,
      h("div", {class: "row", style: "margin:8px 0"}, btn("LEFT", () => WS.send({type: "mouse", op: "button", button: "left", action: "click"}), "btn grow"),
        btn("MIDDLE", () => WS.send({type: "mouse", op: "button", button: "middle", action: "click"}), "btn dim"),
        btn("RIGHT", () => WS.send({type: "mouse", op: "button", button: "right", action: "click"}), "btn grow")),
      h("div", {class: "row"}, h("span", {class: "muted small"}, "Speed"), sens),
      h("h2", {}, "Keyboard"), text,
      h("div", {class: "keys", style: "margin-top:8px"}, ...modBtns, key("esc"), key("tab"),
        ...["left", "up", "down", "right"].map((k) => btn({left: "←", up: "↑", down: "↓", right: "→"}[k], () => sendKey(k))),
        btn("⌫", () => sendKey("backspace")), btn("⏎", () => sendKey("enter")),
        key("home"), key("end"), key("pageup", "PGUP"), key("pagedown", "PGDN"), key("delete", "DEL"), key("printscreen", "PRTSC")),
      h("h2", {}, "Shortcuts"),
      h("div", {class: "grid"}, ...[["Copy", ["ctrl", "c"]], ["Paste", ["ctrl", "v"]], ["Cut", ["ctrl", "x"]], ["Undo", ["ctrl", "z"]], ["Select all", ["ctrl", "a"]],
        ["Save", ["ctrl", "s"]], ["Switch app", ["alt", "tab"]], ["Desktop", ["win", "d"]], ["Task Mgr", ["ctrl", "shift", "esc"]], ["Close win", ["alt", "f4"]],
        ["New tab", ["ctrl", "t"]], ["Close tab", ["ctrl", "w"]], ["Find", ["ctrl", "f"]], ["Explorer", ["win", "e"]], ["Snip", ["win", "shift", "s"]], ["Lock", ["win", "l"]]].map(([l, k]) =>
        h("button", {class: "tile", onclick: () => combo(k)}, l, h("span", {class: "muted small"}, k.join("+").toUpperCase())))),
      h("h2", {}, "Function & media keys"),
      h("div", {class: "keys"}, ...Array.from({length: 12}, (_, i) => key(`f${i + 1}`)),
        key("mediaprev", "⏮"), key("mediaplaypause", "⏯"), key("medianext", "⏭"), key("volumedown", "🔉"), key("volumeup", "🔊"), key("volumemute", "🔇")));
  },
};

/* ── 5. Applications ── */
Pages.apps = {
  title: "Applications", perm: "apps",
  render(v) {
    const act = (p, b) => post(p, b).then((r) => toast((r.verified ? "✓ " : "") + r.message)).catch((e) => report(e.data && e.data.message ? new Error(e.data.message) : e));
    const running = h("div", {class: "list"}, h("p", {class: "muted"}, "Loading…"));
    const loadRunning = () => api("/api/apps/running").then((r) => running.replaceChildren(...r.windows.map((w) =>
      h("div", {class: "item"}, h("div", {class: "ico"}, (w.app || "?")[0]),
        h("div", {class: "t", onclick: () => act("/api/apps/window", {action: "focus", app: w.app})}, w.app, h("div", {class: "s"}, (w.minimized ? "minimized · " : "") + w.title)),
        h("button", {class: "btn small dim", onclick: () => act("/api/apps/window", {action: "minimize", app: w.app})}, "—"),
        h("button", {class: "btn small dim", onclick: () => act("/api/apps/window", {action: "maximize", app: w.app})}, "▢"),
        h("button", {class: "btn small red", onclick: async () => { await act("/api/apps/close", {app: w.app}); loadRunning(); }}, "✕"))),
      r.windows.length ? "" : h("p", {class: "muted"}, "No open windows."))).catch(report);
    const q = h("input", {placeholder: "Search installed apps"}), installed = h("div", {class: "list"});
    const loadInstalled = () => api(`/api/apps/installed?q=${encodeURIComponent(q.value)}`).then((r) => installed.replaceChildren(...r.apps.slice(0, 60).map((a) =>
      h("div", {class: "item"}, h("div", {class: "t"}, a.name), h("button", {class: "btn small", onclick: () => act("/api/apps/launch", {name: a.name}).then(loadRunning)}, "OPEN"))))).catch(report);
    q.addEventListener("input", () => { clearTimeout(q.t); q.t = setTimeout(loadInstalled, 300); });
    const url = h("input", {placeholder: "Website, e.g. youtube.com", inputmode: "url"});
    const vol = h("input", {type: "range", min: 0, max: 100}), bri = h("input", {type: "range", min: 0, max: 100});
    vol.addEventListener("change", () => act("/api/apps/volume", {value: +vol.value}));
    bri.addEventListener("change", () => act("/api/apps/brightness", {value: +bri.value}));
    const projects = h("div", {class: "list"}), flows = h("div", {class: "list"});
    v.append(h("h2", {}, "Open windows"), h("div", {class: "card"}, running, h("button", {class: "btn small dim", onclick: loadRunning}, "↻ REFRESH")),
      h("h2", {}, "Launch"), h("div", {class: "card"}, q, installed),
      h("h2", {}, "Website"), h("div", {class: "card row"}, url, h("button", {class: "btn", onclick: () => act("/api/apps/url", {url: url.value})}, "GO")),
      h("h2", {}, "Media, volume, brightness"), h("div", {class: "card"},
        h("div", {class: "row"}, ...[["previous", "⏮"], ["play_pause", "⏯"], ["next", "⏭"], ["stop", "⏹"]].map(([a, i]) => h("button", {class: "btn dim grow", onclick: () => act("/api/apps/media", {action: a})}, i))),
        h("div", {class: "row", style: "margin-top:8px"}, h("span", {class: "muted small", style: "width:80px"}, "Volume"), vol, h("button", {class: "btn small dim", onclick: () => act("/api/apps/volume", {mute: true})}, "🔇"), h("button", {class: "btn small dim", onclick: () => act("/api/apps/volume", {mute: false})}, "🔊")),
        h("div", {class: "row"}, h("span", {class: "muted small", style: "width:80px"}, "Brightness"), bri)),
      h("h2", {}, "Programming projects"), h("div", {class: "card"}, projects),
      h("h2", {}, "Routines & workflows"), h("div", {class: "card"}, flows,
        h("p", {class: "muted small"}, "Anything else — “open my project and run the tests”, “set up my work layout” — ask NEXUS in the conversation.")));
    loadRunning(); loadInstalled();
    api("/api/apps/audio").then((a) => { if (a.volume != null) vol.value = a.volume; if (a.brightness != null) bri.value = a.brightness; else bri.disabled = true; }).catch(() => {});
    api("/api/projects").then((r) => projects.replaceChildren(...r.projects.map((p) => h("div", {class: "item"}, h("div", {class: "ico"}, "</>"),
      h("div", {class: "t"}, p.name, h("div", {class: "s"}, p.path)), h("button", {class: "btn small", onclick: () => act("/api/projects/open", {path: p.path})}, "OPEN"))),
      r.projects.length ? "" : h("p", {class: "muted"}, "No projects found. Add project folders on the desktop (NEXUS Remote → Folders & options)."))).catch(() => {});
    api("/api/workflows").then((r) => flows.replaceChildren(...r.workflows.map((w) => h("div", {class: "item"}, h("div", {class: "t"}, w.name, h("div", {class: "s"}, w.describe)),
      h("button", {class: "btn small", onclick: () => act("/api/workflows/run", {id: w.id})}, "RUN"))), r.workflows.length ? "" : h("p", {class: "muted"}, "No routines yet."))).catch(() => {});
  },
};

/* ── 6. File manager ── */
Pages.files = {
  title: "Files", perm: "files",
  render(v) {
    const st = this.st ||= {root: 0, path: "", pick: null};
    const crumbs = h("div", {class: "crumbs"}), list = h("div", {class: "list"}), xfers = h("div", {class: "list"});
    const rootSel = h("select", {});
    const search = h("input", {placeholder: "Search this folder"});
    const upl = h("input", {type: "file", multiple: true, class: "hidden"});
    const pickBar = h("div", {class: "card hidden"});
    const load = () => {
      crumbs.replaceChildren(h("span", {onclick: () => { st.path = ""; load(); }}, rootSel.selectedOptions[0]?.textContent || "Root"),
        ...st.path.split("/").filter(Boolean).map((p, i, a) => [" › ", h("span", {onclick: () => { st.path = a.slice(0, i + 1).join("/"); load(); }}, p)]).flat());
      list.replaceChildren(h("p", {class: "muted"}, "Loading…"));
      api(`/api/files/list?root=${st.root}&path=${encodeURIComponent(st.path)}`).then((r) => show(r.entries)).catch((e) => { list.replaceChildren(h("p", {class: "muted"}, e.message)); });
      if (st.pick) pickBar.replaceChildren(h("div", {class: "row"}, h("div", {class: "t grow"}, `${st.pick.op === "move" ? "Move" : "Copy"} “${st.pick.name}” here?`),
        h("button", {class: "btn small dim", onclick: () => { st.pick = null; pickBar.classList.add("hidden"); }}, "Cancel"),
        h("button", {class: "btn small", onclick: () => doPick()}, st.pick.op.toUpperCase() + " HERE")));
      pickBar.classList.toggle("hidden", !st.pick);
    };
    const show = (entries) => list.replaceChildren(...(st.path ? [h("div", {class: "item", onclick: () => { st.path = st.path.split("/").slice(0, -1).join("/"); load(); }}, h("div", {class: "ico"}, "↰"), h("div", {class: "t"}, ".."))] : []),
      ...entries.map((e) => h("div", {class: "item", onclick: () => e.dir ? (st.path = e.path, load()) : menu(e)},
        h("div", {class: "ico"}, e.dir ? "🗀" : "🗎"), h("div", {class: "t"}, e.name, h("div", {class: "s"}, e.dir ? "folder" : `${fmtBytes(e.size)} · ${new Date(e.mtime * 1000).toLocaleDateString()}`)),
        h("button", {class: "btn small dim", onclick: (ev) => { ev.stopPropagation(); menu(e); }}, "⋯"))),
      entries.length ? "" : h("p", {class: "muted"}, "Empty folder."));
    const download = async (e) => {
      try { const {ticket} = await post("/api/files/ticket", {root: st.root, path: e.path});
        const a = h("a", {href: `/api/files/download?ticket=${encodeURIComponent(ticket)}`, download: e.name}); document.body.append(a); a.click(); a.remove();
        setTimeout(loadX, 800); } catch (err) { report(err); }
    };
    const menu = (e) => {
      const sh = $("#sheet");
      const b = (label, fn, cls = "btn dim") => h("button", {class: cls, style: "width:100%;margin-bottom:6px", onclick: async () => { sh.classList.add("hidden"); try { await fn(); } catch (err) { report(err); } load(); }}, label);
      sh.replaceChildren(h("h2", {}, e.name), h("p", {class: "muted small"}, e.dir ? "Folder" : fmtBytes(e.size)),
        b("Open on the computer", () => post("/api/files/open", {root: st.root, path: e.path}).then((r) => toast(r.message))),
        e.dir ? null : b("Download to this phone", () => download(e), "btn"),
        b("Rename", async () => { const n = await promptBox("New name", e.name); if (n) await post("/api/files/rename", {root: st.root, path: e.path, name: n}); }),
        b("Copy to…", () => { st.pick = {op: "copy", root: st.root, path: e.path, name: e.name}; toast("Open the destination folder, then tap COPY HERE"); }),
        b("Move to…", () => { st.pick = {op: "move", root: st.root, path: e.path, name: e.name}; toast("Open the destination folder, then tap MOVE HERE"); }),
        b("Move to Recycle Bin", () => post("/api/files/delete", {root: st.root, path: e.path}).then((r) => toast(r.message)), "btn red"));
      sh.classList.remove("hidden");
    };
    const doPick = async () => {
      const p = st.pick; st.pick = null;
      try { await post("/api/files/transfer", {op: p.op, src_root: p.root, src_path: p.path, dst_root: st.root, dst_path: st.path}); toast(`${p.op === "move" ? "Moved" : "Copied"} ${p.name}`); } catch (e) { report(e); }
      load(); loadX();
    };
    upl.addEventListener("change", () => { for (const f of upl.files) upload(f); upl.value = ""; });
    const upload = (file) => {
      const row = h("div", {class: "item"}), bar = h("div", {class: "bar grow"}, h("b", {style: "width:0"})), txt = h("span", {class: "s"}, "0%");
      const x = new XMLHttpRequest();
      row.append(h("div", {class: "t grow"}, file.name, bar), txt, h("button", {class: "btn small red", onclick: () => x.abort()}, "✕"));
      xfers.prepend(row);
      x.open("POST", `/api/files/upload?root=${st.root}&path=${encodeURIComponent(st.path)}&name=${encodeURIComponent(file.name)}`);
      x.setRequestHeader("Authorization", `Bearer ${S.token}`); x.setRequestHeader("X-Nexus-Nonce", randId()); x.setRequestHeader("X-Nexus-Time", String(Date.now()));
      x.upload.onprogress = (e) => { if (e.lengthComputable) { const p = Math.round(e.loaded / e.total * 100); bar.firstChild.style.width = p + "%"; txt.textContent = p + "%"; } };
      x.onload = () => { const ok = x.status === 200; txt.textContent = ok ? "✓" : (JSON.parse(x.responseText || "{}").error || "failed"); if (ok) load(); };
      x.onerror = () => { txt.textContent = "failed"; };
      x.onabort = () => { txt.textContent = "cancelled"; };
      x.send(file);
    };
    const loadX = () => api("/api/transfers").then((r) => { const active = r.transfers.filter((t) => t.state === "running");
      if (active.length) setTimeout(loadX, 1000);
      xfersSrv.replaceChildren(...r.transfers.slice(0, 8).map((t) => h("div", {class: "item"}, h("div", {class: "t"}, `${t.kind}: ${t.name}`,
        h("div", {class: "bar"}, h("b", {style: `width:${t.total ? Math.round(t.done / t.total * 100) : t.state === "done" ? 100 : 0}%`}))),
        h("span", {class: "pill " + (t.state === "running" ? "running" : t.state)}, t.state),
        t.state === "running" ? h("button", {class: "btn small red", onclick: () => post(`/api/transfers/${t.id}/cancel`).then(loadX)}, "✕") : null)));
    }).catch(() => {});
    const xfersSrv = h("div", {class: "list"});
    search.addEventListener("keydown", (e) => { if (e.key === "Enter" && search.value.trim().length >= 2)
      api(`/api/files/search?root=${st.root}&path=${encodeURIComponent(st.path)}&q=${encodeURIComponent(search.value.trim())}`).then((r) => show(r.results)).catch(report); });
    rootSel.addEventListener("change", () => { st.root = +rootSel.value; st.path = ""; load(); });
    v.append(h("div", {class: "row"}, rootSel, h("button", {class: "btn small dim", onclick: async () => { const n = await promptBox("New folder name"); if (n) post("/api/files/mkdir", {root: st.root, path: st.path, name: n}).then(load).catch(report); }}, "+🗀"),
      h("button", {class: "btn small", onclick: () => upl.click()}, "⇪ UPLOAD")), upl,
      h("div", {style: "height:8px"}), search, crumbs, pickBar, h("div", {class: "card"}, list), h("h2", {}, "Transfers"), h("div", {class: "card"}, xfers, xfersSrv));
    api("/api/files/roots").then((r) => { rootSel.replaceChildren(...r.roots.map((x) => h("option", {value: x.id, selected: x.id === st.root}, x.name)));
      if (!r.roots.length) list.replaceChildren(h("p", {class: "muted"}, "No folders are shared. Add some on the desktop (NEXUS Remote → Folders & options).")); else load(); }).catch(report);
    loadX();
  },
};

/* ── 7. AI agents ── */
Pages.agents = {
  title: "AI agents", perm: "agents",
  render(v) {
    const text = h("textarea", {rows: 3, placeholder: "e.g. Research solid-state batteries and prepare a report on my desktop"});
    const agent = h("select", {}, h("option", {value: "auto"}, "Choose automatically"));
    this.lists = h("div", {});
    v.append(h("h2", {}, "New task"), h("div", {class: "card"}, text, h("div", {class: "row", style: "margin-top:8px"}, agent,
      h("button", {class: "btn", onclick: () => post("/api/tasks", {text: text.value, agent: agent.value}).then((t) => { text.value = ""; toast(`Queued: ${t.title}`); this.refresh(); }).catch(report)}, "START"))),
      h("p", {class: "muted small"}, "Tasks run on the computer and keep going if this phone disconnects, as long as NEXUS is running."), this.lists);
    api("/api/agents").then((r) => { agent.append(...r.agents.map((a) => h("option", {value: a.name}, a.name))); this.show(r.tasks); }).catch(report);
    const iv = setInterval(() => this.refresh(), 4000); cleanup.push(() => clearInterval(iv));
  },
  refresh() { api("/api/agents").then((r) => this.show(r.tasks)).catch(() => {}); },
  show(tasks) {
    if (!this.lists || !this.lists.isConnected) return;
    const groups = [["Running", ["running", "waiting_quota"]], ["Queued", ["queued", "scheduled", "paused"]], ["Completed", ["done"]], ["Failed / cancelled", ["failed", "cancelled"]]];
    this.lists.replaceChildren(...groups.map(([label, sts]) => { const rows = tasks.filter((t) => sts.includes(t.status)); if (!rows.length) return null;
      return [h("h2", {}, `${label} (${rows.length})`), h("div", {class: "card list"}, ...rows.map((t) => h("div", {class: "item", onclick: () => this.detail(t.id)},
        h("div", {class: "t"}, t.title, h("div", {class: "s"}, `${t.agent} · ${fmtTime(t.created)} · ${t.phase ? t.phase+" · "+t.completed+" verified · "+t.remaining+" left" : "budget "+t.rounds[0]+"/"+t.rounds[1]+" rounds"}`),
          t.phase && ["running", "queued"].includes(t.status) ? h("div", {class: "bar"}, h("b", {style: `width:${Math.round(t.progress * 100)}%`})) : null),
        h("span", {class: "pill " + t.status}, t.status))))]; }).flat().filter(Boolean),
      tasks.length ? "" : h("p", {class: "muted"}, "No tasks yet."));
  },
  async detail(id) {
    const t = await api(`/api/tasks/${id}`).catch(report); if (!t) return;
    const sh = $("#sheet");
    const ctl = (a, label, cls = "btn dim small") => h("button", {class: cls, onclick: () => post(`/api/tasks/${id}/${a}`).then((r) => { toast(r.ok ? "Done" : "Not possible now"); sh.classList.add("hidden"); this.refresh(); }).catch(report)}, label);
    const active = ["running", "queued", "scheduled", "paused", "waiting_quota"].includes(t.status);
    sh.replaceChildren(h("h2", {}, t.title), h("p", {class: "muted small"}, `${t.agent} · ${t.status} · ${fmtDur(t.seconds)}`),
      active ? h("div", {class: "row wrap"}, ctl("cancel", "CANCEL", "btn red small"), ctl("finish", "FINISH NOW"), t.status === "paused" ? ctl("resume", "RESUME") : ctl("pause", "PAUSE")) : null,
      t.error ? h("p", {style: "color:var(--red)"}, t.error) : null,
      t.result ? h("div", {class: "card", style: "white-space:pre-wrap;max-height:40vh;overflow:auto"}, t.result) : null,
      t.files.length ? h("div", {}, h("h2", {}, "Generated files"), h("div", {class: "list"}, ...t.files.map((f) => h("div", {class: "item"}, h("div", {class: "t"}, f.name, h("div", {class: "s"}, fmtBytes(f.size))),
        h("button", {class: "btn small", onclick: async () => { try { const {ticket} = await post(`/api/tasks/${id}/ticket`, {name: f.name});
          const a = h("a", {href: `/api/files/download?ticket=${encodeURIComponent(ticket)}`, download: f.name.split("/").pop()}); document.body.append(a); a.click(); a.remove(); } catch (e) { report(e); } }}, "⇩"))))) : null,
      h("h2", {}, "History"), h("div", {class: "list"}, ...t.events.slice().reverse().map((e) => h("div", {class: "item"}, h("span", {class: "s"}, fmtTime(e.t)), h("div", {class: "t", style: "white-space:normal"}, e.text)))));
    sh.classList.remove("hidden");
  },
};

/* ── 8. System monitor ── */
Pages.monitor = {
  title: "System monitor", perm: "monitor",
  render(v) {
    const top = h("div", {class: "grid", style: "grid-template-columns:repeat(3,1fr)"}), net = h("canvas", {class: "spark"});
    const body = h("div", {}), procs = h("div", {class: "list"}), apps = h("div", {class: "list"}), agents = h("div", {class: "list"}), alerts = h("div", {class: "list"});
    v.append(h("div", {class: "card"}, top), h("div", {class: "card"}, h("div", {class: "row"}, h("span", {class: "muted small grow", id: "netlabel"}, "Network"), h("span", {class: "muted small"}, "▲ up  ▼ down")), net), body,
      h("h2", {}, "Alerts"), h("div", {class: "card"}, alerts), h("h2", {}, "Active NEXUS agents"), h("div", {class: "card"}, agents),
      h("h2", {}, "Top processes"), h("div", {class: "card"}, procs), h("h2", {}, "Running applications"), h("div", {class: "card"}, apps));
    const hist = [];
    const draw = () => { const c = net.getContext("2d"), d = devicePixelRatio || 1, w = net.clientWidth, hh = net.clientHeight; net.width = w * d; net.height = hh * d; c.setTransform(d, 0, 0, d, 0, 0);
      const mx = Math.max(1, ...hist.flat()); [[0, "#50eaff"], [1, "#00ff88"]].forEach(([k, col]) => { c.strokeStyle = col; c.lineWidth = 1.5; c.beginPath();
        hist.forEach((p, i) => { const x = w * i / 59, y = hh - 2 - (hh - 4) * p[k] / mx; i ? c.lineTo(x, y) : c.moveTo(x, y); }); c.stroke(); }); };
    const show = (m) => {
      top.replaceChildren(gaugeEl("CPU", m.cpu.percent, m.cpu.temp_c != null ? `${Math.round(m.cpu.temp_c)} °C` : "temp n/a"), gaugeEl("RAM", m.ram.percent, `${m.ram.used_gb}/${m.ram.total_gb} GB`),
        m.gpu.length ? gaugeEl("GPU", m.gpu[0].util, m.gpu[0].temp_c != null ? `${m.gpu[0].temp_c} °C` : "") : gaugeEl("GPU", null, "not measurable"));
      if (m.net && m.net.up_bps != null) { hist.push([m.net.up_bps, m.net.down_bps]); if (hist.length > 60) hist.shift(); draw();
        $("#netlabel").textContent = `▲ ${fmtBytes(m.net.up_bps)}/s  ▼ ${fmtBytes(m.net.down_bps)}/s`; }
      const bar = (label, pct, sub) => h("div", {style: "margin:6px 0"}, h("div", {class: "row"}, h("span", {class: "grow small"}, label), h("span", {class: "muted small"}, sub)),
        h("div", {class: "bar" + (pct > 90 ? " hot" : "")}, h("b", {style: `width:${pct}%`})));
      body.replaceChildren(h("h2", {}, "Cores"), h("div", {class: "card"}, h("div", {class: "row", style: "align-items:flex-end;height:50px;gap:2px"},
          ...m.cpu.per_core.map((p) => h("div", {class: "grow", style: `height:${Math.max(3, p)}%;background:linear-gradient(#50eaff,#3c94ae);border-radius:2px`}))),
          h("p", {class: "muted small"}, `${m.cpu.cores} threads${m.cpu.freq_mhz ? ` · ${m.cpu.freq_mhz} MHz` : ""} · up ${fmtDur(m.uptime_s)}`)),
        ...m.gpu.map((g) => h("div", {class: "card"}, bar(g.name, g.util ?? 0, `${g.util ?? "n/a"}%`), g.mem_total_mb ? bar("VRAM", 100 * g.mem_used_mb / g.mem_total_mb, `${g.mem_used_mb}/${g.mem_total_mb} MB`) : null)),
        h("h2", {}, "Storage & power"), h("div", {class: "card"}, ...m.disks.map((d) => bar(d.mount, d.percent, `${d.used_gb}/${d.total_gb} GB`)),
          m.battery ? bar(`Battery${m.battery.plugged ? " (charging)" : ""}`, m.battery.percent, `${m.battery.percent}%`) : h("p", {class: "muted small"}, "No battery (desktop PC)")));
      if (m.remote) $("#netlabel").title = `NEXUS Remote: ${fmtBytes(m.remote.bytes_out)} sent`;
    };
    const full = () => api("/api/monitor?processes=1").then((m) => { show(m);
      procs.replaceChildren(...m.processes.map((p) => h("div", {class: "item"}, h("div", {class: "t"}, p.name), h("span", {class: "s"}, `${p.cpu.toFixed(0)}% · ${p.mem_mb} MB`))));
      apps.replaceChildren(...(m.windows || []).map((w) => h("div", {class: "item"}, h("div", {class: "t"}, w.app, h("div", {class: "s"}, w.title)))));
      agents.replaceChildren(...((m.agents && m.agents.running) || []).map((t) => h("div", {class: "item", onclick: () => go("agents")}, h("div", {class: "t"}, t.title), h("span", {class: "pill running"}, t.status))),
        m.agents && m.agents.running && m.agents.running.length ? "" : h("p", {class: "muted"}, "No agents running."));
      alerts.replaceChildren(...m.alerts.slice().reverse().map((a) => h("div", {class: "item"}, h("div", {class: "t"}, a.title, h("div", {class: "s"}, a.body)), h("span", {class: "s"}, fmtTime(a.ts)))),
        m.alerts.length ? "" : h("p", {class: "muted"}, "No warnings."));
    }).catch(report);
    full();
    const onT = (m) => show(m);
    WS.on("telemetry", onT); WS.want("telemetry", true);
    const iv = setInterval(full, 15000);
    cleanup.push(() => { WS.handlers.telemetry = WS.handlers.telemetry.filter((x) => x !== onT); WS.want("telemetry", false); clearInterval(iv); });
  },
};

/* ── 9. Notifications ── */
Pages.notifications = {
  title: "Notifications",
  render(v) {
    S.unread = 0; badge();
    const list = h("div", {class: "list"}), prefsBox = h("div", {});
    const perm = "Notification" in window ? Notification.permission : "unsupported";
    v.append(h("div", {class: "card"}, h("div", {class: "row"}, h("div", {class: "grow"}, "Phone notifications", h("div", {class: "muted small"},
      perm === "granted" ? "Allowed. Shown while NEXUS Remote is open or in the background." : perm === "unsupported" ? "This browser cannot show notifications here. On iPhone, add NEXUS to the Home Screen first." : "Not allowed yet.")),
      perm === "default" ? h("button", {class: "btn small", onclick: () => Notification.requestPermission().then(() => go("notifications"))}, "ALLOW") : null)),
      h("h2", {}, "Recent"), h("div", {class: "card"}, list), h("h2", {}, "What to notify"), h("div", {class: "card"}, prefsBox));
    const labels = {task_done: "AI task completed", research: "Research completed", reminders: "Reminders", app_errors: "Application errors", health: "System health warnings",
      downloads: "Completed transfers", connection: "Connection changes", failures: "Failed operations"};
    api("/api/notifications").then((r) => {
      S.notes = r.notifications;
      list.replaceChildren(...r.notifications.slice(0, 100).map((n) => h("div", {class: "item"}, h("div", {class: "ico", style: n.level === "error" ? "color:var(--red)" : ""}, "●"),
        h("div", {class: "t", style: "white-space:normal"}, n.title, h("div", {class: "s"}, n.body)), h("span", {class: "s"}, fmtTime(n.ts)))), r.notifications.length ? "" : h("p", {class: "muted"}, "Nothing yet."));
      prefsBox.replaceChildren(...Object.entries(labels).map(([k, l]) => { const cb = h("input", {type: "checkbox", checked: r.prefs[k] !== false});
        cb.addEventListener("change", () => post("/api/notifications/prefs", {prefs: {[k]: cb.checked}}).catch(report)); return h("label", {class: "switch"}, l, cb); }));
    }).catch(report);
  },
};

/* ── 10. Settings ── */
Pages.settings = {
  title: "Settings",
  render(v) {
    const st = S.state || {};
    const permList = h("div", {}, ...Object.entries(S.perms).map(([k, on]) => h("label", {class: "switch"}, k, h("span", {class: "pill " + (on ? "done" : "")}, on ? "allowed" : "off"))));
    const clipTxt = h("textarea", {rows: 3, placeholder: "Text, a link or code to send to the computer's clipboard"});
    const autoClip = h("input", {type: "checkbox", checked: !!prefs.autoclip});
    const onClip = async (m) => { if (m.withheld) toast(`Not synced: looks like a ${m.withheld}`, "warn"); else if (m.text) { try { await navigator.clipboard.writeText(m.text); toast("Copied from the computer"); } catch (e) { clipTxt.value = m.text; } } };
    WS.on("clipboard", onClip); cleanup.push(() => { WS.handlers.clipboard = WS.handlers.clipboard.filter((x) => x !== onClip); });
    autoClip.addEventListener("change", () => { prefs.autoclip = autoClip.checked; savePrefs(); WS.want("clipboard", autoClip.checked); });
    const pw = (a, label, cls = "btn dim") => h("button", {class: cls, onclick: () => post("/api/power", {action: a}).then((r) => toast(r.message)).catch(report)}, label);
    const wol = h("div", {class: "muted small"});
    v.append(h("h2", {}, "This phone"), h("div", {class: "card"},
        h("div", {}, st.device || S.device?.name), h("div", {class: "muted small"}, `Connected to ${st.computer || "?"} · ${S.connected ? `${S.latency ?? "–"} ms` : "offline"} · ${location.host}`),
        h("div", {class: "muted small"}, location.hostname.endsWith(".ts.net") || /^100\./.test(location.hostname) ? "Via Tailscale (encrypted private network)" : "Via local network (TLS)")),
      h("h2", {}, "Voice"), h("div", {class: "card"}, h("label", {class: "switch"}, "NEXUS replies", (() => { const s = h("select", {style: "width:auto"},
        ...[["stream", "NEXUS voice"], ["tts", "Phone voice"], ["off", "Silent"]].map(([k, l]) => h("option", {value: k, selected: prefs.voice === k}, l))); s.addEventListener("change", () => { prefs.voice = s.value; savePrefs(); }); return s; })())),
      S.perms.clipboard ? h("div", {}, h("h2", {}, "Clipboard"), h("div", {class: "card"}, clipTxt, h("div", {class: "row", style: "margin-top:8px"},
        h("button", {class: "btn grow", onclick: () => post("/api/clipboard", {text: clipTxt.value}).then(() => toast("Sent to the computer clipboard")).catch(report)}, "SEND TO PC"),
        h("button", {class: "btn dim grow", onclick: () => api("/api/clipboard").then(async (r) => {
          if (r.withheld && r.can_force && await confirmBox(`The computer's clipboard looks like a ${r.withheld}. Show it anyway?`, "Show")) r = await api("/api/clipboard?force=1");
          if (r.withheld && !r.text) return toast(`Withheld: ${r.withheld}`, "warn");
          clipTxt.value = r.text; navigator.clipboard?.writeText(r.text).then(() => toast("Copied to this phone")).catch(() => {}); }).catch(report)}, "GET FROM PC")),
        h("label", {class: "switch"}, "Auto-sync PC → phone while open", autoClip), h("p", {class: "muted small"}, "Passwords, one-time codes, keys and card numbers are never synced automatically."))) : null,
      S.perms.power ? h("div", {}, h("h2", {}, "Power"), h("div", {class: "card"}, h("div", {class: "grid"}, pw("lock", "🔒 Lock"), pw("signout", "⎋ Sign out"), pw("sleep", "☾ Sleep"),
        pw("hibernate", "❄ Hibernate"), pw("restart", "↻ Restart", "btn red"), pw("shutdown", "⏻ Shut down", "btn red"), pw("abort", "Cancel restart/shutdown")), wol)) : null,
      h("h2", {}, "Permissions (set on the computer)"), h("div", {class: "card"}, permList),
      h("h2", {}, "App"), h("div", {class: "card"},
        h("p", {class: "muted small"}, "Install: browser menu → Add to Home screen / Install app. On iPhone: Share → Add to Home Screen."),
        h("button", {class: "btn dim", style: "width:100%;margin-bottom:6px", onclick: () => { WS.close(); post("/api/auth/logout").catch(() => {}); S.token = ""; sessionStorage.removeItem("nexus-token"); toast("Signed out — reopen to reconnect"); }}, "Sign out of this session"),
        h("button", {class: "btn red", style: "width:100%", onclick: async () => { if (await confirmBox("Forget the pairing on this phone? You will need a new code from the computer. (Revoke it on the computer too.)", "Forget")) { post("/api/auth/logout").catch(() => {}); unpaired(); } }}, "Forget this computer")),
      h("p", {class: "muted small", style: "text-align:center"}, `NEXUS Remote ${st.version || ""}`));
    if (S.perms.power) api("/api/power").then((r) => wol.textContent = r.note + (r.macs.length ? ` Network adapter MAC: ${r.macs.filter((m) => m.up).map((m) => m.mac).join(", ")}` : "")).catch(() => {});
  },
};

boot();
