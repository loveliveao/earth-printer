import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { fromUrl } from 'geotiff';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const stac = JSON.parse(await fs.readFile(path.join(ROOT, 'data/source/S2A_51TXE_20240827_0_L2A.stac.json'), 'utf8'));
const outDir = path.join(ROOT, 'print/data/ndwi');
await fs.mkdir(outDir, { recursive: true });
// Same 10 m source window as the delivered TCI, then the core AOI within it.
const tciWindow = [3754, 2054, 4841, 2999];
const coreUtm = { left: 398840, right: 404700, bottom: 4472370, top: 4477800 };
let reference;
for (const key of ['green', 'nir']) {
  const tiff = await fromUrl(stac.assets[key].href);
  const image = await tiff.getImage();
  const [ox, oy] = image.getOrigin();
  const [rx, ry] = image.getResolution();
  const window = [tciWindow[0], tciWindow[1], tciWindow[2], tciWindow[3]];
  const raster = (await image.readRasters({ window, samples: [0], interleave: true }));
  const width = window[2] - window[0], height = window[3] - window[1];
  const array = new Float32Array(raster.length);
  for (let i = 0; i < array.length; i++) array[i] = raster[i];
  await fs.writeFile(path.join(outDir, key + '.f32'), Buffer.from(array.buffer));
  const meta = { key, href: stac.assets[key].href, width, height, origin: [ox, oy], resolution: [rx, ry], window, sourceWindow: tciWindow };
  await fs.writeFile(path.join(outDir, key + '.json'), JSON.stringify(meta, null, 2));
  let lo = Infinity, hi = -Infinity;
  for (const value of array) { lo = Math.min(lo, value); hi = Math.max(hi, value); }
  console.log(key, width, height, ox, oy, rx, ry, lo, hi);
  if (!reference) reference = { array, width, height, origin: [ox, oy], resolution: [rx, ry] };
  else {
    if (width !== reference.width || height !== reference.height) throw new Error('B03/B08 dimensions differ');
    const ndwi = new Float32Array(array.length);
    let valid = 0;
    for (let i = 0; i < array.length; i++) {
      const g = reference.array[i], n = array[i];
      ndwi[i] = g + n > 0 ? (g - n) / (g + n) : -2;
      if (g + n > 0) valid++;
    }
    await fs.writeFile(path.join(outDir, 'ndwi.f32'), Buffer.from(ndwi.buffer));
    await fs.writeFile(path.join(outDir, 'ndwi.json'), JSON.stringify({ ...meta, key: 'ndwi', formula: '(B03-B08)/(B03+B08)', valid, validFraction: valid / ndwi.length }, null, 2));
    console.log('NDWI valid fraction', valid / ndwi.length);
  }
  await tiff.close();
}
