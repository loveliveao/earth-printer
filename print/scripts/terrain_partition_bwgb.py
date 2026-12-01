"""Multi-label terrain partitioning for the black/white/gray/blue model.

The cell-column construction follows satprint.mesh.heightmap_split_solids, but
supports three terrain labels below a separate water skin. No upstream source
is patched. Row 0 is north; each terrain label owns its dry cells to the DEM
surface and its water cells to the bottom of the blue skin.
"""
from __future__ import annotations

import numpy as np
from satprint.mesh import Mesh, heightmap_split_solids

LOW, MID, HIGH, WATER = 0, 1, 2, 3
WATER_SKIN_MM = 0.6


def elevation_labels(dem: np.ndarray, low_max_m: float = 100.0,
                     mid_max_m: float = 430.0) -> tuple[np.ndarray, np.ndarray]:
    """Classify cells by the mean of their four real DEM corner elevations."""
    z = np.asarray(dem, dtype=np.float64)
    cell_z = (z[:-1, :-1] + z[:-1, 1:] + z[1:, :-1] + z[1:, 1:]) / 4.0
    labels = np.where(cell_z < low_max_m, LOW,
                      np.where(cell_z < mid_max_m, MID, HIGH)).astype(np.uint8)
    return labels, cell_z


def checkerboard_count(labels: np.ndarray) -> int:
    """Count 2x2 windows in which either diagonal is one isolated label pair."""
    a, b = labels[:-1, :-1], labels[:-1, 1:]
    c, d = labels[1:, :-1], labels[1:, 1:]
    return int((((a == d) & (a != b) & (a != c)) |
                ((b == c) & (b != a) & (b != d))).sum())


def fix_multilabel_diagonals(labels: np.ndarray, cell_z: np.ndarray,
                             max_rounds: int = 100) -> tuple[np.ndarray, dict]:
    """Remove every same-label diagonal pair, growing water but never shrinking it.

    A binary checkerboard fix is insufficient for four labels: A/B/A/C still
    leaves two A columns touching only along a vertical edge. Here either
    diagonal pattern is repaired by changing one singleton to the pair label.
    If the pair is terrain and both singletons are water, one terrain cell
    becomes water instead. Thus water area can only grow.
    """
    out = np.asarray(labels, dtype=np.uint8).copy()
    before = checkerboard_count(out)
    initial_water = int((out == WATER).sum())
    changes = 0
    rounds = 0
    centers = np.array([50.0, 265.0, 570.0, np.nan])
    for rounds in range(1, max_rounds + 1):
        a, b = out[:-1, :-1], out[:-1, 1:]
        c, d = out[1:, :-1], out[1:, 1:]
        diag = ((a == d) & (a != b) & (a != c)) | ((b == c) & (b != a) & (b != d))
        rr, cc = np.nonzero(diag)
        if not len(rr):
            break
        changed_this_round = 0
        for r, k in zip(rr, cc):
            aa, bb = out[r, k], out[r, k + 1]
            dd, cc2 = out[r + 1, k + 1], out[r + 1, k]
            if aa == dd and aa != bb and aa != cc2:
                target = int(aa)
                candidates = [(r, k + 1), (r + 1, k)]
                pair = [(r, k), (r + 1, k + 1)]
            elif bb == cc2 and bb != aa and bb != dd:
                target = int(bb)
                candidates = [(r, k), (r + 1, k + 1)]
                pair = [(r, k + 1), (r + 1, k)]
            else:
                continue  # an earlier edit in this sweep already repaired it
            nonwater = [(r0, c0) for r0, c0 in candidates if out[r0, c0] != WATER]
            if target != WATER and not nonwater:
                # A/B/B/A with B=water: water grows into one terrain diagonal.
                r0, c0 = min(pair, key=lambda p: abs(float(cell_z[p]) - centers[target]))
                out[r0, c0] = WATER
            else:
                choices = nonwater if target != WATER else candidates
                r0, c0 = min(choices, key=lambda p: abs(float(cell_z[p]) - centers[target]))
                out[r0, c0] = target
            changed_this_round += 1
        changes += changed_this_round
        if not changed_this_round:
            raise RuntimeError("checkerboard cleanup stalled")
    after = checkerboard_count(out)
    if after:
        raise RuntimeError(f"{after} checkerboards remain after {max_rounds} rounds")
    return out, {"checkerboards_before": before, "checkerboards_after": after,
                 "cleanup_rounds": rounds, "reassigned_cells": changes,
                 "water_cells_before": initial_water,
                 "water_cells_after": int((out == WATER).sum()),
                 "water_cells_added": int((out == WATER).sum()) - initial_water}


