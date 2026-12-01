#!/usr/bin/env python3
"""Offline verification of the Aira-style 3MF variants against Bambu Studio's
standard-3MF colour-group import logic (bbs_3mf.cpp / ObjColorUtils.cpp).
This does not run Bambu Studio; it reproduces the importer's conditions and checks geometry.
"""
from __future__ import annotations
import os, zipfile, xml.etree.ElementTree as ET, hashlib, json, math
from pathlib import Path

ROOT = Path('/workspace/VibeCoding/geo-relief')
SUFFIX = os.environ.get('PUSHIHE_SUFFIX', '')
SRC = Path(os.environ.get('PUSHIHE_AIRA_SRC',
                          str(ROOT / f'out/geo-relief-pushihe-4color-bwgb-bambu{SUFFIX}.3mf')))
FILES = [
    ROOT / f'out/geo-relief-pushihe-4color-bambu-aira-parts{SUFFIX}.3mf',
    ROOT / f'out/geo-relief-pushihe-4color-bambu-aira-single{SUFFIX}.3mf',
]
NS = {
    'c': 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02',
    'm': 'http://schemas.microsoft.com/3dmanufacturing/material/2015/02',
}
PART_INDEX = {'terrain-low': 0, 'terrain-mid': 1, 'terrain-high': 2, 'water': 3, 'buildings': 2, 'roads': 0}
PARTS_OBJECTS = [('Terrain', ['terrain-low','terrain-mid','terrain-high']),
                 ('Water', ['water']), ('Buildings', ['buildings']), ('Roads', ['roads'])]
SINGLE_OBJECTS = [('Terrain', ['terrain-low','terrain-mid','terrain-high','water','buildings','roads'])]


def expected_objects(path: Path):
    return PARTS_OBJECTS if 'parts' in path.name else SINGLE_OBJECTS

def parse_model(path):
    with zipfile.ZipFile(path) as z:
        bad = z.testzip()
        assert bad is None, f'bad zip member {bad}'
        assert 'Metadata/model_settings.config' not in z.namelist(), 'model_settings.config must be absent'
        raw = z.read('3D/3dmodel.model')
        root = ET.fromstring(raw)
        assert root.tag == '{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}model'
        resources = root.find('c:resources', NS)
        basematerials = resources.find('c:basematerials', NS)
        groups = resources.findall('m:colorgroup', NS)
        assert basematerials is not None and groups, 'basematerials / m:colorgroup missing'
        assert len(groups) == 1 and groups[0].get('id') == '2', 'expected one m:colorgroup id=2'
        color_group = [c.get('color') for c in groups[0].findall('m:color', NS)]
        assert color_group == ['#1A1A1AFF', '#8A9096FF', '#F2F2F2FF', '#2F76B5FF'], color_group
        basem = [b.get('displaycolor') for b in basematerials.findall('c:base', NS)]
        assert basem == color_group, 'basematerials must mirror colorgroup'
        objects = []
        for obj in resources.findall('c:object', NS):
            assert obj.find('c:components', NS) is None, 'no parent assembly allowed'
            mesh = obj.find('c:mesh', NS)
            verts = [(float(v.get('x')), float(v.get('y')), float(v.get('z'))) for v in mesh.findall('c:vertices/c:vertex', NS)]
            tris = []
            for t in mesh.findall('c:triangles/c:triangle', NS):
                tris.append((int(t.get('v1')), int(t.get('v2')), int(t.get('v3')),
                             int(t.get('pid') or obj.get('pid') or -1),
                             int(t.get('p1')) if t.get('p1') is not None else -1,
                             int(t.get('p2')) if t.get('p2') is not None else -1,
                             int(t.get('p3')) if t.get('p3') is not None else -1))
            objects.append({'id': obj.get('id'), 'name': obj.get('name'), 'pid': int(obj.get('pid') or -1), 'pindex': int(obj.get('pindex')) if obj.get('pindex') is not None else -1, 'verts': verts, 'tris': tris})
        build = root.find('c:build', NS)
        items = [{'objectid': it.get('objectid'), 'transform': it.get('transform')} for it in build.findall('c:item', NS)]
        return {'raw': raw, 'color_group': color_group, 'objects': objects, 'items': items, 'zip_entries': z.namelist()}

