"""Closed oriented surface on measured cells, including inner walls of through holes."""

import numpy as np
from .heightmap import heightmap


def closed_surface(grid):
    z = grid.values
    occupied = np.isfinite(z) & (z > 0)
    row, col = np.nonzero(occupied)
    if not len(row):
        raise ValueError("No positive surface")
    # Counterclockwise corners as seen from above. Share vertices along cell edges,
    # splitting diagonally touching components so every boundary edge has two faces.
    width = z.shape[1] + 1
    corners = (row * width + col)[:, None] + np.array([0, 1, width + 1, width])
    pad = np.pad(occupied, 1)
    diagonal = (pad[1:, 1:] & pad[:-1, :-1] & ~pad[1:, :-1] & ~pad[:-1, 1:]) | (
        pad[1:, :-1] & pad[:-1, 1:] & ~pad[1:, 1:] & ~pad[:-1, :-1]
    )
    count = diagonal.size
    corners[:, 2:] += count * diagonal.ravel()[corners[:, 2:]]
    keys, idx = np.unique(corners.ravel(), return_inverse=True)
    idx = idx.reshape(-1, 4)
    yy, xx = np.divmod(keys % count, width)
    top = np.bincount(idx.ravel(), np.repeat(z[row, col], 4)) / np.bincount(idx.ravel())
    xy = np.column_stack([xx, yy]) * grid.pitch + [
        grid.x[0] - grid.pitch / 2,
        grid.y[0] - grid.pitch / 2,
    ]
    verts = np.vstack([np.c_[xy, top], np.c_[xy, np.zeros(len(top))]])
    m = len(top)
    triangles = idx[:, [[0, 1, 2], [0, 2, 3]]].reshape(-1, 3)
    faces = [triangles, triangles[:, ::-1] + m]
    for i, (dy, dx) in enumerate(((-1, 0), (0, 1), (1, 0), (0, -1))):
        boundary = ~pad[row + 1 + dy, col + 1 + dx]
        a, b = idx[boundary, i], idx[boundary, (i + 1) % 4]
        faces.extend([np.c_[a, a + m, b + m], np.c_[a, b + m, b]])
    return verts, np.vstack(faces)


def signed_volume(vertices, faces):
    total = 0.0
    for i in range(0, len(faces), 65536):
        a, b, c = vertices[faces[i : i + 65536]].transpose(1, 0, 2)
        total += np.einsum("ij,ij->", a, np.cross(b, c)) / 6
    return float(total)


def mesh_volume(points, *, pitch=0.18, **options):
    # Reconstruct on its own lattice rather than reusing the primary integral.
    return signed_volume(*closed_surface(heightmap(points, pitch=pitch, **options)))
