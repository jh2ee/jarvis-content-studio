#!/usr/bin/env node
// 실제 브라우저(Chromium/CDP) 타임라인 재생 프리뷰 E2E.
//
// 의존성 없이 Node 내장 fetch/WebSocket으로 CDP를 직접 구동한다.
// 사전 조건: studio/server.py가 격리 샌드박스로 떠 있어야 한다.
//   STUDIO_MANIFEST_SANDBOX=/tmp/manifest-e2e python3 studio/server.py --port 8770
// 실행:
//   STUDIO_URL=http://127.0.0.1:8770 node studio/tests/browser_playback_e2e.mjs
// 환경 변수:
//   CHROME_PATH       Chromium 실행 파일 (기본: 흔한 경로 자동 탐색)
//   E2E_SCREENSHOT    재생 중 스크린샷 경로 (기본 /tmp/manifest-playback-e2e.png)
//   E2E_CDP_PORT      원격 디버깅 포트 (기본 19333)
//
// 검증: Preview 생성 → 재생(시간 진행) → 일시정지(시간 고정) → seek →
//       다른 탭이 새 revision을 저장한 뒤 재생 시도 시 서버 revision
//       확인으로 차단·무효화되는지, +dB clamp 명시가 보이는지.
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const STUDIO_URL = (process.env.STUDIO_URL || 'http://127.0.0.1:8770')
  .replace(/\/$/, '');
const CDP_PORT = Number(process.env.E2E_CDP_PORT || 19333);
const SCREENSHOT = process.env.E2E_SCREENSHOT ||
  '/tmp/manifest-playback-e2e.png';
const CHROME_CANDIDATES = [
  process.env.CHROME_PATH,
  '/opt/meta-chromium/chrome',
  '/usr/bin/chromium',
  '/usr/bin/chromium-browser',
  '/usr/bin/google-chrome',
  '/usr/bin/google-chrome-stable',
].filter(Boolean);
const chromePath = CHROME_CANDIDATES.find((p) => existsSync(p));
if (!chromePath) {
  console.error(JSON.stringify({ ok: false,
    error: 'Chromium 실행 파일을 찾지 못했습니다. CHROME_PATH를 지정하세요.' }));
  process.exit(2);
}

const checks = [];
function check(name, cond, detail = '') {
  checks.push({ name, pass: Boolean(cond), detail });
  if (!cond) throw new Error(`check failed: ${name} ${detail}`);
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function waitFor(fn, label, timeoutMs = 15000) {
  const deadline = Date.now() + timeoutMs;
  let last;
  while (Date.now() < deadline) {
    last = await fn();
    if (last) return last;
    await sleep(200);
  }
  throw new Error(`timeout waiting for: ${label}`);
}

const userDataDir = mkdtempSync(join(tmpdir(), 'manifest-e2e-chrome-'));
const chrome = spawn(chromePath, [
  '--headless=new', '--disable-gpu', '--no-sandbox',
  '--autoplay-policy=no-user-gesture-required',
  `--remote-debugging-port=${CDP_PORT}`,
  `--user-data-dir=${userDataDir}`,
  '--window-size=1280,1000', 'about:blank',
], { stdio: ['ignore', 'ignore', 'pipe'] });
let chromeStderr = '';
chrome.stderr.on('data', (d) => { chromeStderr += d; });

let ws;
let nextId = 1;
const pending = new Map();
function cdp(method, params = {}) {
  const id = nextId++;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params }));
  });
}
async function evaluate(expression) {
  const res = await cdp('Runtime.evaluate', {
    expression, returnByValue: true, awaitPromise: true,
  });
  if (res.exceptionDetails) {
    throw new Error('evaluate failed: ' +
      JSON.stringify(res.exceptionDetails).slice(0, 500));
  }
  return res.result.value;
}
async function screenshot(path) {
  const res = await cdp('Page.captureScreenshot', { format: 'png' });
  writeFileSync(path, Buffer.from(res.data, 'base64'));
  return path;
}

