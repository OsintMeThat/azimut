"""Bench Landmarks on a plan drawn from memory: a ground photo's scene imagined from above.

At real places the ground round an eye is read off the map (the road under the feet, the roads and the
houses ahead) and drawn as an analyst would from a photo: everything too near or too far by one factor of
the hand's own, each thing off by its own error, the more so the farther it stands, its bearing a few
degrees out, its outline shaky. The plan is then searched over 4 by 4 km by both searches: the ground one
(`score`, each thing held loosely about the eye) and the one a drone's frame goes through (`above`, the
layout held rigid, its scale loose). Each row says where the truth ranks.

Offline, on the tile cache of `landmarks_bench.py` (its `--home`, filled by its `--fetch`).

    PYTHONPATH=src python scripts/landmarks_plan_bench.py --home "$TMPDIR/bench-home" --sites v2,mannheim
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import zlib
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import landmarks_bench as lb  # noqa: E402

#: How wrong a hand is: the spread of the one factor it puts on every distance, of how much more it is off
#: ten times farther, of the smooth drift from one side of the plan to the other, of each thing's own place
#: (all as shares of the distance), and of bearings, degrees. The drift is one for the whole plan, so roads
#: drawn meeting still meet and a house beside a road stays beside it, as a hand draws them.
HANDS = {"exact": (0.0, 0.0, 0.0, 0.0, 0.0), "careful": (0.10, 0.08, 0.08, 0.03, 3.0),
         "usual": (0.25, 0.15, 0.15, 0.05, 6.0), "poor": (0.45, 0.30, 0.25, 0.08, 10.0)}
#: What the photo shows: this far, this many degrees either side of its middle.
SEEN_M = 300.0
HALF_VIEW_DEG = 40.0
ROADS_MAX, HOUSES_MAX = 4, 6
#: The truth is a place this near, facing this close.
NEAR_M = 60.0
FACING_DEG = 25.0


def in_eye(points: np.ndarray, eye: np.ndarray, heading: float) -> np.ndarray:
    """Map points in the eye's frame: +y the way it faces, +x its right."""
    d = np.asarray(points, dtype=np.float64).reshape(-1, 2) - eye
    t = math.radians(heading)
    return np.stack([d[:, 0] * math.cos(t) - d[:, 1] * math.sin(t), d[:, 0] * math.sin(t) + d[:, 1] * math.cos(t)], axis=1)


def runs(points: np.ndarray, keep: np.ndarray, least: float) -> list[np.ndarray]:
    """The stretches of a line kept, those `least` metres long."""
    out, start = [], None
    for i in range(len(points) + 1):
        ok = i < len(points) and keep[i]
        if ok and start is None:
            start = i
        if not ok and start is not None:
            run = points[start:i]
            if len(run) >= 2 and np.hypot(*np.diff(run, axis=0).T).sum() >= least:
                out.append(run)
            start = None
    return out


def scene(eye: np.ndarray, heading: float, roads: list[Any], footprints: list[np.ndarray]) -> dict[str, list[Any]] | None:
    """What a photo taken there shows, in the eye's frame: the road stood on, those ahead, the houses ahead."""
    under, ahead = [], []
    for road in roads:
        if np.hypot(*(road.points - eye).T).min() > SEEN_M + 400:
            continue
        pts = in_eye(lb._sampled(road.points, 5.0), eye, heading)
        r = np.hypot(*pts.T)
        if r.min() < 6.0:
            under += [("road", run, True) for run in runs(pts, (r < 150) & (pts[:, 1] > -40), 40)]
            continue
        bearing = np.degrees(np.arctan2(pts[:, 0], pts[:, 1]))
        ahead += [("road", run, False) for run in runs(pts, (np.abs(bearing) < HALF_VIEW_DEG) & (r < SEEN_M), 30)]
    houses = []
    for ring in footprints:
        pts = in_eye(ring, eye, heading)
        c = pts.mean(axis=0)
        r = float(np.hypot(*c))
        if 8 < r < 150 and abs(math.degrees(math.atan2(c[0], c[1]))) < HALF_VIEW_DEG:
            houses.append((r, ("buildings", pts, False)))
    under.sort(key=lambda one: -float(np.hypot(*np.diff(one[1], axis=0).T).sum()))
    ahead.sort(key=lambda one: float(np.hypot(*one[1].T).min()))
    houses.sort(key=lambda one: one[0])
    if not under or len(ahead) + min(len(houses), 3) < 3:
        return None
    return {"things": [*under[:1], *ahead[:ROADS_MAX - 1], *[one for _, one in houses[:HOUSES_MAX]]]}


