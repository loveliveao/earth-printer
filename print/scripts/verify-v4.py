#!/usr/bin/env python3
"""Independent static verification of the clean-v4 3MF files."""
from __future__ import annotations
import collections, hashlib, json, math, sys, zipfile, xml.etree.ElementTree as ET
from pathlib import Path
import numpy as np

ROOT = Path('/workspace/VibeCoding/geo-relief')
REPORT = ROOT / 'print' / 'build-report-v4.json'
NS = {'c': 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02',
      'm': 'http://schemas.microsoft.com/3dmanufacturing/material/2015/02'}
EXPECT = [('#1A1A1A', 'Terrain_Low'), ('#4E545A', 'Terrain_Mid'),
          ('#C9CDD1', 'Terrain_High'), ('#2F76B5', 'Water')]
checks = []
def check(name, ok, detail=''):
    checks.append({'check': name, 'ok': bool(ok), 'detail': detail})

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def read_3mf(path):
    with zipfile.ZipFile(path) as z:
        bad = z.testzip()
        names = z.namelist()
        root = ET.fromstring(z.read('3D/3dmodel.model'))
    resources = root.find('c:resources', NS)
    bases = resources.find('c:basematerials', NS)
    cg = resources.find('m:colorgroup', NS)
    basecolors = [b.get('displaycolor') for b in bases.findall('c:base', NS)]
    groupcolors = [c.get('color') for c in cg.findall('m:color', NS)]
    objects = []
    for obj in resources.findall('c:object', NS):
        mesh = obj.find('c:mesh', NS)
        verts = np.array([[float(v.get('x')), float(v.get('y')), float(v.get('z'))]
                          for v in mesh.findall('c:vertices/c:vertex', NS)], dtype=float)
        tris = mesh.findall('c:triangles/c:triangle', NS)
        faces = np.array([[int(t.get('v1')), int(t.get('v2')), int(t.get('v3'))] for t in tris], dtype=np.int64)
        p1 = [t.get('p1') for t in tris]
        objects.append({'id': obj.get('id'), 'name': obj.get('name'), 'pid': obj.get('pid'),
                        'vertices': verts, 'faces': faces, 'p1': p1,
                        'all_p1': all(x is not None for x in p1)})
    build = root.find('c:build', NS)
    items = [{'objectid': it.get('objectid'), 'transform': it.get('transform')}
             for it in build.findall('c:item', NS)]
    return {'bad': bad, 'names': names, 'root': root, 'basecolors': basecolors,
            'groupcolors': groupcolors, 'objects': objects, 'items': items}

