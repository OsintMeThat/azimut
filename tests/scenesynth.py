"""Scenes with a known truth for the video measure (engine/scenemeasure.py): ground and roofs, a camera flying
over them, and what it sees of them, as tracks or as rendered frames."""

from __future__ import annotations

import math

import numpy as np

from azimut.engine import scenemeasure as sm

SIZE = (960, 720)


def ground_height(x, y, hills=True):
    return 12 * np.sin(x / 70) * np.cos(y / 90) + 0.03 * x if hills else 0.0 * x


def camera(position, yaw_deg, pitch_deg):
    """World (east, north, up) to camera (x right, y down, z ahead): R, t."""
    yaw, pitch = math.radians(yaw_deg), math.radians(pitch_deg)
    ahead = np.array([math.cos(pitch) * math.sin(yaw), math.cos(pitch) * math.cos(yaw), math.sin(pitch)])
    right = np.array([math.cos(yaw), -math.sin(yaw), 0.0])
    down = np.cross(ahead, right)
    R = np.stack([right, down, ahead])
    return R, -R @ np.asarray(position, dtype=float)


def flight(frames=4, step=18.0, height=60.0, turn=4.0, pitch=-35.0, yaw0=30.0):
    """Cameras along a gently turning path, `step` metres apart, `height` over the ground's middle."""
    out, x, y, yaw = [], -40.0, -60.0, yaw0
    for _ in range(frames):
        out.append(camera((x, y, height), yaw, pitch))
        x += step * math.sin(math.radians(yaw))
        y += step * math.cos(math.radians(yaw))
        yaw += turn
    return out


def spin(frames=4, height=60.0, turn=6.0):
    """A camera turning where it hovers."""
    return [camera((-40.0, -60.0, height), 30.0 + k * turn, -35.0) for k in range(frames)]


def points(count=900, hills=True, seed=0):
    rng = np.random.default_rng(seed)
    x, y = rng.uniform(-120, 220, count), rng.uniform(-20, 260, count)
    return np.stack([x, y, ground_height(x, y, hills)], axis=1)


ROOFS = {"A": (10.0, 60.0), "B": (32.0, 75.0), "C": (5.0, 95.0), "D": (45.0, 110.0), "E": (70.0, 70.0), "F": (60.0, 140.0)}


def roofs(hills=True):
    return {name: np.array([x, y, ground_height(np.array(x), np.array(y), hills) + 4.0]) for name, (x, y) in ROOFS.items()}


def seen(cams, X, lens, noise=0.0, seed=1):
    """Pixels from each frame's middle where each point shows, NaN where it does not."""
    rng = np.random.default_rng(seed)
    focal = lens.focal(SIZE[0])
    out = np.full((len(X), len(cams), 2), np.nan)
    for k, (R, t) in enumerate(cams):
        xc = X @ R.T + t
        px = sm.project(xc, focal, lens.model) + rng.normal(0, noise, (len(X), 2))
        angle = np.degrees(np.arctan2(np.hypot(xc[:, 0], xc[:, 1]), xc[:, 2]))
        inside = (xc[:, 2] > 0.5) & (np.abs(px[:, 0]) < SIZE[0] / 2) & (np.abs(px[:, 1]) < SIZE[1] / 2) \
            & (angle < sm.ANGLE_MAX_DEG - 2)
        out[inside, k] = px[inside]
    return out


def clicks(cams, things, lens, noise=1.0, seed=2):
    """Each thing as clicked at every moment it shows, as `measure` takes it: (time, u, v)."""
    names = list(things)
    px = seen(cams, np.array([things[n] for n in names]), lens, noise, seed)
    out = []
    for i, name in enumerate(names):
        out.append((name, [(float(k), (x + SIZE[0] / 2) / SIZE[0], (y + SIZE[1] / 2) / SIZE[1])
                           for k, (x, y) in enumerate(px[i]) if np.isfinite(x)]))
    return out


def click_rows(cams, things, lens, noise=1.0, seed=2):
    names = list(things)
    px = seen(cams, np.array([things[n] for n in names]), lens, noise, seed)
    return {name: px[i] for i, name in enumerate(names)}


def layout_error(found, things):
    """How far the things measured stand from the truth once turned, scaled and moved onto it, as a share of the
    layout's size (no mirror allowed)."""
    measured = {("thing", one["name"]): complex(one["x"], one["y"]) for one in found if one.get("x") is not None}
    truth = {key: complex(*things[key[1]][:2]) for key in measured}
    return sm._apart(truth, measured)


# -- frames rendered over a flat textured ground ------------------------------------------------

#: The ground's texture covers this much, metres (west, north) of its top-left corner, at this many a pixel.
TEXTURE_ORIGIN = (-150.0, 320.0)
TEXTURE_M = 0.2


def texture(seed=4, side=2200):
    """A ground to match points on: blotches, fields and roofs, drawn once."""
    import cv2

    rng = np.random.default_rng(seed)
    out = cv2.GaussianBlur(rng.integers(0, 255, (side, side)).astype(np.uint8), (0, 0), 3)
    out = cv2.normalize(out, None, 0, 255, cv2.NORM_MINMAX)
    for _ in range(500):
        x, y = rng.integers(0, side, 2)
        w, h = rng.integers(8, 60, 2)
        cv2.rectangle(out, (int(x), int(y)), (int(x + w), int(y + h)), int(rng.integers(0, 255)), -1)
    return out


def flight_at(t, step=18.0, height=60.0, turn=4.0):
    """The camera of `flight` at a moment between its frames too."""
    k = float(t)
    yaw = 30.0 + turn * k
    # positions summed as flight lays them, the last leg's share added
    x, y, heading = -40.0, -60.0, 30.0
    whole = int(math.floor(k))
    for _ in range(whole):
        x += step * math.sin(math.radians(heading))
        y += step * math.cos(math.radians(heading))
        heading += turn
    x += (k - whole) * step * math.sin(math.radians(heading))
    y += (k - whole) * step * math.cos(math.radians(heading))
    return camera((x, y, height), yaw, -35.0)


def render(cam, lens, ground, osd=True):
    """What a pinhole camera sees of the flat ground, with a drone's burnt-in text over it."""
    import cv2

    R, t = cam
    focal = lens.focal(SIZE[0])
    K = np.array([[focal, 0, SIZE[0] / 2], [0, focal, SIZE[1] / 2], [0, 0, 1]])
    A = np.array([[TEXTURE_M, 0, TEXTURE_ORIGIN[0]], [0, -TEXTURE_M, TEXTURE_ORIGIN[1]], [0, 0, 1]])
    H = K @ np.column_stack([R[:, 0], R[:, 1], t]) @ A
    out = cv2.warpPerspective(ground, H, SIZE, flags=cv2.INTER_LINEAR, borderValue=90)
    if osd:
        cv2.putText(out, "ALT 060m  BAT 15.8V  LOW BATTERY", (40, 60), cv2.FONT_HERSHEY_SIMPLEX, 1.1, 255, 3)
        cv2.putText(out, "AIR  -13", (40, SIZE[1] - 40), cv2.FONT_HERSHEY_SIMPLEX, 1.4, 255, 4)
        cv2.rectangle(out, (SIZE[0] // 2 - 30, SIZE[1] // 2 - 30), (SIZE[0] // 2 + 30, SIZE[1] // 2 + 30), 255, 2)
    return out
