import zipfile, xml.etree.ElementTree as ET
from pathlib import Path
p=Path('/workspace/VibeCoding/pushihe-terrain/out/pushihe-terrain-4color-bwgb-bambu.3mf')
NS={'c':'http://schemas.microsoft.com/3dmanufacturing/core/2015/02','m':'http://schemas.microsoft.com/3dmanufacturing/material/2015/02'}
with zipfile.ZipFile(p) as z:
    print(z.namelist())
    root=ET.fromstring(z.read('3D/3dmodel.model'))
    res=root.find('c:resources',NS)
    for o in res.findall('c:object',NS):
        mesh=o.find('c:mesh',NS)
        v=mesh.find('c:vertices',NS) if mesh is not None else None
        t=mesh.find('c:triangles',NS) if mesh is not None else None
        print(o.get('id'),repr(o.get('name')),'pid',o.get('pid'),'pindex',o.get('pindex'),'verts',len(v) if v is not None else None,'tris',len(t) if t is not None else None,'components',len(o.findall('c:components/c:component',NS)))
        if mesh is not None and len(v):
            xs=[float(x.get('x')) for x in v]; ys=[float(x.get('y')) for x in v]; zs=[float(x.get('z')) for x in v]
            print('  bbox',min(xs),max(xs),min(ys),max(ys),min(zs),max(zs))
    b=root.find('c:build',NS)
    for it in b.findall('c:item',NS): print('item',it.get('objectid'),it.get('transform'))