def _grid_faces(relief: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    rows, cols = relief.shape
    r = np.arange(rows - 1)[:, None]
    c = np.arange(cols - 1)[None, :]
    a = (r * cols + c).ravel()
    return a, a + 1, a + cols, a + cols + 1


def terrain_label_mesh(relief_mm: np.ndarray, width_mm: float, depth_mm: float,
                       base_mm: float, labels: np.ndarray, label: int,
                       terrain_bands: np.ndarray,
                       skin_mm: float = WATER_SKIN_MM) -> Mesh:
    """One closed terrain band, including its share of the block under water.

    Dry cells reach the terrain; water cells reach the underside of the water
    skin. Vertical walls close outer label boundaries and dry/wet steps. Every
    bottom triangle is at z=0. The blue skin is made separately by satprint.
    """
    relief = np.asarray(relief_mm, dtype=np.float64)
    if np.min(relief) < 0:
        relief = relief - np.min(relief)
    rows, cols = relief.shape
    if labels.shape != (rows - 1, cols - 1):
        raise ValueError("labels must be (rows-1, cols-1)")
    xs = np.linspace(0.0, width_mm, cols)
    ys = np.linspace(depth_mm, 0.0, rows)
    gx, gy = np.meshgrid(xs, ys)
    n = rows * cols
    top = np.column_stack([gx.ravel(), gy.ravel(), (relief + base_mm).ravel()])
    bottom = top.copy()
    bottom[:, 2] = 0.0
    under = top.copy()
    under[:, 2] -= np.minimum(skin_mm, top[:, 2] / 2.0)
    vertices = np.vstack([top, bottom, under])
    low = 2 * n
    a, b, d, e = _grid_faces(relief)
    selected = ((labels == label) |
                ((labels == WATER) & (terrain_bands == label))).ravel()
    # Captain-approved full-column fallback: every selected cell, including
    # cells under water, rises to the terrain surface. This removes all
    # dry/wet vertex splits (the residual boundary-edge source) and matches
    # satprint's own land-under-water behavior; the blue skin stays a
    # separate overlapping part as upstream already does.
    dry = selected.copy()
    own = selected
    own_faces = np.concatenate([np.column_stack([a[own], d[own], e[own]]),
                                np.column_stack([a[own], e[own], b[own]])])
    top_faces = own_faces
    base_faces = np.where(top_faces >= low, top_faces - low, top_faces)[:, ::-1] + n
    walls = []

    # Current-cell directed top edges, oriented out of the cell as in satprint.
    edge_specs = [
        (b, a, -1, 0),  # north: top triangle edge b -> a
        (a, d, 0, -1),  # west: a -> d
        (d, e, 1, 0),   # south: d -> e
        (e, b, 0, 1),   # east: e -> b
    ]
    cell_index = np.arange(labels.size).reshape(labels.shape)
    for u0, v0, dr, dc in edge_specs:
        cells = np.flatnonzero(selected)
        r, c = np.divmod(cells, cols - 1)
        nr, nc = r + dr, c + dc
        inside = (nr >= 0) & (nr < rows - 1) & (nc >= 0) & (nc < cols - 1)
        neighbor = np.full(len(cells), -1, dtype=np.int64)
        neighbor[inside] = cell_index[nr[inside], nc[inside]]
        neighbor_selected = np.zeros(len(cells), dtype=bool)
        neighbor_selected[inside] = selected[neighbor[inside]]
        current_dry = dry[cells]
        u, v = u0[cells].copy(), v0[cells].copy()
        u_wet = ~current_dry
        if u_wet.any():
            u[u_wet] += low
            v[u_wet] += low
        external = ~neighbor_selected
        if external.any():
            ue, ve = u[external], v[external]
            ub = np.where(ue >= low, ue - low + n, ue + n)
            vb = np.where(ve >= low, ve - low + n, ve + n)
            walls.append(np.vstack([np.column_stack([ub, vb, ve]),
                                    np.column_stack([ub, ve, ue])]))
        # Add an internal vertical step only from the higher, dry side. The
        # reverse wet-side iteration skips it, avoiding duplicate faces.
        step = neighbor_selected & current_dry & ~dry[np.maximum(neighbor, 0)]
        if step.any():
            us, vs = u[step], v[step]
            walls.append(np.vstack([np.column_stack([us + low, vs + low, vs]),
                                    np.column_stack([us + low, vs, us])]))
    faces = np.vstack([top_faces, *walls, base_faces]).astype(np.int64)
    used, remap = np.unique(faces, return_inverse=True)
    return Mesh(vertices=vertices[used].astype(np.float32),
                faces=remap.reshape(faces.shape).astype(np.int64))


def partition_terrain(relief_mm: np.ndarray, width_mm: float, depth_mm: float,
                      base_mm: float, labels: np.ndarray,
                      terrain_bands: np.ndarray) -> tuple[list[Mesh], Mesh]:
    """Return low/mid/high closed terrain meshes and satprint's blue water skin."""
    water = labels == WATER
    water_mesh, _ = heightmap_split_solids(relief_mm, width_mm, depth_mm,
                                           base_mm, water, skin_mm=WATER_SKIN_MM)
    terrain = [terrain_label_mesh(relief_mm, width_mm, depth_mm, base_mm,
                                  labels, label, terrain_bands)
               for label in (LOW, MID, HIGH)]
    return terrain, water_mesh