def simulate_bambu(obj, color_group):
    """Mirror _handle_start_triangle + modify_import_color + standard_3mf_corner_color."""
    tc = []
    for v1, v2, v3, pid, p1, p2, p3 in obj['tris']:
        if pid < 0:
            continue
        idx = [p1, p2, p3]
        for i in range(3):
            if idx[i] < 0:
                if obj['pindex'] >= 0:
                    idx[i] = obj['pindex'] if i == 0 else idx[0]
        first = next((x for x in idx if x >= 0), -1)
        if first >= 0:
            idx = [first if x < 0 else x for x in idx]
        tc.append((pid, tuple(idx)))
    if len(tc) != len(obj['tris']):
        return {'ok': False, 'reason': 'triangle_colors size mismatch', 'triangle_colors': len(tc), 'triangles': len(obj['tris'])}
    used = []
    for pid, idx in tc:
        col = color_group[idx[0]] if 0 <= idx[0] < len(color_group) else color_group[0]
        used.append(col)
    from collections import Counter
    counts = Counter(used)
    object_level = obj['pindex'] >= 0 and all(t[1] == (obj['pindex'],)*3 for t in tc) and obj['pid'] == tc[0][0]
    return {'ok': True, 'triangles': len(tc), 'object_level_color': object_level, 'colors': dict(counts), 'volume_color_data_entries': 1}

def read_source_parts():
    with zipfile.ZipFile(SRC) as z:
        root = ET.fromstring(z.read('3D/3dmodel.model'))
        res = root.find('c:resources', NS)
        parts = {}
        for obj in res.findall('c:object', NS):
            mesh = obj.find('c:mesh', NS)
            if mesh is None:
                continue
            parts[obj.get('name')] = (
                [(float(v.get('x')), float(v.get('y')), float(v.get('z'))) for v in mesh.findall('c:vertices/c:vertex', NS)],
                [(int(t.get('v1')), int(t.get('v2')), int(t.get('v3'))) for t in mesh.findall('c:triangles/c:triangle', NS)],
            )
        return parts

def main():
    parts = read_source_parts()
    report = {'source': str(SRC), 'files': {}}
    for path in FILES:
        m = parse_model(path)
        expected = expected_objects(path)
        assert [o['name'] for o in m['objects']] == [e[0] for e in expected], 'object names/order mismatch'
        assert len(m['items']) == len(expected), 'build item count mismatch'
        out = {'bytes': path.stat().st_size, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'zip_entries': m['zip_entries'], 'objects': []}
        for obj, (name, src_names) in zip(m['objects'], expected):
            exp_verts, exp_tris = [], []
            base = 0
            for sn in src_names:
                sv, st = parts[sn]
                exp_verts.extend(sv)
                exp_tris.extend((a+base, b+base, c+base, PART_INDEX[sn]) for a, b, c in st)
                base += len(sv)
            assert len(obj['verts']) == len(exp_verts), (name, len(obj['verts']), len(exp_verts))
            assert len(obj['tris']) == len(exp_tris), (name, len(obj['tris']), len(exp_tris))
            max_delta = max((max(abs(a-b) for a, b in zip(av, ev)) for av, ev in zip(obj['verts'], exp_verts)), default=0.0)
            assert max_delta < 1e-4, (name, max_delta)
            assert all((t[0], t[1], t[2], t[4]) == e for t, e in zip(obj['tris'], exp_tris)), f'{name} triangles/p1 mismatch'
            sim = simulate_bambu(obj, m['color_group'])
            assert sim['ok'], sim
            out['objects'].append({'name': name, 'id': obj['id'], 'pid': obj['pid'], 'pindex': obj['pindex'], 'vertices': len(obj['verts']), 'triangles': len(obj['tris']), 'max_vertex_delta_vs_source': max_delta, **sim})
        # bbox of all vertices
        allv = [v for o in m['objects'] for v in o['verts']]
        out['bbox_mm'] = {'min': [min(v[i] for v in allv) for i in range(3)], 'max': [max(v[i] for v in allv) for i in range(3)]}
        total_tris = sum(o['triangles'] for o in out['objects'])
        out['total_triangles'] = total_tris
        assert total_tris == sum(len(parts[n][1]) for _, names in expected for n in names)
        report['files'][path.name] = out
    print(json.dumps(report, ensure_ascii=False, indent=2))

if __name__ == '__main__':
    main()
