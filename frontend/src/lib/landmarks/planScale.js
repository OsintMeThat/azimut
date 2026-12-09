/**
 * The plan's scale: the ground round the eye laid out so the near and the far read at once.
 *
 * A linear plan holding a tower a kilometre off leaves the road under the feet a few pixels long. The plan
 * stretches the near ground instead: a thing `r` metres off stands `k · ln(1 + r / knee)` pixels from the
 * eye. Under the knee the plan is near linear, past it each tenfold farther takes about the same room, so
 * rings at 10, 30, 100, 300 m and 1, 3 km stand evenly apart. Bearings stay true: a point keeps its
 * direction from the eye, only its distance is stretched. What the hand does is read back in true metres
 * (`fromOffset`), so a knob dragged twice as far out in metres is twice as far on the ground.
 *
 * The plan's frame is the engine's: the eye at (0, 0), +y ahead, +x right, metres. On screen +y is down.
 */

/** Pixels from the eye for `r` metres. */
export const radial = (r, { k, knee }) => k * Math.log1p(Math.max(0, r) / knee);

/** Metres from the eye for `px` pixels. */
export const unradial = (px, { k, knee }) => knee * Math.expm1(Math.max(0, px) / k);

/** Metres a pixel spans across the plan's rings at `r` metres from the eye. */
export const metresPerPixel = (r, { k, knee }) => (knee + Math.max(0, r)) / k;

/** The knee for a plan holding `reach` metres: a three-hundredth of it, between 2 and 50 m. */
export const kneeFor = (reach) => Math.min(50, Math.max(2, reach / 300));

/**
 * A plan at true scale, `pxPerMetre` pixels a metre everywhere: the same `{ k, knee }` with a knee so far
 * out that the stretch never bends, so every function here reads it as it reads the stretched one. The
 * scale ground lays real imagery under it, whose sizes a stretched plan would lie about.
 */
export const LINEAR_KNEE = 1e12;
export const linearScale = (pxPerMetre) => ({ k: Math.max(1e-9, pxPerMetre) * LINEAR_KNEE, knee: LINEAR_KNEE });
/** Pixels a metre on a true-scale plan. */
export const pxPerMetre = (scale) => scale.k / scale.knee;

/** The scale that lays `reach` metres `px` pixels from the eye. */
export function fitScale(reach, px) {
  const knee = kneeFor(reach);
  return { k: Math.max(1e-6, px) / Math.log1p(Math.max(knee, reach) / knee), knee };
}

/** A plan point (metres) as an offset from the eye on screen (pixels, +y down). */
export function toOffset([x, y], scale) {
  const r = Math.hypot(x, y);
  if (!(r > 0)) return { x: 0, y: 0 };
  const per = radial(r, scale) / r;
  return { x: x * per, y: -y * per };
}

/** An offset from the eye on screen back to a plan point, metres. */
export function fromOffset({ x, y }, scale) {
  const px = Math.hypot(x, y);
  if (!(px > 0)) return [0, 0];
  const per = unradial(px, scale) / px;
  return [x * per, -y * per];
}

/**
 * A shape's points with more between them where the stretch bends a straight stretch, so a road passing
 * near the eye is drawn bending as the plan lays it: each side cut into pieces about `stepPx` long on
 * screen, at most `most` a side. A closed shape's last side, back to its first corner, too.
 */
export function densify(points, scale, { closed = false, stepPx = 6, most = 48 } = {}) {
  if (!Array.isArray(points) || points.length < 2) return points ?? [];
  const list = closed ? [...points, points[0]] : points;
  const out = [list[0]];
  for (let i = 1; i < list.length; i += 1) {
    const [ax, ay] = list[i - 1];
    const [bx, by] = list[i];
    const a = toOffset(list[i - 1], scale);
    const b = toOffset(list[i], scale);
    // how far its middle in metres strays off the chord on screen says whether it bends: a side running
    // straight from the eye stays straight
    const m = toOffset([(ax + bx) / 2, (ay + by) / 2], scale);
    const chord = Math.hypot(b.x - a.x, b.y - a.y);
    const stray = chord > 0 ? Math.abs((b.x - a.x) * (m.y - a.y) - (b.y - a.y) * (m.x - a.x)) / chord : 0;
    const pieces = stray < 0.5 ? 1 : Math.min(most, Math.max(2, Math.ceil(Math.hypot(b.x - a.x, b.y - a.y) / stepPx)));
    for (let k = 1; k <= pieces; k += 1) out.push([ax + ((bx - ax) * k) / pieces, ay + ((by - ay) * k) / pieces]);
  }
  if (closed) out.pop();
  return out;
}

/** Round distances for rings, 1, 3, 10, 30… metres, those between `from` and `to`. */
export function roundDistances(from, to) {
  const out = [];
  for (let power = 0; power <= 5; power += 1) {
    for (const lead of [1, 3]) {
      const metres = lead * 10 ** power;
      if (metres >= from && metres <= to) out.push({ metres, strong: lead === 1 });
    }
  }
  return out;
}

/** The farthest ring a plan draws, metres. */
export const RING_MAX = 16_000;

/**
 * The rings a plan draws: round distances from `minPx` pixels out to `maxPx`, from 10 m unless the plan is
 * zoomed in under a hundred metres, never two closer than `gapPx` on screen (the nearer one kept).
 */
export function ringsFor(scale, { minPx = 10, maxPx, gapPx = 9 }) {
  const out = [];
  const to = Math.min(RING_MAX, unradial(maxPx, scale));
  const from = Math.max(unradial(minPx, scale), to > 100 ? 10 : 1);
  for (const ring of roundDistances(from, to)) {
    const px = radial(ring.metres, scale);
    if (out.length && px - out.at(-1).px < gapPx) continue;
    out.push({ ...ring, px });
  }
  return out;
}

/**
 * Where ring labels go: along a bearing on the field's roomier side, each kept only when it stands clear of
 * the last one kept (`gapPx` along the ray) and whole inside the field (`textPx` wide). `eye` and the
 * field's `width` and `height` are pixels.
 */
export function ringLabels(rings, { eye, width, height, gapPx = 30, textPx = 44, nearPx = 30, text = (metres) => `${metres} m` }) {
  const right = eye.x <= width / 2;
  // just behind the eye's side, clear of the photo's cone ahead
  const bearing = ((right ? 100 : 260) * Math.PI) / 180;
  const out = [];
  let last = -Infinity;
  for (const ring of rings) {
    const x = eye.x + Math.sin(bearing) * ring.px;
    const y = eye.y - Math.cos(bearing) * ring.px;
    const left = right ? x + 3 : x - 3 - textPx;
    if (left < 2 || left + textPx > width - 2 || y < 12 || y > height - 4) continue;
    // clear of the eye and what is drawn about it, and of the label before
    if (ring.px < nearPx || ring.px - last < gapPx) continue;
    last = ring.px;
    out.push({ metres: ring.metres, x: right ? x + 3 : x - 3, y: y - 3, anchor: right ? 'start' : 'end', text: text(ring.metres) });
  }
  return out;
}
