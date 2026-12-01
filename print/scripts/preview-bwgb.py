"""Oblique/top preview for the black-white-gray-blue Pushihe model."""
from __future__ import annotations

from pathlib import Path
import numpy as np
import shapely
from shapely.geometry import Point
from satprint.buildings import model_projection


def render_preview(parts, relief, labels, width_mm, depth_mm, base_mm, bbox,
                   out_path, band_stats) -> None:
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
    palette = [to_rgba(meshes[n][1]) for n in
               ("terrain-low", "terrain-mid", "terrain-high", "water")]
    facecolors = np.array(palette, dtype=float)[labels]

    fig = plt.figure(figsize=(16, 9), dpi=160)
    ax = fig.add_subplot(1, 2, 1, projection="3d")
    light = LightSource(azdeg=315, altdeg=45)
    ax.plot_surface(X, Y, Z, facecolors=facecolors, rstride=1, cstride=1,
                    shade=True, lightsource=light, linewidth=0, antialiased=False)
    for name in ("roads", "buildings"):
        mesh, color = meshes[name]
        coll = Poly3DCollection(mesh.vertices[mesh.faces], facecolors=[color],
                                edgecolors=[color], shade=True, lightsource=light, zorder=5)
        ax.add_collection3d(coll)
    ax.set_xlim(0, width_mm)
    ax.set_ylim(0, depth_mm)
    ax.set_zlim(0, float(Z.max()) * 1.05)
    ax.set_box_aspect((width_mm, depth_mm, float(Z.max()) * 1.6))
    ax.view_init(elev=52, azim=-58)
    ax.set_axis_off()
    ax.set_title("蒲石河核心 AOI · 黑 / 灰 / 白三档真实高程 + 蓝色水体", fontsize=13)

    ax2 = fig.add_subplot(1, 2, 2)
    shade = light.hillshade(Z, vert_exag=1.0, dx=width_mm / (cols - 1),
                            dy=depth_mm / (rows - 1))
    rgb = np.ones((rows, cols, 3))
    base_rgb = np.array(palette, dtype=float)[labels][..., :3]
    cell_shade = 0.60 + 0.40 * shade[:-1, :-1, None]
    cell_rgb = base_rgb * cell_shade
    cell_rgb[labels == 3] = np.array(palette[3])[:3]
    rgb[:-1, :-1] = cell_rgb
    ax2.imshow(rgb, extent=(0, width_mm, 0, depth_mm), origin="upper")
    for name in ("roads", "buildings"):
        mesh, color = meshes[name]
        ax2.add_collection(PolyCollection(mesh.vertices[:, :2][mesh.faces],
                                         facecolors=color, edgecolors="none"))
    to_model = model_projection(bbox, width_mm, depth_mm)
    for label, lon, lat in (("上水库", 124.69972, 40.4205),
                            ("下水库坝体", 124.6530, 40.4047),
                            ("开关站 / 建筑", 124.6842, 40.4199)):
        pt = shapely.transform(Point(lon, lat), to_model)
        ax2.annotate(label, (pt.x, pt.y), xytext=(pt.x + 12, pt.y - 12), fontsize=10,
                     color="black", arrowprops={"arrowstyle": "->", "lw": 0.8},
                     bbox={"boxstyle": "round,pad=0.2", "fc": "white", "alpha": 0.82, "lw": 0})
    ax2.set_xlim(0, width_mm)
    ax2.set_ylim(0, depth_mm)
    ax2.set_aspect("equal")
    ax2.set_xlabel("x (mm，西→东)")
    ax2.set_ylabel("y (mm，南→北)")
    percentages = " / ".join(f"{s['raw_dem_fraction_percent']:.1f}%" for s in band_stats)
    ax2.set_title(f"俯视 · {width_mm:.0f}×{depth_mm:.1f}×{float(Z.max()):.3f} mm\n"
                  f"低/中/高原始 DEM 占比：{percentages}；256×256 板居中 (128,128)", fontsize=11)
    handles = [
        plt.Line2D([], [], marker="s", ls="", markersize=11, color=meshes["terrain-low"][1],
                   label="槽位 1 · 黑 #1A1A1A · terrain-low + roads"),
        plt.Line2D([], [], marker="s", ls="", markersize=11, color=meshes["terrain-mid"][1],
                   label="槽位 2 · 灰 #8A9096 · terrain-mid"),
        plt.Line2D([], [], marker="s", ls="", markersize=11, color=meshes["terrain-high"][1],
                   markeredgecolor="#999999",
                   label="槽位 3 · 白 #F2F2F2 · terrain-high + buildings"),
        plt.Line2D([], [], marker="s", ls="", markersize=11, color=meshes["water"][1],
                   label="槽位 4 · 蓝 #2F76B5 · water"),
    ]
    ax2.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.0, -0.11),
               fontsize=10, frameon=False)
    fig.suptitle("out/geo-relief-pushihe-4color-bwgb.3mf — 6 个独立 part / 4 色 / 无绿色", fontsize=14)
    fig.tight_layout()
    fig.savefig(out_path, bbox_inches="tight", facecolor="white")
    plt.close(fig)
