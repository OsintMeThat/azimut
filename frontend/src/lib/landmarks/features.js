/**
 * What the map data holds of a clue's kind or tag in the loaded area, drawn on the map when the analyst
 * asks (the eye on a clue's row): every road, every tower, every field, as the search reads them.
 *
 * `GET /api/landmarks/features/{prepared}?kind=…` (or `tag=…`) answers GeoJSON: a FeatureCollection, the
 * nearest first, how many there are in all (`count`), whether only the first were sent (`truncated`), each
 * feature's `source` among its properties, and a `note` when there is nothing to show. Read only when an
 * eye is turned on, kept per loading and per kind or tag.
 *
 * On the map they lie in the clue's colour, thin, under the ghost and the spots: lines as lines, points as
 * small dots, areas as a light fill with their outline. A road seen from space that the map lacks
 * (`properties.seen`) is dashed in the colour of its own (`seen.js`).
 */
import { kindOf } from './clues.js';
import { tagLabel } from './tags.js';
import { shortText } from './named.js';
import { seenStroke } from './seen.js';

/** What a clue's eye asks for: its script, its filter or its tag when it names one, else its kind. */
export const featureKey = (clue) =>
  clue?.query ? `query:${clue.query}` : clue?.filter ? `filter:${clue.filter}` : clue?.tag ? `tag:${clue.tag}` : `kind:${clue?.kind ?? ''}`;

/** The kinds in the plural, as a legend names them. */
const PLURALS = {
  road: 'Roads',
  rail: 'Railways',
  water: 'Water',
  buildings: 'Buildings',
  trees: 'Trees',
  field: 'Fields',
  worship: 'Places of worship',
  tower: 'Towers and masts',
};

/** A kind or a tag named as a whole, as the legend says it: "Roads", "Water towers". */
export function featuresName({ kind = null, tag = null, filter = null, query = null } = {}) {
  if (query) return `From the script ${shortText(query, 26)}`;
  if (filter) return `Matching ${shortText(filter)}`;
  if (tag) {
    const label = tagLabel(tag);
    return /s$/.test(label) ? label : `${label}s`;
  }
  return PLURALS[kind] ?? kindOf(kind)?.label ?? 'Features';
}

/**
 * A route's answer made safe: `{ features, total, inView, truncated, source, note }`, `total` its `count`,
 * `inView` how many meet the view it was asked for (null when asked for the whole area), `source` the
 * features' own, each once.
 */
export function cleanFeatures(answer) {
  const list = Array.isArray(answer?.features) ? answer.features.filter((one) => one?.geometry?.type && Array.isArray(one.geometry.coordinates)) : [];
  const total = Number(answer?.count);
  const viewed = Number(answer?.in_view);
  const inView = Number.isFinite(viewed) && viewed >= list.length ? Math.round(viewed) : null;
  // asked for a view, it is cut only where more meet it than came
  const most = inView ?? total;
  const sources = [...new Set(list.map((one) => one.properties?.source).filter((one) => typeof one === 'string' && one))];
  return {
    features: list,
    total: Number.isFinite(total) && total >= list.length ? Math.round(total) : list.length,
    inView,
    truncated: Boolean(answer?.truncated) || (Number.isFinite(most) && most > list.length),
    source: sources.length ? sources.join(', ') : typeof answer?.source === 'string' ? answer.source : '',
    note: typeof answer?.note === 'string' ? answer.note : '',
  };
}

/**
 * What a layer of a kind the loaded data lacks says, beside its clue's eye and in the legend: the load
 * that brings it, its weight once weighed. "not loaded yet: 132 MB to load under Map data".
 */
export function lackingText(data) {
  const weight = Number(data?.megabytes) > 0 ? (data.megabytes < 1 ? 'under 1 MB' : `${Math.round(data.megabytes)} MB`) : '';
  return weight ? `not loaded yet: ${weight} to load under Map data` : 'not loaded yet: load it under Map data';
}

/**
 * The legend's line for one layer: "Roads · 1,240 in the area · OpenStreetMap", truncation said; a kind too
 * many to draw at once says what of it is in view: "Buildings · 130,987 in the area · 3,757 in view".
 */
