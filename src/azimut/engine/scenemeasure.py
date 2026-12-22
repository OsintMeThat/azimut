"""Where things seen in a video stand, measured from the camera's own motion, laid out as seen from above.

The analyst (or a program) names a few things and clicks each at two moments or more. The frames of those
moments are matched to one another (SIFT), the camera's motion between them is solved (the essential matrix,
then each further frame placed on the points already measured), and the whole is adjusted at once: every
camera, every matched point and, when the lens is not said, its width (`_adjust`, a bundle adjustment in
numpy). The things are then measured from their clicks with the cameras held, and laid on the ground plane the
matched points stand on, x to the right and y ahead of the camera at the first moment, in a unit of the
scene's own: the camera's height over that plane at the first moment. A layout in that unit is what
`fitcheck.py` holds against the ground.

**Refused rather than guessed.** Too few points matching, a camera that only turned (or barely moved), an
answer that does not reproject, or one that changes when half the matched points are left out answers
`ok: false` with the reason. Each thing says how far it may be off (`spread`, one standard deviation in the
plan's unit) and the angle its rays cross at.

**Lens.** A pinhole lens, or a fisheye as most FPV cameras carry (equidistant: the angle off the axis grows
with the distance from the middle). With no model said both are tried, and both reported when they disagree;
with no width said it is fitted, which few moments tell poorly.

**Burnt-in text** (the OSD of a drone's feed, a channel's logo) stays put while the picture moves: points that
do are left out, and boxes the caller names (`mask`) are never read. Sparse points only: no picture of the
ground is made.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal

import cv2
import numpy as np

Model = Literal["pinhole", "fisheye"]
MODELS: tuple[Model, ...] = ("pinhole", "fisheye")
#: The widths a lens not said is fitted from, degrees across, for each model.
HFOV_TRIED: dict[str, tuple[float, ...]] = {"pinhole": (55.0, 80.0, 105.0), "fisheye": (100.0, 130.0, 160.0)}
HFOV_RANGE = (10.0, 178.0)
#: Rays farther than this off the axis are left out: a plane laid there stretches them past use.
ANGLE_MAX_DEG = 80.0
#: Frames are read this wide at the most, pixels.
ANALYSIS_WIDTH = 1280
FEATURES = 3000
RATIO = 0.8
#: Matched points two moments need at least, and the most kept for the adjustment.
MATCHES_MIN = 30
TRACKS_MAX = 1200
#: A point moving less than STATIC_PX while the picture's middle point moves MOVING_PX is burnt in.
STATIC_PX = 0.6
MOVING_PX = 4.0
#: The essential matrix's give, and where the adjustment's weights start falling, pixels.
INLIER_PX = 2.0
HUBER_PX = 1.5
#: An answer reprojecting worse than this, pixels of the frames read, is no answer.
REPROJ_MAX_PX = 3.0
#: Rays crossing at less than this tell no distance: the camera turned or barely moved.
PARALLAX_MIN_DEG = 1.5
#: A pair whose matched points a homography holds this share of lies on a plane.
PLANAR_SHARE = 0.9
#: Two starts fitting within this share of each other, and laying the points differently, are not told apart.
TIED_SHARE = 0.15
#: A homography this close to a turn alone says the camera only turned.
TURN_ONLY = 0.015
#: How far a click is trusted, pixels of the frames read, at least.
CLICK_PX = 2.0
#: Half the points left out moves the layout by more than this share of its size: unstable.
STABLE_SHARE = 0.12
#: The two lenses' layouts differ by more than this share of its size: they disagree.
DISAGREE_SHARE = 0.10
#: The moments read at the most, named and added between them.
MOMENTS_MAX = 12
ADDED_MAX = 6
ITERATIONS = 40


class Refused(Exception):
    """What cannot be measured, said plainly."""


@dataclass(frozen=True)
class Lens:
    model: Model
    hfov_deg: float

    def focal(self, width: float) -> float:
        half = math.radians(self.hfov_deg) / 2
        return (width / 2) / math.tan(half) if self.model == "pinhole" else (width / 2) / half


def hfov_of(model: str, focal: float, width: float) -> float:
    half = math.atan(width / 2 / focal) if model == "pinhole" else width / 2 / focal
    return math.degrees(2 * half)


def project(xc: np.ndarray, focal: float, model: str) -> np.ndarray:
    """Points in a camera's frame (x right, y down, z ahead) to pixels from the frame's middle."""
    x, y, z = xc[..., 0], xc[..., 1], xc[..., 2]
    if model == "pinhole":
        z = np.where(np.abs(z) < 1e-9, 1e-9, z)
        return focal * np.stack([x / z, y / z], axis=-1)
    r = np.hypot(x, y)
    theta = np.arctan2(r, z)
    scale = np.where(r > 1e-12, theta / np.maximum(r, 1e-12), 1.0 / np.maximum(z, 1e-12))
    return focal * np.stack([x * scale, y * scale], axis=-1)


def to_plane(offsets: np.ndarray, focal: float, model: str) -> tuple[np.ndarray, np.ndarray]:
    """Pixels from the middle to the normalised image plane (x/z, y/z), and which lie within `ANGLE_MAX_DEG`."""
    d = offsets / focal
    if model == "pinhole":
        theta = np.arctan(np.hypot(d[..., 0], d[..., 1]))
        return d, np.isfinite(theta) & (theta < math.radians(ANGLE_MAX_DEG))
    theta = np.hypot(d[..., 0], d[..., 1])
    scale = np.where(theta > 1e-12, np.tan(np.minimum(theta, 1.5)) / np.maximum(theta, 1e-12), 1.0)
    return d * scale[..., None], np.isfinite(theta) & (theta < math.radians(ANGLE_MAX_DEG))


def _skew(v: np.ndarray) -> np.ndarray:
    out = np.zeros((*v.shape[:-1], 3, 3))
    out[..., 0, 1], out[..., 0, 2], out[..., 1, 2] = -v[..., 2], v[..., 1], -v[..., 0]
    out[..., 1, 0], out[..., 2, 0], out[..., 2, 1] = v[..., 2], -v[..., 1], v[..., 0]
    return out


def _turn(omega: np.ndarray) -> np.ndarray:
    return cv2.Rodrigues(np.asarray(omega, dtype=np.float64).reshape(3, 1))[0]


# -- the geometry, from tracks ------------------------------------------------------------------


@dataclass
class Solved:
    """Cameras (x_cam = R x + t) for the frames placed, the points measured, the lens's focal, pixels."""

    R: np.ndarray
    t: np.ndarray
    placed: np.ndarray
    X: np.ndarray
    alive: np.ndarray
    focal: float
    rms_px: float = math.inf