def _drift(rng: np.random.Generator) -> Any:
    """A smooth random field over the plan, spread 1, by log distance and bearing."""
    waves = rng.normal(0, 1, (12, 2)) * (1.2, 1.4)
    phase, size = rng.uniform(0, 2 * math.pi, 12), rng.normal(0, math.sqrt(2 / 12), 12)
    return lambda u, t: (np.cos(np.outer(u, waves[:, 0]) + np.outer(t, waves[:, 1]) + phase) * size).sum(axis=1)


def imagined(things: list[Any], hand: str, rng: np.random.Generator) -> list[Any]:
    """The things as a hand puts them on a plan: one smooth distortion for them all, each a little off beside."""
    whole, far, drift, own, turn = HANDS[hand]
    scale, slope = rng.normal(0, whole), rng.normal(0, far)
    along, round_ = _drift(rng), _drift(rng)
    out = []
    for kind, pts, on_eye in things:
        pts = lb._simplify(pts, 3.0) if kind == "road" else pts
        base = pts if kind == "road" else pts.mean(axis=0, keepdims=True)
        r, t = np.maximum(np.hypot(*base.T), 0.5), np.arctan2(base[:, 0], base[:, 1])
        u = np.log(r / 50)
        k = np.exp(scale + slope * u + drift * along(u, t) + rng.normal(0, own))
        a = t + np.radians(turn) * round_(u, t) * (0.5 if on_eye else 1.0)
        moved = np.stack([np.sin(a) * r * k, np.cos(a) * r * k], axis=1)
        if kind == "buildings":
            # a house keeps a house's size: it is moved, not swollen with its distance
            moved = moved + (pts - base) * math.exp(rng.normal(0, 2 * own))
        else:
            moved = moved + rng.normal(0, own / 2, moved.shape) * r[:, None]
        out.append((kind, moved, on_eye))
    return out


def by_ground(score: Any, g: Any, stack: Any, area: Any, plan: list[Any], give: Any) -> list[tuple[float, float, float]]:
    clues = [g.Clue(id=f"c{i}", kind=kind, how="plan", on_eye=on_eye, give=give, band="near",
                    shape=g.Shape("line" if kind == "road" else "polygon", tuple((float(x), float(y)) for x, y in pts)))
             for i, (kind, pts, on_eye) in enumerate(plan)]
    return [(s["lat"], s["lon"], s["heading"]) for s in score.score(stack, area, clues)["spots"]]


def by_above(above: Any, g: Any, stack: Any, area: Any, plan: list[Any], loose: float) -> list[tuple[float, float, float]]:
    reach = max(float(np.abs(pts).max()) for _, pts, _ in plan) * 1.1
    side, k = 1000, 2 * reach / 1000
    elements = tuple(above.Element(f"e{i}", kind, "line" if kind == "road" else "polygon",
                                   tuple((float(0.5 + x / (2 * reach)), float(0.5 - y / (2 * reach))) for x, y in pts))
                     for i, (kind, pts, _) in enumerate(plan))
    found = above.search(stack, area, above.Pattern(side, side, elements, scale=(k / loose, k * loose)))
    # the plan's middle is the eye
    return [(s["frame_centre"][0], s["frame_centre"][1], s["turn"]) for s in found["spots"]]


