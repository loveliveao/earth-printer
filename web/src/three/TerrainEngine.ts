import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { decodeBase64 } from '../api';
import { centerOf, groundSize } from '../geo';
import type { BaseRingOptions, PaletteDefinition, PreviewData, PreviewOptions, SatelliteData } from '../types';

export type CameraView = 'perspective' | 'top' | 'reset';
export interface CameraChange {
  azimuthDeg: number;
  azimuthWrappedDeg: number;
  mmPerPixel: number;
}

const clampVal = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

export class TerrainEngine {
  private container: HTMLElement;
  private renderer: THREE.WebGLRenderer;
  private scene = new THREE.Scene();
  private camera: THREE.PerspectiveCamera;
  private controls: OrbitControls;
  private observer: ResizeObserver;
  private model = new THREE.Group();
  private terrain: THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial> | null = null;
  private pedestal: THREE.Mesh | null = null;
  private pedestalLip: THREE.Mesh | null = null;
  private baseRingMesh: THREE.Mesh | null = null;
  private southIndicatorMesh: THREE.Mesh | null = null;
  private baseRingTextures: THREE.Texture[] = [];
  private grid: THREE.GridHelper;
  private data: PreviewData | null = null;
  private elevations: Float32Array = new Float32Array();
  private water: Uint8Array = new Uint8Array();
  private palette: PaletteDefinition | null = null;
  private options: PreviewOptions | null = null;
  private colorSignature = '';
  private geometrySignature = '';
  private baseSignature = '';
  private textureModeSignature = '';
  private satelliteTexture: THREE.Texture | null = null;
  private satelliteLoadGeneration = 0;
  private onCameraChange?: (state: CameraChange) => void;
  private lastCameraState: CameraChange = {
    azimuthDeg: Number.NaN,
    azimuthWrappedDeg: Number.NaN,
    mmPerPixel: Number.NaN,
  };
  private uniforms = {
    uContourInterval: { value: 0 },
    uWaterVisible: { value: 1 },
    uWaterColor: { value: new THREE.Color('#2F76B5') },
    uSatelliteMode: { value: 0 },
    uShape: { value: 0 },
    uPlanAspect: { value: new THREE.Vector2(1, 1) },
  };

