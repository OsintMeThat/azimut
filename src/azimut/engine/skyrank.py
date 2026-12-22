"""Places given, ranked by how well a skyline traced on a photo lies on the relief seen from each.

Horizon's Find searches an area for where a trace lies best; a program that already holds a few places (a
sweep's candidates, a list of villages) asks instead how the trace fits at each. Every place is scored as
Find scores its best places (`finder.score_point`, in full, at the heights the question allows), and, with
`around_m`, a few spots on a ring that far about it too, roughly first, the best of them in full beside the
place itself. Nothing is
kept in the case; the turns swept are kept in the turn cache as a search's are.

`explained` is the share of the trace the relief explains, as Find says it: a ranking, not a probability.

**Heights.** A drone's range is tried at `heights` spaced by `HEIGHT_RATIO` at most: what the relief shows
under the eye goes by the height over the distance, so rising from 50 m to 80 m changes the skyline as much as
rising from 250 m to 400 m. Three heights at the least, `HEIGHTS_MOST` at the most.

**Terrain.** Read from the disk unless the caller says `download`: a place needing a tile of the planet's levels
the disk lacks is unread, and said so. `estimate` says which tiles that is, before.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Sequence
from concurrent.futures import Future
from dataclasses import replace
from typing import TYPE_CHECKING, Any

import numpy as np

from . import finder, horizon, horizon_finds, terrain, tiles

if TYPE_CHECKING:
    from ..workspace import Case

#: A drone's heights are tried this far apart at most, as a ratio, and this many at most.
HEIGHT_RATIO = 1.6
HEIGHTS_MOST = 8
#: What a terrain tile is said to weigh before it is read, MB, and the seconds a place takes in full at one
#: height and roughly (measured near the Vercors, the terrain on the disk).
TILE_MB = 0.085
FULL_S = 0.6
ROUGH_S = 0.3
#: The places one rank takes, and the spots tried on a ring about each when asked.
POINTS_MAX = 200
SPOTS = 6
AROUND_MAX_M = 2_000.0
#: What a place scored says, past its place.
SAID = {"explained": "explained", "heading": "heading_deg", "fov": "hfov_deg", "tilt": "tilt_deg",
        "roll": "roll_deg", "height": "height_m", "verdict": "verdict", "gap": "gap_deg", "relief": "relief_m",
        "ground": "ground_m"}


def heights(low: float, high: float) -> tuple[float, ...]:
    """The heights a range is tried at: spaced by `HEIGHT_RATIO` at most, three at least when it is a range."""
    if high - low < 1e-6:
        return (round(low, 1),)
    low = max(low, 1.0)
    count = min(HEIGHTS_MOST, max(3, math.ceil(math.log(high / low) / math.log(HEIGHT_RATIO)) + 1))
    return tuple(round(float(h), 1) for h in np.geomspace(low, high, count))


def _plan(case: Case | None, ask: dict[str, Any], points: Sequence[tuple[float, float]]) -> tuple[finder.Plan, finder.Trace]:
    middle = (float(np.mean([p[0] for p in points])), float(np.mean([p[1] for p in points])))
    ask = {**ask, "area": [list(middle)] * 3}
    plan, trace = horizon_finds.plan_of(ask)
    if case is not None:
        plan, trace, _framed = horizon_finds.on_frames(case, ask, plan, trace)
    who = ask.get("who") or {}
    low = float(who.get("low", plan.heights[0]))
    plan = replace(plan, final_heights=heights(low, float(who.get("high", low))))
    return plan, trace


def lanes(speed: str | None) -> int:
    """The processes a rank scores in: as a search's speed says, and never past min(4, half the cores) unless
    asked for the fastest."""
    count = horizon_finds.lanes_for(speed)
    return count if speed == "fastest" else max(1, min(count, 4, horizon_finds.cores() // 2))


def tiles_needed(plan: finder.Plan, trace: finder.Trace, places: Sequence[tuple[float, float]]) -> set[tuple[int, int, int]]:
    """The terrain tiles of the planet's levels a rank reads round the places (at most: every tile within reach
    of each level's band)."""
    far, _cuts = finder.reaches(plan, trace)
    out: set[tuple[int, int, int]] = set()
    for lat, lon in places:
        distances = horizon.ray_distances(far, horizon.NEAR_STEP)
        zooms = np.minimum(horizon.lod_zooms(distances, lat), terrain.PLANET_ZOOM)
        for zoom in np.unique(zooms).tolist():
            reach = float(distances[zooms == zoom].max()) + 1.0
            south, west = terrain.destination(lat, lon, 225.0, reach * math.sqrt(2))
            north, east = terrain.destination(lat, lon, 45.0, reach * math.sqrt(2))
            # the terrain's grid has 2^zoom tiles across, as a map's does, each 512 px
            x0, y0 = (int(v) for v in tiles.project(float(north), float(west), zoom))
            x1, y1 = (int(v) for v in tiles.project(float(south), float(east), zoom))
            out.update((zoom, x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1))
    return out


def estimate(case: Case | None, ask: dict[str, Any], points: Sequence[tuple[float, float]], around_m: float) -> dict[str, Any]:
    """What a rank needs, from the disk alone: the heights it tries, the terrain tiles it reads and how many are
    on the disk, what fetching the rest would weigh and from where, and about how long it takes."""
    plan, trace = _plan(case, ask, points)
    needed = tiles_needed(plan, trace, [(lat, lon) for _i, lat, lon in spots(points, around_m)])
    kept = sum(not isinstance(terrain._cached(*key), terrain._Miss) for key in needed)
    rough = len(points) * SPOTS if around_m > 0 else 0
    full = len(points) * (2 if around_m > 0 else 1)
    work = rough * ROUGH_S + full * FULL_S * len(plan.final_heights)
    return {
        "places": len(points), "spots": rough, "heights": list(plan.final_heights),
        "terrain": {"tiles": len(needed), "on_disk": kept},
        "download_mb": round((len(needed) - kept) * TILE_MB, 1),
        "hosts": [terrain.MAPTERHORN.url.split("/")[2], "s3.amazonaws.com"],
        "processes": lanes(ask.get("speed")),
        "seconds": round(work / horizon_finds.gain_of(lanes(ask.get("speed")))),
    }