def _triangulate(sol: Solved, plane: np.ndarray, rows: np.ndarray) -> np.ndarray:
    """Points from their normalised views in every frame placed (linear, all views at once)."""
    frames = np.flatnonzero(sol.placed)
    P = np.concatenate([sol.R[frames], sol.t[frames, :, None]], axis=2)  # (F, 3, 4)
    obs = plane[rows][:, frames]  # (T, F, 2)
    seen = np.isfinite(obs[..., 0])
    a = obs[..., 0:1] * P[None, :, 2] - P[None, :, 0]
    b = obs[..., 1:2] * P[None, :, 2] - P[None, :, 1]
    A = np.concatenate([a, b], axis=1) * np.concatenate([seen, seen], axis=1)[..., None]
    A = np.nan_to_num(A)
    _u, _s, vt = np.linalg.svd(A)
    X = vt[:, -1]
    return X[:, :3] / np.where(np.abs(X[:, 3:]) < 1e-12, 1e-12, X[:, 3:])


def _depth_ok(sol: Solved, X: np.ndarray, plane: np.ndarray, rows: np.ndarray) -> np.ndarray:
    frames = np.flatnonzero(sol.placed)
    depth = np.einsum("fj,tj->tf", sol.R[frames, 2], X) + sol.t[frames, 2][None]
    seen = np.isfinite(plane[rows][:, frames, 0])
    return np.all((depth > 1e-6) | ~seen, axis=1) & np.isfinite(X).all(axis=1)


def parallax(sol: Solved, X: np.ndarray, plane: np.ndarray, rows: np.ndarray) -> np.ndarray:
    """The widest angle, degrees, two rays to each point make from the frames that see it."""
    frames = np.flatnonzero(sol.placed)
    centres = -np.einsum("fji,fj->fi", sol.R[frames], sol.t[frames])
    rays = X[:, None] - centres[None]
    rays /= np.maximum(np.linalg.norm(rays, axis=-1, keepdims=True), 1e-12)
    seen = np.isfinite(plane[rows][:, frames, 0])
    cos = np.einsum("tfi,tgi->tfg", rays, rays)
    cos[~(seen[:, :, None] & seen[:, None, :])] = 1.0
    return np.degrees(np.arccos(np.clip(cos.min(axis=(1, 2)), -1, 1)))


def _give(plane: np.ndarray, rows: np.ndarray, i: int, focal: float) -> float:
    """The give on the image plane for `INLIER_PX`: a wide lens's edge is stretched there by 1 + tan²."""
    stretch = float(np.median(1 + (plane[rows, i] ** 2).sum(axis=1))) if len(rows) else 1.0
    return INLIER_PX / focal * stretch


def _pair_inliers(plane: np.ndarray, i: int, j: int, focal: float) -> tuple[np.ndarray, Any]:
    rows = np.flatnonzero(np.isfinite(plane[:, i, 0]) & np.isfinite(plane[:, j, 0]))
    if len(rows) < 8:
        return rows[:0], None
    E, mask = cv2.findEssentialMat(plane[rows, i], plane[rows, j], focal=1.0, pp=(0.0, 0.0), method=cv2.RANSAC,
                                   prob=0.999, threshold=_give(plane, rows, i, focal))
    if E is None or mask is None:
        return rows[:0], None
    return rows[mask.ravel() > 0], E[:3]


def _turned_only(plane: np.ndarray, rows: np.ndarray, i: int, j: int, focal: float) -> bool:
    """Whether the views of two frames are one turn of the camera apart: their homography is a rotation."""
    H, _mask = cv2.findHomography(plane[rows, i], plane[rows, j], cv2.RANSAC, _give(plane, rows, i, focal))
    if H is None:
        return False
    s = np.linalg.svd(H, compute_uv=False)
    s = s / np.cbrt(np.prod(s))
    return bool(np.abs(s - 1).max() < TURN_ONLY)


