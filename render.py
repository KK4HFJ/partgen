"""Shaded matplotlib previews of the STLs -- this PNG is what the vision LLM checks against `intent`."""
import numpy as np, trimesh, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

LIGHT = np.array([0.4, -0.6, 0.8]) / np.linalg.norm([0.4, -0.6, 0.8])
VIEWS = [("Base - iso", 30, -60, 0), ("Base - from left (USB side)", 15, 180, 0),
         ("Base - top", 89, -90, 0), ("Lid - iso", 35, -60, 1)]


def _draw(ax, m, title, elev, azim):
    shade = 0.35 + 0.65 * np.clip(m.face_normals @ LIGHT, 0, 1)
    colors = np.c_[0.25 * shade, 0.55 * shade, 0.85 * shade, np.ones_like(shade)]
    # Edges in the face colour close the hairline seams between triangles, which otherwise show as
    # dark hatching that the vision check can mistake for ribs.
    ax.add_collection3d(Poly3DCollection(m.triangles, facecolors=colors, edgecolors=colors, linewidths=0.3))
    lo, hi = m.bounds; c = (lo + hi) / 2; r = (hi - lo).max() / 2
    ax.set_xlim(c[0] - r, c[0] + r); ax.set_ylim(c[1] - r, c[1] + r); ax.set_zlim(c[2] - r, c[2] + r)
    ax.set_box_aspect((1, 1, 1)); ax.view_init(elev, azim); ax.set_axis_off(); ax.set_title(title, fontsize=10)


def render(stls, png):
    # matplotlib depth-sorts whole triangles (painter's algorithm); long CAD triangles sort
    # wrong and show through walls. Splitting them to <=2.5 mm edges fixes most of it.
    meshes = []
    for s in stls:
        m = trimesh.load(s)
        v, f = trimesh.remesh.subdivide_to_size(m.vertices, m.faces, max_edge=2.5)
        meshes.append(trimesh.Trimesh(v, f))
    fig = plt.figure(figsize=(10, 8))
    for i, (title, elev, azim, idx) in enumerate(VIEWS):
        _draw(fig.add_subplot(2, 2, i + 1, projection="3d"), meshes[idx], title, elev, azim)
    plt.tight_layout(); fig.savefig(png, dpi=110); plt.close(fig)
    return str(png)
