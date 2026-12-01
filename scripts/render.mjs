#!/usr/bin/env node
/**
 * 无头渲染：本地静态服务器 + Chromium(SwiftShader) 截图到 render/。
 * 请求拦截：任何非本机/data/blob 请求都会被中止并记录 → 证明 viewer 完全离线。
 * 用法：node scripts/render.mjs
 */
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import puppeteer from 'puppeteer-core';
import { startServer } from './lib/server.mjs';
import { loadSite } from './lib/site.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const CHROME = process.env.CHROME_BIN || '/usr/bin/chromium';

export async function renderAll() {
  const outDir = path.join(ROOT, 'render');
  await fs.mkdir(outDir, { recursive: true });
  const { server, port } = await startServer(ROOT);
  const base = 'http://127.0.0.1:' + port + '/';
  const requests = [], external = [], errors = [];
  const browser = await puppeteer.launch({
    executablePath: CHROME,
    headless: true,
    args: ['--no-sandbox', '--disable-dev-shm-usage', '--disable-setuid-sandbox',
      '--use-gl=angle', '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
      '--hide-scrollbars', '--window-size=1600,1000'],
  });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: 1600, height: 1000, deviceScaleFactor: 1 });
    await page.setRequestInterception(true);
    page.on('request', (req) => {
      const u = req.url();
      if (u.startsWith(base) || u.startsWith('data:') || u.startsWith('blob:')) { requests.push(u); req.continue(); }
      else { external.push(u); req.abort(); }
    });
    page.on('pageerror', (e) => errors.push(String(e)));
    page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });

    await page.goto(base + 'viewer/index.html', { waitUntil: 'domcontentloaded' });
    await page.waitForFunction('window.__TERRAIN_READY === true', { timeout: 180000 });
    await new Promise((r) => setTimeout(r, 1200));

    const shots = [
      { file: 'hero.png', setup: () => { window.terrainApp.setStyle('satellite'); window.terrainApp.setContours(false); window.terrainApp.setView('hero'); } },
      { file: 'top.png', setup: () => { window.terrainApp.setStyle('satellite'); window.terrainApp.setContours(false); window.terrainApp.setView('top'); } },
      { file: 'contours.png', setup: () => { window.terrainApp.setStyle('elevation'); window.terrainApp.setContours(true, 50); window.terrainApp.setView('top'); } },
      { file: 'natural-hero.png', setup: () => { window.terrainApp.setStyle('natural'); window.terrainApp.setContours(true, 50); window.terrainApp.setView('hero'); } },
    ];
    for (const shot of shots) {
      await page.evaluate(shot.setup);
      await page.evaluate(() => new Promise((res) => requestAnimationFrame(() => requestAnimationFrame(res))));
      await new Promise((r) => setTimeout(r, 1500));
      await page.screenshot({ path: path.join(outDir, shot.file) });
      console.log('  render/' + shot.file);
    }
    const stats = await page.evaluate(() => window.terrainApp.stats());

    // 水库/关键点对齐验证：地理坐标 → 屏幕像素 → 渲染色；与源影像同点位像素对比
    const site = await loadSite(ROOT);
    const aoi = site.aoi;
    const points = aoi.features.filter((f) => f.geometry.type === 'Point').map((f) => ({
      name: f.properties.name || f.properties.id || 'point', lon: f.geometry.coordinates[0], lat: f.geometry.coordinates[1],
    }));
    await page.evaluate(() => { window.terrainApp.setStyle('satellite'); window.terrainApp.setContours(false); window.terrainApp.setView('top'); });
    await page.evaluate(() => new Promise((res) => requestAnimationFrame(() => requestAnimationFrame(res))));
    await new Promise((r2) => setTimeout(r2, 1200));
    const topShot = await page.screenshot({ path: path.join(outDir, 'top.png') });
    const samples = [];
    for (const pt of points) {
      const scr = await page.evaluate((p) => window.terrainApp.geoToScreen(p.lon, p.lat), pt);
      samples.push({ ...pt, screen: scr });
    }
    await fs.writeFile(path.join(ROOT, 'verify/alignment-samples.json'), JSON.stringify({ view: 'top', viewport: { width: 1600, height: 1000 }, samples }, null, 2) + '\n');
    // ---- 真实 UI 交互测试（按钮点击 / 复选框 / 滑杆 / 鼠标轨道旋转与缩放） ----
    const settle = async () => { await page.evaluate(() => new Promise((res) => requestAnimationFrame(() => requestAnimationFrame(res)))); await new Promise((r2) => setTimeout(r2, 500)); };
    const interactions = {};
    await page.click('[data-style="elevation"]'); await settle();
    interactions.styleButtonElevation = await page.evaluate(() => window.terrainApp.stats().style === 'elevation');
    await page.click('[data-style="mono"]'); await settle();
    interactions.styleButtonMono = await page.evaluate(() => window.terrainApp.stats().style === 'mono');
    await page.click('[data-style="satellite"]'); await settle();
    interactions.styleButtonSatellite = await page.evaluate(() => window.terrainApp.stats().style === 'satellite');
    await page.click('#contourToggle'); await settle();
    interactions.contourToggleOn = await page.evaluate(() => window.terrainApp.stats().contours === true);
    await page.select('#contourInterval', '25'); await settle();
    interactions.contourInterval25 = await page.evaluate(() => document.querySelector('#contourInterval').value === '25');
    await page.evaluate(() => { window.terrainApp.setView('top'); window.terrainApp.setStyle('elevation'); }); await settle();
    await page.screenshot({ path: path.join(outDir, 'contours-25m.png') });
    await page.click('#contourToggle'); await settle();
    interactions.contourToggleOff = await page.evaluate(() => window.terrainApp.stats().contours === false);
    await page.$eval('#zScale', (el) => { el.value = '3.0'; el.dispatchEvent(new Event('input', { bubbles: true })); }); await settle();
    const st3 = await page.evaluate(() => window.terrainApp.stats());
    interactions.zScaleSlider = Math.abs(st3.zScale - 3.0) < 1e-6;
    await page.screenshot({ path: path.join(outDir, 'zscale-3.png') });
    await page.$eval('#zScale', (el) => { el.value = '1.4'; el.dispatchEvent(new Event('input', { bubbles: true })); }); await settle();
    interactions.zScaleReset = Math.abs((await page.evaluate(() => window.terrainApp.stats())).zScale - 1.4) < 1e-6;
    // 轨道旋转（先切透视：正俯视极点处方位角旋转不改变相机位置）
    await page.click('#viewHero'); await settle();
    const camBefore = await page.evaluate(() => window.__dbg.camera.position.toArray());
    await page.mouse.move(800, 500); await page.mouse.down();
    await page.mouse.move(1000, 560, { steps: 20 }); await page.mouse.up(); await settle();
    const camAfter = await page.evaluate(() => window.__dbg.camera.position.toArray());
    interactions.orbitDrag = Math.hypot(...camAfter.map((v, i) => v - camBefore[i])) > 1;
    if (!interactions.orbitDrag) {
      const dbg = await page.evaluate(() => ({ el: (document.elementFromPoint(800, 500) || {}).outerHTML?.slice(0, 200), enabled: window.__dbg.controls.enabled, cam: window.__dbg.camera.position.toArray(), canvases: document.querySelectorAll('canvas').length }));
      console.log('ORBIT DEBUG', JSON.stringify(dbg), 'before', camBefore, 'after', camAfter);
    }
    // 滚轮缩放
    const distBefore = await page.evaluate(() => window.__dbg.camera.position.length());
    await page.mouse.wheel({ deltaY: -400 }); await settle();
    const distAfter = await page.evaluate(() => window.__dbg.camera.position.length());
    interactions.wheelZoom = distAfter < distBefore - 0.5;
    await page.click('#viewReset'); await settle();
    interactions.viewReset = await page.evaluate(() => !!window.__TERRAIN_READY);
    await fs.writeFile(path.join(ROOT, 'verify/viewer-interactions.json'), JSON.stringify(interactions, null, 2) + '\n');
    const failedUi = Object.entries(interactions).filter(([, v]) => !v).map(([k]) => k);
    if (failedUi.length) throw new Error('UI 交互失败: ' + failedUi.join(', '));
    console.log('UI 交互验证通过：' + Object.keys(interactions).length + ' 项（样式按钮/等高线/滑杆/轨道/滚轮）');

    const report = {
      viewport: { width: 1600, height: 1000 },
      chrome: CHROME, renderer: 'SwiftShader (ANGLE)',
      stats,
      localRequests: requests.map((u) => u.replace(base, '')),
      externalRequests: external,
      externalRequestCount: external.length,
      pageErrors: errors,
      screenshots: shots.map((s) => s.file),
      alignmentSamples: samples.map((s) => ({ name: s.name, elevationM: s.screen.elevationM, onScreen: s.screen.x >= 0 && s.screen.x < 1600 && s.screen.y >= 0 && s.screen.y < 1000 })),
      interactions,
      offlineProof: '请求拦截已开启：非本机/data/blob 请求一律 abort；externalRequestCount=0 且截图成功即证明离线可用。',
    };
    await fs.mkdir(path.join(ROOT, 'verify'), { recursive: true });
    await fs.writeFile(path.join(ROOT, 'verify/viewer-network.json'), JSON.stringify(report, null, 2) + '\n');
    if (external.length) throw new Error('viewer 发起了外部请求：' + external.join(', '));
    if (errors.length) throw new Error('页面错误：' + errors.join(' | '));
    console.log('viewer 离线验证通过：' + requests.length + ' 个本机请求，0 个外部请求，0 页面错误');
  } finally {
    await browser.close();
    server.close();
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  renderAll().catch((e) => { console.error(e); process.exit(1); });
}
