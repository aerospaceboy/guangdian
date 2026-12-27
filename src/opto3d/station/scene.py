"""Project synthetic laser stripes into the calibrated V3.5 camera geometry."""

import cv2
import numpy as np
from opto3d.simulation import geometry, surface
from . import specimens


class Simulator:
    def __init__(self, return_radius=None):
        self.cfg, self.cam, self.R, self.pupil, self.axis = geometry()
        self.return_radius = self.cfg["table_d"] / 2 if return_radius is None else return_radius
        self.blank = np.full((self.cam.image_height, self.cam.image_width, 3), 22, np.uint8)

    def project(self, xyz):
        cam = (xyz - self.pupil) @ self.R.T
        return cv2.projectPoints(
            cam, np.zeros(3), np.zeros(3), self.cam.camera_matrix, self.cam.dist_coeffs
        )[0].reshape(-1, 2)

    def board(self, z):
        # 12 x 9 squares. Each checker edge follows the calibrated projection.
        scale = 3
        image = np.full(
            (self.cam.image_height * scale, self.cam.image_width * scale), 165, np.uint8
        )
        for y in range(9):
            for x in range(12):
                xy = np.array([[x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1]], float)
                xy = (xy - [6, 4.5]) * 15
                corners = self.project(np.c_[xy, np.full(4, z)])
                q = np.rint(corners * scale + (scale - 1) / 2).astype(np.int32)
                cv2.fillConvexPoly(image, q, 30 if (x + y) % 2 == 0 else 202)
        gray = cv2.resize(
            image, (self.cam.image_width, self.cam.image_height), interpolation=cv2.INTER_AREA
        )
        return cv2.cvtColor(cv2.GaussianBlur(gray, (3, 3), 0.75), cv2.COLOR_GRAY2BGR)

    def _stripe(self, base, key, theta, case, height, offset):
        v = np.array(self.cfg[key][:2])
        v /= np.linalg.norm(v)
        # The physical table extends to 95 mm. Keep the stripe cutoff separate
        # from the integration domain so border loss can be tested explicitly.
        rmax = 90.0 if case == "plane" and height else self.return_radius
        r = np.arange(-rmax + 0.02, rmax, 0.04)
        wx, wy = r * v[0], r * v[1]
        x = wx * np.cos(theta) + wy * np.sin(theta)
        y = wy * np.cos(theta) - wx * np.sin(theta)
        if case == "target":
            z = height * (np.hypot(x - offset, y) < 30)
        elif case == "plane":
            z = np.full_like(r, height)
        else:
            z = surface(case, x, y)
        keep = np.ones(len(wx), bool)
        if case in specimens.VOLUMES:
            laser = np.asarray(self.cfg[key], float)
            aim = np.asarray(self.cfg["laser_aim"], float) - laser
            origin = laser + aim / np.linalg.norm(aim) * self.cfg["laser_l"] / 2
            keep = specimens.observed(case, x, y, z, theta, origin, self.pupil)
        uv = self.project(np.c_[wx[keep], wy[keep], z[keep]])
        # Supersample only the projected strip. Keep the sensor and its
        # integer rounding identical, including segments clipped at the edge.
        out = base.copy()
        if len(uv) < 2:
            return out
        h, w = base.shape[:2]
        x0, y0 = np.maximum(0, np.floor(uv.min(0)).astype(int) - [1, 14])
        x1, y1 = np.minimum([w, h], np.ceil(uv.max(0)).astype(int) + [2, 15])
        if x1 <= x0 or y1 <= y0:
            return out
        signal = np.zeros((y1 - y0, x1 - x0), np.float32)
        # Suppress interpolation across step edges. Render each visible curve
        # independently with oversampled subpixel coordinates.
        for segment in np.split(
            uv,
            np.flatnonzero(
                (np.linalg.norm(np.diff(uv, axis=0), axis=1) > 2)
                | (np.diff(np.flatnonzero(keep)) > 1)
            )
            + 1,
        ):
            if len(segment) < 2:
                continue
            if segment[0, 0] > segment[-1, 0]:
                segment = segment[::-1]
            xx = np.arange(np.ceil(segment[0, 0]), np.floor(segment[-1, 0]) + 1, dtype=int)
            if not len(xx):
                continue
            yy = np.interp(xx, segment[:, 0], segment[:, 1])
            slope = np.gradient(yy) if len(xx) > 1 else np.zeros_like(yy)
            rows = yy.astype(int)[:, None] + np.arange(-13, 14)
            values = 187 * np.exp(
                -0.5 * ((rows - yy[:, None]) / (2.15 * np.hypot(1, slope[:, None]))) ** 2
            )
            valid = (rows >= 0) & (rows < h) & (xx[:, None] >= 0) & (xx[:, None] < w)
            np.maximum.at(
                signal,
                (rows[valid] - y0, np.broadcast_to(xx[:, None], rows.shape)[valid] - x0),
                values[valid],
            )
        red = out[y0:y1, x0:x1, 2]
        red[:] = cv2.add(red, np.rint(signal).astype(np.uint8))
        return out

    def triplet(self, angle, case="target", height=35, offset=11, board=False):
        dark = self.board(height) if board else self.blank
        return (
            dark,
            *(
                self._stripe(dark, key, np.deg2rad(angle), case, height, offset)
                for key in ("A", "B")
            ),
        )
