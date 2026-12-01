#!/usr/bin/env python3
"""Build Aira-style 3MF variants from the current Bambu 4-colour file.
No parent assembly, no Metadata/model_settings.config: top-level mesh objects,
m:colorgroup, per-triangle p1/p2/p3 as in the Aira sample that imports with colour in Bambu Studio.
"""
from __future__ import annotations
import zipfile, xml.etree.ElementTree as ET, hashlib, json, os
from pathlib import Path

ROOT = Path('/workspace/VibeCoding/geo-relief')
SUFFIX = os.environ.get('PUSHIHE_SUFFIX', '')
SRC = Path(os.environ.get('PUSHIHE_AIRA_SRC',
                          str(ROOT / f'out/geo-relief-pushihe-4color-bwgb-bambu{SUFFIX}.3mf')))
OUT_PARTS = ROOT / f'out/geo-relief-pushihe-4color-bambu-aira-parts{SUFFIX}.3mf'
OUT_SINGLE = ROOT / f'out/geo-relief-pushihe-4color-bambu-aira-single{SUFFIX}.3mf'

NS = {
    'c': 'http://schemas.microsoft.com/3dmanufacturing/core/2015/02',
    'm': 'http://schemas.microsoft.com/3dmanufacturing/material/2015/02',
}
COLORS = [
    ('#1A1A1AFF', 'Terrain_Low'),
    ('#8A9096FF', 'Terrain_Mid'),
    ('#F2F2F2FF', 'Terrain_High'),
    ('#2F76B5FF', 'Water'),
]
# semantic source part -> palette index
PART_INDEX = {
    'terrain-low': 0,
    'terrain-mid': 1,
    'terrain-high': 2,
    'water': 3,
    'buildings': 2,
    'roads': 0,
}
TRANSFORM = '1 0 0 0 1 0 0 0 1 53.0000 58.0537 0'

def read_parts():
    with zipfile.ZipFile(SRC) as z:
        root = ET.fromstring(z.read('3D/3dmodel.model'))
        resources = root.find('c:resources', NS)
        parts = {}
        for obj in resources.findall('c:object', NS):
            mesh = obj.find('c:mesh', NS)
            if mesh is None:
                continue
            verts = [(float(v.get('x')), float(v.get('y')), float(v.get('z'))) for v in mesh.findall('c:vertices/c:vertex', NS)]
            tris = [(int(t.get('v1')), int(t.get('v2')), int(t.get('v3'))) for t in mesh.findall('c:triangles/c:triangle', NS)]
            parts[obj.get('name')] = (verts, tris)
        return parts

def f(x):
    s = f'{x:.6f}'.rstrip('0').rstrip('.')
    return s if s not in ('', '-0') else '0'

def object_xml(obj_id: int, name: str, parts: list[tuple[str, tuple[list, list]]], object_pindex: int | None = None) -> str:
    vertices, triangles = [], []
    base = 0
    for part_name, (verts, tris) in parts:
        vertices.extend(verts)
        pi = PART_INDEX[part_name]
        for a, b, c in tris:
            idx = f'{pi}'
            triangles.append(f'<triangle v1="{a+base}" v2="{b+base}" v3="{c+base}" p1="{idx}" p2="{idx}" p3="{idx}"/>')
        base += len(verts)
    attr = f' id="{obj_id}" type="model" name="{name}" pid="2"'
    if object_pindex is not None:
        attr += f' pindex="{object_pindex}"'
    lines = [f'    <object{attr}>', '      <mesh>', '        <vertices>']
    lines += [f'          <vertex x="{f(x)}" y="{f(y)}" z="{f(z)}"/>' for x, y, z in vertices]
    lines += ['        </vertices>', '        <triangles>']
    lines += [f'          {t}' for t in triangles]
    lines += ['        </triangles>', '      </mesh>', '    </object>']
    return '\n'.join(lines)

def model_xml(objects_xml: list[str], title: str) -> str:
    bases = '\n'.join(f'      <base name="{n}" displaycolor="{c}"/>' for c, n in COLORS)
    groups = '\n'.join(f'      <m:color color="{c}"/>' for c, _ in COLORS)
    items = '\n'.join(f'    <item objectid="{i+3}" transform="{TRANSFORM}"/>' for i in range(len(objects_xml)))
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:m="http://schemas.microsoft.com/3dmanufacturing/material/2015/02">
  <metadata name="Application">satprint</metadata>
  <metadata name="Title">{title}</metadata>
  <metadata name="CreationDate">2026-12-01</metadata>
  <resources>
    <basematerials id="1">
{bases}
    </basematerials>
    <m:colorgroup id="2">
{groups}
    </m:colorgroup>
{chr(10).join(objects_xml)}
  </resources>
  <build>
{items}
  </build>
</model>
'''

CONTENT_TYPES = '''<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>
</Types>
'''
RELS = '''<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>
</Relationships>
'''

def _zinfo(name: str) -> zipfile.ZipInfo:
    zi = zipfile.ZipInfo(name, date_time=(2024, 1, 1, 0, 0, 0))
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.external_attr = 0o644 << 16
    return zi

def write_3mf(path: Path, xml: str):
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr(_zinfo('[Content_Types].xml'), CONTENT_TYPES)
        z.writestr(_zinfo('_rels/.rels'), RELS)
        z.writestr(_zinfo('3D/3dmodel.model'), xml)

def sha(path: Path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()

def main():
    p = read_parts()
    missing = [n for n in PART_INDEX if n not in p]
    if missing:
        raise SystemExit(f'missing source parts: {missing}')

    # Variant A: top-level semantic objects, terrain bands merged with per-triangle colour
    objs = [
        object_xml(3, 'Terrain', [(n, p[n]) for n in ('terrain-low', 'terrain-mid', 'terrain-high')]),
        object_xml(4, 'Water', [('water', p['water'])], object_pindex=3),
        object_xml(5, 'Buildings', [('buildings', p['buildings'])], object_pindex=2),
        object_xml(6, 'Roads', [('roads', p['roads'])], object_pindex=0),
    ]
    write_3mf(OUT_PARTS, model_xml(objs, f'geo-relief-pushihe-4color-aira-parts{SUFFIX}'))

    # Variant B: one top-level Terrain object, every triangle carries its own p1 (exact Aira channel)
    objs_single = [object_xml(3, 'Terrain', [(n, p[n]) for n in PART_INDEX])]
    write_3mf(OUT_SINGLE, model_xml(objs_single, f'geo-relief-pushihe-4color-aira-single{SUFFIX}'))

    report = {}
    for path in (OUT_PARTS, OUT_SINGLE):
        with zipfile.ZipFile(path) as z:
            root = ET.fromstring(z.read('3D/3dmodel.model'))
            resources = root.find('c:resources', NS)
            objects = []
            for obj in resources.findall('c:object', NS):
                mesh = obj.find('c:mesh', NS)
                tris = mesh.findall('c:triangles/c:triangle', NS)
                objects.append({'id': obj.get('id'), 'name': obj.get('name'), 'pid': obj.get('pid'), 'pindex': obj.get('pindex'), 'triangles': len(tris), 'all_have_p1': all(t.get('p1') is not None for t in tris)})
            report[path.name] = {'bytes': path.stat().st_size, 'sha256': sha(path), 'zip_entries': z.namelist(), 'objects': objects}
    print(json.dumps(report, ensure_ascii=False, indent=2))

if __name__ == '__main__':
    main()
