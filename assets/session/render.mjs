#!/usr/bin/env node
// Captures stage.html (the lab, the dot-matrix rat and RATLABS SESSIONS) into
// session-card.png, the 1920x1080 still the TV shows during an audio session.
//
// The page runs in headless Chromium on a virtual clock (performance.now and
// requestAnimationFrame are replaced), so the dots' intro has fully played and
// the capture lands on the same moment every time: the wordmark's sheen just
// past the middle of RATLABS.
//
//   node render.mjs            needs chromium; takes a few seconds
//
// Only needed after changing the page or its assets; the result is committed.
import { spawn } from 'node:child_process';
import { createServer } from 'node:http';
import { readFile, writeFile, mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { existsSync } from 'node:fs';
import { join, extname, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const FPS = 30, AT_MS = 8625;   // 6 s sheen period: band at ~45% of the wordmark
const OUT = join(HERE, 'session-card.png');

// Serve the folder over http: file:// pages taint canvases, and RatDots reads pixels back.
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.png': 'image/png', '.jpg': 'image/jpeg', '.ttf': 'font/ttf' };
const server = createServer(async (req, res) => {
  const name = decodeURIComponent(new URL(req.url, 'http://x').pathname).replace(/^\/+/, '');
  if (name.includes('..') || name.includes('/')) { res.writeHead(404).end(); return; }
  try {
    const body = await readFile(join(HERE, name));
    res.writeHead(200, { 'content-type': TYPES[extname(name)] || 'application/octet-stream' }).end(body);
  } catch { res.writeHead(404).end(); }
});
await new Promise(r => server.listen(0, '127.0.0.1', r));
const pageUrl = `http://127.0.0.1:${server.address().port}/stage.html`;

const profile = await mkdtemp(join(tmpdir(), 'omaroku-render-'));
// The real binary, not the /usr/bin launcher: that adds the desktop's flags and extensions.
const CHROMIUM = ['/usr/lib/chromium/chromium', '/usr/bin/chromium'].find(p => existsSync(p));
const chrome = spawn(CHROMIUM, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`,
  '--hide-scrollbars', '--force-device-scale-factor=1', '--window-size=1920,1080', '--no-first-run',
  '--disable-extensions', '--disable-background-timer-throttling', '--disable-renderer-backgrounding',
  '--disable-backgrounding-occluded-windows', 'about:blank'],
  { stdio: ['ignore', 'ignore', 'pipe'] });
const browserWs = await new Promise((resolve, reject) => {
  let err = '';
  chrome.stderr.on('data', d => {
    err += d;
    const m = /DevTools listening on (ws:\/\/\S+)/.exec(err);
    if (m) resolve(m[1]);
  });
  chrome.on('exit', c => reject(new Error('chromium exited ' + c + '\n' + err)));
});
const port = new URL(browserWs).port;
const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
const ws = new WebSocket(targets.find(t => t.type === 'page').webSocketDebuggerUrl);
await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });

let nextId = 0;
const waiting = new Map();
ws.onmessage = e => {
  const msg = JSON.parse(e.data);
  const w = msg.id && waiting.get(msg.id);
  if (!w) return;
  waiting.delete(msg.id);
  msg.error ? w.reject(new Error(msg.error.message)) : w.resolve(msg.result);
};
const send = (method, params = {}) => new Promise((resolve, reject) => {
  const id = ++nextId;
  waiting.set(id, { resolve, reject });
  ws.send(JSON.stringify({ id, method, params }));
});
const evaluate = async expr => {
  const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || 'page error');
  return r.result.value;
};

try {
  await send('Page.enable');
  await send('Page.addScriptToEvaluateOnNewDocument', { source: `
    (function () {
      var now = 0, queue = [], ids = 0, seed = 1337;
      performance.now = function () { return now; };
      window.requestAnimationFrame = function (cb) { queue.push([++ids, cb]); return ids; };
      window.cancelAnimationFrame = function (id) { queue = queue.filter(function (e) { return e[0] !== id; }); };
      window.__setTime = function (t) { now = t; var run = queue; queue = []; run.forEach(function (e) { e[1](now); }); };
      Math.random = function () { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
    })();` });
  await send('Emulation.setDeviceMetricsOverride', { width: 1920, height: 1080, deviceScaleFactor: 1, mobile: false });
  await send('Page.navigate', { url: pageUrl });

  // Wait for the rat and both titles to be mounted and started (intro triggered).
  for (let i = 0; ; i++) {
    if (await evaluate('!!(window.__instances && __instances.every(function (s) { return s.started && s.grid; }))')) break;
    if (i > 200) throw new Error('stage never became ready');
    await new Promise(r => setTimeout(r, 50));
  }
  // Play the intro through on the virtual clock, up to the moment captured.
  for (let t = 0; t <= AT_MS; t += 1000 / FPS) await evaluate(`__setTime(${t})`);

  const shot = await send('Page.captureScreenshot', { format: 'png', fromSurface: true });
  await writeFile(OUT, Buffer.from(shot.data, 'base64'));
  process.stderr.write(`wrote ${OUT}\n`);
} finally {
  ws.close();
  chrome.kill();
  server.close();
  await rm(profile, { recursive: true, force: true });
}