def initials(tracks: np.ndarray, focal: float, model: str) -> list[Solved]:
    """The cameras and points from the tracks (pixels from the frame's middle, NaN where unseen): the pair of
    neighbouring frames sharing most points first, each other frame placed on the points measured. A flat
    ground seen from two places fits two motions (a plane's homography decomposes two ways), so when the pair's
    points lie on a plane each of those is a start too, and the frames after tell them apart."""
    plane, inside = to_plane(tracks, focal, model)
    plane[~inside] = np.nan
    count, frames = tracks.shape[:2]
    pairs = [(i, *_pair_inliers(plane, i, i + 1, focal)) for i in range(frames - 1)]
    good = np.ones(count, dtype=bool)
    for i, rows, _E in pairs:
        both = np.isfinite(plane[:, i, 0]) & np.isfinite(plane[:, i + 1, 0])
        bad = both.copy()
        bad[rows] = False
        good &= ~bad
    plane[~good] = np.nan
    i, rows, E = max(pairs, key=lambda pair: len(pair[1]))
    rows = rows[good[rows]]
    if len(rows) < MATCHES_MIN:
        raise Refused(f"Too few points match between these moments ({len(rows)}, {MATCHES_MIN} needed): pick "
                      "moments closer together, or with more to see.")
    if _turned_only(plane, rows, i, i + 1, focal):
        raise Refused("The camera only turned between these moments: a turn tells no distance. Pick moments "
                      "while it moves.")
    _n, R, t, _mask = cv2.recoverPose(E, plane[rows, i], plane[rows, i + 1], focal=1.0, pp=(0.0, 0.0))
    starts = [(R, t.ravel())]
    H, kept = cv2.findHomography(plane[rows, i], plane[rows, i + 1], cv2.RANSAC, _give(plane, rows, i, focal))
    if H is not None and kept is not None and kept.sum() >= PLANAR_SHARE * len(rows):
        _count, turns, shifts, _normals = cv2.decomposeHomographyMat(H, np.eye(3))
        for turn, shift in zip(turns, shifts):
            size = float(np.linalg.norm(shift))
            if size > 1e-9:
                starts.append((turn, shift.ravel() / size))
    out = []
    for R, t in starts:
        sol = Solved(np.repeat(np.eye(3)[None], frames, axis=0), np.zeros((frames, 3)),
                     np.zeros(frames, dtype=bool), np.full((count, 3), np.nan), np.zeros(count, dtype=bool), focal)
        sol.R[i + 1], sol.t[i + 1] = R, t
        sol.placed[[i, i + 1]] = True
        _measure(sol, plane)
        if sol.alive[rows].mean() < 0.5:
            continue  # most points behind a camera: not this motion
        for k in [*range(i + 2, frames), *range(i - 1, -1, -1)]:
            known = np.flatnonzero(sol.alive & np.isfinite(plane[:, k, 0]))
            if len(known) < 8:
                continue
            ok, rvec, tvec, found = cv2.solvePnPRansac(sol.X[known], plane[known, k], np.eye(3), None,
                                                       reprojectionError=_give(plane, known, k, focal),
                                                       iterationsCount=200,
                                                       flags=cv2.SOLVEPNP_EPNP)
            if not ok or found is None or len(found) < 8:
                continue
            sol.R[k], sol.t[k] = cv2.Rodrigues(rvec)[0], tvec.ravel()
            sol.placed[k] = True
            _measure(sol, plane)
        out.append(sol)
    return out


def _measure(sol: Solved, plane: np.ndarray) -> None:
    """Every track seen in two frames placed measured, those behind a camera let go."""
    frames = np.flatnonzero(sol.placed)
    seen = np.isfinite(plane[:, frames, 0]).sum(axis=1)
    rows = np.flatnonzero(seen >= 2)
    if not len(rows):
        return
    X = _triangulate(sol, plane, rows)
    ok = _depth_ok(sol, X, plane, rows)
    sol.X[rows] = np.where(ok[:, None], X, np.nan)
    sol.alive[rows] = ok


def _jacobian(xc: np.ndarray, focal: float, model: str) -> np.ndarray:
    """d pixels / d camera-frame point, (M, 2, 3), by central differences."""
    out = np.empty((len(xc), 2, 3))
    h = 1e-6 * np.maximum(np.linalg.norm(xc, axis=1), 1e-3)
    for k in range(3):
        step = np.zeros_like(xc)
        step[:, k] = h
        out[:, :, k] = (project(xc + step, focal, model) - project(xc - step, focal, model)) / (2 * h[:, None])
    return out


def _robust(r: np.ndarray) -> tuple[np.ndarray, float]:
    norm = np.linalg.norm(r, axis=1)
    weight = np.where(norm <= HUBER_PX, 1.0, HUBER_PX / np.maximum(norm, 1e-12))
    cost = np.where(norm <= HUBER_PX, norm**2, 2 * HUBER_PX * norm - HUBER_PX**2)
    return weight, float(cost.sum())