export function legendText(layer) {
  const name = featuresName(layer);
  if (!layer.data || layer.data.status === 'reading') return `${name} · reading…`;
  if (layer.data.status === 'failed') return `${name} · ${layer.data.error || 'could not be read'}`;
  if (layer.data.status === 'waiting') return `${name} · load the map data to show them`;
  if (layer.data.status === 'lacking') return `${name} · ${lackingText(layer.data)}`;
  const { total, inView, features, truncated, source, note } = layer.data;
  if (total === 0 && note) return `${name} · ${note}`;
  const count = total === 0 ? 'none in the area' : `${total.toLocaleString('en-US')} in the area`;
  const shown = features.length.toLocaleString('en-US');
  if (inView !== null && inView !== undefined) {
    const viewed = inView === 0 ? 'none in view' : truncated ? `the ${shown} nearest the middle of ${inView.toLocaleString('en-US')} in view: zoom in for all` : `${inView.toLocaleString('en-US')} in view`;
    return [name, count, viewed, source].filter(Boolean).join(' · ');
  }
  // a query thing cut at its limit says so in its own words
  return [name, count, truncated ? note || `first ${shown} shown` : '', source].filter(Boolean).join(' · ');
}

/** Who drew what the layers show, as their sources name them, each said once. */
const PROVIDERS = [
  ['OpenStreetMap', /OpenStreetMap/],
  ['Overture', /Overture/],
  ['ESA WorldCover', /WorldCover/],
  ['Meta', /Meta/],
  ['Microsoft', /Microsoft/],
];

/**
 * The one legend line the layers shown from the Map data list fold into, their rows saying the rest: who drew
 * them, those still read, and those cut where the map looks. "Layers · OpenStreetMap, Overture · zoom in to see
 * all the buildings".
 */
export function layersLegend(layers) {
  const done = layers.filter((layer) => layer.data?.status === 'done');
  const credits = PROVIDERS.filter(([, named]) => done.some((layer) => named.test(layer.data.source ?? ''))).map(([name]) => name);
  const reading = layers.some((layer) => !layer.data || layer.data.status === 'reading');
  const cut = done.filter((layer) => layer.data.truncated).map((layer) => featuresName(layer).toLowerCase());
  return ['Layers', credits.join(', '), reading ? 'reading…' : '', cut.length ? `zoom in to see all the ${cut.join(', ')}` : ''].filter(Boolean).join(' · ');
}

/** What a layer cut short says, beside its clue's eye: its note, '' when it was not cut or says nothing. */
export const cutNote = (layer) => (layer?.data?.status === 'done' && layer.data.truncated && layer.data.note ? layer.data.note : '');

const POINTS = new Set(['Point', 'MultiPoint']);
const AREAS = new Set(['Polygon', 'MultiPolygon']);

/** A layer's features as the map surface draws them (`lib/map/surface.js` shapes), in its colour. */
export function featureShapes(layer) {
  const out = [];
  const colour = layer.colour ?? '#ffffff';
  (layer.data?.features ?? []).forEach((feature, index) => {
    const type = feature.geometry.type;
    const id = `${layer.key}-${index}`;
    if (POINTS.has(type)) {
      const points = type === 'Point' ? [feature.geometry.coordinates] : feature.geometry.coordinates;
      points.forEach(([lon, lat], k) => {
        if (Number.isFinite(lat) && Number.isFinite(lon)) {
          out.push({ id: `${id}-${k}`, kind: 'dot', at: { lat, lon }, style: { stroke: '#0b0d10', strokeWidth: 1, fill: colour, fillOpacity: 0.95, radius: 3.5 }, interactive: false });
        }
      });
      return;
    }
    const area = AREAS.has(type);
    out.push({
      id,
      kind: 'geojson',
      geometry: feature.geometry,
      style: area
        ? { stroke: colour, strokeWidth: 1, strokeOpacity: 0.85, fill: colour, fillOpacity: 0.12 }
        : feature.properties?.seen
          ? seenStroke(feature.properties.origin)
          : { stroke: colour, strokeWidth: 1.6, strokeOpacity: 0.9 },
      interactive: false,
    });
  });
  return out;
}
