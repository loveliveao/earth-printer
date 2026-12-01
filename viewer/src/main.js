import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { buildTerrainGeometry, computeColors, resampleElevation } from '../../scripts/lib/terrain.mjs';

const srgbToLinear = (c) => (c < 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4));

const state = {
  style: 'satellite',
  contours: false,
  contourInterval: 50,
  zScale: 1.4,
  view: 'hero',
};
const colorCache = new Map();

async function loadData() {
  const [demMeta, manifest, demBuf] = await Promise.all([
    fetch('data/dem.json').then((r) => r.json()),
    fetch('data/manifest.json').then((r) => r.json()),
    fetch('data/dem.f32').then((r) => r.arrayBuffer()),
  ]);
  const values = new Float32Array(demBuf);
  const dem = {
    width: demMeta.width, height: demMeta.height, values,
    bounds: demMeta.bounds, min: demMeta.min, max: demMeta.max,
  };
  return { dem, manifest };
}

async function init() {
  const { dem, manifest } = await loadData();
  const params = manifest.params;
  state.zScale = params.zScale;
  state.contourInterval = params.contour;
  const container = document.getElementById('app');
  const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
  renderer.setPixelRatio(1);
  renderer.setSize(container.clientWidth, container.clientHeight);
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.toneMappingExposure = 1.45; // Sentinel-2 原图偏暗，仅显示端提亮，不改动数据文件
  container.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color('#282c34');
  const camera = new THREE.PerspectiveCamera(42, container.clientWidth / container.clientHeight, 0.5, 5000);
  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.maxPolarAngle = Math.PI * 0.495;

  scene.add(new THREE.HemisphereLight(0xdfe9ff, 0x2a2f38, 1.15));
  const sun = new THREE.DirectionalLight(0xffffff, 2.1);
  sun.position.set(-160, 240, -120);
  scene.add(sun);
  const fill = new THREE.DirectionalLight(0xbfd4ff, 0.45);
  fill.position.set(120, 80, 160);
  scene.add(fill);

  const elevations = resampleElevation(dem, params.mesh);
  let model = buildTerrainGeometry({
    dem, res: params.mesh, zScale: state.zScale,
    modelSizeMm: params.modelSizeMm, baseMm: params.baseMm, elevations,
  });

  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute('position', new THREE.BufferAttribute(model.positions, 3));
  geometry.setAttribute('normal', new THREE.BufferAttribute(model.normals, 3));
  geometry.setAttribute('uv', new THREE.BufferAttribute(model.uvs, 2));
  geometry.setIndex(new THREE.BufferAttribute(model.indices, 1));
  // 每顶点真实高程（米）：供片元着色器绘制平滑等高线，侧壁/底板为 -9999（不绘制）
  const elevAttr = new Float32Array(model.vertexCount);
  elevAttr.fill(-9999);
  elevAttr.set(model.elevations.subarray(0, model.topCount));
  geometry.setAttribute('aElevation', new THREE.BufferAttribute(elevAttr, 1));
  geometry.computeBoundingSphere();

  const texture = await new THREE.TextureLoader().loadAsync('data/satellite.jpg');
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = renderer.capabilities.getMaxAnisotropy();
  texture.minFilter = THREE.LinearMipmapLinearFilter;
  texture.magFilter = THREE.LinearFilter;

  const material = new THREE.MeshStandardMaterial({
    map: texture, roughness: 0.95, metalness: 0.0, side: THREE.FrontSide,
  });
  // 片元级等高线：对卫星贴图与三种调色板统一生效（fwidth 抗锯齿）
  const contourUniforms = {
    uContourInterval: { value: 0 },
    uContourStrength: { value: 0.62 },
  };
  material.onBeforeCompile = (shader) => {
    Object.assign(shader.uniforms, contourUniforms);
    shader.vertexShader = 'attribute float aElevation;\nvarying float vElevation;\n' + shader.vertexShader;
    shader.vertexShader = shader.vertexShader.replace('#include <begin_vertex>', '#include <begin_vertex>\n  vElevation = aElevation;');
    shader.fragmentShader = 'varying float vElevation;\nuniform float uContourInterval;\nuniform float uContourStrength;\n' + shader.fragmentShader;
    shader.fragmentShader = shader.fragmentShader.replace('#include <opaque_fragment>', `#include <opaque_fragment>
  if (uContourInterval > 0.0 && vElevation > -1000.0) {
    float c = vElevation / uContourInterval;
    float w = max(fwidth(c), 1e-5);
    float d = abs(fract(c - 0.5) - 0.5) / w;
    float line = 1.0 - smoothstep(0.55, 1.35, d);
    gl_FragColor.rgb = mix(gl_FragColor.rgb, gl_FragColor.rgb * 0.30, line * uContourStrength);
  }
`);
  };
  function syncContourUniform() {
    contourUniforms.uContourInterval.value = state.contours ? state.contourInterval : 0;
  }
  const mesh = new THREE.Mesh(geometry, material);
  scene.add(mesh);

  function colorsFor(style) {
    const palette = style === 'satellite' ? 'natural' : style;
    const key = palette;
    if (!colorCache.has(key)) {
      const raw = computeColors(model, palette, 0);
      const linear = new Float32Array(raw.length);
      for (let i = 0; i < raw.length; i++) linear[i] = srgbToLinear(raw[i]);
      colorCache.set(key, linear);
    }
    return colorCache.get(key);
  }

  function applyStyle() {
    syncContourUniform();
    if (state.style === 'satellite') {
      material.map = texture;
      material.vertexColors = false;
      if (geometry.getAttribute('color')) geometry.deleteAttribute('color');
    } else {
      material.map = null;
      material.vertexColors = true;
      geometry.setAttribute('color', new THREE.BufferAttribute(colorsFor(state.style), 3));
    }
    material.needsUpdate = true;
    updateLegend();
  }

  const D = Math.max(model.sizeX, model.sizeZ);
  function setView(view) {
    state.view = view;
    if (view === 'top') {
      camera.up.set(0, 0, -1);
      camera.position.set(0, D * 1.55, 0.001);
      controls.target.set(0, 0, 0);
    } else {
      camera.up.set(0, 1, 0);
      camera.position.set(D * 0.62, D * 0.66, D * 0.88);
      controls.target.set(0, model.totalHeightMm * 0.12, 0);
    }
    controls.update();
    document.getElementById('viewHero').classList.toggle('active', view === 'hero');
    document.getElementById('viewTop').classList.toggle('active', view === 'top');
  }

  function updateStats() {
    const g = manifest.georeference;
    const s = [
      ['模型尺寸', model.sizeX.toFixed(1) + ' × ' + model.sizeZ.toFixed(1) + ' × ' + model.totalHeightMm.toFixed(1) + ' mm'],
      ['地形净高 / 底座', model.heightMm.toFixed(1) + ' / ' + model.baseMm.toFixed(0) + ' mm'],
      ['地面覆盖', (g.groundWidthM / 1000).toFixed(2) + ' × ' + (g.groundDepthM / 1000).toFixed(2) + ' km'],
      ['高程范围', g.demMinM.toFixed(0) + ' – ' + g.demMaxM.toFixed(1) + ' m（高差 ' + g.reliefM.toFixed(0) + ' m）'],
      ['网格 / 三角形', model.nx + '×' + model.ny + ' / ' + model.triangleCount.toLocaleString()],
      ['垂直夸张', state.zScale.toFixed(2) + '×'],
      ['等高线', state.contours ? state.contourInterval + ' m' : '关闭'],
    ];
    document.getElementById('stats').innerHTML = s.map(([k, v]) => '<div><span>' + k + '</span><span>' + v + '</span></div>').join('');
  }

  function updateLegend() {
    const el = document.getElementById('legend');
    const g = manifest.georeference;
    if (state.style === 'elevation') {
      const bands = manifest.elevationBands;
      let html = '<h2 style="margin:0 0 8px;font-size:12px;color:var(--muted)">海拔分带图例（8 带，等间距）</h2>';
      for (let i = 7; i >= 0; i--) {
        const lo = bands.minM + i * bands.intervalM, hi = lo + bands.intervalM;
        const t = (i + 0.5) / 8;
        const c = elevationBandColor(i);
        html += '<div class="band"><i style="background:' + c + '"></i>' + lo.toFixed(0) + ' – ' + hi.toFixed(0) + ' m</div>';
      }
      el.innerHTML = html;
      el.classList.remove('hidden');
    } else {
      el.innerHTML = '<h2 style="margin:0 0 8px;font-size:12px;color:var(--muted)">高程</h2>' +
        '<div style="height:10px;border-radius:3px;background:linear-gradient(90deg,#2e4d2a,#7a8047,#a39264,#8a8376,#eee)"></div>' +
        '<div style="display:flex;justify-content:space-between;color:var(--muted);font-size:11px;margin-top:4px"><span>' +
        g.demMinM.toFixed(0) + ' m</span><span>' + g.demMaxM.toFixed(0) + ' m</span></div>' +
        '<div style="color:var(--muted);font-size:11px;margin-top:6px">上库正常蓄水位 392 m · 下库 66 m（公开资料）</div>';
      el.classList.remove('hidden');
    }
  }
  function elevationBandColor(i) {
    const cols = ['#2d6ab1', '#2f9d6e', '#66bd63', '#a6d96a', '#fee08b', '#fdae61', '#f46d43', '#d73027'];
    return cols[Math.max(0, Math.min(7, i))];
  }

  function rebuild() {
    model = buildTerrainGeometry({
      dem, res: params.mesh, zScale: state.zScale,
      modelSizeMm: params.modelSizeMm, baseMm: params.baseMm, elevations,
    });
    geometry.setAttribute('position', new THREE.BufferAttribute(model.positions, 3));
    geometry.setAttribute('normal', new THREE.BufferAttribute(model.normals, 3));
    geometry.computeBoundingSphere();
    updateStats();
  }

  // ---- UI 绑定 ----
  document.querySelectorAll('#styles button').forEach((btn) => {
    btn.addEventListener('click', () => {
      state.style = btn.dataset.style;
      document.querySelectorAll('#styles button').forEach((b) => b.classList.toggle('active', b === btn));
      applyStyle();
    });
  });
  document.getElementById('contourToggle').addEventListener('change', (e) => {
    state.contours = e.target.checked;
    applyStyle(); updateStats();
  });
  document.getElementById('contourInterval').addEventListener('change', (e) => {
    state.contourInterval = Number(e.target.value);
    applyStyle(); updateStats();
  });
  const slider = document.getElementById('zScale');
  slider.value = String(state.zScale);
  let pending = false;
  slider.addEventListener('input', () => {
    state.zScale = Number(slider.value);
    document.getElementById('zScaleValue').textContent = state.zScale.toFixed(2) + '×';
    if (!pending) {
      pending = true;
      requestAnimationFrame(() => { rebuild(); pending = false; });
    }
  });
  document.getElementById('viewHero').addEventListener('click', () => setView('hero'));
  document.getElementById('viewTop').addEventListener('click', () => setView('top'));
  document.getElementById('viewReset').addEventListener('click', () => setView('hero'));

  window.addEventListener('resize', () => {
    camera.aspect = container.clientWidth / container.clientHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(container.clientWidth, container.clientHeight);
  });

  applyStyle();
  setView('hero');
  updateStats();
  document.getElementById('loading').classList.add('hidden');

  renderer.setAnimationLoop(() => { controls.update(); renderer.render(scene, camera); });

  window.__dbg = { scene, camera, renderer, mesh, controls, getModel: () => model };
  window.terrainApp = {
    setStyle(style) { state.style = style; document.querySelectorAll('#styles button').forEach((b) => b.classList.toggle('active', b.dataset.style === style)); applyStyle(); },
    setContours(on, interval) {
      state.contours = on;
      if (interval) state.contourInterval = interval;
      document.getElementById('contourToggle').checked = on;
      document.getElementById('contourInterval').value = String(state.contourInterval);
      applyStyle(); updateStats();
    },
    setZScale(v) { state.zScale = v; slider.value = String(v); document.getElementById('zScaleValue').textContent = v.toFixed(2) + '×'; rebuild(); },
    setView,
    geoToScreen(lon, lat) {
      const f = model.frame;
      const x = (lon - f.lonMid) * f.mPerDegLon * model.scale;
      const z = -(lat - f.latMid) * f.mPerDegLat * model.scale;
      // 最近节点高程
      const i = Math.round(((lon - f.west) / (f.east - f.west)) * (model.nx - 1));
      const j = Math.round(((f.north - lat) / (f.north - f.south)) * (model.ny - 1));
      const e = model.elevations[Math.max(0, Math.min(model.ny - 1, j)) * model.nx + Math.max(0, Math.min(model.nx - 1, i))];
      const y = (e - model.zMin) * model.zScale * model.scale;
      const v = new THREE.Vector3(x, y, z).project(camera);
      return { x: (v.x * 0.5 + 0.5) * renderer.domElement.width, y: (-v.y * 0.5 + 0.5) * renderer.domElement.height, z: v.z, elevationM: e };
    },
    stats: () => ({ vertices: model.vertexCount, triangles: model.triangleCount, zScale: state.zScale, style: state.style, contours: state.contours }),
    drawCalls: () => renderer.info.render.calls,
  };
  requestAnimationFrame(() => { window.__TERRAIN_READY = true; });
}

init().catch((e) => {
  document.getElementById('loading').textContent = '加载失败：' + e.message;
  console.error(e);
});