def adjust(sol: Solved, tracks: np.ndarray, model: str, free_focal: bool, width: float) -> Solved:
    """Every camera, every point and with `free_focal` the lens's focal, adjusted at once (Levenberg-Marquardt,
    the points eliminated by their Schur complement, Huber weights), the first camera placed held and the
    scale held to its distance from the farthest."""
    frames = np.flatnonzero(sol.placed)
    fixed = frames[0]
    free = [f for f in frames if f != fixed]
    slot: dict[int, int] = {int(f): n for n, f in enumerate(free)}
    columns = 6 * len(free) + (1 if free_focal else 0)
    ti, fi = np.nonzero(np.isfinite(tracks[..., 0]) & sol.placed[None] & sol.alive[:, None])
    if len(ti) < 2 * MATCHES_MIN:
        raise Refused("Too few points measured to solve the camera's motion.")
    z = tracks[ti, fi]
    cam = np.array([slot.get(int(f), -1) for f in fi])
    R, t, X, focal = sol.R.copy(), sol.t.copy(), sol.X.copy(), sol.focal
    low, high = (Lens(model, HFOV_RANGE[0]).focal(width), Lens(model, HFOV_RANGE[1]).focal(width))  # type: ignore[arg-type]

    def residual(R: np.ndarray, t: np.ndarray, X: np.ndarray, focal: float) -> tuple[np.ndarray, np.ndarray]:
        xc = np.einsum("mij,mj->mi", R[fi], X[ti]) + t[fi]
        return project(xc, focal, model) - z, xc

    r, xc = residual(R, t, X, focal)
    weight, cost = _robust(r)
    damping = 1e-3
    for _ in range(ITERATIONS):
        J = _jacobian(xc, focal, model)
        JX = np.einsum("mij,mjk->mik", J, R[fi])
        Jc = np.zeros((len(ti), 2, columns))
        moving = cam >= 0
        if moving.any():
            rx = xc[moving] - t[fi[moving]]
            block = np.concatenate([np.einsum("mij,mjk->mik", J[moving], -_skew(rx)), J[moving]], axis=2)
            rows = np.flatnonzero(moving)
            for k in range(6):
                Jc[rows, :, 6 * cam[moving] + k] = block[:, :, k]
        if free_focal:
            Jc[:, :, -1] = (r + z) / focal
        w = weight[:, None, None]
        Hcc = np.einsum("mai,maj->ij", Jc * w, Jc)
        gc = np.einsum("mai,ma->i", Jc * w, r)
        Hpp = np.zeros((len(X), 3, 3))
        np.add.at(Hpp, ti, np.einsum("mai,maj->mij", JX * w, JX))
        gp = np.zeros((len(X), 3))
        np.add.at(gp, ti, np.einsum("mai,ma->mi", JX * w, r))
        Hcp = np.zeros((len(X), columns, 3))
        np.add.at(Hcp, ti, np.einsum("mai,maj->mij", Jc * w, JX))
        while True:
            Hpp_d = Hpp + damping * (Hpp * np.eye(3)) + 1e-9 * np.eye(3)
            inv = np.linalg.inv(Hpp_d)
            HcpI = np.einsum("pci,pij->pcj", Hcp, inv)
            S = Hcc + damping * np.diag(np.diag(Hcc)) + 1e-9 * np.eye(columns) - np.einsum("pci,pdi->cd", HcpI, Hcp)
            b = gc - np.einsum("pci,pi->c", HcpI, gp)
            try:
                dc = np.linalg.solve(S, -b) if columns else np.zeros(0)
            except np.linalg.LinAlgError:
                damping *= 10
                continue
            dp = -np.einsum("pij,pj->pi", inv, gp + np.einsum("pci,c->pi", Hcp, dc))
            R2, t2, f2 = R.copy(), t.copy(), focal
            for f, n in slot.items():
                R2[f] = _turn(dc[6 * n:6 * n + 3]) @ R[f]
                t2[f] = t[f] + dc[6 * n + 3:6 * n + 6]
            if free_focal:
                f2 = float(np.clip(focal + dc[-1], high, low))
            X2 = X + np.where(sol.alive[:, None], dp, 0.0)
            r2, xc2 = residual(R2, t2, X2, f2)
            weight2, cost2 = _robust(r2)
            if np.isfinite(cost2) and cost2 < cost:
                break
            damping *= 4
            if damping > 1e8:
                break
        if not (np.isfinite(cost2) and cost2 < cost):
            break
        done = (cost - cost2) / max(cost, 1e-12) < 1e-7
        R, t, X, focal, r, xc, weight, cost = R2, t2, X2, f2, r2, xc2, weight2, cost2
        damping = max(damping / 3, 1e-9)
        # the scale held: the farthest camera from the first at a distance of 1
        centres = -np.einsum("fji,fj->fi", R[frames], t[frames])
        size = float(np.linalg.norm(centres - centres[0], axis=1).max())
        if size > 1e-12:
            t, X = t / size, X / size
            r, xc = residual(R, t, X, focal)
        if done:
            break
    rms = float(np.sqrt((np.linalg.norm(r, axis=1) ** 2).mean()))
    return Solved(R, t, sol.placed.copy(), X, sol.alive.copy(), focal, rms)


def prune(sol: Solved, tracks: np.ndarray, model: str) -> np.ndarray:
    """The tracks once the observations reprojecting farther than four times the Huber width are dropped."""
    ti, fi = np.nonzero(np.isfinite(tracks[..., 0]) & sol.placed[None] & sol.alive[:, None])
    xc = np.einsum("mij,mj->mi", sol.R[fi], sol.X[ti]) + sol.t[fi]
    off = np.linalg.norm(project(xc, sol.focal, model) - tracks[ti, fi], axis=1)
    out = tracks.copy()
    out[ti[off > 4 * HUBER_PX], fi[off > 4 * HUBER_PX]] = np.nan
    return out


# -- the things clicked, and the ground -----------------------------------------------------------


