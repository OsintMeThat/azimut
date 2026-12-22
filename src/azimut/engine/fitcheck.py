"""Does a layout measured in a picture predict the ground, in metres.

Things measured from a video, or traced on a frame seen from above, hold their places relative to one
another in a unit of their own. Paired with the same things on the ground, one turn, one scale and one shift
carry the layout onto the map. Any layout fits some ground a little, so the fit's own residuals say nothing:
what counts is how far off it puts a thing it was **not** fitted on. So some pairs are held out, the fit is
made on the others, and the held-out ones are predicted and measured in metres.

- Pairs said `check` are held out, those said `fit` fitted on.
- With none said, each pair is held out in turn, and the side of the layout that stands farthest from the
  rest is held out as a group too: a fit bent to a whole side flatters itself less than one that misses a
  single thing in the middle.

**Swaps.** The same held-out test is run again with two ground points exchanged, for every two. A pairing
that carries the place gets much worse when two of its things are exchanged; one that does as well exchanged
does not tell them apart.

The fit is the least squares of a turn, a scale and a shift (`landmarks/above_match._similarity` is the same
one), written in complex numbers, where it is a straight line `ground = a * scene + b`: a thing held out of
it then misses by its own residual over one less its weight in the fit, so no fit is made twice.

Everything is in metres and nothing here is a probability: a coincidence can still predict well with few
pairs, which the warnings say.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np

from .landmarks import grid

Use = Literal["fit", "check"]

#: The fewest pairs a fit is made on, and held out of it.
FIT_MIN = 3
CHECK_MIN = 1
#: Points whose spread across their line is under this share of their spread along it are on one line.
LINE_SHARE = 0.05
#: The ground is laid flat about the points' middle: past this span that is metres off.
SPAN_MAX_M = 50_000.0
#: The swaps answered, best first.
SWAPS_MOST = 10
#: A swap (or the mirrored reading) does as well when its misses are within this factor of the pairing's own,
#: past a metre for what nobody measures finer.
AS_WELL = 1.25
AS_WELL_M = 1.0
#: The misses are said to be large against the ground when past this share of the gap between neighbours.
GAP_SHARE = 0.33
#: A fit explaining less than this of the ground's spread is no likeness.
LIKENESS_MIN = 0.75


@dataclass(frozen=True)
class Pair:
    name: str
    scene: tuple[float, float]
    ground: tuple[float, float]  # (lat, lon)
    use: Use | None = None


def _metres(pairs: Sequence[Pair]) -> tuple[np.ndarray, float, float]:
    """The ground points as complex metres (east + north i) about their middle, and that middle."""
    lats = np.array([pair.ground[0] for pair in pairs])
    lons = np.array([pair.ground[1] for pair in pairs])
    # read from the first one, so that points either side of the antimeridian stand together
    lons = lons[0] + (lons - lons[0] + 540.0) % 360.0 - 180.0
    lat0, lon0 = float(lats.mean()), float(lons.mean())
    x, y = grid.local(lat0, lon0, lats, lons)
    return x + 1j * y, lat0, lon0


def on_a_line(points: np.ndarray) -> bool:
    """Whether points (complex) stand on one line, or all at one spot."""
    centred = points - points.mean()
    spread = np.linalg.svd(np.stack([centred.real, centred.imag]), compute_uv=False)
    return bool(spread[0] <= 0 or spread[-1] < LINE_SHARE * spread[0])


def _fit(scene: np.ndarray, ground: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The least squares `ground = a * scene + b`, for one ground or several (rows): `a`, `b`, and how much
    each thing weighs in its own prediction."""
    centre = scene.mean()
    away = scene - centre
    size = float((np.abs(away) ** 2).sum())
    a = (ground * np.conj(away)).sum(axis=-1) / size
    b = ground.mean(axis=-1) - a * centre
    return a, b, 1.0 / len(scene) + np.abs(away) ** 2 / size


