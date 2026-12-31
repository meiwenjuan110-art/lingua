// First-screen / page-load performance probe through CDP (dedicated headless Chrome on :9333).
// Usage: node perf_cdp.mjs <out.json>
// Talks to the isolated LINGUA instance on 127.0.0.1:8077 (temp DB copy); credentials from env only.
import fs from "node:fs";

const CDP = "http://127.0.0.1:9333";
const ORIGIN = "http://127.0.0.1:8077";
const IDENT = process.env.LINGUA_PROBE_IDENTIFIER || "admin@lingua.local";
const PWD = process.env.LINGUA_PROBE_PASSWORD || "";
const OUT = process.argv[2] || "cdp_perf.json";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const login = await (await fetch(`${ORIGIN}/api/v1/auth/login`, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ identifier: IDENT, password: PWD }),
})).json();
if (!login.token) throw new Error("login failed");

const targets = await (await fetch(`${CDP}/json`)).json();
const page = targets.find((t) => t.type === "page");
if (!page) throw new Error("no page target");
const ws = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((res, rej) => { ws.onopen = res; ws.onerror = rej; });
let seq = 0;
const pending = new Map();
ws.onmessage = (ev) => {
  const m = JSON.parse(ev.data);
  if (m.id && pending.has(m.id)) {
    const p = pending.get(m.id); pending.delete(m.id);
    if (m.error) p.rej(new Error(JSON.stringify(m.error))); else p.res(m.result);
  }
};
const send = (method, params = {}) => new Promise((res, rej) => { const id = ++seq; pending.set(id, { res, rej }); ws.send(JSON.stringify({ id, method, params })); });
const evaluate = async (expression) => {
  const r = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || JSON.stringify(r.exceptionDetails));
  return r.result.value;
};

await send("Page.enable");
await send("Runtime.enable");
await send("Network.enable");
await send("Network.setCacheDisabled", { cacheDisabled: true });
await send("Page.addScriptToEvaluateOnNewDocument", {
  source: `try{localStorage.setItem('lingua_token', ${JSON.stringify(login.token)});}catch(e){}
  window.__lcp=0; window.__fcp=0; window.__cls=0;
  try{new PerformanceObserver((l)=>{for(const e of l.getEntries()){ if(e.name==='first-contentful-paint'){window.__fcp=e.startTime;} }}).observe({type:'paint',buffered:true});}catch(e){}
  try{new PerformanceObserver((l)=>{for(const e of l.getEntries()){window.__lcp=e.startTime;}}).observe({type:'largest-contentful-paint',buffered:true});}catch(e){}
  try{new PerformanceObserver((l)=>{for(const e of l.getEntries()){ if(!e.hadRecentInput) window.__cls += e.value; }}).observe({type:'layout-shift',buffered:true});}catch(e){}`,
});

const PROFILES = {
  fast4g: { latency: 40, downMbps: 10, upMbps: 5, cpu: 4 },
  slow4g: { latency: 150, downMbps: 1.6, upMbps: 0.75, cpu: 4 },
  unthrottled: { latency: 0, downMbps: 0, upMbps: 0, cpu: 1 },
};

async function applyProfile(name) {
  const p = PROFILES[name];
  await send("Network.emulateNetworkConditions", {
    offline: false, latency: p.latency,
    downloadThroughput: p.downMbps ? (p.downMbps * 1024 * 1024) / 8 : -1,
    uploadThroughput: p.upMbps ? (p.upMbps * 1024 * 1024) / 8 : -1,
  });
  await send("Emulation.setCPUThrottlingRate", { rate: p.cpu });
}