def locate(sol: Solved, clicks: np.ndarray, model: str) -> tuple[np.ndarray, np.ndarray, float, float]:
    """A thing from its clicks (frames by pixels from the middle, NaN where unclicked) with the cameras held:
    its point, the covariance of it, its reprojection (pixels) and the widest angle its rays cross at."""
    plane, inside = to_plane(clicks[None], sol.focal, model)
    plane[~inside] = np.nan
    plane[:, ~sol.placed] = np.nan
    if np.isfinite(plane[0, :, 0]).sum() < 2:
        return np.full(3, np.nan), np.full((3, 3), np.nan), math.nan, 0.0
    X = _triangulate(sol, plane, np.array([0]))[0]
    seen = np.flatnonzero(np.isfinite(plane[0, :, 0]))
    z = clicks[seen]
    for _ in range(15):
        xc = np.einsum("fij,j->fi", sol.R[seen], X) + sol.t[seen]
        r = (project(xc, sol.focal, model) - z).ravel()
        J = np.einsum("fij,fjk->fik", _jacobian(xc, sol.focal, model), sol.R[seen]).reshape(-1, 3)
        H = J.T @ J + 1e-12 * np.eye(3)
        step = np.linalg.solve(H, -J.T @ r)
        X = X + step
        if np.linalg.norm(step) < 1e-9 * max(np.linalg.norm(X), 1e-9):
            break
    xc = np.einsum("fij,j->fi", sol.R[seen], X) + sol.t[seen]
    r = project(xc, sol.focal, model) - z
    rms = float(np.sqrt((np.linalg.norm(r, axis=1) ** 2).mean()))
    J = np.einsum("fij,fjk->fik", _jacobian(xc, sol.focal, model), sol.R[seen]).reshape(-1, 3)
    sigma = max(CLICK_PX, rms)
    cov = sigma**2 * np.linalg.pinv(J.T @ J)
    angle = float(parallax(sol, X[None], plane, np.array([0]))[0])
    return X, cov, rms, angle


@dataclass(frozen=True)
class Ground:
    """The plane most points stand on: a point on it, its normal (towards the cameras), the share of the points
    within its give, how far they stand off it (median, unit of the scene), and the plan's axes."""

    origin: np.ndarray
    normal: np.ndarray
    inliers: float
    flatness: float
    ahead: np.ndarray
    right: np.ndarray
    unit: float


def ground(sol: Solved, rng: np.random.Generator) -> Ground:
    """The ground plane by RANSAC over the points measured, and the plan laid on it."""
    X = sol.X[sol.alive]
    frames = np.flatnonzero(sol.placed)
    centres = -np.einsum("fji,fj->fi", sol.R[frames], sol.t[frames])
    reach = float(np.median(np.linalg.norm(X - centres[0], axis=1)))
    give = 0.02 * reach
    best, best_n = None, -1
    for _ in range(300):
        a, b, c = X[rng.choice(len(X), 3, replace=False)]
        n = np.cross(b - a, c - a)
        if np.linalg.norm(n) < 1e-12:
            continue
        n /= np.linalg.norm(n)
        count = int((np.abs((X - a) @ n) < give).sum())
        if count > best_n:
            best, best_n = (a, n), count
    if best is None:
        raise Refused("The points measured stand on one line: no ground can be laid under them.")
    a, n = best
    near = X[np.abs((X - a) @ n) < give]
    middle = near.mean(axis=0)
    n = np.linalg.svd(near - middle)[2][-1]
    if float((centres[0] - middle) @ n) < 0:
        n = -n
    height = float((centres[0] - middle) @ n)
    if height <= 1e-9:
        raise Refused("The camera stands on the ground the points lie on: nothing is seen from above.")
    axis = sol.R[frames[0]].T @ np.array([0.0, 0.0, 1.0])
    ahead = axis - (axis @ n) * n
    if np.linalg.norm(ahead) < 0.1:  # looking straight down: the top of the picture is ahead
        up = sol.R[frames[0]].T @ np.array([0.0, -1.0, 0.0])
        ahead = up - (up @ n) * n
    ahead /= np.linalg.norm(ahead)
    right = np.cross(ahead, n)
    origin = centres[0] - height * n
    off = np.abs((X - middle) @ n) / height
    return Ground(origin, n, best_n / len(X), float(np.median(off)), ahead, right, height)


def plan_of(point: np.ndarray, g: Ground) -> tuple[float, float, float]:
    """A point laid on the plan: x right, y ahead, its height over the ground, in the camera's first height."""
    d = (point - g.origin) / g.unit
    return float(d @ g.right), float(d @ g.ahead), float(d @ g.normal)


# -- one lens, whole ------------------------------------------------------------------------


@dataclass
class Reading:
    lens: Lens
    said: bool
    sol: Solved
    ground: Ground
    things: list[dict[str, Any]]
    cameras: np.ndarray
    parallax_deg: float
    layout: dict[Key, complex]


#: An element of a layout: ("thing", its name) or ("moment", the index of its frame).
Key = tuple[str, Any]


def _layout(things: list[dict[str, Any]], cameras: np.ndarray, frames: np.ndarray) -> dict[Key, complex]:
    """The plan as complex numbers, keyed: each thing measured by its name, each camera by its frame."""
    out: dict[Key, complex] = {("thing", one["name"]): complex(one["x"], one["y"])
                                for one in things if one.get("x") is not None}
    out.update({("moment", int(f)): complex(x, y) for f, (x, y) in zip(frames.tolist(), cameras[:, :2])})
    return out


#: The elements two layouts must share for one to be laid onto the other.
SHARED_MIN = 3


def _apart(a: dict[Key, complex], b: dict[Key, complex]) -> float | None:
    """How far two layouts differ on the elements both hold, once turned, scaled and moved onto one another, as a
    share of the first's size; None when they share fewer than `SHARED_MIN`."""
    shared = [key for key in a if key in b]
    if len(shared) < SHARED_MIN:
        return None
    first = np.array([a[key] for key in shared])
    second = np.array([b[key] for key in shared])
    ca, cb = first - first.mean(), second - second.mean()
    scale = (ca * np.conj(cb)).sum() / max(float((np.abs(cb) ** 2).sum()), 1e-12)
    size = math.sqrt(float((np.abs(ca) ** 2).mean()))
    return math.sqrt(float((np.abs(ca - scale * cb) ** 2).mean())) / max(size, 1e-12)


