"""Closed oriented surface on measured cells, including inner walls of through holes."""

import numpy as np
from opto3d.utils import metric_kernel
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
    # Dense captures have a bounded range of integer corner IDs. Direct
    # indexing removes a sort over four keys per occupied cell. Keep a
    # sparse fallback so large, mostly empty user-specified domains stay small.
    if count <= 8 * len(row) and count <= 3_000_000:
        ids = np.full(int(corners.max()) + 1, -1, np.int32)
        ids[corners] = 0
        keys = np.flatnonzero(ids >= 0)
        ids[keys] = np.arange(len(keys), dtype=np.int32)
        idx = ids[corners]
    else:
        keys, idx = np.unique(corners.ravel(), return_inverse=True)
    idx = idx.reshape(-1, 4)
    yy, xx = np.divmod(keys % count, width)
    top = np.bincount(idx.ravel(), np.repeat(z[row, col], 4)) / np.bincount(idx.ravel())
    xy = np.column_stack([xx, yy]) * grid.pitch + [
        grid.x[0] - grid.pitch / 2,
        grid.y[0] - grid.pitch / 2,
    ]
    m = len(top)
    # A fixed diagonal overweights two opposite corners. Keep each actual
    # measured top at the center of a symmetric four-triangle fan instead.
    # The mesh uses its own grid; a hole still has only inward-facing walls.
    centers = np.column_stack([grid.x[col], grid.y[row], z[row, col]])
    verts = np.vstack([np.c_[xy, top], np.c_[xy, np.zeros(m)], centers])
    triangles = np.empty((len(row), 4, 3), dtype=idx.dtype)
    triangles[:, :, 0] = idx
    triangles[:, :, 1] = idx[:, [1, 2, 3, 0]]
    triangles[:, :, 2] = np.arange(2 * m, 2 * m + len(row))[:, None]
    bottom = idx[:, [[2, 1, 0], [3, 2, 0]]].reshape(-1, 3) + m
    faces = [triangles.reshape(-1, 3), bottom]
    for i, (dy, dx) in enumerate(((-1, 0), (0, 1), (1, 0), (0, -1))):
        boundary = ~pad[row + 1 + dy, col + 1 + dx]
        a, b = idx[boundary, i], idx[boundary, (i + 1) % 4]
        faces.extend([np.c_[a, a + m, b + m], np.c_[a, b + m, b]])
    return verts, np.vstack(faces)


def signed_volume(vertices, faces):
    # A common local reference suppresses cancellation for translated models.
    vertices = np.asarray(vertices, dtype=np.float64)
    if (
        vertices.ndim != 2
        or vertices.shape[1] != 3
        or not len(vertices)
        or not np.isfinite(vertices).all()
    ):
        raise ValueError("Invalid mesh vertices")
    vertices = vertices - vertices.mean(axis=0)
    total = 0.0
    for i in range(0, len(faces), 65536):
        a, b, c = vertices[faces[i : i + 65536]].transpose(1, 0, 2)
        total += np.einsum("ij,ij->", a, np.cross(b, c)) / 6
    return float(total)


def mesh_volume(points, *, pitch=0.18, compute=None, **options):
    # Reconstruct on its own lattice rather than reusing the primary integral.
    grid = heightmap(points, pitch=pitch, _mesh_only=True, **options)
    streamed = metric_kernel.tetrahedra(grid)
    if compute is not None:
        compute["mesh"] = "explicit" if streamed is None else "streamed"
    if streamed is not None:
        return streamed
    return signed_volume(*closed_surface(grid))
