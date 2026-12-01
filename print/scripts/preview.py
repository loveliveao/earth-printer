"""Matplotlib preview render for the four-color Pushihe model."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import shapely
from shapely.geometry import Point
from satprint.buildings import model_projection

LABELS = {"land": "山体/地形", "water": "水体", "buildings": "建筑物/构筑物", "roads": "道路"}


def render_preview(parts, relief, mask, width_mm, depth_mm, base_mm, bbox, out_path) -> None:
    """Two-panel PNG: oblique 3D render and a top-down part/filament map."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    for font in ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
                 "/usr/share/fonts/opentype/noto/NotoSerifCJK-Bold.ttc"):
        if Path(font).exists():
            font_manager.fontManager.addfont(font)
    plt.rcParams["font.family"] = ["Noto Sans CJK JP", "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    from matplotlib.colors import LightSource, to_rgba
    from matplotlib.collections import PolyCollection
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    meshes = {name: (mesh, color) for name, mesh, color in parts}
    rows, cols = relief.shape
    xs = np.linspace(0.0, width_mm, cols)
    ys = np.linspace(depth_mm, 0.0, rows)
    X, Y = np.meshgrid(xs, ys)
    Z = base_mm + relief

    land_rgba = np.array(to_rgba(meshes["land"][1]))
    water_rgba = np.array(to_rgba(meshes["water"][1]))
    facecolors = np.tile(land_rgba, (rows - 1, cols - 1, 1))
    facecolors[mask] = water_rgba

    fig = plt.figure(figsize=(16, 8.5), dpi=160)
    ax = fig.add_subplot(1, 2, 1, projection="3d")
    light = LightSource(azdeg=315, altdeg=45)
    ax.plot_surface(X, Y, Z, facecolors=facecolors, rstride=1, cstride=1,
                    shade=True, lightsource=light, linewidth=0, antialiased=False)
    for name in ("roads", "buildings"):
        mesh, color = meshes[name]
        tri = mesh.vertices[mesh.faces]
        coll = Poly3DCollection(tri, facecolors=[color], edgecolors=[color], shade=True,
                                lightsource=light, zorder=5)
        ax.add_collection3d(coll)
    ax.set_xlim(0, width_mm)
    ax.set_ylim(0, depth_mm)
    ax.set_zlim(0, float(Z.max()) * 1.05)
    ax.set_box_aspect((width_mm, depth_mm, float(Z.max()) * 1.6))
    ax.view_init(elev=52, azim=-58)
    ax.set_axis_off()
    ax.set_title("蒲石河抽水蓄能 · 核心 AOI 四色分件（satprint 0.5.2）", fontsize=13)

    ax2 = fig.add_subplot(1, 2, 2)
    shade = light.hillshade(Z, vert_exag=1.0, dx=width_mm / (cols - 1),
                            dy=depth_mm / (rows - 1))
    rgb = np.ones((rows, cols, 3))
    rgb *= land_rgba[:3] * (0.45 + 0.55 * shade[..., None])
    cell = np.zeros((rows, cols), dtype=bool)
    cell[:-1, :-1] = mask
    rgb[cell] = water_rgba[:3]
    ax2.imshow(rgb, extent=(0, width_mm, 0, depth_mm), origin="upper")
    for name in ("roads", "buildings"):
        mesh, color = meshes[name]
        polys = mesh.vertices[:, :2][mesh.faces]
        ax2.add_collection(PolyCollection(polys, facecolors=color, edgecolors="none"))
    to_model = model_projection(bbox, width_mm, depth_mm)
    for label, lon, lat in (("上水库", 124.69972, 40.4205),
                            ("下水库坝体", 124.6530, 40.4047),
                            ("开关站 / 建筑", 124.6842, 40.4199)):
        pt = shapely.transform(Point(lon, lat), to_model)
        px, py = pt.x, pt.y
        ax2.annotate(label, (px, py), xytext=(px + 12, py - 12), fontsize=10,
                     color="black", arrowprops={"arrowstyle": "->", "lw": 0.8},
                     bbox={"boxstyle": "round,pad=0.2", "fc": "white", "alpha": 0.75, "lw": 0})
    ax2.set_xlim(0, width_mm)
    ax2.set_ylim(0, depth_mm)
    ax2.set_aspect("equal")
    ax2.set_xlabel("x (mm，西→东)")
    ax2.set_ylabel("y (mm，南→北)")
    ax2.set_title(f"俯视 · {width_mm:.0f}×{depth_mm:.1f}×{float(Z.max()):.1f} mm，"
                  f"256×256 板居中，水面占 {100 * mask.mean():.2f}%", fontsize=12)
    handles = [plt.Line2D([], [], marker="s", ls="", markersize=11,
                          color=meshes[name][1],
                          label=f"挤出机 {i + 1} · {LABELS[name]} ({name})")
               for i, name in enumerate(("land", "water", "buildings", "roads"))]
    ax2.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.0, -0.10),
               fontsize=10, frameon=False)
    fig.suptitle("out/geo-relief-pushihe-4color.3mf — 4 个独立 part / 4 个 AMS 槽位", fontsize=14)
    fig.tight_layout()
    fig.savefig(out_path, bbox_inches="tight")
    plt.close(fig)
