#!/usr/bin/env python3
"""Build a tiny 4-cube 3MF using the same Aira-style colour channel as the terrain fix.
If Bambu Studio shows these four colours but not the terrain, the problem is the terrain
structure; if it shows none, the import workflow/version is at fault.
"""
from __future__ import annotations
import zipfile, hashlib
from pathlib import Path

ROOT = Path('/workspace/VibeCoding/pushihe-terrain')
OUT = ROOT / 'out/bambu-four-color-test.3mf'
COLORS = [('#1A1A1AFF', 'Black'), ('#8A9096FF', 'Gray'), ('#F2F2F2FF', 'White'), ('#2F76B5FF', 'Blue')]
# 10 mm cubes, separated by 15 mm gaps; build transform places the row near plate centre.
CUBE_VERTS = [(0,0,0),(10,0,0),(10,10,0),(0,10,0),(0,0,10),(10,0,10),(10,10,10),(0,10,10)]
CUBE_TRIS = [(0,1,2),(0,2,3),(4,6,5),(4,7,6),(0,4,5),(0,5,1),(1,5,6),(1,6,2),(2,6,7),(2,7,3),(3,7,4),(3,4,0)]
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

def f(x):
    s=f'{x:.6f}'.rstrip('0').rstrip('.')
    return s if s not in ('', '-0') else '0'

def main():
    parts=[]
    items=[]
    for i,(color,name) in enumerate(COLORS):
        oid=i+3
        vs='\n'.join(f'          <vertex x="{f(x+180+i*25)}" y="{f(y+120)}" z="{f(z)}"/>' for x,y,z in CUBE_VERTS)
        ts='\n'.join(f'          <triangle v1="{a}" v2="{b}" v3="{c}" p1="{i}" p2="{i}" p3="{i}"/>' for a,b,c in CUBE_TRIS)
        parts.append(f'''    <object id="{oid}" type="model" name="ColorTest_{name}" pid="2" pindex="{i}">
      <mesh>
        <vertices>
{vs}
        </vertices>
        <triangles>
{ts}
        </triangles>
      </mesh>
    </object>''')
        items.append(f'    <item objectid="{oid}"/>')
    bases='\n'.join(f'      <base name="{n}" displaycolor="{c}"/>' for c,n in COLORS)
    groups='\n'.join(f'      <m:color color="{c}"/>' for c,_ in COLORS)
    xml=f'''<?xml version="1.0" encoding="UTF-8"?>
<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" xmlns:m="http://schemas.microsoft.com/3dmanufacturing/material/2015/02">
  <metadata name="Application">BambuColorTest</metadata>
  <metadata name="Title">Bambu four-color import test</metadata>
  <metadata name="CreationDate">2026-12-01</metadata>
  <resources>
    <basematerials id="1">
{bases}
    </basematerials>
    <m:colorgroup id="2">
{groups}
    </m:colorgroup>
{chr(10).join(parts)}
  </resources>
  <build>
{chr(10).join(items)}
  </build>
</model>
'''
    def zi(name):
        info = zipfile.ZipInfo(name, date_time=(2024, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o644 << 16
        return info
    with zipfile.ZipFile(OUT,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr(zi('[Content_Types].xml'),CONTENT_TYPES)
        z.writestr(zi('_rels/.rels'),RELS)
        z.writestr(zi('3D/3dmodel.model'),xml)
    h=hashlib.sha256(OUT.read_bytes()).hexdigest()
    print(f'{OUT} {OUT.stat().st_size} bytes sha256={h}')

if __name__=='__main__': main()
