/**
 * Roads seen from space: what Meta and Microsoft detected from imagery that OpenStreetMap lacks, read from
 * the loaded area (`GET /api/landmarks/seen/{prepared}`), as Rapid shows its machine-traced roads.
 *
 * They are drawn dashed, in a colour no map layer wears, so a road the map does not hold never reads as one
 * it does; a road both detectors saw is a little bolder. A road clue's eye draws the seen roads it lists in
 * the same way.
 */
/** The colour of a road seen from space, Rapid's magenta for what is not the map yet. */
export const SEEN_COLOUR = '#d633c8';

/** A seen road's stroke: dashed, bolder where both detectors saw it. */
export function seenStroke(origin) {
  return { stroke: SEEN_COLOUR, strokeWidth: origin === 'both' ? 2.4 : 1.6, strokeOpacity: 0.95, dash: [4, 3] };
}

/** The route's answer made safe: `{ features, total, truncated, credits }`, `total` its `count`, lines only. */
export function cleanSeen(answer) {
  const features = (Array.isArray(answer?.features) ? answer.features : []).filter(
    (one) => /^(Multi)?LineString$/.test(one?.geometry?.type ?? '') && Array.isArray(one.geometry.coordinates)
  );
  const count = Number(answer?.count);
  const viewed = Number(answer?.in_view);
  // read for the part of the area the map shows: cut only where more meet it than came
  const inView = Number.isFinite(viewed) && viewed >= features.length ? Math.round(viewed) : null;
  const most = inView ?? count;
  const credits = Array.isArray(answer?.credits) ? answer.credits.filter((one) => typeof one === 'string' && one) : [];
  return {
    features,
    total: Number.isFinite(count) && count >= features.length ? Math.round(count) : features.length,
    inView,
    truncated: Boolean(answer?.truncated) || (Number.isFinite(most) && most > features.length),
    credits,
  };
}

/** The roads as the map surface draws them (`lib/map/surface.js` shapes). */
export function seenShapes(features) {
  return features.map((feature, index) => ({
    id: `seen-${index}`,
    kind: 'geojson',
    geometry: feature.geometry,
    style: seenStroke(feature.properties?.origin),
    interactive: false,
  }));
}

/** The legend's line: "Roads seen from space · 1,240 in the area · first 20,000 shown · Road detections © Microsoft (ODbL)". */
export function seenLegend({ total, inView = null, features, truncated, credits }) {
  const count = `${total.toLocaleString('en-US')} in the area`;
  const shown = features.length.toLocaleString('en-US');
  const cut =
    inView === null
      ? truncated
        ? `first ${shown} shown`
        : ''
      : inView === 0
        ? 'none in view'
        : truncated
          ? `the ${shown} nearest the middle of ${inView.toLocaleString('en-US')} in view: zoom in for all`
          : `${inView.toLocaleString('en-US')} in view`;
  return ['Roads seen from space', count, cut, credits.join('; ')].filter(Boolean).join(' · ');
}
