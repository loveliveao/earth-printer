#!/usr/bin/env node
/**
 * Black-box headless Chromium E2E acceptance test for Earth Printer web app.
 *
 * Covers SPEC.md §9:
 *   1. AC-Name      — Non-Pushihe location naming & export filename consistency
 *   2. AC-Favorites — LocalStorage favorites save / reload persist / restore / delete
 *   3. AC-Compass   — Continuous 350° <-> 10° North-crossing drag without wrap jump or CSS lag
 *   4. AC-Water     — Qingyuan Upper Reservoir (124.679, 42.1419, 6.8 km) flat water + 3MF check
 *   5. AC-BaseRing  — Live 3D base ring editing + 150 + 2*12 = 174mm 3MF bbox & 2-manifold check
 *
 * Usage:
 *   node verify/e2e_webapp.mjs [--url http://127.0.0.1:8765] [--spawn] [--timeout-ms 180000]
 */
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import zlib from 'node:zlib';
import puppeteer from 'puppeteer-core';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..');
const CHROME_BIN = process.env.CHROME_BIN || '/usr/bin/chromium';

function parseArgs(argv) {
  const opts = {
    url: 'http://127.0.0.1:8765',
    spawnServer: false,
    timeoutMs: 180000,
    keepDownloads: false,
  };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === '--url' && argv[i + 1]) {
      opts.url = argv[++i].replace(/\/+$/, '');
    } else if (arg.startsWith('--url=')) {
      opts.url = arg.slice('--url='.length).replace(/\/+$/, '');
    } else if (arg === '--spawn') {
      opts.spawnServer = true;
    } else if (arg === '--timeout-ms' && argv[i + 1]) {
      opts.timeoutMs = Number(argv[++i]) || opts.timeoutMs;
    } else if (arg === '--keep-downloads') {
      opts.keepDownloads = true;
    }
  }
  return opts;
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function logStep(name, detail = '') {
  const ts = new Date().toISOString().slice(11, 19);
  console.log(`[${ts}] [${name}]${detail ? ' ' + detail : ''}`);
}

async function checkHealth(baseUrl) {
  try {
    const res = await fetch(`${baseUrl}/api/health`, { signal: AbortSignal.timeout(4000) });
    if (!res.ok) return null;
    const data = await res.json();
    return data?.ok ? data : null;
  } catch {
    return null;
  }
}

async function ensureServer(baseUrl, spawnServer) {
  const existing = await checkHealth(baseUrl);
  if (existing) {
    return { health: existing, proc: null };
  }
  if (!spawnServer) {
    throw new Error(
      `Earth Printer server is not reachable at ${baseUrl}/api/health. Start it with "bash server/run.sh" or pass --spawn.`
    );
  }
  const u = new URL(baseUrl);
  const host = u.hostname || '127.0.0.1';
  const port = u.port || '8765';
  logStep('SERVER', `Spawning server/run.sh on ${host}:${port}...`);
  const proc = spawn('bash', ['server/run.sh'], {
    cwd: ROOT,
    env: { ...process.env, HOST: host, PORT: port },
    stdio: ['ignore', 'pipe', 'pipe'],
  });
  let logs = '';
  proc.stdout?.on('data', (d) => { logs += d.toString(); });
  proc.stderr?.on('data', (d) => { logs += d.toString(); });

  const deadline = Date.now() + 30000;
  while (Date.now() < deadline) {
    if (proc.exitCode !== null) {
      throw new Error(`server/run.sh exited prematurely (${proc.exitCode}):\n${logs}`);
    }
    const h = await checkHealth(baseUrl);
    if (h) return { health: h, proc };
    await sleep(400);
  }
  proc.kill('SIGTERM');
  throw new Error(`Timed out waiting for server at ${baseUrl}:\n${logs}`);
}

// ---------------------------------------------------------------------------
// Minimal Pure-Node ZIP + 3MF XML + 2-Manifold Verifier
// ---------------------------------------------------------------------------
function extractZipEntries(zipBuf) {
  const entries = new Map();
  // Find End of Central Directory (0x06054b50)
  let eocdOffset = -1;
  const minOffset = Math.max(0, zipBuf.length - 65557);
  for (let i = zipBuf.length - 22; i >= minOffset; i -= 1) {
    if (zipBuf.readUInt32LE(i) === 0x06054b50) {
      eocdOffset = i;
      break;
    }
  }
  if (eocdOffset < 0) {
    throw new Error('Invalid ZIP buffer: EOCD signature not found');
  }
  const totalEntries = zipBuf.readUInt16LE(eocdOffset + 10);
  let cdOffset = zipBuf.readUInt32LE(eocdOffset + 16);

  for (let idx = 0; idx < totalEntries; idx += 1) {
    if (zipBuf.readUInt32LE(cdOffset) !== 0x02014b50) {
      throw new Error(`Invalid central directory header at ${cdOffset}`);
    }
    const method = zipBuf.readUInt16LE(cdOffset + 10);
    const compSize = zipBuf.readUInt32LE(cdOffset + 20);
    const nameLen = zipBuf.readUInt16LE(cdOffset + 28);
    const extraLen = zipBuf.readUInt16LE(cdOffset + 30);
    const commentLen = zipBuf.readUInt16LE(cdOffset + 32);
    const localHeaderOff = zipBuf.readUInt32LE(cdOffset + 42);
    const name = zipBuf.subarray(cdOffset + 46, cdOffset + 46 + nameLen).toString('utf8');
    cdOffset += 46 + nameLen + extraLen + commentLen;

    if (zipBuf.readUInt32LE(localHeaderOff) !== 0x04034b50) {
      throw new Error(`Invalid local file header for ${name}`);
    }
    const lNameLen = zipBuf.readUInt16LE(localHeaderOff + 26);
    const lExtraLen = zipBuf.readUInt16LE(localHeaderOff + 28);
    const dataStart = localHeaderOff + 30 + lNameLen + lExtraLen;
    const compData = zipBuf.subarray(dataStart, dataStart + compSize);

    let data;
    if (method === 0) {
      data = Buffer.from(compData);
    } else if (method === 8) {
      data = zlib.inflateRawSync(compData);
    } else {
      throw new Error(`Unsupported ZIP compression method ${method} for ${name}`);
    }
    entries.set(name, data);
  }
  return entries;
}

function parseXmlAttributes(attrStr) {
  const attrs = {};
  const re = /([A-Za-z0-9_:-]+)\s*=\s*"([^"]*)"/g;
  let m;
  while ((m = re.exec(attrStr)) !== null) {
    attrs[m[1]] = m[2];
  }
  return attrs;
}