def _depths(sol: Solved, rows: np.ndarray) -> np.ndarray:
    """The points' depths from the first camera placed, over their middle: how a motion lays them."""
    fixed = np.flatnonzero(sol.placed)[0]
    depth = sol.X[rows] @ sol.R[fixed, 2] + sol.t[fixed, 2]
    return depth / max(float(np.median(depth)), 1e-12)


def solve(tracks: np.ndarray, width: float, lens: Lens, free_focal: bool) -> Solved:
    """The motion that fits best of those the starts lead to, each adjusted, its stray observations dropped and
    adjusted again. `Refused` when two lay the points differently and fit about as well (a flat ground seen
    from two places)."""
    done = []
    for start in initials(tracks, lens.focal(width), lens.model):
        if start.alive.sum() < MATCHES_MIN:
            continue
        try:
            sol = adjust(start, tracks, lens.model, free_focal, width)
            kept = prune(sol, tracks, lens.model)
            done.append(adjust(replace(sol, alive=sol.alive & (np.isfinite(kept[..., 0]).sum(axis=1) >= 2)), kept,
                               lens.model, free_focal, width))
        except Refused:
            continue
    if not done:
        raise Refused("Too few points could be measured to solve the camera's motion.")
    done.sort(key=lambda one: one.rms_px)
    best = done[0]
    plane, inside = to_plane(tracks, best.focal, lens.model)
    plane[~inside] = np.nan
    rows = np.flatnonzero(best.alive)
    crossing = float(np.median(parallax(best, best.X[rows], plane, rows)))
    if crossing < PARALLAX_MIN_DEG:
        raise Refused(f"The camera barely moved between these moments (its rays cross at {crossing:.1f}°): pick "
                      "moments farther apart while it flies.")
    for other in done[1:]:
        if other.rms_px > best.rms_px * (1 + TIED_SHARE) + 0.05:
            break
        rows = np.flatnonzero(best.alive & other.alive)
        if len(rows) >= MATCHES_MIN and other.placed.sum() == best.placed.sum() \
                and float(np.sqrt(np.mean((_depths(best, rows) - _depths(other, rows)) ** 2))) > 0.05:
            raise Refused("The ground is flat and two motions fit it as well: name a third moment, farther on.")
    return best


def read(tracks: np.ndarray, clicks: dict[str, np.ndarray], width: float, lens: Lens, said: bool,
         seed: int = 0) -> Reading:
    """The scene read through one lens: solved, checked, and the things laid on the plan."""
    if not said:
        tried = []
        for hfov in HFOV_TRIED[lens.model]:
            try:
                tried.append(solve(tracks, width, Lens(lens.model, hfov), free_focal=True))
            except Refused:
                continue
        if not tried:
            raise Refused("The camera's motion could not be solved with this lens.")
        sol = min(tried, key=lambda one: one.rms_px)
        lens = Lens(lens.model, hfov_of(lens.model, sol.focal, width))
    else:
        sol = solve(tracks, width, lens, free_focal=False)
    if sol.rms_px > REPROJ_MAX_PX:
        raise Refused(f"The camera's motion does not hold together (points reproject {sol.rms_px:.1f} px off): "
                      "the lens may be wrong, or the scene moves.")
    if sol.placed.sum() < 2:
        raise Refused("Only one moment could be placed: the others share too little with it.")
    rng = np.random.default_rng(seed)
    g = ground(sol, rng)
    frames = np.flatnonzero(sol.placed)
    centres = -np.einsum("fji,fj->fi", sol.R[frames], sol.t[frames])
    cameras = np.array([plan_of(c, g) for c in centres])
    things: list[dict[str, Any]] = []
    for name, seen in clicks.items():
        X, cov, rms, angle = locate(sol, seen, lens.model)
        if not np.isfinite(X).all():
            things.append({"name": name, "x": None, "y": None, "unread": "seen at fewer than two moments placed"})
            continue
        x, y, z = plan_of(X, g)
        axes = np.stack([g.right, g.ahead]) / g.unit
        spread = math.sqrt(float(np.linalg.eigvalsh(axes @ cov @ axes.T).max()))
        things.append({"name": name, "x": round(x, 4), "y": round(y, 4), "z": round(z, 4),
                       "spread": round(spread, 4), "parallax_deg": round(angle, 2), "click_px": round(rms, 2)})
    if not any(one.get("x") is not None for one in things):
        raise Refused("None of the things is seen at two moments the camera's motion was solved for.")
    measured = [one for one in things if one.get("x") is not None]
    para = float(np.median([one["parallax_deg"] for one in measured]))
    return Reading(lens, said, sol, g, things, cameras, para, _layout(things, cameras, frames))


@dataclass(frozen=True)
class Stability:
    """How far the layout moves when each half of the matched points is left out, as a share of its size (the
    worse half), and what a half could not place at all: a reason, or None."""

    share: float
    lost: str | None = None