async function scenario(label, url, readyExpr, profile, cache = false) {
  await applyProfile(profile);
  await send("Network.setCacheDisabled", { cacheDisabled: !cache });
  await send("Page.navigate", { url: "about:blank" });
  await sleep(400);
  const t0 = Date.now();
  await send("Page.navigate", { url });
  let ready = false; let readyMs = null;
  while (Date.now() - t0 < 30000) {
    try { if (await evaluate(readyExpr)) { ready = true; readyMs = Date.now() - t0; break; } } catch (e) { /* navigating */ }
    await sleep(50);
  }
  await sleep(3000); // let the rest of the network settle (images, lazy chunks)
  const data = await evaluate(`(() => {
    const nav = performance.getEntriesByType('navigation')[0] || {};
    const res = performance.getEntriesByType('resource').map(r => ({name: r.name.replace(location.origin, ''), type: r.initiatorType, transfer: r.transferSize, enc: r.encodedBodySize, dec: r.decodedBodySize, dur: Math.round(r.duration), start: Math.round(r.startTime), rt: Math.round(r.responseStart - r.requestStart)}));
    return {nav: {ttfb: Math.round(nav.responseStart), respEnd: Math.round(nav.responseEnd), dcl: Math.round(nav.domContentLoadedEventEnd), load: Math.round(nav.loadEventEnd), dur: Math.round(nav.duration)}, fcp: Math.round(window.__fcp||0), lcp: Math.round(window.__lcp||0), cls: +(window.__cls||0).toFixed(4), res};
  })()`);
  const byType = {};
  let totalTransfer = 0;
  for (const r of data.res) {
    const t = r.type || "other";
    byType[t] = byType[t] || { n: 0, transfer: 0, dec: 0 };
    byType[t].n += 1; byType[t].transfer += r.transfer || 0; byType[t].dec += r.dec || 0;
    totalTransfer += r.transfer || 0;
  }
  return { label, url, profile, cache, ready, readyMs, ttfbMs: data.nav.ttfb, fcpMs: data.fcp, lcpMs: data.lcp, cls: data.cls, dclMs: data.nav.dcl, loadMs: data.nav.load, totalTransfer, byType, resources: data.res };
}

const results = [];
const homeReady = `document.querySelectorAll('#courseGrid .course-card').length > 0 && !!document.querySelector('.hero-home')`;
const videoReady = `document.querySelectorAll('.sentence-card').length > 0`;
const journeyReady = `!!document.querySelector('.journey-wrap.page-enter') && !!document.querySelector('.journey-stage')`;

for (let round = 0; round < 2; round++) {
  // 2 rounds: second round gives warm-process numbers (server caches warm)
  results.push(await scenario(`home_cold_fast4g_r${round}`, `${ORIGIN}/`, homeReady, "fast4g"));
  results.push(await scenario(`home_cold_slow4g_r${round}`, `${ORIGIN}/`, homeReady, "slow4g"));
  results.push(await scenario(`home_cold_unthrottled_r${round}`, `${ORIGIN}/`, homeReady, "unthrottled"));
  results.push(await scenario(`video_big_fast4g_r${round}`, `${ORIGIN}/#/video/v_de56c0bf6c1b`, videoReady, "fast4g"));
  results.push(await scenario(`video_big_unthrottled_r${round}`, `${ORIGIN}/#/video/v_de56c0bf6c1b`, videoReady, "unthrottled"));
  results.push(await scenario(`journey_fast4g_r${round}`, `${ORIGIN}/#/journey/j_78e2d2a55aea`, journeyReady, "fast4g"));
  results.push(await scenario(`journey_unthrottled_r${round}`, `${ORIGIN}/#/journey/j_78e2d2a55aea`, journeyReady, "unthrottled"));
}
// warm-cache reload (browser cache allowed: shows revalidation cost of no-cache assets)
results.push(await scenario("home_reload_fast4g_cache_on", `${ORIGIN}/`, homeReady, "fast4g", true));
results.push(await scenario("home_reload_fast4g_cache_on_2", `${ORIGIN}/`, homeReady, "fast4g", true));

fs.writeFileSync(OUT, JSON.stringify(results, null, 2));
for (const r of results) {
  const t = Object.entries(r.byType).map(([k, v]) => `${k}:${v.n}/${Math.round(v.transfer / 1024)}KB`).join(" ");
  console.log(`${r.label.padEnd(34)} ready=${(r.ready ? String(r.readyMs) : "FAIL").padStart(5)}ms ttfb=${String(r.ttfbMs).padStart(4)} fcp=${String(r.fcpMs).padStart(5)} lcp=${String(r.lcpMs).padStart(5)} cls=${r.cls} dcl=${String(r.dclMs).padStart(5)} load=${String(r.loadMs).padStart(5)} total=${Math.round(r.totalTransfer / 1024)}KB | ${t}`);
}