function parse3mfModel(zipBuf) {
  const entries = extractZipEntries(zipBuf);
  const modelBuf = entries.get('3D/3dmodel.model');
  assert(modelBuf, '3MF archive missing 3D/3dmodel.model');
  const xml = modelBuf.toString('utf8');

  const titleMatch = xml.match(/<metadata\s+name="Title">([^<]*)<\/metadata>/);
  const title = titleMatch ? titleMatch[1] : '';

  const baseMaterials = [];
  const baseBlock = xml.match(/<basematerials\b[^>]*>([\s\S]*?)<\/basematerials>/);
  if (baseBlock) {
    const baseRe = /<base\b([^>]*)\/>/g;
    let m;
    while ((m = baseRe.exec(baseBlock[1])) !== null) {
      baseMaterials.push(parseXmlAttributes(m[1]));
    }
  }

  const colorGroup = [];
  const cgBlock = xml.match(/<m:colorgroup\b[^>]*>([\s\S]*?)<\/m:colorgroup>/);
  if (cgBlock) {
    const colRe = /<m:color\b([^>]*)\/>/g;
    let m;
    while ((m = colRe.exec(cgBlock[1])) !== null) {
      colorGroup.push(parseXmlAttributes(m[1]));
    }
  }

  const vertices = [];
  const vRe = /<vertex\s+x="([^"]+)"\s+y="([^"]+)"\s+z="([^"]+)"\s*\/>/g;
  let vm;
  while ((vm = vRe.exec(xml)) !== null) {
    vertices.push(Number(vm[1]), Number(vm[2]), Number(vm[3]));
  }
  const verts = new Float64Array(vertices);
  const vertexCount = verts.length / 3;
  assert(vertexCount > 100, `Expected > 100 vertices in 3MF, got ${vertexCount}`);

  const faceIndices = [];
  const faceP1 = [];
  const tRe = /<triangle\s+v1="(\d+)"\s+v2="(\d+)"\s+v3="(\d+)"([^>]*)\/>/g;
  let tm;
  while ((tm = tRe.exec(xml)) !== null) {
    const a = Number(tm[1]);
    const b = Number(tm[2]);
    const c = Number(tm[3]);
    const p1m = tm[4].match(/\bp1="(\d+)"/);
    const p1 = p1m ? Number(p1m[1]) : 0;
    faceIndices.push(a, b, c);
    faceP1.push(p1);
  }
  const faces = new Int32Array(faceIndices);
  const colors = new Int32Array(faceP1);
  const faceCount = colors.length;
  assert(faceCount > 100, `Expected > 100 triangles in 3MF, got ${faceCount}`);

  let minX = Infinity, maxX = -Infinity;
  let minY = Infinity, maxY = -Infinity;
  let minZ = Infinity, maxZ = -Infinity;
  for (let i = 0; i < vertexCount; i += 1) {
    const x = verts[i * 3];
    const y = verts[i * 3 + 1];
    const z = verts[i * 3 + 2];
    if (x < minX) minX = x;
    if (x > maxX) maxX = x;
    if (y < minY) minY = y;
    if (y > maxY) maxY = y;
    if (z < minZ) minZ = z;
    if (z > maxZ) maxZ = z;
  }

  return {
    title,
    baseMaterials,
    colorGroup,
    vertexCount,
    faceCount,
    verts,
    faces,
    colors,
    bbox: {
      minX, maxX, minY, maxY, minZ, maxZ,
      spanX: maxX - minX,
      spanY: maxY - minY,
      spanZ: maxZ - minZ,
    },
  };
}

function checkManifold3mf(vertexCount, faces) {
  assert(vertexCount < 16_000_000, `Vertex count ${vertexCount} exceeds 24-bit edge packing limit`);
  const STRIDE = 16_777_216;
  const halfEdges = new Map();
  const undirEdges = new Map();
  const faceCount = faces.length / 3;

  const inc = (map, key) => {
    map.set(key, (map.get(key) || 0) + 1);
  };

  for (let f = 0; f < faceCount; f += 1) {
    const a = faces[f * 3];
    const b = faces[f * 3 + 1];
    const c = faces[f * 3 + 2];
    const edges = [[a, b], [b, c], [c, a]];
    for (const [u, v] of edges) {
      inc(halfEdges, u * STRIDE + v);
      const lo = u < v ? u : v;
      const hi = u < v ? v : u;
      inc(undirEdges, lo * STRIDE + hi);
    }
  }

  let badUndirEdges = 0;
  for (const count of undirEdges.values()) {
    if (count !== 2) badUndirEdges += 1;
  }
  let badHalfEdges = 0;
  for (const count of halfEdges.values()) {
    if (count !== 1) badHalfEdges += 1;
  }
  return { badUndirEdges, badHalfEdges };
}

// ---------------------------------------------------------------------------
// DOM Interaction Helpers
// ---------------------------------------------------------------------------
async function setInputAndCommit(page, selector, valueStr) {
  await page.waitForSelector(selector, { visible: true, timeout: 15000 });
  const ok = await page.evaluate((sel, val) => {
    const el = document.querySelector(sel);
    if (!el) return false;
    el.focus();
    const proto = el instanceof HTMLTextAreaElement
      ? HTMLTextAreaElement.prototype
      : HTMLInputElement.prototype;
    const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
    if (setter) {
      setter.call(el, val);
    } else {
      el.value = val;
    }
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
    return true;
  }, selector, String(valueStr));
  assert(ok, `Input ${selector} not found`);
  await page.focus(selector);
  await page.keyboard.press('Enter');
  await page.evaluate((sel) => {
    const el = document.querySelector(sel);
    if (el) el.blur();
  }, selector);
  await sleep(150);
}

async function setSearchQuery(page, valueStr) {
  await page.waitForSelector('input[aria-label="搜索地点"]', { visible: true, timeout: 15000 });
  const ok = await page.evaluate((val) => {
    const el = document.querySelector('input[aria-label="搜索地点"]');
    if (!el) return false;
    el.focus();
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set;
    if (setter) setter.call(el, val);
    else el.value = val;
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
    return true;
  }, String(valueStr));
  assert(ok, 'Search input [aria-label="搜索地点"] not found');
  await sleep(200);
}

// Regression: parseCoordinateInput must tolerate ASCII/Chinese separators and km/公里 units,
// surfacing the [data-testid="coord-jump-option"] quick-jump entry.
async function assertCoordinateQuickJump(page, rawInput, expected = {}) {
  await setSearchQuery(page, rawInput);
  await page.waitForSelector('[data-testid="coord-jump-option"]', { visible: true, timeout: 5000 });
  const option = await page.evaluate(() => {
    const el = document.querySelector('[data-testid="coord-jump-option"]');
    return el ? { text: (el.textContent || '').trim() } : null;
  });
  assert(option, `[data-testid="coord-jump-option"] not visible for coordinate input "${rawInput}"`);
  if (expected.spanLabel) {
    assert(
      option.text.includes(expected.spanLabel),
      `Coordinate quick-jump for "${rawInput}" did not show span ${expected.spanLabel}: "${option.text}"`
    );
  }
  await page.click('[data-testid="coord-jump-option"]');
  await sleep(700);
  const loc = await getLocationTexts(page);
  const { lon, lat } = expected;
  assert(Math.abs(loc.lon - lon) < 0.01, `Quick-jump lon for "${rawInput}": expected ~${lon}, got ${loc.lon}`);
  assert(Math.abs(loc.lat - lat) < 0.01, `Quick-jump lat for "${rawInput}": expected ~${lat}, got ${loc.lat}`);
  return { option, loc };
}