def _misses(scene: np.ndarray, ground: np.ndarray, fitted: np.ndarray, checked: np.ndarray) -> np.ndarray:
    """How far off the fit on `fitted` puts each of `checked`, metres; each in turn when none is checked."""
    if len(checked):
        a, b, _ = _fit(scene[fitted], ground[..., fitted])
        return np.abs(a[..., None] * scene[checked] + b[..., None] - ground[..., checked])
    a, b, weight = _fit(scene, ground)
    return np.abs(a[..., None] * scene + b[..., None] - ground) / np.maximum(1 - weight, 1e-9)


def _side(scene: np.ndarray) -> np.ndarray | None:
    """The end of the layout standing farthest from the rest, as many as half of it (three left to fit on at
    least, not on one line); None with too few."""
    count = min(len(scene) - FIT_MIN, len(scene) // 2)
    if count < 2:
        return None
    centred = scene - scene.mean()
    across, _size, _rest = np.linalg.svd(np.stack([centred.real, centred.imag]), full_matrices=False)
    order = np.argsort(across[0, 0] * centred.real + across[1, 0] * centred.imag, kind="stable")
    ends = [order[:count], order[-count:]]
    ends.sort(key=lambda end: -abs(scene[end].mean() - np.delete(scene, end).mean()))
    return next((np.sort(end) for end in ends if not on_a_line(np.delete(scene, end))), None)


def _rms(misses: np.ndarray) -> np.ndarray:
    return np.sqrt((misses**2).mean(axis=-1))


def _as_well(other: float, own: float) -> bool:
    return other <= own * AS_WELL + AS_WELL_M


def _gap(ground: np.ndarray) -> float:
    """The middle distance from a ground point to its nearest neighbour, metres."""
    apart = np.abs(ground[:, None] - ground[None])
    np.fill_diagonal(apart, np.inf)
    return float(np.median(apart.min(axis=1)))


def _list(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def refuse(reason: str) -> dict[str, Any]:
    return {"ok": False, "reason": reason, "warnings": []}


def check(pairs: Sequence[Pair], mirror: bool = False) -> dict[str, Any]:
    """The layout fitted on some pairs and held against the others (see the module). `mirror` tries it
    flipped left to right too, for a mirrored video or a picture measured with its height growing downwards,
    and keeps the one that predicts better (`fit.mirrored`)."""
    held = np.array([i for i, pair in enumerate(pairs) if pair.use == "check"], dtype=np.int64)
    fitted = np.array([i for i in range(len(pairs)) if i not in set(held.tolist())], dtype=np.int64)
    if len(held) and len(fitted) < FIT_MIN:
        return refuse(f"The fit needs {FIT_MIN} pairs at least, and {len(fitted)} are left to fit on.")
    if not len(held) and len(pairs) < FIT_MIN + CHECK_MIN:
        return refuse(f"This takes {FIT_MIN} pairs to fit on and {CHECK_MIN} to check at least: {len(pairs)} given.")
    scene = np.array([complex(*pair.scene) for pair in pairs])
    ground, lat0, lon0 = _metres(pairs)
    if float(np.abs(ground[:, None] - ground[None]).max()) > SPAN_MAX_M:
        return refuse(f"The ground points stand more than {SPAN_MAX_M / 1000:.0f} km apart: these are not one scene.")
    for points, where in ((scene, "in the scene"), (ground, "on the ground")):
        if on_a_line(points[fitted]):
            return refuse(f"The things fitted on stand on one line {where}, which fits a wrong place as well as "
                          "the right one: add one standing off it.")
    readings = [(False, scene)] + ([(True, -np.conj(scene))] if mirror else [])
    misses = [_misses(laid, ground, fitted, held) for _, laid in readings]
    best = int(np.argmin([float(_rms(one)) for one in misses]))
    mirrored, laid = readings[best]
    missed = misses[best]
    slope, shift, _ = _fit(laid[fitted], ground[fitted])
    a, b = complex(slope), complex(shift)
    predicted = a * laid + b
    residual = np.abs(predicted - ground)
    told = held if len(held) else np.arange(len(pairs))
    if not len(held):
        # each thing as the fit on the others puts it
        predicted = ground + (predicted - ground) / np.maximum(1 - _fit(laid, ground)[2], 1e-9)
    checked = [_miss(pairs[i].name, float(m), complex(predicted[i]), lat0, lon0) for i, m in zip(told, missed)]
    out: dict[str, Any] = {
        "ok": True,
        "held_out": "said" if len(held) else "each in turn",
        "fit": {
            "scale": float(f"{abs(a):.6g}"), "turn_deg": round(_turn(a), 2), "mirrored": mirrored,
            "residuals": [{"name": pairs[i].name, "m": round(float(residual[i]), 2)} for i in fitted],
        },
        "checked": checked,
        "median_m": round(float(np.median(missed)), 2),
        "worst_m": round(float(missed.max()), 2),
    }
    side = None if len(held) else _side(laid)
    if side is not None:
        rest = np.delete(np.arange(len(pairs)), side)
        off = _misses(laid, ground, rest, side)
        out["side"] = {
            "held": [pairs[i].name for i in side],
            "checked": [{"name": pairs[i].name, "m": round(float(m), 2)} for i, m in zip(side, off)],
            "median_m": round(float(np.median(off)), 2), "worst_m": round(float(off.max()), 2),
        }
    swaps = _swaps(pairs, laid, ground, fitted, held)
    out["swaps"] = [{key: swap[key] for key in ("a", "b", "median_m", "worst_m")} for swap in swaps[:SWAPS_MOST]]
    warnings = []
    if len(fitted) - (0 if len(held) else 1) == FIT_MIN:
        warnings.append("Each prediction is made from three pairs, which fit many places: more pairs say more.")
    spread = float((np.abs(ground[fitted] - ground[fitted].mean()) ** 2).sum())
    if 1 - float((residual[fitted] ** 2).sum()) / spread < LIKENESS_MIN:
        warnings.append("The scene and the ground hardly look alike: the fit leaves much of the ground's layout unexplained.")
    gap = _gap(ground)
    if out["median_m"] > GAP_SHARE * gap:
        warnings.append(f"The misses are large beside the {gap:.0f} m between neighbouring things: a wrong place could do as well.")
    own = float(_rms(missed))
    if mirror and _as_well(float(_rms(misses[1 - best])), own):
        warnings.append("The scene predicts the ground about as well mirrored: which way round it stands is not told.")
    same = [swap for swap in swaps if _as_well(swap["rms"], own)]
    if same:
        named = _list([f"{swap['a']} with {swap['b']}" for swap in same[:3]])
        warnings.append(f"Exchanging {named} on the ground does as well: the layout does not tell them apart.")
    out["warnings"] = warnings
    return out


def _turn(a: complex) -> float:
    """The compass bearing the scene's +y axis runs along on the ground."""
    up = a * 1j
    return math.degrees(math.atan2(up.real, up.imag)) % 360.0


def _miss(name: str, metres: float, predicted: complex, lat0: float, lon0: float) -> dict[str, Any]:
    lat, lon = grid.from_local(lat0, lon0, np.array(predicted.real), np.array(predicted.imag))
    return {"name": name, "m": round(metres, 2),
            "predicted": [round(float(lat), 6), round((float(lon) + 540.0) % 360.0 - 180.0, 6)]}


def _swaps(pairs: Sequence[Pair], scene: np.ndarray, ground: np.ndarray, fitted: np.ndarray,
           held: np.ndarray) -> list[dict[str, Any]]:
    """Every two ground points exchanged and the held-out test run again, the best first."""
    first, second = np.triu_indices(len(pairs), 1)
    exchanged = np.repeat(ground[None], len(first), axis=0)
    rows = np.arange(len(first))
    exchanged[rows, first], exchanged[rows, second] = ground[second], ground[first]
    missed = _misses(scene, exchanged, fitted, held)
    rms = _rms(missed)
    return [
        {"a": pairs[int(first[i])].name, "b": pairs[int(second[i])].name,
         "median_m": round(float(np.median(missed[i])), 2), "worst_m": round(float(missed[i].max()), 2),
         "rms": float(rms[i])}
        for i in np.argsort(rms, kind="stable")
    ]