def rank(stack: Any, spots: list[tuple[float, float, float]], eye: np.ndarray, heading: float) -> int | None:
    for i, (lat, lon, facing) in enumerate(spots):
        x, y = stack.grid.xy(np.array(lat), np.array(lon))
        if math.hypot(float(x) - eye[0], float(y) - eye[1]) <= NEAR_M and abs((facing - heading + 180) % 360 - 180) <= FACING_DEG:
            return i + 1
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--home", required=True)
    parser.add_argument("--sites", default="v2,mannheim,gezira")
    parser.add_argument("--hands", default="careful,usual,poor")
    parser.add_argument("--places", type=int, default=6, help="places a site")
    parser.add_argument("--gives", default="2", help="the ground search's give on distances, a comma list")
    parser.add_argument("--plan", action="store_true", help="search as an imagined plan (planned.py)")
    parser.add_argument("--above", action="store_true", help="search as a drone's frame too")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--json")
    args = parser.parse_args()
    home = Path(args.home).resolve()
    if not (home / lb.MARKER).exists():
        parser.error(f"{home} is not a bench home (no {lb.MARKER})")
    os.environ["AZIMUT_HOME"] = str(home)
    from azimut.engine import mvt, peaks
    from azimut.engine.landmarks import above, data, planned, score
    from azimut.engine.landmarks import grid as g

    def refuse(*_a: object, **_k: object) -> Any:
        raise OSError("the bench runs offline")

    peaks.fetch_vector_tile = refuse  # type: ignore[assignment]
    data._overture_fetch = data._base_fetch = data._worldcover_fetch = refuse  # type: ignore[assignment]
    data.mlroads.fetch_meta = refuse  # type: ignore[assignment]

    rows: list[dict[str, Any]] = []
    for site in args.sites.split(","):
        area = lb.site_area(lb.SITES[site])
        prepared = data.prepare(area, list(lb.KINDS), reach_m=1000.0)
        data.wait_idle(1800)
        stack = data.stack(prepared)
        if stack is None:
            print(f"[{site}] no map: {data.status(prepared)}", flush=True)
            continue
        roads = [r for r in lb.map_roads(data, mvt, prepared, stack) if len(r.points) >= 2]
        prints = [np.asarray(f, dtype=np.float64).reshape(-1, 2) for f in stack.footprints]
        xy = np.stack(stack.grid.xy(np.array([p[0] for p in area]), np.array([p[1] for p in area])), axis=1)
        lo, hi = xy.min(axis=0) + 500, xy.max(axis=0) - 500
        rng = np.random.default_rng([args.seed, zlib.crc32(site.encode())])
        places: list[tuple[np.ndarray, float, dict[str, list[Any]]]] = []
        for i in rng.permutation(len(roads)):
            pts = lb._sampled(roads[i].points, 5.0)
            at = int(rng.integers(len(pts)))
            eye = pts[at] + rng.normal(0, 1.5, 2)
            if not ((eye > lo) & (eye < hi)).all() or any(np.hypot(*(eye - p[0])) < 400 for p in places):
                continue
            seen = scene(eye, heading := float(rng.uniform(0, 360)), roads, prints)
            if seen is not None:
                places.append((eye, heading, seen))
            if len(places) == args.places:
                break
        for n, (eye, heading, seen) in enumerate(places):
            near = lb.square_round(eye, min(4000.0, float((xy.max(axis=0) - xy.min(axis=0)).min()) - 100), stack.grid, rng)
            for hand in args.hands.split(","):
                plan = imagined(seen["things"], hand, np.random.default_rng([args.seed, n, zlib.crc32(f"{site}{hand}".encode())]))
                row: dict[str, Any] = {"site": site, "group": lb.SITES[site]["group"], "place": n, "hand": hand, "things": len(plan)}
                for give in [float(v) for v in args.gives.split(",") if v]:
                    started = time.monotonic()
                    row[f"ground x{give:g}"] = rank(stack, by_ground(score, g, stack, near, plan, g.Give(distance=give)), eye, heading)
                    row[f"ground x{give:g} s"] = round(time.monotonic() - started, 1)
                if args.plan:
                    started = time.monotonic()
                    clues = [g.Clue(id=f"c{i}", kind=kind, how="plan", on_eye=on_eye,
                                    shape=g.Shape("line" if kind == "road" else "polygon", tuple((float(x), float(y)) for x, y in pts)))
                             for i, (kind, pts, on_eye) in enumerate(plan)]
                    row["plan"] = rank(stack, [(s["lat"], s["lon"], s["heading"]) for s in planned.search(stack, near, clues)["spots"]],
                                       eye, heading)
                    row["plan s"] = round(time.monotonic() - started, 1)
                if args.above:
                    started = time.monotonic()
                    try:
                        row["drone"] = rank(stack, by_above(above, g, stack, near, plan, 1.6), eye, heading)
                    except ValueError as exc:
                        row["drone"], row["drone said"] = None, str(exc)
                    row["drone s"] = round(time.monotonic() - started, 1)
                rows.append(row)
                print(json.dumps(row), flush=True)
    for name in [key for key in (rows[0] if rows else {}) if key in ("drone", "plan") or key.startswith("ground") and not key.endswith(" s")]:
        for hand in args.hands.split(","):
            ranks = [row[name] for row in rows if row["hand"] == hand]
            held = [r for r in ranks if r is not None]
            print(f"{name:12} {hand:8} first {sum(r == 1 for r in held)}/{len(ranks)}, top 5 {sum(r <= 5 for r in held)}, "
                  f"top 20 {sum(r <= 20 for r in held)}", flush=True)
    if args.json:
        Path(args.json).write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