async function setRangeValue(page, selector, valueNum) {
  await page.waitForSelector(selector, { visible: true, timeout: 15000 });
  await page.evaluate((sel, val) => {
    const el = document.querySelector(sel);
    if (!el) throw new Error(`Range input ${sel} not found`);
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set;
    if (setter) setter.call(el, String(val));
    else el.value = String(val);
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  }, selector, valueNum);
  await sleep(150);
}

async function setCenterAndSpan(page, lon, lat, spanKm) {
  await setInputAndCommit(page, 'input[aria-label="中心经度"]', String(lon));
  await setInputAndCommit(page, 'input[aria-label="中心纬度"]', String(lat));
  if (spanKm !== undefined) {
    await setRangeValue(page, '#span-range', spanKm);
  }
  // Allow debounced reverse-geocode (~450ms) to settle
  await sleep(900);
}

async function getLocationTexts(page) {
  return page.evaluate(() => {
    const nameInput = document.querySelector('[aria-label="地点名称"]');
    const headerName = document.querySelector('.project-name strong')?.textContent?.trim() || '';
    const hudName = document.querySelector('.hud-location h1')?.textContent?.trim() || '';
    const sidebarText = document.querySelector('.generate-wrap p')?.textContent?.trim() || '';
    const inputVal = nameInput && 'value' in nameInput ? String(nameInput.value).trim() : null;
    const lonEl = document.querySelector('input[aria-label="中心经度"]');
    const latEl = document.querySelector('input[aria-label="中心纬度"]');
    return {
      inputVal,
      headerName,
      hudName,
      sidebarText,
      lon: lonEl ? Number(lonEl.value) : NaN,
      lat: latEl ? Number(latEl.value) : NaN,
    };
  });
}

async function selectWaterMode(page, mode) {
  await page.select('.water-section select', mode);
  await sleep(150);
}

async function selectExportFormat(page, formatLabelRegex) {
  const clicked = await page.evaluate((patternSrc) => {
    const re = new RegExp(patternSrc);
    const buttons = Array.from(document.querySelectorAll('.format-list button'));
    const target = buttons.find((b) => re.test(b.textContent || ''));
    if (!target) return false;
    target.click();
    return true;
  }, formatLabelRegex.source);
  assert(clicked, `Could not select export format matching ${formatLabelRegex}`);
  await sleep(100);
}

async function selectExportCols(page, cols) {
  const clicked = await page.evaluate((targetCols) => {
    const buttons = Array.from(document.querySelectorAll('.export-panel .segmented button'));
    const target = buttons.find((b) => (b.textContent || '').trim().startsWith(String(targetCols)));
    if (!target) return false;
    target.click();
    return true;
  }, cols);
  if (clicked) await sleep(100);
}

async function clickShapeButton(page, shapeLabel) {
  const clicked = await page.evaluate((label) => {
    const buttons = Array.from(document.querySelectorAll('.shape-switch button'));
    const target = buttons.find((b) => (b.textContent || '').trim() === label || (b.getAttribute('title') || '').includes(label));
    if (!target) return false;
    target.click();
    return true;
  }, shapeLabel);
  assert(clicked, `Shape button "${shapeLabel}" not found`);
  await sleep(250);
}

async function generatePreviewAndWait(page, timeoutMs) {
  await page.waitForSelector('button.generate-button:not(:disabled)', { timeout: 15000 });
  const prevHud = await page.evaluate(() => document.querySelector('.hud-location h1')?.textContent || '');
  await page.click('button.generate-button');

  // Wait for loading overlay or HUD completion
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    const state = await page.evaluate(() => {
      const loading = !!document.querySelector('.viewport-loading');
      const err = document.querySelector('.viewport-error p')?.textContent?.trim() || '';
      const hud = document.querySelector('.hud-location h1')?.textContent?.trim() || '';
      const canvas = document.querySelector('.three-mount canvas');
      return {
        loading,
        err,
        hud,
        hasCanvas: !!canvas && canvas.width > 0 && canvas.height > 0,
      };
    });
    if (state.err) {
      throw new Error(`Preview generation failed in UI: ${state.err}`);
    }
    if (!state.loading && state.hud && state.hasCanvas) {
      // Wait 2 animation frames so Three.js mesh & compass settle
      await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
      return state;
    }
    await sleep(300);
  }
  throw new Error(`Timed out waiting for 3D preview generation (prevHud=${prevHud})`);
}

async function exportAndFetch3mf(page, baseUrl, timeoutMs) {
  await page.waitForSelector('button.export-button:not(:disabled)', { timeout: 15000 });

  // Intercept the POST /api/export and subsequent GET /api/jobs/{jobId} responses
  let jobId = null;
  let lastJobPayload = null;
  const onResponse = async (res) => {
    try {
      const u = res.url();
      if (u.includes('/api/export') && res.request().method() === 'POST') {
        const body = await res.json();
        if (body?.jobId) jobId = body.jobId;
      } else if (jobId && u.includes(`/api/jobs/${encodeURIComponent(jobId)}`) && !u.endsWith('/download')) {
        const body = await res.json();
        lastJobPayload = body;
      }
    } catch {
      // ignore non-JSON or aborted responses
    }
  };
  page.on('response', onResponse);

  try {
    await page.click('button.export-button');
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      const ui = await page.evaluate(() => {
        const err = document.querySelector('.export-error')?.textContent?.trim() || '';
        const readyBtn = document.querySelector('button.download-ready');
        const readyText = readyBtn?.textContent?.trim() || '';
        return { err, ready: !!readyBtn, readyText };
      });
      if (ui.err) {
        throw new Error(`Export failed in UI: ${ui.err}`);
      }
      const status = String(lastJobPayload?.status || '').toLowerCase();
      if (ui.ready && ['done', 'complete', 'completed', 'success', 'succeeded', 'finished'].includes(status)) {
        const dlPath = lastJobPayload.result?.downloadUrl || lastJobPayload.downloadUrl || `/api/jobs/${encodeURIComponent(jobId)}/download`;
        const dlUrl = dlPath.startsWith('http') ? dlPath : `${baseUrl}${dlPath}`;
        const dlRes = await fetch(dlUrl);
        assert.equal(dlRes.status, 200, `Download returned HTTP ${dlRes.status}`);
        const contentDisposition = dlRes.headers.get('content-disposition') || '';
        const buf = Buffer.from(await dlRes.arrayBuffer());
        return {
          jobId,
          job: lastJobPayload,
          uiReadyText: ui.readyText,
          contentDisposition,
          buffer: buf,
        };
      }
      await sleep(300);
    }
    throw new Error(`Timed out waiting for export completion (jobId=${jobId}, status=${lastJobPayload?.status})`);
  } finally {
    page.off('response', onResponse);
  }
}