def main():
    rep = json.loads(REPORT.read_text())
    for key, expect in (('3mf_single', rep['3mf_single']), ('3mf_parts', rep['3mf_parts'])):
        path = ROOT / expect['path']
        check(f'{key} exists', path.exists(), str(path))
        if not path.exists(): continue
        check(f'{key} sha256 matches report', sha(path) == expect['sha256'], sha(path))
        q = read_3mf(path)
        check(f'{key} zip CRC ok', q['bad'] is None, str(q['bad']))
        check(f'{key} exactly 3 zip entries', len(q['names']) == 3, str(q['names']))
        check(f'{key} no model_settings', 'Metadata/model_settings.config' not in q['names'])
        check(f'{key} no parent components', not q['root'].findall('.//c:components', NS))
        check(f'{key} basematerials 4', len(q['basecolors']) == 4, str(q['basecolors']))
        check(f'{key} colorgroup 4', len(q['groupcolors']) == 4, str(q['groupcolors']))
        check(f'{key} palette order', all(c.upper().startswith(e[0]) for c, e in zip(q['groupcolors'], EXPECT)),
              str(q['groupcolors']))
        check(f'{key} basematerials == colorgroup',
              [c.upper() for c in q['basecolors']] == [c.upper() for c in q['groupcolors']])
        check(f'{key} objects', len(q['objects']) == (1 if key == '3mf_single' else 2),
              str([o['name'] for o in q['objects']]))
        names = [o['name'] for o in q['objects']]
        if key == '3mf_parts':
            check(f'{key} only Terrain + Dams', names == ['Terrain', 'Dams'], str(names))
            check(f'{key} no Roads object', all('Road' not in n for n in names), str(names))
        else:
            check(f'{key} single object only', names == ['Pushihe_Terrain_4Color'], str(names))
        for o in q['objects']:
            check(f"{key} {o['name']} all p1", o['all_p1'])
            check(f"{key} {o['name']} pid=2", o['pid'] == '2')
            check(f"{key} {o['name']} face indices in range",
                  int(o['faces'].min()) >= 0 and int(o['faces'].max()) < len(o['vertices']))
            edge_count = collections.Counter()
            for a, b, c in o['faces']:
                for x, y in ((a, b), (b, c), (c, a)):
                    edge_count[tuple(sorted((int(x), int(y))))] += 1
            bad_edges = sum(1 for v in edge_count.values() if v != 2)
            check(f"{key} {o['name']} closed 2-manifold", bad_edges == 0, f'{bad_edges} bad edges')
            v0 = o['vertices'][o['faces'][:, 0]]
            v1 = o['vertices'][o['faces'][:, 1]]
            v2 = o['vertices'][o['faces'][:, 2]]
            vol = float(np.einsum('ij,ij->i', v0, np.cross(v1, v2)).sum() / 6.0)
            check(f"{key} {o['name']} positive volume", vol > 0, f'{vol:.3f} mm3')
            if key == '3mf_single':
                lo, hi = o['vertices'].min(axis=0), o['vertices'].max(axis=0)
                check('single bbox width', abs((hi[0]-lo[0])-150.0) < 0.01, f'{lo} {hi}')
                check('single bbox depth', abs((hi[1]-lo[1])-139.89265) < 0.02, f'{lo} {hi}')
                check('single bbox height', abs((hi[2]-lo[2])-31.331) < 0.05, f'{lo} {hi}')
                p1 = np.array([int(x) for x in o['p1']])
                counts = {i: int((p1 == i).sum()) for i in range(4)}
                check('single uses all four colors', all(v > 0 for v in counts.values()), str(counts))
                # No black face may share an edge with a blue water face.
                edge_faces = collections.defaultdict(list)
                for fi, (a, b, c) in enumerate(o['faces']):
                    for x, y in ((a, b), (b, c), (c, a)):
                        edge_faces[(min(int(x), int(y)), max(int(x), int(y)))].append(fi)
                blue_black = 0
                for fs in edge_faces.values():
                    if len(fs) == 2 and {int(p1[fs[0]]), int(p1[fs[1]])} == {0, 3}:
                        blue_black += 1
                check('no blue-black shared edge (no black ring)', blue_black == 0,
                      f'{blue_black} blue-black edges')
        if key == '3mf_single':
            o = q['objects'][0]
            # every triangle that is blue must have all vertices at one of the two flat water levels
            p1 = np.array([int(x) for x in o['p1']])
            wtri = p1 == 3
            z = o['vertices'][:, 2]
            tri_z = z[o['faces'][wtri]]
            lo_hi = (float(tri_z.min()), float(tri_z.max()))
            check('blue triangles exist', int(wtri.sum()) > 0, str(int(wtri.sum())))
            ptp = np.ptp(tri_z, axis=1)
            check('every blue triangle flat <=0.001mm', float(ptp.max()) < 0.001,
                  f'max triangle z span {float(ptp.max()):.6f} mm')
            uniq = np.unique(np.round(tri_z, 3))
            check('blue has exactly two water levels',
                  len(uniq) <= 2 and abs(uniq.min() - 8.042) < 0.01 and abs(uniq.max() - 19.653) < 0.01,
                  str(uniq[:10]))

    # Report-level checks: geometry and structures.
    check('report exists', REPORT.exists())
    check('water upper level 382', abs(rep['water']['upper']['level_m'] - 382.0) < 0.01)
    check('water lower level 59', abs(rep['water']['lower']['level_m'] - 59.0) < 0.01)
    check('water flatness exact', rep['water_flatness']['water_vertex_z_min_mm'] == 8.0424
          and rep['water_flatness']['water_vertex_z_max_mm'] == 19.6527,
          str(rep['water_flatness']))
    check('roads removed from model', rep.get('roads') == 'removed by request'
          and rep.get('road_lines') == 0 and rep.get('road_solids') == 0, str(rep.get('roads')))
    check('water edge buffer 1 cell', rep.get('water_edge', {}).get('buffer_cells') == 1,
          str(rep.get('water_edge')))
    check('only 3 dam structures remain', len(rep['structures']) == 3,
          str([s['source_id'] for s in rep['structures']]))
    check('tunnel outlet and switch station gone',
          all(s['source_id'] not in ('way/1019397031', 'way/1019397032')
              for s in rep['structures']), str([s['source_id'] for s in rep['structures']]))
    check('dark grey middle band is #4E545A',
          rep['palette'][1]['color'].upper() == '#4E545A', str(rep['palette'][1]))
    st = {s['source_id']: s for s in rep['structures']}
    lower = st['way/672451672']
    check('lower dam footprint scale 1.0', lower['footprint_scale'] == 1.0, str(lower))
    check('lower dam crest 70.1', abs(lower['crest_m'] - 70.1) < 0.01, str(lower))
    check('lower dam uses published override', 'override' in lower['crest_basis'], lower['crest_basis'])
    check('upper dam crest near 394-395.5', 393.9 <= st['way/956430432']['crest_m'] <= 395.6,
          str(st['way/956430432']['crest_m']))
    check('all dams true scale', all(st[k]['footprint_scale'] == 1.0 for k in
          ('way/672450878', 'way/672451672', 'way/956430432')))
    check('high grey >=450 present', rep['band_stats'][2]['fraction_percent'] > 5.0,
          str(rep['band_stats'][2]))
    check('black/mid/lightgrey/blue bands sum to 100',
          abs(sum(b['fraction_percent'] for b in rep['band_stats']) - 100.0) < 0.05,
          str(sum(b['fraction_percent'] for b in rep['band_stats'])))
    check('protected old outputs unchanged', rep['protected_unchanged'])
    check('v4 low threshold is 60 m', abs(rep['thresholds_m']['low_max'] - 60.0) < 0.01,
          str(rep['thresholds_m']))
    check('lower basin suppress buffer present',
          rep['thresholds_m'].get('lower_basin_buffer_deg', 0) > 0,
          str(rep['thresholds_m']))

    # Independent downstream-water black check from the single 3MF TOP surface
    # only. Side/base faces are unpainted black in the 3MF and are hidden in
    # normal use, so they must not be counted as terrain colours.
    import shapely
    from shapely import contains_xy
    from shapely.geometry import shape
    q = read_3mf(ROOT / rep['3mf_single']['path'])
    o = q['objects'][0]
    n_top = 2 * (rep['print']['rows'] - 1) * (rep['print']['cols'] - 1)
    p1 = np.array([int(x) for x in o['p1']])[:n_top]
    verts = o['vertices']
    cent = verts[o['faces'][:n_top]].mean(axis=1)
    lon = 124.643 + cent[:, 0] / 150.0 * 0.069
    lat = 40.383 + cent[:, 1] / 139.89264887072463 * 0.049
    lower_poly = shape(json.loads((ROOT / 'print' / 'data' / 'water-lower-ndwi.geojson').read_text())['features'][0]['geometry'])
    inside = contains_xy(lower_poly, lon, lat)
    black = p1 == 0
    check('top surface: zero black triangles inside lower water polygon',
          int((black & inside).sum()) == 0, str(int((black & inside).sum())))
    dist_km = shapely.distance(lower_poly, shapely.points(lon[black], lat[black])) * 111.32
    check('top surface: zero black triangles within 2 km of lower reservoir',
          int((dist_km < 1.99).sum()) == 0,
          f'{(dist_km < 1.99).sum()} black <1.99km, nearest {dist_km.min():.3f} km' if dist_km.size else 'none')
    check('black band still present far from lower reservoir',
          int(black.sum()) > 0 and int((dist_km >= 2.0).sum()) > 0,
          f'black={int(black.sum())}, far={int((dist_km >= 2.0).sum())}')

    # Measured OSM dam length from source JSON.
    src = json.loads((ROOT / 'print' / 'data' / 'osm-structures-core.json').read_text())
    def len_m(coords):
        s = 0.0
        for a, b in zip(coords, coords[1:]):
            dy = (b['lat'] - a['lat']) * 110574.0
            dx = (b['lon'] - a['lon']) * 111320.0 * math.cos(math.radians(40.4075))
            s += math.hypot(dx, dy)
        return s
    way = next(el for el in src['elements'] if el['id'] == 672451672)
    L = len_m(way['geometry'])
    check('lower dam OSM length ~332m / published 336m', 325 <= L <= 340, f'{L:.1f} m')

    failed = [c for c in checks if not c['ok']]
    out = {'checks_total': len(checks), 'checks_failed': len(failed),
           'verdict': 'PASS' if not failed else 'FAIL', 'checks': checks}
    p = ROOT / 'print' / 'verify-report-v4.json'
    p.write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps({'verdict': out['verdict'], 'total': out['checks_total'],
                      'failed': out['checks_failed'],
                      'failures': failed}, ensure_ascii=False, indent=2))
    return 0 if not failed else 1

if __name__ == '__main__':
    sys.exit(main())