def stability(reading: Reading, tracks: np.ndarray, clicks: dict[str, np.ndarray], width: float, seed: int = 0,
              moments: Sequence[float] = ()) -> Stability:
    """Each half of the matched points read alone, through the same lens. A half that cannot be solved, or that
    loses a moment or a thing the whole placed, is unstable and says which."""

    def named(key: Key) -> str:
        kind, value = key
        if kind == "thing":
            return str(value)
        return f"the moment at {moments[value]:g} s" if value < len(moments) else "a moment"

    rng = np.random.default_rng(seed + 1)
    alive = np.flatnonzero(reading.sol.alive)
    halves = np.array_split(rng.permutation(alive), 2)
    worst = 0.0
    for half in halves:
        part = np.full_like(tracks, np.nan)
        part[half] = tracks[half]
        try:
            other = read(part, clicks, width, reading.lens, True, seed)
        except Refused as exc:
            return Stability(math.inf, f"half the matched points alone could not be solved ({exc})")
        lost = [key for key in reading.layout if key not in other.layout]
        if lost:
            return Stability(math.inf, f"half the matched points alone lose {', '.join(named(k) for k in lost[:3])}")
        apart = _apart(reading.layout, other.layout)
        worst = max(worst, apart if apart is not None else math.inf)
    return Stability(worst)


def lenses_disagree(first: Reading, second: Reading, moments: Sequence[float] = ()) -> str | None:
    """A warning when two lens models lay the scene out differently, or place different moments or things;
    None when they agree."""
    if set(first.layout) != set(second.layout):
        missing = sorted({str(key[1]) if key[0] == "thing" else f"{moments[key[1]]:g} s"
                          if key[1] < len(moments) else "a moment"
                          for key in set(first.layout) ^ set(second.layout)})
        return (f"The two lens models place different moments or things ({', '.join(missing[:4])}): compare by_lens; "
                f"{first.lens.model} reprojects better.")
    apart = _apart(first.layout, second.layout)
    if apart is None or apart > DISAGREE_SHARE:
        said = "share too little to compare" if apart is None else f"differ by {apart:.0%} of its size"
        return f"The two lens models disagree: their layouts {said}. Both are in by_lens; {first.lens.model} reprojects better."
    return None


# -- frames to tracks ------------------------------------------------------------------------


def _mask(shape: tuple[int, int], boxes: Sequence[Sequence[float]]) -> np.ndarray:
    height, width = shape
    out = np.full(shape, 255, dtype=np.uint8)
    for u0, v0, u1, v1 in boxes:
        out[int(min(v0, v1) * height):int(math.ceil(max(v0, v1) * height)),
            int(min(u0, u1) * width):int(math.ceil(max(u0, u1) * width))] = 0
    return out


def features(grey: np.ndarray, boxes: Sequence[Sequence[float]]) -> tuple[np.ndarray, np.ndarray]:
    sift = cv2.SIFT_create(nfeatures=FEATURES)  # type: ignore[attr-defined]
    points, descriptors = sift.detectAndCompute(grey, _mask(grey.shape, boxes))
    if descriptors is None:
        return np.zeros((0, 2), dtype=np.float32), np.zeros((0, 128), dtype=np.float32)
    return np.array([p.pt for p in points], dtype=np.float32), descriptors