// Helper for finding base-ring / toggle controls by aria-label or label text
async function setSwitchByLabel(page, labelNames, targetChecked) {
  const candidates = Array.isArray(labelNames) ? labelNames : [labelNames];
  const clickResult = await page.evaluate((names, desired) => {
    const readChecked = (el) => {
      if (el instanceof HTMLInputElement && el.type === 'checkbox') return el.checked;
      return el.getAttribute('aria-checked') === 'true';
    };
    for (const name of names) {
      const ariaSwitch = document.querySelector(`[aria-label="${name}"]`);
      if (ariaSwitch) {
        if (readChecked(ariaSwitch) !== desired) ariaSwitch.click();
        return { found: true, mode: 'aria', key: name };
      }
    }
    // Fallback: match .inline-setting or <label> text
    for (const row of document.querySelectorAll('.inline-setting, label')) {
      const txt = row.textContent || '';
      if (!names.some((n) => txt.includes(n))) continue;
      const btn = row.querySelector('button[role="switch"], input[type="checkbox"]');
      if (btn) {
        if (readChecked(btn) !== desired) btn.click();
        return { found: true, mode: 'row', key: txt.trim().slice(0, 30) };
      }
    }
    return { found: false };
  }, candidates, targetChecked);
  assert(clickResult.found, `Switch/checkbox for "${candidates.join(' / ')}" not found`);
  await sleep(150);
  const actualChecked = await page.evaluate((names) => {
    const readChecked = (el) => {
      if (el instanceof HTMLInputElement && el.type === 'checkbox') return el.checked;
      return el.getAttribute('aria-checked') === 'true';
    };
    for (const name of names) {
      const ariaSwitch = document.querySelector(`[aria-label="${name}"]`);
      if (ariaSwitch) return readChecked(ariaSwitch);
    }
    for (const row of document.querySelectorAll('.inline-setting, label')) {
      const txt = row.textContent || '';
      if (!names.some((n) => txt.includes(n))) continue;
      const btn = row.querySelector('button[role="switch"], input[type="checkbox"]');
      if (btn) return readChecked(btn);
    }
    return null;
  }, candidates);
  assert.equal(actualChecked, targetChecked, `Failed to set "${candidates[0]}" to ${targetChecked}`);
}

async function setInputByLabel(page, labelNames, valueStr) {
  const candidates = Array.isArray(labelNames) ? labelNames : [labelNames];
  const result = await page.evaluate((names, val) => {
    let input = null;
    for (const name of names) {
      input = document.querySelector(`input[aria-label="${name}"]`);
      if (input) break;
    }
    if (!input) {
      for (const lbl of document.querySelectorAll('label')) {
        if (!names.some((n) => (lbl.textContent || '').includes(n))) continue;
        const forId = lbl.getAttribute('for');
        input = forId ? document.getElementById(forId) : lbl.querySelector('input');
        if (!input) {
          input = lbl.closest('.compact-control, .range-label, .field-stacked, div')?.querySelector('input') || null;
        }
        if (input) break;
      }
    }
    if (!input) return { found: false };
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')?.set;
    if (setter) setter.call(input, String(val));
    else input.value = String(val);
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
    return { found: true, value: input.value };
  }, candidates, String(valueStr));
  assert(result.found, `Input for "${candidates.join(' / ')}" not found`);
  await sleep(150);
}

function shortestAngleDiffDeg(a, b) {
  return ((((a - b + 540) % 360) + 360) % 360) - 180;
}

function parseCssTransformAngleDeg(transformStr) {
  if (!transformStr || transformStr === 'none') return 0;
  const m = transformStr.match(/^matrix\(([^)]+)\)$/);
  if (!m) return NaN;
  const nums = m[1].split(',').map((s) => Number(s.trim()));
  if (nums.length < 2 || !Number.isFinite(nums[0]) || !Number.isFinite(nums[1])) return NaN;
  return (Math.atan2(nums[1], nums[0]) * 180) / Math.PI;
}