def spots(points: Sequence[tuple[float, float]], around_m: float) -> list[tuple[int, float, float]]:
    """Each place with its index, and with `around_m` the spots on a ring that far about it."""
    out = [(i, float(lat), float(lon)) for i, (lat, lon) in enumerate(points)]
    if around_m > 0:
        bearings = np.arange(SPOTS) * 360.0 / SPOTS
        for i, (lat, lon) in enumerate(points):
            lats, lons = terrain.destination(lat, lon, bearings, around_m)
            out += [(i, float(a), float(o)) for a, o in zip(lats, lons)]
    return out


def _place(point: dict[str, Any], index: int, given: tuple[float, float]) -> dict[str, Any]:
    out: dict[str, Any] = {"lat": point["lat"], "lon": point["lon"], "index": index}
    out.update({name: point[key] for key, name in SAID.items() if key in point})
    if point.get("mirrored"):
        out["mirrored"] = True
    moved = terrain.distance(given[0], given[1], point["lat"], point["lon"])
    if moved >= 1:
        out["moved_m"] = round(moved)
    return out


def rank(case: Case | None, ask: dict[str, Any], points: Sequence[tuple[float, float]], around_m: float,
         set_progress: Callable[[dict[str, Any]], None], stopping: Callable[[], bool],
         download: bool = False) -> dict[str, Any]:
    """`{places, unread, heights, seconds}`: the places best first, and those no eye could be read at, with why.
    `ask` is what `finds/try` takes, `at` aside. Terrain is fetched only with `download`."""
    started = time.monotonic()
    plan, trace = _plan(case, ask, points)
    fetch: Callable[[int, int, int], terrain.Fetched | None] | None = None if download else terrain.kept_tile
    tried = spots(points, around_m)
    stages = [("rough", tried)] if around_m > 0 else []
    total = len(tried) + len(points)
    done = 0
    count = lanes(ask.get("speed"))
    pool = finder._lanes(count, plan, trace, fetch) if count > 1 and len(points) >= 2 * count else None
    sampler = terrain.Sampler(fetch=fetch, keep=finder.SEARCH_TILES, plates=True) if pool is None else None
    unread: dict[int, str] = {}

    def score(jobs: Sequence[tuple[int, float, float]], stage: str) -> list[tuple[int, dict[str, Any]]]:
        nonlocal done
        heights = plan.final_heights or None if stage == "full" else None
        out: list[tuple[int, dict[str, Any]]] = []
        if pool is None:
            assert sampler is not None
            for index, lat, lon in jobs:
                if stopping():
                    raise InterruptedError("cancelled")
                try:
                    out.append((index, finder._score_stage(lat, lon, around_m, stage, heights, trace, plan, sampler)))
                except terrain.TerrainUnavailable as exc:
                    unread.setdefault(index, _unread(exc))
                done += 1
                set_progress({"done": done, "total": total, "stage": stage})
            return out
        futures: list[tuple[int, Future[dict[str, Any]]]] = [
            (index, pool.submit(finder._lane_score, (lat, lon, around_m, stage, heights))) for index, lat, lon in jobs]
        for index, future in futures:
            if stopping():
                raise InterruptedError("cancelled")
            try:
                out.append((index, future.result()))
            except terrain.TerrainUnavailable as exc:
                unread.setdefault(index, _unread(exc))
            done += 1
            set_progress({"done": done, "total": total, "stage": stage})
        return out

    try:
        best: dict[int, dict[str, Any]] = {}
        for stage, jobs in stages:
            for index, point in score(jobs, stage):
                if point["explained"] > best.get(index, {"explained": -math.inf})["explained"]:
                    best[index] = point
        # each place in full, and the spot about it that read better roughly: a rough read misjudges by a little
        chosen = [(i, float(lat), float(lon)) for i, (lat, lon) in enumerate(points)]
        chosen += [(i, best[i]["lat"], best[i]["lon"]) for i, (lat, lon) in enumerate(points)
                   if i in best and (best[i]["lat"], best[i]["lon"]) != (round(lat, 6), round(lon, 6))]
        total = len(stages and tried) + len(chosen)
        full: dict[int, dict[str, Any]] = {}
        for index, point in score(chosen, "full"):
            if point["explained"] > full.get(index, {"explained": -math.inf})["explained"]:
                full[index] = point
    finally:
        if pool is not None:
            pool.shutdown(wait=False, cancel_futures=True)
    places, missed = [], []
    for i, given in enumerate(points):
        scored = full.get(i)
        if scored is None or scored["explained"] < 0:
            reason = unread.get(i) or "No eye could stand here at the heights asked: the ground rises above them."
            missed.append({"index": i, "lat": given[0], "lon": given[1], "reason": reason})
            continue
        places.append(_place(scored, i, given))
    places.sort(key=lambda place: (-place["explained"], place["index"]))
    return {"places": places, "unread": missed, "heights": list(plan.final_heights),
            "seconds": round(time.monotonic() - started, 1)}


def _unread(exc: terrain.TerrainUnavailable) -> str:
    if isinstance(exc, terrain.NotKept):
        return "The terrain here is not on the disk: rank with download to fetch it."
    return f"The terrain could not be loaded here: {exc}"