def match(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Pairs of indexes (in a, in b) passing the ratio test both ways."""
    if len(a) < 2 or len(b) < 2:
        return np.zeros((0, 2), dtype=np.int64)
    matcher = cv2.BFMatcher(cv2.NORM_L2)

    def one_way(x: np.ndarray, y: np.ndarray) -> dict[int, int]:
        found = {}
        for pair in matcher.knnMatch(x, y, k=2):
            if len(pair) == 2 and pair[0].distance < RATIO * pair[1].distance:
                found[pair[0].queryIdx] = pair[0].trainIdx
        return found

    forward, back = one_way(a, b), one_way(b, a)
    return np.array([(i, j) for i, j in forward.items() if back.get(j) == i], dtype=np.int64).reshape(-1, 2)


def tracks_of(found: Sequence[tuple[np.ndarray, np.ndarray]], size: tuple[int, int]) -> tuple[np.ndarray, int]:
    """Neighbouring frames' matches chained into tracks, pixels from the frame's middle (NaN where unseen), the
    points that stay put while the picture moves (burnt-in) left out; and how many were."""
    centre = np.array([size[0] / 2, size[1] / 2])
    rows: list[dict[int, np.ndarray]] = []
    current: dict[int, int] = {}
    burnt = 0
    for k in range(len(found) - 1):
        pairs = match(found[k][1], found[k + 1][1])
        a, b = found[k][0][pairs[:, 0]], found[k + 1][0][pairs[:, 1]]
        moved = np.linalg.norm(b - a, axis=1)
        if len(moved) and float(np.median(moved)) > MOVING_PX:
            still = moved < STATIC_PX
            burnt += int(still.sum())
            pairs = pairs[~still]
        nxt: dict[int, int] = {}
        for i, j in pairs.tolist():
            row = current.get(i)
            if row is None:
                row = len(rows)
                rows.append({k: found[k][0][i] - centre})
            rows[row][k + 1] = found[k + 1][0][j] - centre
            nxt[j] = row
        current = nxt
    out = np.full((len(rows), len(found), 2), np.nan)
    for row, seen in enumerate(rows):
        for k, xy in seen.items():
            out[row, k] = xy
    if len(out) > TRACKS_MAX:
        length = np.isfinite(out[..., 0]).sum(axis=1)
        out = out[np.argsort(-length, kind="stable")[:TRACKS_MAX]]
    return out, burnt


# -- the whole measure --------------------------------------------------------------------------

Frame = Callable[[float], np.ndarray]


def measure(frame: Frame, size: tuple[int, int], things: Sequence[tuple[str, Sequence[tuple[float, float, float]]]],
            lens_model: str | None = None, hfov_deg: float | None = None,
            mask: Sequence[Sequence[float]] = (), seed: int = 0) -> dict[str, Any]:
    """Things clicked at moments of a video (`frame(time)` gives its grey frame, `size` its width and height),
    measured and laid out from above. See the module."""
    width, height = size
    scale = min(1.0, ANALYSIS_WIDTH / width)
    read_size = (round(width * scale), round(height * scale))
    times = sorted({round(float(t), 3) for _name, seen in things for t, _u, _v in seen})
    if len(times) < 2:
        return {"ok": False, "reason": "Name two moments at least: one moment tells no distance.", "warnings": []}
    if len(times) > MOMENTS_MAX:
        return {"ok": False, "reason": f"Name {MOMENTS_MAX} moments at the most.", "warnings": []}
    cache: dict[float, tuple[np.ndarray, np.ndarray]] = {}

    def found(t: float) -> tuple[np.ndarray, np.ndarray]:
        if t not in cache:
            grey = frame(t)
            if grey.shape[:2] != (read_size[1], read_size[0]):
                grey = cv2.resize(grey, read_size, interpolation=cv2.INTER_AREA)
            cache[t] = features(grey, mask)
        return cache[t]

    # moments added half way between two named ones that share too little
    moments = list(times)
    added = 0
    k = 0
    while k < len(moments) - 1:
        a, b = found(moments[k]), found(moments[k + 1])
        shared = len(match(a[1], b[1]))
        if shared < 3 * MATCHES_MIN and added < ADDED_MAX and moments[k + 1] - moments[k] > 0.1:
            moments.insert(k + 1, round((moments[k] + moments[k + 1]) / 2, 3))
            added += 1
            continue
        k += 1
    tracks, burnt = tracks_of([found(t) for t in moments], read_size)
    clicks = {}
    for name, seen in things:
        row = np.full((len(moments), 2), np.nan)
        for t, u, v in seen:
            row[moments.index(round(float(t), 3))] = (u * read_size[0] - read_size[0] / 2, v * read_size[1] - read_size[1] / 2)
        clicks[name] = row
    warnings = []
    if burnt:
        warnings.append(f"{burnt} points that never moved with the picture (burnt-in text) were left out.")
    if added:
        warnings.append(f"{added} moments were read between those named, to follow the camera.")
    models: list[Model] = [lens_model] if lens_model in MODELS else list(MODELS)  # type: ignore[list-item]
    readings: list[Reading] = []
    reasons: list[str] = []
    for model in models:
        lens = Lens(model, hfov_deg if hfov_deg is not None else HFOV_TRIED[model][1])
        try:
            readings.append(read(tracks, clicks, read_size[0], lens, hfov_deg is not None, seed))
        except Refused as exc:
            reasons.append(str(exc))
    if not readings:
        return {"ok": False, "reason": reasons[0], "warnings": warnings}
    readings.sort(key=lambda one: one.sol.rms_px)
    best = readings[0]
    shaky = stability(best, tracks, clicks, read_size[0], seed, moments)
    if shaky.lost is not None or shaky.share > STABLE_SHARE:
        said = shaky.lost or f"the layout moves by {shaky.share:.0%} of its size when half the matched points are left out"
        return {"ok": False, "warnings": warnings,
                "reason": f"The answer is not stable: {said}. Pick moments with more parallax, or say the lens."}
    out = _answer(best, read_size, scale, moments)
    out["stable_share"] = round(shaky.share, 3)
    if len(readings) == 2:
        out["by_lens"] = [_answer(one, read_size, scale, moments, brief=True) for one in readings]
        disagree = lenses_disagree(best, readings[1], moments)
        if disagree is not None:
            warnings.append(disagree)
    if not best.said:
        warnings.append(f"No lens width was said: {best.lens.hfov_deg:.0f}° fitted best, which a few moments tell "
                        "poorly.")
    if best.ground.flatness > 0.05 or best.ground.inliers < 0.5:
        warnings.append("The ground is not flat here: positions are laid on the plane that fits it best.")
    for one in best.things:
        if one.get("x") is not None and one["parallax_deg"] < PARALLAX_MIN_DEG:
            warnings.append(f"{one['name']}'s rays cross at {one['parallax_deg']:.1f}°: its distance is weakly told.")
    out["warnings"] = warnings
    return out


def _answer(reading: Reading, size: tuple[int, int], scale: float, moments: Sequence[float],
            brief: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "things": reading.things,
        "reprojection_px": round(reading.sol.rms_px / scale, 2),
        "lens_used": {"model": reading.lens.model, "hfov_deg": round(reading.lens.hfov_deg, 1),
                      "said": reading.said},
    }
    if brief:
        return out
    frames = np.flatnonzero(reading.sol.placed)
    return {
        "ok": True, **out,
        "plane": {"unit": "the camera's height over the ground at the first moment placed",
                  "points_on_it": round(reading.ground.inliers, 3),
                  "off_it": round(reading.ground.flatness, 4)},
        "parallax_deg": round(reading.parallax_deg, 2),
        "cameras": [{"time": moments[f], "x": round(c[0], 4), "y": round(c[1], 4), "z": round(c[2], 4)}
                    for f, c in zip(frames.tolist(), reading.cameras)],
        "moments": list(moments),
        "points": int(reading.sol.alive.sum()),
    }