// ---------------------------------------------------------------------------
// Main E2E Suite
// ---------------------------------------------------------------------------
async function main() {
  const opts = parseArgs(process.argv.slice(2));
  const { health, proc } = await ensureServer(opts.url, opts.spawnServer);
  logStep('INIT', `Connected to ${opts.url} (service=${health.service}, version=${health.version})`);

  const dlDir = await fs.mkdtemp(path.join(os.tmpdir(), 'earthprinter-e2e-'));
  const browser = await puppeteer.launch({
    executablePath: CHROME_BIN,
    headless: true,
    args: [
      '--no-sandbox',
      '--disable-dev-shm-usage',
      '--use-gl=angle',
      '--use-angle=swiftshader',
      '--enable-unsafe-swiftshader',
      '--hide-scrollbars',
      '--window-size=1600,1000',
    ],
  });

  const pageErrors = [];
  const consoleErrors = [];
  const webglErrors = [];
  const apiErrors = [];
  let latestPreviewPayload = null;

  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1600, height: 1000, deviceScaleFactor: 1 });
    const cdp = await page.createCDPSession();
    await cdp.send('Page.setDownloadBehavior', { behavior: 'allow', downloadPath: dlDir });

    page.on('pageerror', (err) => pageErrors.push(String(err)));
    page.on('console', (msg) => {
      if (msg.type() === 'error') {
        const text = msg.text();
        // Ignore third-party basemap tile network errors when offline
        if (/openstreetmap\.org|arcgisonline\.com|tile|Failed to fetch.*tile/i.test(text)) {
          return;
        }
        if (/webgl|gl_error|context lost/i.test(text)) {
          webglErrors.push(text);
        }
        consoleErrors.push(text);
      }
    });
    page.on('response', async (res) => {
      const u = res.url();
      if (u.startsWith(opts.url + '/api/') && res.status() >= 500) {
        apiErrors.push(`${res.status()} ${u}`);
      }
      if (u.includes('/api/preview') && res.request().method() === 'POST' && !u.includes('/jobs') && res.status() === 200) {
        try { latestPreviewPayload = await res.json(); } catch {}
      } else if ((u.includes('/api/preview/jobs/') || u.includes('/api/jobs/')) && !u.endsWith('/download') && res.status() === 200) {
        try {
          const body = await res.json();
          if (body?.result?.demF32Base64) latestPreviewPayload = body.result;
        } catch {}
      }
    });

    await page.goto(opts.url, { waitUntil: 'domcontentloaded', timeout: 60000 });
    await page.waitForSelector('#span-range', { timeout: 20000 });
    await sleep(600);

    // =========================================================================
    // 1. AC-Name (Location 1: 124.679, 42.1419, 6.8 km)
    // =========================================================================
    logStep('AC-Name', 'Jumping to 124.679, 42.1419 (6.8 km) and verifying location naming...');
    const searchInput = await page.$('input[aria-label="搜索地点"]');
    assert(searchInput, 'Search input not found');
    await setInputAndCommit(page, 'input[aria-label="搜索地点"]', '124.679 42.1419 6.8km');
    await sleep(700);
    // Check if smart coordinate parser already jumped; if not, use center inputs + span slider
    let loc1 = await getLocationTexts(page);
    if (Math.abs(loc1.lon - 124.679) > 0.01 || Math.abs(loc1.lat - 42.1419) > 0.01) {
      await setCenterAndSpan(page, 124.679, 42.1419, 6.8);
      loc1 = await getLocationTexts(page);
    } else {
      await sleep(600);
      loc1 = await getLocationTexts(page);
    }
    assert(Math.abs(loc1.lon - 124.679) < 0.01, `Expected lon ~124.679, got ${loc1.lon}`);
    assert(Math.abs(loc1.lat - 42.1419) < 0.01, `Expected lat ~42.1419, got ${loc1.lat}`);
    assert(loc1.headerName && !loc1.headerName.includes('蒲石河'), `Header still shows 蒲石河: "${loc1.headerName}"`);
    assert(loc1.sidebarText && !loc1.sidebarText.includes('蒲石河'), `Sidebar still shows 蒲石河: "${loc1.sidebarText}"`);
    if (loc1.inputVal !== null) {
      assert(loc1.inputVal.length > 0 && !loc1.inputVal.includes('蒲石河'), `Location input shows 蒲石河: "${loc1.inputVal}"`);
    }
    logStep('AC-Name', `Location 1 UI name = "${loc1.headerName}"`);

    // Regression: smart coordinate quick-jump accepts ASCII/Chinese separators and km/公里 units.
    logStep('AC-Name', 'Verifying coordinate quick-jump for ASCII and Chinese separator/unit variants...');
    const jumpAscii = await assertCoordinateQuickJump(page, '124.679,42.1419,6.8km', {
      lon: 124.679,
      lat: 42.1419,
      spanLabel: '6.8',
    });
    const jumpChinese = await assertCoordinateQuickJump(page, '124.679，42.1419，10公里', {
      lon: 124.679,
      lat: 42.1419,
      spanLabel: '10.0',
    });
    logStep(
      'AC-Name',
      `Quick-jump options OK: ASCII "${jumpAscii.option.text.slice(0, 48)}" / Chinese "${jumpChinese.option.text.slice(0, 48)}"`
    );

    // =========================================================================
    // 2. AC-Favorites
    // =========================================================================
    logStep('AC-Favorites', 'Saving 124.679, 42.1419 to favorites and testing reload persistence...');
    await page.evaluate(() => localStorage.removeItem('georelief.favorites.v1'));
    await page.reload({ waitUntil: 'domcontentloaded', timeout: 60000 });
    await page.waitForSelector('#span-range', { timeout: 20000 });
    await setCenterAndSpan(page, 124.679, 42.1419, 6.8);
    const savedLoc = await getLocationTexts(page);
    assert(!savedLoc.headerName.includes('蒲石河'), `Unexpected 蒲石河 before saving favorite: ${savedLoc.headerName}`);

    const saveFavBtn = await page.$('[aria-label="收藏当前地点"]');
    assert(saveFavBtn, 'Favorite save button [aria-label="收藏当前地点"] not found');
    await saveFavBtn.click();
    await sleep(300);

    const favRaw1 = await page.evaluate(() => localStorage.getItem('georelief.favorites.v1'));
    assert(favRaw1, 'localStorage["georelief.favorites.v1"] was not populated');
    const favParsed1 = JSON.parse(favRaw1);
    assert(Array.isArray(favParsed1) && favParsed1.length === 1, `Expected 1 favorite, got ${favRaw1}`);
    assert(Math.abs(favParsed1[0].center[0] - 124.679) < 0.01, 'Saved favorite lon mismatch');
    assert(Math.abs(favParsed1[0].center[1] - 42.1419) < 0.01, 'Saved favorite lat mismatch');
    await page.waitForSelector('[data-testid="favorites-list"] [data-testid="favorite-item"]', { timeout: 5000 });

    // Reload page and confirm favorite persists
    await page.reload({ waitUntil: 'domcontentloaded', timeout: 60000 });
    await page.waitForSelector('[data-testid="favorites-list"] [data-testid="favorite-item"]', { timeout: 10000 });

    // Switch away to a preset (e.g. 蒲石河 or 玉龙雪山)
    await page.evaluate(() => {
      const btn = Array.from(document.querySelectorAll('.preset-pills button')).find((b) =>
        /玉龙雪山|富士山|天荒坪|蒲石河/.test(b.textContent || '')
      );
      if (!btn) throw new Error('No preset button found');
      btn.click();
    });
    await sleep(400);
    const switchedLoc = await getLocationTexts(page);
    assert(Math.abs(switchedLoc.lat - 42.1419) > 0.5, 'Failed to switch away from saved favorite');

    // Click saved favorite to restore 124.679, 42.1419
    await page.evaluate(() => {
      const item = document.querySelector('[data-testid="favorite-item"]');
      if (!item) throw new Error('Favorite item missing');
      const applyBtn = item.querySelector('button:not([aria-label^="删除收藏"])') || item;
      applyBtn.click();
    });
    await sleep(400);
    const restoredLoc = await getLocationTexts(page);
    assert(Math.abs(restoredLoc.lon - 124.679) < 0.01, `Favorite restore lon mismatch: ${restoredLoc.lon}`);
    assert(Math.abs(restoredLoc.lat - 42.1419) < 0.01, `Favorite restore lat mismatch: ${restoredLoc.lat}`);

    // Delete favorite and reload to verify deletion persists
    const delBtn = await page.$('[aria-label^="删除收藏"]');
    assert(delBtn, 'Delete favorite button [aria-label^="删除收藏"] not found');
    await delBtn.click();
    await sleep(300);

    const favAfterDel = await page.evaluate(() => JSON.parse(localStorage.getItem('georelief.favorites.v1') || '[]'));
    assert.equal(favAfterDel.length, 0, 'Favorite was not removed from localStorage');
    await page.reload({ waitUntil: 'domcontentloaded', timeout: 60000 });
    await page.waitForSelector('#span-range', { timeout: 20000 });
    const favCountAfterReload = await page.evaluate(() => ({
      domCount: document.querySelectorAll('[data-testid="favorite-item"]').length,
      lsCount: JSON.parse(localStorage.getItem('georelief.favorites.v1') || '[]').length,
    }));
    assert.equal(favCountAfterReload.domCount, 0, 'Deleted favorite reappeared in DOM after reload');
    assert.equal(favCountAfterReload.lsCount, 0, 'Deleted favorite reappeared in localStorage after reload');
    logStep('AC-Favorites', 'Save, reload persistence, restore, and delete verified.');

    // =========================================================================
    // 3. AC-Water & Preview for 124.679, 42.1419, 6.8 km
    // =========================================================================
    logStep('AC-Water', 'Generating preview for 124.679, 42.1419 (6.8 km)...');
    await setCenterAndSpan(page, 124.679, 42.1419, 6.8);
    await selectWaterMode(page, 'auto');
    latestPreviewPayload = null;
    await generatePreviewAndWait(page, opts.timeoutMs);

    const qyLocAfterPreview = await getLocationTexts(page);
    assert(!qyLocAfterPreview.hudName.includes('蒲石河'), `HUD name still contains 蒲石河: ${qyLocAfterPreview.hudName}`);

    assert(latestPreviewPayload, 'Did not capture /api/preview payload');
    assert(
      latestPreviewPayload.waterPixelCount > 500,
      `Expected waterPixelCount > 500 for Qingyuan, got ${latestPreviewPayload.waterPixelCount}`
    );
    assert(latestPreviewPayload.waterValidation, 'Missing waterValidation in preview payload');
    assert.equal(latestPreviewPayload.waterValidation.checked, true, 'waterValidation.checked should be true');
    assert.equal(latestPreviewPayload.waterValidation.passed, true, 'waterValidation.passed should be true');
    assert(latestPreviewPayload.waterValidation.flatWaterCount >= 1, 'Expected flatWaterCount >= 1');

    const waterBadge = await page.evaluate(() => {
      const badge = document.querySelector('[data-testid="water-validation-badge"]');
      return badge
        ? { text: badge.textContent?.trim() || '', title: badge.getAttribute('title') || '' }
        : null;
    });
    assert(waterBadge, '[data-testid="water-validation-badge"] not found when flatWaterCount > 0');
    assert(
      waterBadge.text.includes('水面水平校验通过'),
      `Expected [data-testid="water-validation-badge"] to show "水面水平校验通过", got "${waterBadge.text}"`
    );
    assert(waterBadge.title.length > 0, 'water-validation-badge title attribute is empty; expected elevation deviation details');
    assert(
      /(?:m\b|米)/.test(waterBadge.title),
      `water-validation-badge title is missing an elevation deviation value in metres: "${waterBadge.title}"`
    );
    logStep(
      'AC-Water',
      `Preview OK: waterPixels=${latestPreviewPayload.waterPixelCount}, flatBodies=${latestPreviewPayload.waterValidation.flatWaterCount}, badge="${waterBadge.text}", title="${waterBadge.title}"`
    );

    // =========================================================================
    // 4. AC-Compass (Smooth continuous 350° <-> 10° crossing due North)
    // =========================================================================
    logStep('AC-Compass', 'Testing compass continuity across 350° <-> 10° due North...');
    const compassInfo = await page.evaluate(() => {
      const ctrl = document.querySelector('[data-testid="compass-control"], .orientation-widget, .compass-btn');
      const dial = document.querySelector('.compass-dial');
      if (!ctrl || !dial) return null;
      const cs = getComputedStyle(dial);
      const rect = document.querySelector('.three-mount canvas')?.getBoundingClientRect();
      return {
        transition: cs.transition,
        transitionDuration: cs.transitionDuration,
        azimuthAttr: ctrl.getAttribute('data-azimuth-deg'),
        canvasRect: rect ? { x: rect.x, y: rect.y, width: rect.width, height: rect.height } : null,
      };
    });
    assert(compassInfo && compassInfo.canvasRect, 'Compass control or Three.js canvas not found');
    assert(compassInfo.azimuthAttr !== null, 'Missing data-azimuth-deg attribute on compass control');
    assert(
      compassInfo.transition === 'none' || compassInfo.transitionDuration === '0s',
      `Expected .compass-dial transition to be none/0s, got transition="${compassInfo.transition}", duration="${compassInfo.transitionDuration}"`
    );

    // Reset to face North first
    await page.click('[data-testid="compass-control"], .orientation-widget, .compass-btn');
    await sleep(250);

    const cx = compassInfo.canvasRect.x + compassInfo.canvasRect.width * 0.5;
    const cy = compassInfo.canvasRect.y + compassInfo.canvasRect.height * 0.55;

    async function sampleCompass() {
      return page.evaluate(() => {
        const ctrl = document.querySelector('[data-testid="compass-control"], .orientation-widget, .compass-btn');
        const dial = document.querySelector('.compass-dial');
        const deg = Number(ctrl?.getAttribute('data-azimuth-deg'));
        const wrappedAttr = ctrl?.getAttribute('data-azimuth-wrapped');
        const wrapped = wrappedAttr !== null ? Number(wrappedAttr) : ((deg % 360) + 360) % 360;
        const transform = dial ? getComputedStyle(dial).transform : 'none';
        return { deg, wrapped, transform };
      });
    }

    // Move cursor to one side of North (~20° away)
    await page.mouse.move(cx, cy);
    await page.mouse.down();
    for (let i = 1; i <= 15; i += 1) {
      await page.mouse.move(cx - i * 8, cy);
      await sleep(16);
    }
    await page.mouse.up();
    await sleep(350);

    const sweepSamples = [];
    // Pass 1: Drag smoothly across due North to the opposite side (~+240px)
    await page.mouse.move(cx, cy);
    await page.mouse.down();
    for (let i = 1; i <= 40; i += 1) {
      await page.mouse.move(cx + i * 6, cy);
      await sleep(16);
      sweepSamples.push({ phase: 'pass1', ...(await sampleCompass()) });
    }
    await page.mouse.up();
    for (let i = 0; i < 10; i += 1) {
      await sleep(25);
      sweepSamples.push({ phase: 'pass1_settle', ...(await sampleCompass()) });
    }

    // Pass 2: Drag smoothly back across due North (~-240px)
    await page.mouse.move(cx, cy);
    await page.mouse.down();
    for (let i = 1; i <= 40; i += 1) {
      await page.mouse.move(cx - i * 6, cy);
      await sleep(16);
      sweepSamples.push({ phase: 'pass2', ...(await sampleCompass()) });
    }
    await page.mouse.up();
    for (let i = 0; i < 10; i += 1) {
      await sleep(25);
      sweepSamples.push({ phase: 'pass2_settle', ...(await sampleCompass()) });
    }

    let maxStepDelta = 0;
    let maxCssStepDelta = 0;
    let sawHighSide = false; // e.g. 335..358
    let sawLowSide = false;  // e.g. 2..25
    let pass1Net = 0;
    let pass2Net = 0;

    for (let i = 0; i < sweepSamples.length; i += 1) {
      const s = sweepSamples[i];
      assert(Number.isFinite(s.deg), `Invalid data-azimuth-deg at step ${i}`);
      const w = ((s.wrapped % 360) + 360) % 360;
      if (w >= 335 && w <= 358) sawHighSide = true;
      if (w >= 2 && w <= 25) sawLowSide = true;

      if (i > 0) {
        const prev = sweepSamples[i - 1];
        const rawDelta = Math.abs(s.deg - prev.deg);
        if (rawDelta > maxStepDelta) maxStepDelta = rawDelta;
        assert(rawDelta < 30, `Compass azimuth jump >= 30° at step ${i}: ${prev.deg} -> ${s.deg}`);

        const aPrev = parseCssTransformAngleDeg(prev.transform);
        const aCurr = parseCssTransformAngleDeg(s.transform);
        if (Number.isFinite(aPrev) && Number.isFinite(aCurr)) {
          const cssDelta = Math.abs(shortestAngleDiffDeg(aCurr, aPrev));
          if (cssDelta > maxCssStepDelta) maxCssStepDelta = cssDelta;
          assert(cssDelta < 30, `CSS .compass-dial transform jump >= 30° at step ${i}: ${aPrev} -> ${aCurr}`);
        }
        if (s.phase === 'pass1' && prev.phase === 'pass1') pass1Net += s.deg - prev.deg;
        if (s.phase === 'pass2' && prev.phase === 'pass2') pass2Net += s.deg - prev.deg;
      }
    }
    assert(sawHighSide && sawLowSide, `Drag did not cross both sides of due North (sawHigh=${sawHighSide}, sawLow=${sawLowSide})`);
    assert(pass1Net * pass2Net < 0, `Pass1 (${pass1Net.toFixed(1)}°) and Pass2 (${pass2Net.toFixed(1)}°) did not rotate in opposite directions`);
    logStep(
      'AC-Compass',
      `Crossed North both ways cleanly: maxStepDelta=${maxStepDelta.toFixed(2)}°, maxCssStepDelta=${maxCssStepDelta.toFixed(2)}°, pass1Net=${pass1Net.toFixed(1)}°, pass2Net=${pass2Net.toFixed(1)}°`
    );

    // =========================================================================
    // 5. AC-Water 3MF Export Verification (Qingyuan 124.679, 42.1419, 6.8 km)
    // =========================================================================
    logStep('AC-Water-3MF', 'Exporting 3MF for 124.679, 42.1419 (no base ring) and inspecting mesh XML...');
    await selectExportFormat(page, /3MF/i);
    await selectExportCols(page, 256);
    const qyExport = await exportAndFetch3mf(page, opts.url, opts.timeoutMs);

    const qyFilename = qyExport.job?.result?.fileName || qyExport.job?.result?.filename || qyExport.job?.fileName || qyExport.job?.filename || '';
    assert(qyFilename.length > 0, 'Exported filename was empty in job payload');
    assert(!qyFilename.includes('蒲石河'), `Exported filename contains 蒲石河: "${qyFilename}"`);
    assert(!qyExport.contentDisposition.includes('蒲石河'), `Content-Disposition contains 蒲石河: "${qyExport.contentDisposition}"`);
    assert(!qyExport.uiReadyText.includes('蒲石河'), `Download button text contains 蒲石河: "${qyExport.uiReadyText}"`);

    const qyWv = qyExport.job?.result?.waterValidation || qyExport.job?.waterValidation;
    assert(qyWv && qyWv.passed === true, `Export waterValidation failed: ${JSON.stringify(qyWv)}`);
    assert(qyWv.maxTriZSpanMm <= 0.02, `Expected maxTriZSpanMm <= 0.02, got ${qyWv.maxTriZSpanMm}`);

    const qy3mf = parse3mfModel(qyExport.buffer);
    assert(!qy3mf.title.includes('蒲石河'), `3MF XML Title contains 蒲石河: "${qy3mf.title}"`);
    assert(qy3mf.baseMaterials.length >= 2, '3MF missing <basematerials>');
    assert(qy3mf.colorGroup.length >= 2, '3MF missing <m:colorgroup>');
    const qyManifold = checkManifold3mf(qy3mf.vertexCount, qy3mf.faces);
    assert.equal(qyManifold.badUndirEdges, 0, `Qingyuan 3MF has ${qyManifold.badUndirEdges} non-manifold undirected edges`);
    assert.equal(qyManifold.badHalfEdges, 0, `Qingyuan 3MF has ${qyManifold.badHalfEdges} bad half-edges`);

    const waterSlot = qy3mf.baseMaterials.findIndex((b) => /water/i.test(b.name || ''));
    assert(waterSlot >= 0, `Could not find Water slot in 3MF basematerials: ${JSON.stringify(qy3mf.baseMaterials)}`);

    const waterTriZ = [];
    let minWaterZ = Infinity;
    let maxWaterZ = -Infinity;
    for (let f = 0; f < qy3mf.faceCount; f += 1) {
      if (qy3mf.colors[f] !== waterSlot) continue;
      const a = qy3mf.faces[f * 3];
      const b = qy3mf.faces[f * 3 + 1];
      const c = qy3mf.faces[f * 3 + 2];
      const za = qy3mf.verts[a * 3 + 2];
      const zb = qy3mf.verts[b * 3 + 2];
      const zc = qy3mf.verts[c * 3 + 2];
      const zMinT = Math.min(za, zb, zc);
      const zMaxT = Math.max(za, zb, zc);
      if (zMinT < minWaterZ) minWaterZ = zMinT;
      if (zMaxT > maxWaterZ) maxWaterZ = zMaxT;
      waterTriZ.push({ zMid: (za + zb + zc) / 3, zSpan: zMaxT - zMinT, zMinT, zMaxT });
    }
    assert(waterTriZ.length > 100, `Expected > 100 water triangles in 3MF, got ${waterTriZ.length}`);

    // Filter upper-reservoir water triangles (top elevation cluster near maxWaterZ)
    const upperThreshold = minWaterZ + 0.5 * (maxWaterZ - minWaterZ);
    const upperWaterTris = waterTriZ.filter((t) => t.zMid >= upperThreshold);
    assert(upperWaterTris.length > 50, `Expected > 50 upper reservoir water triangles, got ${upperWaterTris.length}`);
    let upperMaxTriSpan = 0;
    let upperMinZ = Infinity;
    let upperMaxZ = -Infinity;
    for (const t of upperWaterTris) {
      if (t.zSpan > upperMaxTriSpan) upperMaxTriSpan = t.zSpan;
      if (t.zMinT < upperMinZ) upperMinZ = t.zMinT;
      if (t.zMaxT > upperMaxZ) upperMaxZ = t.zMaxT;
    }
    assert(upperMaxTriSpan <= 0.02, `Upper reservoir triangle Z span ${upperMaxTriSpan} mm > 0.02 mm`);
    assert(upperMaxZ - upperMinZ <= 0.02, `Upper reservoir overall Z span ${(upperMaxZ - upperMinZ).toFixed(4)} mm > 0.02 mm`);
    logStep(
      'AC-Water-3MF',
      `Verified ${qy3mf.faceCount} faces, ${upperWaterTris.length} upper-reservoir water tris, maxTriSpan=${upperMaxTriSpan.toFixed(5)} mm, filename="${qyFilename}"`
    );

    // =========================================================================
    // 6. AC-BaseRing (Live 3D Preview + Export Bounding Box & 2-Manifold)
    // =========================================================================
    logStep('AC-BaseRing', 'Testing baseplate info ring live preview & 3MF export...');
    await page.evaluate(() => {
      for (const details of document.querySelectorAll('.export-panel details')) {
        if ((details.textContent || '').includes('外围信息圈') && !details.open) {
          details.querySelector('summary')?.click();
        }
      }
    });
    await sleep(150);

    const threeCanvas = await page.$('.three-mount canvas');
    assert(threeCanvas, 'Three.js canvas not found');
    const beforeRingShot = await threeCanvas.screenshot();

    await setSwitchByLabel(page, ['添加外围信息圈'], true);
    await sleep(300);
    const afterRingShot = await threeCanvas.screenshot();
    assert(!beforeRingShot.equals(afterRingShot), 'Three.js canvas pixels did not change when enabling base ring');

    await setSwitchByLabel(page, ['显示经纬度', '经纬度'], false);
    await setSwitchByLabel(page, ['显示经纬度', '经纬度'], true);
    await setSwitchByLabel(page, ['显示比例尺', '比例尺'], false);
    await setSwitchByLabel(page, ['显示比例尺', '比例尺'], true);
    await setSwitchByLabel(page, ['显示正南朝向', '正南朝向'], false);
    await setSwitchByLabel(page, ['显示正南朝向', '正南朝向'], true);

    await setInputByLabel(page, ['自定义铭文'], '清原2026');
    await setInputByLabel(page, ['外围宽度'], '14');
    await setInputByLabel(page, ['外围高度'], '6');

    // Switch shapes (circle, hexagon, rect) and styles (engraved, flat, raised)
    for (const shapeLabel of ['圆形', '六边形', '1:1']) {
      await clickShapeButton(page, shapeLabel);
      await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
    }
    for (const styleLabel of ['凹陷刻字', '平面镶嵌', '凸起浮雕']) {
      const ok = await page.evaluate((lbl) => {
        const btns = Array.from(document.querySelectorAll('.export-panel button'));
        const b = btns.find((el) => (el.textContent || '').trim().includes(lbl));
        if (!b) return false;
        b.click();
        return true;
      }, styleLabel);
      assert(ok, `Base ring style button "${styleLabel}" not found`);
      await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
    }

    // Set widthMm = 12, heightMm = 5 on rect (1:1) with default modelSizeMm = 150 and export 3MF
    await setInputByLabel(page, ['外围宽度'], '12');
    await setInputByLabel(page, ['外围高度'], '5');
    await sleep(200);

    const ringExport = await exportAndFetch3mf(page, opts.url, opts.timeoutMs);
    const ring3mf = parse3mfModel(ringExport.buffer);
    const ringManifold = checkManifold3mf(ring3mf.vertexCount, ring3mf.faces);
    assert.equal(ringManifold.badUndirEdges, 0, `Base-ring 3MF has ${ringManifold.badUndirEdges} non-manifold undirected edges`);
    assert.equal(ringManifold.badHalfEdges, 0, `Base-ring 3MF has ${ringManifold.badHalfEdges} bad half-edges`);

    const expectedRingSpan = qy3mf.bbox.spanX + 24.0; // +2 * 12mm
    assert(
      Math.abs(ring3mf.bbox.spanX - expectedRingSpan) <= 1.5,
      `Expected base-ring 3MF spanX ~${expectedRingSpan.toFixed(1)} mm (150 + 2*12), got ${ring3mf.bbox.spanX.toFixed(2)} mm`
    );
    assert(
      Math.abs(ring3mf.bbox.spanY - (qy3mf.bbox.spanY + 24.0)) <= 1.5,
      `Expected base-ring 3MF spanY ~${(qy3mf.bbox.spanY + 24.0).toFixed(1)} mm, got ${ring3mf.bbox.spanY.toFixed(2)} mm`
    );
    assert(ring3mf.baseMaterials.length >= 3, 'Base-ring 3MF missing expected multi-color basematerials');
    assert(ring3mf.colorGroup.length >= 3, 'Base-ring 3MF missing expected multi-color m:colorgroup');
    logStep(
      'AC-BaseRing',
      `Verified 3MF bbox ${ring3mf.bbox.spanX.toFixed(2)} x ${ring3mf.bbox.spanY.toFixed(2)} mm (base ${qy3mf.bbox.spanX.toFixed(2)} x ${qy3mf.bbox.spanY.toFixed(2)} mm), 0 bad edges`
    );

    // =========================================================================
    // 7. AC-Name Location 2 (Select another non-Pushihe location & export)
    // =========================================================================
    logStep('AC-Name-2', 'Selecting second non-Pushihe location (玉龙雪山) & verifying UI + export filename...');
    await setSwitchByLabel(page, ['添加外围信息圈'], false);
    const clickedYulong = await page.evaluate(() => {
      const btns = Array.from(document.querySelectorAll('.preset-pills button'));
      const target = btns.find((b) => (b.textContent || '').includes('玉龙雪山'))
        || btns.find((b) => !(b.textContent || '').includes('蒲石河'));
      if (!target) return null;
      target.click();
      return target.textContent?.trim() || '';
    });
    assert(clickedYulong, 'No non-Pushihe preset button found');
    await sleep(300);

    const loc2 = await getLocationTexts(page);
    assert(!loc2.headerName.includes('蒲石河'), `Location 2 header contains 蒲石河: "${loc2.headerName}"`);
    assert(loc2.headerName.includes('玉龙雪山') || loc2.headerName === clickedYulong, `Location 2 header mismatch: "${loc2.headerName}"`);

    await selectWaterMode(page, 'none');
    await generatePreviewAndWait(page, opts.timeoutMs);
    const loc2Preview = await getLocationTexts(page);
    assert(!loc2Preview.hudName.includes('蒲石河'), `Location 2 HUD contains 蒲石河: "${loc2Preview.hudName}"`);

    const yulongExport = await exportAndFetch3mf(page, opts.url, opts.timeoutMs);
    const yulongFilename = yulongExport.job?.result?.fileName || yulongExport.job?.result?.filename || yulongExport.job?.fileName || yulongExport.job?.filename || '';
    assert(yulongFilename.length > 0, 'Location 2 exported filename was empty in job payload');
    assert(!yulongFilename.includes('蒲石河'), `Location 2 filename contains 蒲石河: "${yulongFilename}"`);
    assert(
      yulongFilename.includes('玉龙雪山') || !yulongFilename.includes('Pushihe'),
      `Location 2 filename did not reflect selected place: "${yulongFilename}"`
    );
    assert(!yulongExport.contentDisposition.includes('蒲石河'), `Location 2 Content-Disposition contains 蒲石河`);
    logStep('AC-Name-2', `Location 2 verified: UI="${loc2Preview.hudName}", filename="${yulongFilename}"`);

    // =========================================================================
    // Final Runtime Error Assertions
    // =========================================================================
    assert.equal(pageErrors.length, 0, `Uncaught pageerrors: ${pageErrors.join(' | ')}`);
    assert.equal(webglErrors.length, 0, `WebGL errors: ${webglErrors.join(' | ')}`);
    assert.equal(consoleErrors.length, 0, `Console errors: ${consoleErrors.join(' | ')}`);
    assert.equal(apiErrors.length, 0, `Backend 5xx API errors: ${apiErrors.join(' | ')}`);

    logStep('PASS', 'ALL 5 ACCEPTANCE CRITERIA PASSED!');
  } finally {
    await browser.close();
    if (!opts.keepDownloads) {
      await fs.rm(dlDir, { recursive: true, force: true }).catch(() => {});
    }
    if (proc) {
      proc.kill('SIGTERM');
    }
  }
}

main().catch((err) => {
  console.error('[FAIL]', err);
  process.exit(1);
});