  constructor(container: HTMLElement, onCameraChange?: (state: CameraChange) => void) {
    this.container = container;
    this.onCameraChange = onCameraChange;
    this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: 'high-performance' });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.NeutralToneMapping;
    this.renderer.toneMappingExposure = 1.12;
    this.renderer.setClearColor('#181b22');
    this.renderer.domElement.setAttribute('aria-label', '可交互三维地形预览');
    container.appendChild(this.renderer.domElement);

    this.scene.background = new THREE.Color('#181b22');
    this.scene.fog = new THREE.Fog('#181b22', 460, 1050);
    this.camera = new THREE.PerspectiveCamera(39, 1, 0.1, 3000);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.075;
    this.controls.minDistance = 45;
    this.controls.maxDistance = 720;
    this.controls.maxPolarAngle = Math.PI * 0.495;
    this.controls.target.set(0, 12, 0);

    this.scene.add(new THREE.HemisphereLight(0xe4f1ff, 0x15191d, 1.65));
    const sun = new THREE.DirectionalLight(0xfff6e9, 2.65);
    sun.position.set(-180, 280, -140);
    this.scene.add(sun);
    const rim = new THREE.DirectionalLight(0x71d8c0, 0.65);
    rim.position.set(190, 90, 150);
    this.scene.add(rim);

    this.grid = new THREE.GridHelper(700, 70, 0x3d5b54, 0x30383d);
    this.grid.position.y = -0.35;
    const gridMaterials = Array.isArray(this.grid.material) ? this.grid.material : [this.grid.material];
    gridMaterials.forEach((material) => { material.transparent = true; material.opacity = 0.25; });
    this.scene.add(this.grid);
    this.scene.add(this.model);

    this.observer = new ResizeObserver(() => this.resize());
    this.observer.observe(container);
    this.resize();
    this.setView('perspective');
    this.renderer.setAnimationLoop(() => {
      this.controls.update();
      this.emitCameraChange();
      this.renderer.render(this.scene, this.camera);
    });
  }

  private resize() {
    const width = Math.max(1, this.container.clientWidth);
    const height = Math.max(1, this.container.clientHeight);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(width, height, false);
    this.emitCameraChange();
  }

  private emitCameraChange() {
    if (!this.onCameraChange) return;
    this.camera.updateMatrixWorld();
    const offset = this.camera.position.clone().sub(this.controls.target);
    // Model north is world -Z. Project (0, 0, -1) into camera view space so the
    // compass stays strictly locked to the rendered terrain across all tilts.
    const northInCam = new THREE.Vector3(0, 0, -1).transformDirection(this.camera.matrixWorldInverse);
    const projLen = Math.hypot(northInCam.x, northInCam.y);
    const rawAzimuthDeg = projLen > 1e-4
      ? (THREE.MathUtils.radToDeg(Math.atan2(northInCam.x, northInCam.y)) + 360) % 360
      : (THREE.MathUtils.radToDeg(Math.atan2(offset.x, offset.z)) + 360) % 360;

    let unwrappedDeg = rawAzimuthDeg;
    if (Number.isFinite(this.lastCameraState.azimuthDeg)) {
      const prevWrapped = ((this.lastCameraState.azimuthDeg % 360) + 360) % 360;
      const delta = ((((rawAzimuthDeg - prevWrapped + 540) % 360) + 360) % 360) - 180;
      unwrappedDeg = this.lastCameraState.azimuthDeg + delta;
    }

    const distance = this.camera.position.distanceTo(this.controls.target);
    const viewportHeight = Math.max(1, this.container.clientHeight);
    const mmPerPixel = 2 * distance * Math.tan(THREE.MathUtils.degToRad(this.camera.fov / 2)) / viewportHeight;
    const previous = this.lastCameraState;
    if (
      !Number.isNaN(previous.azimuthDeg) &&
      Math.abs(previous.azimuthDeg - unwrappedDeg) < 0.01 &&
      Math.abs(previous.mmPerPixel - mmPerPixel) < 0.0001
    ) {
      return;
    }
    this.lastCameraState = {
      azimuthDeg: unwrappedDeg,
      azimuthWrappedDeg: rawAzimuthDeg,
      mmPerPixel,
    };
    this.onCameraChange(this.lastCameraState);
  }

  setData(data: PreviewData | null) {
    this.clearTerrain();
    this.data = data;
    this.colorSignature = '';
    this.geometrySignature = '';
    this.baseSignature = '';
    this.textureModeSignature = '';
    if (!data) return;

    const demBuffer = decodeBase64(data.demF32Base64);
    const waterBuffer = decodeBase64(data.waterMaskU8Base64 || '');
    this.elevations = new Float32Array(demBuffer);
    this.water = new Uint8Array(waterBuffer);
    const count = data.rows * data.cols;
    if (this.elevations.length < count) throw new Error('高程数据长度与网格尺寸不一致');

    const positions = new Float32Array(count * 3);
    const elevations = new Float32Array(count);
    const water = new Float32Array(count);
    const uvs = new Float32Array(count * 2);
    const colors = new Float32Array(count * 3);
    const indices = new Uint32Array((data.rows - 1) * (data.cols - 1) * 6);
    elevations.set(this.elevations.subarray(0, count));
    let maxWaterVal = 0;
    for (let index = 0; index < count; index += 1) {
      const wv = this.water[index] || 0;
      if (wv > maxWaterVal) maxWaterVal = wv;
    }
    const useByteScale = maxWaterVal > 2;
    for (let row = 0; row < data.rows; row += 1) {
      for (let col = 0; col < data.cols; col += 1) {
        const index = row * data.cols + col;
        uvs[index * 2] = col / (data.cols - 1);
        uvs[index * 2 + 1] = 1 - row / (data.rows - 1);
        const wv = this.water[index] || 0;
        water[index] = useByteScale ? wv / 255 : wv > 0 ? 1 : 0;
      }
    }
    let cursor = 0;
    for (let row = 0; row < data.rows - 1; row += 1) {
      for (let col = 0; col < data.cols - 1; col += 1) {
        const a = row * data.cols + col;
        const b = a + 1;
        const c = a + data.cols;
        const d = c + 1;
        indices[cursor++] = a; indices[cursor++] = c; indices[cursor++] = b;
        indices[cursor++] = b; indices[cursor++] = c; indices[cursor++] = d;
      }
    }
    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute('position', new THREE.BufferAttribute(positions, 3));
    geometry.setAttribute('aElevation', new THREE.BufferAttribute(elevations, 1));
    geometry.setAttribute('aWater', new THREE.BufferAttribute(water, 1));
    const uvAttribute = new THREE.BufferAttribute(uvs, 2);
    geometry.setAttribute('uv', uvAttribute);
    geometry.setAttribute('aGridUv', uvAttribute);
    geometry.setAttribute('color', new THREE.BufferAttribute(colors, 3));
    geometry.setIndex(new THREE.BufferAttribute(indices, 1));

    const material = new THREE.MeshStandardMaterial({
      vertexColors: true,
      roughness: 0.91,
      metalness: 0.015,
      side: THREE.FrontSide,
    });
    material.onBeforeCompile = (shader) => {
      Object.assign(shader.uniforms, this.uniforms);
      shader.vertexShader = `
        attribute float aElevation;
        attribute float aWater;
        attribute vec2 aGridUv;
        varying float vElevation;
        varying float vWater;
        varying vec2 vGridUv;
      ${shader.vertexShader}`;
      shader.vertexShader = shader.vertexShader.replace('#include <begin_vertex>', `
        #include <begin_vertex>
        vElevation = aElevation;
        vWater = aWater;
        vGridUv = aGridUv;
      `);
      shader.fragmentShader = `
        varying float vElevation;
        varying float vWater;
        varying vec2 vGridUv;
        uniform float uContourInterval;
        uniform float uWaterVisible;
        uniform vec3 uWaterColor;
        uniform float uSatelliteMode;
        uniform int uShape;
        uniform vec2 uPlanAspect;
      ${shader.fragmentShader}`;
      shader.fragmentShader = shader.fragmentShader.replace('#include <clipping_planes_fragment>', `
        #include <clipping_planes_fragment>
        vec2 shapeP = (vGridUv - 0.5) * uPlanAspect;
        if (uShape == 1 && length(shapeP) > 0.5) discard;
        if (uShape == 2) {
          float hexDistance = -10.0;
          for (int side = 0; side < 6; side++) {
            float angle = float(side) * 1.0471975512;
            vec2 normal2d = vec2(cos(angle), sin(angle));
            hexDistance = max(hexDistance, dot(shapeP, normal2d));
          }
          float hexRadius = min(uPlanAspect.x * 0.5, uPlanAspect.y * 0.4330127019);
          if (hexDistance > hexRadius) discard;
        }
      `);
      shader.fragmentShader = shader.fragmentShader.replace('#include <color_fragment>', `
        #include <color_fragment>
        float waterOpacity = mix(1.0, 0.42, uSatelliteMode);
        diffuseColor.rgb = mix(diffuseColor.rgb, uWaterColor, clamp(vWater * uWaterVisible * waterOpacity, 0.0, 1.0));
      `);
      shader.fragmentShader = shader.fragmentShader.replace('#include <opaque_fragment>', `
        #include <opaque_fragment>
        if (uContourInterval > 0.0) {
          float contour = vElevation / uContourInterval;
          float lineWidth = max(fwidth(contour), 0.00001);
          float distanceToLine = abs(fract(contour - 0.5) - 0.5) / lineWidth;
          float line = 1.0 - smoothstep(0.55, 1.35, distanceToLine);
          gl_FragColor.rgb = mix(gl_FragColor.rgb, gl_FragColor.rgb * 0.34, line * 0.56);
        }
      `);
    };
    this.terrain = new THREE.Mesh(geometry, material);
    this.terrain.frustumCulled = false;
    this.model.add(this.terrain);
    this.applyOptions(true);
    this.setView('perspective');
  }

  setSatellite(data: SatelliteData | null) {
    const generation = ++this.satelliteLoadGeneration;
    this.satelliteTexture?.dispose();
    this.satelliteTexture = null;
    this.textureModeSignature = '';
    if (!data?.imageJpegBase64) {
      this.applyTextureMode(true);
      return;
    }
    const image = new Image();
    image.onload = () => {
      if (generation !== this.satelliteLoadGeneration) return;
      const texture = new THREE.Texture(image);
      texture.colorSpace = THREE.SRGBColorSpace;
      texture.anisotropy = Math.min(8, this.renderer.capabilities.getMaxAnisotropy());
      texture.needsUpdate = true;
      this.satelliteTexture = texture;
      this.textureModeSignature = '';
      this.applyTextureMode(true);
    };
    image.onerror = () => {
      if (generation === this.satelliteLoadGeneration) this.applyTextureMode(true);
    };
    image.src = `data:image/jpeg;base64,${data.imageJpegBase64}`;
    this.applyTextureMode(true);
  }

  private clearTerrain() {
    if (this.terrain) {
      this.model.remove(this.terrain);
      this.terrain.geometry.dispose();
      this.terrain.material.dispose();
      this.terrain = null;
    }
    this.clearPedestal();
  }

  private clearPedestal() {
    for (const mesh of [this.pedestal, this.pedestalLip, this.baseRingMesh, this.southIndicatorMesh]) {
      if (!mesh) continue;
      this.model.remove(mesh);
      mesh.geometry.dispose();
      if (Array.isArray(mesh.material)) {
        mesh.material.forEach((mat) => mat.dispose());
      } else {
        mesh.material.dispose();
      }
    }
    for (const tex of this.baseRingTextures) {
      tex.dispose();
    }
    this.baseRingTextures = [];
    this.pedestal = null;
    this.pedestalLip = null;
    this.baseRingMesh = null;
    this.southIndicatorMesh = null;
  }

  updateOptions(options: PreviewOptions, palette: PaletteDefinition) {
    this.options = options;
    this.palette = palette;
    this.applyOptions(false);
  }

  private applyTextureMode(force = false) {
    const { terrain, options, satelliteTexture } = this;
    if (!terrain || !options) return;
    const useSatellite = options.viewMode === 'satellite' && !!satelliteTexture;
    const signature = `${terrain.uuid}-${options.viewMode}-${useSatellite ? satelliteTexture?.uuid : 'palette'}`;
    this.uniforms.uSatelliteMode.value = useSatellite ? 1 : 0;
    if (!force && signature === this.textureModeSignature) return;
    this.textureModeSignature = signature;
    terrain.material.map = useSatellite ? satelliteTexture : null;
    terrain.material.vertexColors = !useSatellite;
    terrain.material.needsUpdate = true;
  }

  private applyOptions(force: boolean) {
    const { data, options, palette, terrain } = this;
    if (!data || !options || !palette) return;
    this.applyTextureMode(force);
    this.uniforms.uContourInterval.value = options.contourInterval;
    this.uniforms.uWaterVisible.value = options.showWater && palette.water_color ? 1 : 0;
    this.uniforms.uShape.value = options.shapeMode === 'circle' ? 1 : options.shapeMode === 'hexagon' ? 2 : 0;
    const { width, height } = groundSize(data.bounds);
    const shortSide = Math.min(width, height);
    this.uniforms.uPlanAspect.value.set(width / shortSide, height / shortSide);
    const waterHex = options.customColors[palette.terrain_colors.length] || palette.water_color?.[1] || '#2F76B5';
    this.uniforms.uWaterColor.value.set(waterHex);

    const geometryKey = `${options.zScale}-${options.modelSizeMm}-${options.baseMm}`;
    if (terrain && (force || geometryKey !== this.geometrySignature)) {
      this.geometrySignature = geometryKey;
      const position = terrain.geometry.getAttribute('position') as THREE.BufferAttribute;
      const scale = options.modelSizeMm / Math.max(width, height);
      for (let row = 0; row < data.rows; row += 1) {
        for (let col = 0; col < data.cols; col += 1) {
          const index = row * data.cols + col;
          position.setXYZ(
            index,
            (col / (data.cols - 1) - 0.5) * width * scale,
            options.baseMm + (this.elevations[index] - data.minElevM) * scale * options.zScale,
            (row / (data.rows - 1) - 0.5) * height * scale,
          );
        }
      }
      position.needsUpdate = true;
      terrain.geometry.computeVertexNormals();
      terrain.geometry.computeBoundingSphere();
    }

    // The first data frame can arrive before App has committed its derived
    // thresholds. Never paint that frame as one flat band-zero mesh.
    const thresholdsM = !options.thresholdsM.length && palette.terrain_colors.length > 1
      ? palette.fractions.map((fraction) => data.minElevM + (data.maxElevM - data.minElevM) * fraction)
      : options.thresholdsM;
    const colorKey = `${palette.id}-${thresholdsM.join(',')}-${options.customColors.join(',')}`;
    if (terrain && (force || colorKey !== this.colorSignature)) {
      this.colorSignature = colorKey;
      const colorAttribute = terrain.geometry.getAttribute('color') as THREE.BufferAttribute;
      const colors = palette.terrain_colors.map((_, index) => new THREE.Color(options.customColors[index] || palette.terrain_colors[index][1]));
      for (let index = 0; index < data.rows * data.cols; index += 1) {
        let band = 0;
        while (band < thresholdsM.length && this.elevations[index] >= thresholdsM[band]) band += 1;
        const color = colors[Math.min(band, colors.length - 1)];
        colorAttribute.setXYZ(index, color.r, color.g, color.b);
      }
      colorAttribute.needsUpdate = true;
    }

    const br = options.baseRing;
    const baseKey = [
      options.shapeMode,
      options.modelSizeMm,
      options.baseMm,
      data.bounds.join(','),
      br.enabled,
      br.widthMm,
      br.heightMm,
      br.textHeightMm,
      br.style,
      br.showCoords,
      br.showScale,
      br.showSouth,
      br.customLabel,
      br.ringColor,
      br.textColor,
    ].join('|');
    if (force || baseKey !== this.baseSignature) {
      this.baseSignature = baseKey;
      this.rebuildPedestal();
    }
  }

  private rebuildPedestal() {
    const { data, options, palette } = this;
    if (!data || !options || !palette) return;
    this.clearPedestal();
    const { width, height } = groundSize(data.bounds);
    const scale = options.modelSizeMm / Math.max(width, height);
    const widthMm = width * scale;
    const depthMm = height * scale;
    const ringEnabled = !!options.baseRing?.enabled;

    let geometry: THREE.BufferGeometry;
    let lipGeometry: THREE.BufferGeometry | null = null;
    if (options.shapeMode === 'circle') {
      const radius = Math.min(widthMm, depthMm) / 2;
      geometry = new THREE.CylinderGeometry(radius, radius, options.baseMm, 96, 1, false);
      if (!ringEnabled) lipGeometry = new THREE.CylinderGeometry(radius + 0.35, radius + 0.35, 0.65, 96);
    } else if (options.shapeMode === 'hexagon') {
      const radius = Math.min(widthMm / Math.sqrt(3), depthMm / 2);
      geometry = new THREE.CylinderGeometry(radius, radius, options.baseMm, 6, 1, false);
      if (!ringEnabled) lipGeometry = new THREE.CylinderGeometry(radius + 0.25, radius + 0.25, 0.65, 6);
    } else {
      geometry = new THREE.BoxGeometry(widthMm, options.baseMm, depthMm);
      if (!ringEnabled) lipGeometry = new THREE.BoxGeometry(widthMm + 0.55, 0.65, depthMm + 0.55);
    }

    const baseHex = options.customColors[palette.base_slot || 0] || palette.terrain_colors[palette.base_slot || 0]?.[1] || '#4E545A';
    const material = new THREE.MeshStandardMaterial({ color: new THREE.Color(baseHex).multiplyScalar(0.53), roughness: 0.88, metalness: 0.02 });
    this.pedestal = new THREE.Mesh(geometry, material);
    this.pedestal.position.y = options.baseMm / 2;
    this.model.add(this.pedestal);

    if (lipGeometry) {
      const lipMaterial = new THREE.MeshStandardMaterial({ color: '#22282d', roughness: 0.78, metalness: 0.08 });
      this.pedestalLip = new THREE.Mesh(lipGeometry, lipMaterial);
      this.pedestalLip.position.y = 0.325;
      this.model.add(this.pedestalLip);
    }

    if (ringEnabled) {
      this.buildBaseRing(widthMm, depthMm, width, height, options.baseRing);
    }

    this.grid.position.y = -0.35;
  }

  private buildBaseRing(
    widthMm: number,
    depthMm: number,
    groundWidthM: number,
    groundHeightM: number,
    br: BaseRingOptions,
  ) {
    const { data, options } = this;
    if (!data || !options) return;

    const ringW = clampVal(br.widthMm, 6, 24);
    const ringH = clampVal(br.heightMm, 2, 15);
    const reliefH = clampVal(br.textHeightMm, 0.3, 1.5);
    const overlap = 0.15;

    let outerHalfW = widthMm / 2 + ringW;
    let outerHalfD = depthMm / 2 + ringW;
    let circleInnerR = 0;
    let hexInnerR = 0;

    const outerShape = new THREE.Shape();
    const holePath = new THREE.Path();

    if (options.shapeMode === 'circle') {
      circleInnerR = Math.min(widthMm, depthMm) / 2;
      const rOut = circleInnerR + ringW;
      const rHole = Math.max(1, circleInnerR - overlap);
      outerHalfW = rOut;
      outerHalfD = rOut;
      outerShape.absarc(0, 0, rOut, 0, Math.PI * 2, false);
      holePath.absarc(0, 0, rHole, 0, Math.PI * 2, true);
    } else if (options.shapeMode === 'hexagon') {
      hexInnerR = Math.min(widthMm / Math.sqrt(3), depthMm / 2);
      const rOut = hexInnerR + (2 * ringW) / Math.sqrt(3);
      const rHole = Math.max(1, hexInnerR - (2 * overlap) / Math.sqrt(3));
      outerHalfW = (rOut * Math.sqrt(3)) / 2;
      outerHalfD = rOut;
      for (let i = 0; i < 6; i += 1) {
        const angle = Math.PI / 2 + i * (Math.PI / 3);
        const px = rOut * Math.cos(angle);
        const py = rOut * Math.sin(angle);
        if (i === 0) outerShape.moveTo(px, py);
        else outerShape.lineTo(px, py);
      }
      outerShape.closePath();
      for (let i = 0; i < 6; i += 1) {
        const angle = Math.PI / 2 - i * (Math.PI / 3);
        const px = rHole * Math.cos(angle);
        const py = rHole * Math.sin(angle);
        if (i === 0) holePath.moveTo(px, py);
        else holePath.lineTo(px, py);
      }
      holePath.closePath();
    } else {
      const innerHalfW = Math.max(1, widthMm / 2 - overlap);
      const innerHalfD = Math.max(1, depthMm / 2 - overlap);
      outerShape.moveTo(-outerHalfW, -outerHalfD);
      outerShape.lineTo(outerHalfW, -outerHalfD);
      outerShape.lineTo(outerHalfW, outerHalfD);
      outerShape.lineTo(-outerHalfW, outerHalfD);
      outerShape.closePath();

      holePath.moveTo(-innerHalfW, -innerHalfD);
      holePath.lineTo(-innerHalfW, innerHalfD);
      holePath.lineTo(innerHalfW, innerHalfD);
      holePath.lineTo(innerHalfW, -innerHalfD);
      holePath.closePath();
    }
    outerShape.holes.push(holePath);

    const ringGeo = new THREE.ExtrudeGeometry(outerShape, {
      depth: ringH,
      bevelEnabled: false,
      curveSegments: 96,
    });
    ringGeo.rotateX(-Math.PI / 2);

    // Normalize top-cap UVs to [0, 1] over the outer bounding box so the
    // CanvasTexture & bumpMap align 1:1 with model X (West->East) & Z (North->South).
    const pos = ringGeo.getAttribute('position') as THREE.BufferAttribute;
    const uv = ringGeo.getAttribute('uv') as THREE.BufferAttribute;
    for (let i = 0; i < pos.count; i += 1) {
      const y = pos.getY(i);
      if (y > ringH - 0.01) {
        const x = pos.getX(i);
        const z = pos.getZ(i);
        const u = clampVal((x + outerHalfW) / (2 * outerHalfW), 0, 1);
        const v = clampVal((outerHalfD - z) / (2 * outerHalfD), 0, 1);
        uv.setXY(i, u, v);
      } else {
        uv.setXY(i, 0.002, 0.002);
      }
    }
    uv.needsUpdate = true;

    const canvasW = 1280;
    const canvasH = Math.max(256, Math.round((canvasW * outerHalfD) / outerHalfW));
    const mmToPx = canvasW / (2 * outerHalfW);
    const toPxX = (xMm: number) => (xMm + outerHalfW) * mmToPx;
    const toPxY = (zMm: number) => (zMm + outerHalfD) * mmToPx;

    const colorCanvas = document.createElement('canvas');
    colorCanvas.width = canvasW;
    colorCanvas.height = canvasH;
    const colorCtx = colorCanvas.getContext('2d');

    const bumpCanvas = document.createElement('canvas');
    bumpCanvas.width = canvasW;
    bumpCanvas.height = canvasH;
    const bumpCtx = bumpCanvas.getContext('2d');

    if (colorCtx && bumpCtx) {
      colorCtx.fillStyle = br.ringColor || '#2B3138';
      colorCtx.fillRect(0, 0, canvasW, canvasH);

      bumpCtx.fillStyle = br.style === 'engraved' ? '#d8d8d8' : br.style === 'raised' ? '#383838' : '#808080';
      bumpCtx.fillRect(0, 0, canvasW, canvasH);

      const [cLon, cLat] = centerOf(data.bounds);
      const coordsText = br.showCoords
        ? `${Math.abs(cLat).toFixed(3)}°${cLat >= 0 ? 'N' : 'S'} ${Math.abs(cLon).toFixed(3)}°${cLon >= 0 ? 'E' : 'W'}`
        : '';
      const maxGroundM = Math.max(groundWidthM, groundHeightM);
      const spanKm = maxGroundM / 1000;
      let scaleDenom = Math.max(1, Math.round((maxGroundM * 1000) / options.modelSizeMm));
      if (scaleDenom >= 1000) scaleDenom = Math.round(scaleDenom / 100) * 100;
      const scaleText = br.showScale ? `${spanKm.toFixed(1)}km · 1:${scaleDenom.toLocaleString('en-US')}` : '';
      const southText = br.showSouth ? '▼ 南 S' : '';
      const customText = (br.customLabel || '').trim().slice(0, 24);

      const fontMm = clampVal(ringW * 0.42, 2.4, 5.6);
      const fontPx = fontMm * mmToPx;
      const fontSpec = `600 ${fontPx.toFixed(1)}px "Noto Sans CJK SC", "PingFang SC", "Microsoft YaHei", "DM Sans", sans-serif`;

      const textFill = br.textColor || '#E6ECEA';
      const bumpFill = br.style === 'engraved' ? '#121212' : br.style === 'raised' ? '#ffffff' : '#808080';

      const drawTextAt = (
        text: string,
        xMm: number,
        zMm: number,
        angleRad: number,
        align: CanvasTextAlign = 'center',
        scaleFactor = 1,
      ) => {
        if (!text) return;
        for (const [ctx, fill] of [[colorCtx, textFill], [bumpCtx, bumpFill]] as const) {
          ctx.save();
          ctx.translate(toPxX(xMm), toPxY(zMm));
          ctx.rotate(angleRad);
          ctx.fillStyle = fill;
          ctx.font = `600 ${(fontPx * scaleFactor).toFixed(1)}px "Noto Sans CJK SC", "PingFang SC", "Microsoft YaHei", "DM Sans", sans-serif`;
          ctx.textAlign = align;
          ctx.textBaseline = 'middle';
          ctx.fillText(text, 0, 0);
          ctx.restore();
        }
      };

      const drawArcText = (
        text: string,
        centerAngleRad: number,
        radiusMm: number,
        topHalf: boolean,
        scaleFactor = 1,
      ) => {
        if (!text) return;
        colorCtx.save();
        colorCtx.font = `600 ${(fontPx * scaleFactor).toFixed(1)}px "Noto Sans CJK SC", "PingFang SC", "Microsoft YaHei", "DM Sans", sans-serif`;
        const chars = Array.from(text);
        const charWidths = chars.map((ch) => Math.max(4, colorCtx.measureText(ch).width / mmToPx));
        colorCtx.restore();

        const spacingMm = fontMm * 0.08 * scaleFactor;
        const totalArcMm = charWidths.reduce((sum, w) => sum + w, 0) + Math.max(0, chars.length - 1) * spacingMm;
        const totalAngle = totalArcMm / Math.max(10, radiusMm);
        let cursorAngle = topHalf ? centerAngleRad - totalAngle / 2 : centerAngleRad + totalAngle / 2;

        for (let i = 0; i < chars.length; i += 1) {
          const halfChar = charWidths[i] / 2;
          cursorAngle += topHalf ? halfChar / radiusMm : -halfChar / radiusMm;
          const xMm = radiusMm * Math.cos(cursorAngle);
          const zMm = radiusMm * Math.sin(cursorAngle);
          const rot = topHalf ? cursorAngle + Math.PI / 2 : cursorAngle - Math.PI / 2;
          drawTextAt(chars[i], xMm, zMm, rot, 'center', scaleFactor);
          cursorAngle += topHalf
            ? (halfChar + spacingMm) / radiusMm
            : -(halfChar + spacingMm) / radiusMm;
        }
      };

      const drawScaleBar = (xMm: number, zMm: number, barWidthMm: number) => {
        const barH = Math.max(0.7, fontMm * 0.16);
        const tickH = barH * 2.2;
        for (const [ctx, fill] of [[colorCtx, textFill], [bumpCtx, bumpFill]] as const) {
          ctx.save();
          ctx.fillStyle = fill;
          ctx.fillRect(toPxX(xMm - barWidthMm), toPxY(zMm - barH / 2), barWidthMm * mmToPx, barH * mmToPx);
          ctx.fillRect(toPxX(xMm - barWidthMm), toPxY(zMm - tickH / 2), Math.max(1.5, 0.5 * mmToPx), tickH * mmToPx);
          ctx.fillRect(toPxX(xMm - 0.5), toPxY(zMm - tickH / 2), Math.max(1.5, 0.5 * mmToPx), tickH * mmToPx);
          ctx.restore();
        }
      };

      colorCtx.font = fontSpec;
      if (options.shapeMode === 'circle') {
        const rMid = circleInnerR + ringW * 0.5;
        if (southText) drawArcText(southText, Math.PI / 2, rMid, false, 0.92);
        if (coordsText && customText) {
          drawArcText(coordsText, -Math.PI * 0.68, rMid, true, 0.84);
          drawArcText(customText, -Math.PI * 0.32, rMid, true, 0.84);
        } else if (coordsText) {
          drawArcText(coordsText, -Math.PI / 2, rMid, true, 0.88);
        } else if (customText) {
          drawArcText(customText, -Math.PI / 2, rMid, true, 0.88);
        }
        if (scaleText) {
          drawArcText(scaleText, Math.PI * 0.12, rMid, false, 0.82);
        }
      } else if (options.shapeMode === 'hexagon') {
        const apothemMid = (hexInnerR * Math.sqrt(3)) / 2 + ringW * 0.5;
        const edgeLen = hexInnerR * 0.86;
        // NW edge: normal (-0.5, -sqrt(3)/2), tangent (+sqrt(3)/2, -0.5) => angle -30 deg
        if (coordsText) {
          drawTextAt(
            coordsText,
            -apothemMid * 0.5,
            -apothemMid * (Math.sqrt(3) / 2),
            -Math.PI / 6,
            'center',
            Math.min(0.84, edgeLen / Math.max(20, coordsText.length * fontMm * 0.52)),
          );
        }
        // NE edge: normal (+0.5, -sqrt(3)/2), tangent (+sqrt(3)/2, +0.5) => angle +30 deg
        if (customText) {
          drawTextAt(
            customText,
            apothemMid * 0.5,
            -apothemMid * (Math.sqrt(3) / 2),
            Math.PI / 6,
            'center',
            0.84,
          );
        }
        // SE edge: normal (+0.5, +sqrt(3)/2) => angle -30 deg (upright from south)
        if (scaleText) {
          drawTextAt(
            scaleText,
            apothemMid * 0.5,
            apothemMid * (Math.sqrt(3) / 2),
            -Math.PI / 6,
            'center',
            0.80,
          );
        }
        // South corner/chamfer badge inside mitred vertex
        if (southText) {
          drawTextAt(southText, 0, hexInnerR + ringW * 0.42, 0, 'center', 0.82);
        }
      } else {
        const zNorth = -(depthMm / 2 + ringW * 0.5);
        const zSouth = depthMm / 2 + ringW * 0.5;
        const padX = Math.max(2, widthMm * 0.03);
        if (coordsText && customText) {
          drawTextAt(coordsText, -widthMm / 2 + padX, zNorth, 0, 'left', 0.92);
          drawTextAt(customText, widthMm / 2 - padX, zNorth, 0, 'right', 0.92);
        } else if (coordsText) {
          drawTextAt(coordsText, 0, zNorth, 0, 'center', 0.95);
        } else if (customText) {
          drawTextAt(customText, 0, zNorth, 0, 'center', 0.95);
        }

        if (southText && scaleText) {
          drawTextAt(southText, -widthMm / 2 + padX, zSouth, 0, 'left', 0.92);
          drawTextAt(scaleText, widthMm / 2 - padX, zSouth, 0, 'right', 0.9);
          drawScaleBar(widthMm / 2 - padX - 42, zSouth, 12);
        } else if (southText) {
          drawTextAt(southText, 0, zSouth, 0, 'center', 0.95);
        } else if (scaleText) {
          drawTextAt(scaleText, 0, zSouth, 0, 'center', 0.95);
        }
      }
    }

    const colorTex = new THREE.CanvasTexture(colorCanvas);
    colorTex.colorSpace = THREE.SRGBColorSpace;
    colorTex.anisotropy = Math.min(8, this.renderer.capabilities.getMaxAnisotropy());
    colorTex.needsUpdate = true;

    const bumpTex = new THREE.CanvasTexture(bumpCanvas);
    bumpTex.anisotropy = Math.min(4, this.renderer.capabilities.getMaxAnisotropy());
    bumpTex.needsUpdate = true;

    this.baseRingTextures.push(colorTex, bumpTex);

    const capMat = new THREE.MeshStandardMaterial({
      map: colorTex,
      bumpMap: br.style === 'flat' ? null : bumpTex,
      bumpScale: br.style === 'flat' ? 0 : reliefH * 1.4,
      roughness: 0.78,
      metalness: 0.05,
    });
    const sideMat = new THREE.MeshStandardMaterial({
      color: br.ringColor || '#2B3138',
      roughness: 0.82,
      metalness: 0.06,
    });

    this.baseRingMesh = new THREE.Mesh(ringGeo, [capMat, sideMat]);
    this.model.add(this.baseRingMesh);

    if (br.showSouth) {
      const pointerSize = clampVal(ringW * 0.22, 1.4, 3.2);
      const pointerShape = new THREE.Shape();
      // Pointing in -sy (which becomes +Z = South after rotateX(-PI/2)).
      pointerShape.moveTo(0, -pointerSize);
      pointerShape.lineTo(-pointerSize * 0.82, pointerSize * 0.55);
      pointerShape.lineTo(pointerSize * 0.82, pointerSize * 0.55);
      pointerShape.closePath();

      const indicatorDepth = br.style === 'flat' ? 0.08 : reliefH;
      const pointerGeo = new THREE.ExtrudeGeometry(pointerShape, {
        depth: indicatorDepth,
        bevelEnabled: false,
      });
      pointerGeo.rotateX(-Math.PI / 2);

      const pointerMat = new THREE.MeshStandardMaterial({
        color: br.textColor || '#E6ECEA',
        roughness: 0.65,
        metalness: 0.08,
      });
      this.southIndicatorMesh = new THREE.Mesh(pointerGeo, pointerMat);
      const zSouthRim = options.shapeMode === 'circle'
        ? circleInnerR + ringW * 0.84
        : options.shapeMode === 'hexagon'
          ? hexInnerR + ringW * 0.82
          : depthMm / 2 + ringW * 0.82;
      const yIndicator = br.style === 'engraved'
        ? Math.max(0.4, ringH - reliefH * 0.6)
        : br.style === 'flat'
          ? ringH - 0.02
          : ringH - 0.02;
      this.southIndicatorMesh.position.set(0, yIndicator, zSouthRim);
      this.model.add(this.southIndicatorMesh);
    }
  }

  setView(view: CameraView) {
    const size = this.options?.modelSizeMm || 150;
    const distance = Math.max(100, size);
    this.controls.target.set(0, this.data ? 12 : 0, 0);
    if (view === 'top') {
      this.camera.up.set(0, 0, -1);
      this.camera.position.set(0, distance * 1.58, 0.001);
    } else {
      this.camera.up.set(0, 1, 0);
      this.camera.position.set(distance * 0.72, distance * 0.68, distance * 0.94);
    }
    this.camera.lookAt(this.controls.target);
    this.controls.update();
  }

  faceNorth() {
    const target = this.controls.target;
    const distance = Math.max(45, this.camera.position.distanceTo(target));
    this.camera.up.set(0, 1, 0);
    this.camera.position.set(target.x, target.y + distance * 0.55, target.z + distance * Math.sqrt(1 - 0.55 ** 2));
    this.camera.lookAt(target);
    this.controls.update();
    this.emitCameraChange();
  }

  dispose() {
    this.renderer.setAnimationLoop(null);
    this.observer.disconnect();
    this.controls.dispose();
    this.satelliteLoadGeneration += 1;
    this.satelliteTexture?.dispose();
    this.satelliteTexture = null;
    this.clearTerrain();
    this.grid.geometry.dispose();
    const gridMaterials = Array.isArray(this.grid.material) ? this.grid.material : [this.grid.material];
    gridMaterials.forEach((material) => material.dispose());
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }
}