try {
  const version = await waitFor(async () => {
    try {
      const r = await fetch(`http://127.0.0.1:${CDP_PORT}/json/version`);
      return r.ok ? r.json() : null;
    } catch { return null; }
  }, 'chrome devtools endpoint');
  check('chrome launched', version.Browser, version.Browser);

  const newTarget = await fetch(
    `http://127.0.0.1:${CDP_PORT}/json/new?about:blank`, { method: 'PUT' });
  const target = await newTarget.json();
  ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    ws.onopen = resolve;
    ws.onerror = reject;
  });
  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) reject(new Error(JSON.stringify(msg.error)));
      else resolve(msg.result);
    }
  };
  await cdp('Page.enable');
  await cdp('Runtime.enable');
  await cdp('Page.navigate', { url: `${STUDIO_URL}/manifest-editor` });

  await waitFor(() => evaluate(
    `document.getElementById('meta').textContent.includes('revision:')`),
  'editor load');
  const volumeNote = await evaluate(
    `document.getElementById('player-volume-note').textContent`);
  check('+dB clamp note visible',
    volumeNote.includes('+dB') && volumeNote.includes('clamp') &&
    volumeNote.includes('export'), volumeNote.trim());

  await evaluate(`[...document.querySelectorAll('button')]
    .find(b => b.textContent === 'Preview').click()`);
  await waitFor(() => evaluate(
    `!document.getElementById('play-toggle').disabled &&
     document.getElementById('player-status').textContent
       .includes('재생 준비 완료')`), 'preview ready');
  const readyStatus = await evaluate(
    `document.getElementById('player-status').textContent`);
  check('preview ready with clamp note',
    readyStatus.includes('clamp'), readyStatus);

  await evaluate(`document.getElementById('play-toggle').click()`);
  await waitFor(() => evaluate(
    `document.getElementById('player-status').textContent
       .includes('재생 중')`), 'playing status');
  await sleep(1300);
  const playingTime = await evaluate(
    `document.getElementById('player-time').textContent`);
  const currentWhilePlaying = parseFloat(playingTime);
  check('playback time advances', currentWhilePlaying > 0.3, playingTime);
  await screenshot(SCREENSHOT);

  await evaluate(`document.getElementById('play-toggle').click()`);
  await sleep(300);
  const pausedTime1 = await evaluate(
    `document.getElementById('player-time').textContent`);
  await sleep(700);
  const pausedTime2 = await evaluate(
    `document.getElementById('player-time').textContent`);
  check('pause freezes time', pausedTime1 === pausedTime2,
    `${pausedTime1} -> ${pausedTime2}`);

  const seekResult = await evaluate(`(() => {
    const seek = document.getElementById('seek');
    const target = Number(seek.max) / 2;
    seek.value = String(target);
    seek.dispatchEvent(new Event('input', { bubbles: true }));
    seek.dispatchEvent(new Event('change', { bubbles: true }));
    return { target,
      time: document.getElementById('player-time').textContent };
  })()`);
  check('seek moves playhead',
    Math.abs(parseFloat(seekResult.time) - seekResult.target) < 0.2,
    JSON.stringify(seekResult));
  await sleep(500); // seek change의 서버 revision 확인이 끝나길 기다린다

  // 다른 탭 시뮬레이션: API로 새 revision을 저장한다.
  const cur = await (await fetch(`${STUDIO_URL}/api/manifest/sandbox`)).json();
  const doc = cur.manifest;
  doc.captions[0].words[0].text = '다른탭';
  doc.captions[0].text = doc.captions[0].words.map((w) => w.text).join(' ');
  const put = await fetch(`${STUDIO_URL}/api/manifest/sandbox`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', Origin: STUDIO_URL },
    body: JSON.stringify({ manifest: doc, base_revision: cur.revision }),
  });
  const saved = await put.json();
  check('other-tab save creates new revision',
    put.ok && saved.revision && saved.revision !== cur.revision,
    JSON.stringify(saved).slice(0, 200));

  await evaluate(`document.getElementById('play-toggle').click()`);
  await waitFor(() => evaluate(
    `document.getElementById('player-status').textContent
       .includes('다른 탭/서버에서 새 revision')`),
  'stale preview blocked by server revision check');
  const blocked = await evaluate(`({
    status: document.getElementById('player-status').textContent,
    playDisabled: document.getElementById('play-toggle').disabled,
    frameSrc: document.getElementById('frame').src,
  })`);
  check('stale preview invalidated',
    blocked.playDisabled && blocked.frameSrc.endsWith('about:blank'),
    JSON.stringify(blocked));
  const staleShot = SCREENSHOT.replace(/\.png$/, '-stale-blocked.png');
  await screenshot(staleShot);

  console.log(JSON.stringify({
    ok: true, browser: version.Browser, studio_url: STUDIO_URL,
    screenshot: SCREENSHOT, stale_screenshot: staleShot, checks,
  }, null, 2));
} catch (err) {
  let failureShot = null;
  try {
    if (ws) failureShot = await screenshot(
      SCREENSHOT.replace(/\.png$/, '-failure.png'));
  } catch { /* 스크린샷 실패는 원래 오류를 가리지 않는다 */ }
  console.error(JSON.stringify({
    ok: false, error: err.message, checks, failure_screenshot: failureShot,
    chrome_stderr_tail: chromeStderr.slice(-500),
  }, null, 2));
  process.exitCode = 1;
} finally {
  try { ws?.close(); } catch { /* noop */ }
  chrome.kill('SIGTERM');
  await sleep(300);
  rmSync(userDataDir, { recursive: true, force: true });
}
