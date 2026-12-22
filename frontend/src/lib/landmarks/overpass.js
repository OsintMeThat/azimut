/**
 * Overpass, run on this machine over the loaded area: what Overpass Turbo does, read from the map data
 * Landmarks loaded (and a country pack), nothing sent anywhere.
 *
 * - A **filter** is one set of tag clauses (`[shop][name~"^BLA",i]`): `checkFilter` reads it as it is
 *   typed (`/api/landmarks/filters/check`), `countFilter` says how many the area holds.
 * - A **query** pasted from Overpass Turbo is read as things and pairs for a pattern (`parseQuery`,
 *   `/api/landmarks/filters/parse`), what it cannot map said.
 * - A **script** is a whole query the script editor writes, by blocks (`buildQuery`) or by hand, checked
 *   as it is typed (`check`), run over the area (`run`, stopped by `cancel`), its results drawn on the
 *   map as Turbo draws them (`styledShapes`, its `{{style:}}` colours read by `styleFor`).
 */
import { api as http } from '../api.js';

/** The routes, over the app's fetch wrapper (or a stand-in in tests). */
export function createOverpassApi(api = http) {
  return {
    /** A filter read as it is typed: `{ ok, filter, name, tag, kind, geometry, needs_pack, says }` or `{ ok: false, error, at }`. */
    checkFilter: (text) => api.post('/api/landmarks/filters/check', { text }),
    /** How many things a filter holds in a loaded area: `{ filter, count, kind, geometry, needs_pack, source, note }`. */
    countFilter: (prepared, filter) => api.get(`/api/landmarks/tags/${encodeURIComponent(prepared)}?${new URLSearchParams({ filter })}`),
    /** A pasted Overpass Turbo query read as things and pairs: `{ things, pairs, notes, skipped }`. */
    parseQuery: (text) => api.post('/api/landmarks/filters/parse', { text }),
    /** A script read for its syntax: `{ ok, errors: [{ line, col, message }], statements, settings, style, tiles, tiles_why }`. */
    check: (query) => api.post('/api/landmarks/overpass/check', { query }),
    /** A script run over a loaded area, under an id it may be stopped by. */
    run: (prepared, query, run = null) => api.post('/api/landmarks/overpass', { prepared, query, ...(run ? { run } : {}) }),
    /** Stops a script running under `run`: `{ stopped }`. */
    cancel: (run) => api.post('/api/landmarks/overpass/cancel', { run }),
  };
}

export const overpassApi = createOverpassApi();

// -- the guided editor: a query from blocks -------------------------------------------------------------

/** What a block looks for, as Overpass names it. */
export const ELEMENTS = [
  { id: 'nwr', label: 'Anything' },
  { id: 'node', label: 'Points' },
  { id: 'way', label: 'Ways' },
  { id: 'relation', label: 'Relations' },
];
/** How a block's clause tests a tag. */
export const OPS = [
  { id: 'exists', label: 'has' },
  { id: '=', label: '=' },
  { id: '!=', label: '≠' },
  { id: '~', label: 'matches' },
  { id: '!~', label: 'does not match' },
  { id: 'missing', label: 'has no' },
  { id: '>', label: '>' },
  { id: '>=', label: '≥' },
  { id: '<', label: '<' },
  { id: '<=', label: '≤' },
];
const NUMBER_OPS = new Set(['>', '>=', '<', '<=']);

/** A key or a value as Overpass quotes it. */
const quoted = (text) => `"${String(text ?? '').replace(/\\/g, '\\\\').replace(/"/g, '\\"')}"`;

/** One clause as Overpass writes it: `["amenity"="cafe"]`, `["name"~"^bla",i]`, `(if: number(t["height"]) > 20)`. */
export function clauseQL({ key = '', op = 'exists', value = '', i = false } = {}) {
  const k = String(key).trim();
  if (!k) return '';
  if (op === 'exists') return `[${quoted(k)}]`;
  if (op === 'missing') return `[!${quoted(k)}]`;
  if (NUMBER_OPS.has(op)) {
    const n = Number(value);
    return Number.isFinite(n) ? `(if: number(t[${quoted(k)}]) ${op} ${n})` : '';
  }
  const v = String(value);
  return `[${quoted(k)}${op}${quoted(v)}${(op === '~' || op === '!~') && i ? ',i' : ''}]`;
}

/** The set names blocks write to: a, b, c… */
export const setName = (index) => String.fromCharCode(97 + (index % 26));

/**
 * A query from blocks, in Overpass Turbo's own form: each block one statement into its set (`->.a`), what
 * it looks for (`type`), its clauses, and where (inside the area, `{{bbox}}`, or `around` another block's
 * set by so many metres); then what is shown: one block, or several joined (`union`) or the first less
 * the others (`difference`). `{ blocks, show: { sets: [indexes], as: 'union' | 'difference' } }`.
 */
export function buildQuery({ blocks = [], show = null } = {}) {
  const lines = ['[out:json][timeout:25];'];
  blocks.forEach((block, index) => {
    const type = ELEMENTS.some((one) => one.id === block.type) ? block.type : 'nwr';
    const clauses = (block.clauses ?? []).map(clauseQL).join('');
    const near = block.around && Number.isInteger(block.around.of) && block.around.of !== index && block.around.of < blocks.length && Number(block.around.metres) > 0;
    const where = near ? `(around.${setName(block.around.of)}:${Math.round(Number(block.around.metres))})` : '({{bbox}})';
    lines.push(`${type}${clauses}${where}->.${setName(index)};`);
  });
  const sets = (show?.sets?.length ? show.sets : blocks.length ? [blocks.length - 1] : []).filter((i) => i >= 0 && i < blocks.length);
  if (sets.length === 1) lines.push(`.${setName(sets[0])} out center;`);
  else if (sets.length > 1) {
    // a difference takes one set from one: the rest, when several, joined first
    const rest = sets.slice(1).map((i) => `.${setName(i)};`);
    const joined = show?.as === 'difference' ? `.${setName(sets[0])}; - ${rest.length > 1 ? `(${rest.join(' ')});` : rest[0]}` : sets.map((i) => `.${setName(i)};`).join(' ');
    lines.push(`(${joined});`, 'out center;');
  }
  return lines.join('\n');
}

/** A new block, looking for anything with a tag. */
export const newBlock = () => ({ type: 'nwr', clauses: [{ key: '', op: '=', value: '', i: false }], around: null });

// -- the free editor: highlighting and the shortcuts -------------------------------------------------

/** The shortcuts Overpass Turbo writes in a query, and what each stands for here. */
export const SHORTCUTS = [
  { text: '{{bbox}}', title: 'The loaded area' },
  { text: '{{center}}', title: 'The middle of the loaded area' },
  { text: '{{geocodeArea:}}', title: 'A place by its name, inside the loaded area' },
  { text: '{{style: node { color: red; } }}', title: 'How the results are drawn, in MapCSS' },
];

const TOKENS = [
  ['comment', /^(\/\/[^\n]*|\/\*[\s\S]*?\*\/)/],
  ['shortcut', /^\{\{[\s\S]*?\}\}/],
  ['string', /^("(?:[^"\\\n]|\\.)*"?|'(?:[^'\\\n]|\\.)*'?)/],
  ['setting', /^\[(?:out|timeout|maxsize|bbox|date|diff|adiff):[^\]]*\]/],
  ['keyword', /^(?:nwr|node|way|relation|rel|area|out|is_in|foreach|if|for|complete|retro|compare|make|convert|timeline|local|map_to_area|pivot|around|poly|newer|changed|user|uid|id|bb|center|body|skel|ids_only|tags|meta|geom|qt|asc|count|number|t|is_tag|count_tags|u|set)\b/],
  ['set', /^\.[A-Za-z_][A-Za-z0-9_]*/],
  ['number', /^-?\d+(?:\.\d+)?/],
  ['punct', /^(?:->|[[\]();:,=!~<>{}-])/],
  ['text', /^[^\s"'{}[\]();:,=!~<>./\-\d]+/],
  ['space', /^\s+/],
];

/** A query cut into tokens for its highlighting, `{ text, kind }` each; everything kept, in order. */
export function tokens(query) {
  const out = [];
  let rest = String(query ?? '');
  while (rest) {
    let hit = null;
    for (const [kind, pattern] of TOKENS) {
      const match = pattern.exec(rest);
      if (match && match[0]) {
        hit = { text: match[0], kind };
        break;
      }
    }
    if (!hit) hit = { text: rest[0], kind: 'text' };
    out.push(hit);
    rest = rest.slice(hit.text.length);
  }
  return out;
}

/** An error as the editor says it: "Line 3, column 12: …". */
export const errorText = (error) => `Line ${error.line}${error.col ? `, column ${error.col}` : ''}: ${error.message}`;

/** What each statement gave, as a row says it: "Line 2 · 14 points, 3 ways". */
export function countLine(count) {
  const parts = [];
  for (const [key, one, many] of [['nodes', 'point', 'points'], ['ways', 'way', 'ways'], ['relations', 'relation', 'relations'], ['areas', 'area', 'areas'], ['derived', 'derived', 'derived']]) {
    const n = Number(count?.[key]);
    if (n > 0) parts.push(`${n.toLocaleString('en-US')} ${n === 1 ? one : many}`);
  }
  const total = Number(count?.total) || 0;
  return `Line ${count?.line ?? '?'} · ${parts.length ? parts.join(', ') : total ? `${total.toLocaleString('en-US')}` : 'none'}`;
}

/**
 * What a run says beside its results, one line each: the constructs read only approximately, by line
 * ("Line 4: around, read from the footprints"), then its whole-run notes (`says`, a sentence or several).
 */
export function runNotes(ran) {
  const placed = (ran?.unsupported ?? []).filter((one) => one?.construct).map((one) => `Line ${one.line}: ${one.construct}${one.why ? `, ${one.why}` : ''}`);
  const said = [ran?.says].flat().filter((one) => typeof one === 'string' && one.trim());
  return [...placed, ...said];
}

// -- the results on the map, as Turbo draws them -------------------------------------------------------

/**
 * Overpass Turbo's own look, when the query says none (its default MapCSS, js/overpass.ts): points and
 * areas a blue #03f edge, 2 wide at 0.7, filled #fc0 at 0.3; lines #03f, 5 wide at 0.6; what a relation
 * holds #d0f.
 */
export const TURBO = Object.freeze({ stroke: '#03f', fill: '#fc0', relation: '#d0f' });

/** A MapCSS selector read: `{ type, tests }`, `type` node, way, relation, area or any (`*`), each test `{ key, op, value }`. */
export function readSelector(selector) {
  const text = String(selector ?? '').trim();
  const match = /^(node|way|relation|area|\*)?/.exec(text);
  const type = match?.[1] && match[1] !== '*' ? match[1] : null;
  const tests = [];
  for (const one of text.slice(match?.[0]?.length ?? 0).matchAll(/\[\s*(!?)([^\]=!~<>]+?)\s*(?:(=|!=|~=)\s*([^\]]*?))?\s*\]/g)) {
    const key = one[2].trim().replace(/^"|"$/g, '');
    const value = (one[4] ?? '').trim().replace(/^"|"$/g, '');
    tests.push({ key, op: one[1] ? 'missing' : (one[3] ?? 'exists'), value });
  }
  return { type, tests };
}

const passes = (tags, { key, op, value }) => {
  const has = tags != null && key in tags;
  if (op === 'missing') return !has;
  if (op === 'exists') return has;
  if (op === '=') return has && String(tags[key]) === value;
  if (op === '!=') return !has || String(tags[key]) !== value;
  if (op === '~=') return has && String(tags[key]).split(';').map((one) => one.trim()).includes(value);
  return false;
};

/** The look a feature takes from the query's `{{style:}}`, later rules over earlier ones, as MapCSS cascades. */
export function styleFor(feature, rules = []) {
  const props = feature?.properties ?? {};
  const type = props.type === 'node' ? 'node' : props.type === 'relation' ? 'relation' : 'way';
  const closed = ['Polygon', 'MultiPolygon'].includes(feature?.geometry?.type);
  const look = {};
  for (const rule of rules ?? []) {
    const { type: wanted, tests } = readSelector(rule.selector);
    const typeFits = !wanted || wanted === type || (wanted === 'area' && closed);
    if (!typeFits || !tests.every((test) => passes(props.tags ?? {}, test))) continue;
    for (const key of ['color', 'width', 'fill_color', 'opacity', 'fill_opacity', 'casing_color', 'casing_width']) if (rule[key] !== undefined && rule[key] !== null) look[key] = rule[key];
  }
  return look;
}

const POINTS = new Set(['Point', 'MultiPoint']);
const AREAS = new Set(['Polygon', 'MultiPolygon']);

/** A script's results as the map surface draws them, each in its style or Turbo's own. */
export function styledShapes(elements, rules = [], { prefix = 'script' } = {}) {
  const out = [];
  (elements?.features ?? elements ?? []).forEach((feature, index) => {
    const geometry = feature?.geometry;
    if (!geometry?.type || !Array.isArray(geometry.coordinates)) return;
    const look = styleFor(feature, rules);
    // Turbo's own look under the query's: what a relation holds violet, the rest blue edged and yellow filled
    const edge = look.color ?? (feature.properties?.type === 'relation' ? TURBO.relation : TURBO.stroke);
    const id = `${prefix}-${index}`;
    const tip = elementTip(feature);
    if (POINTS.has(geometry.type)) {
      const points = geometry.type === 'Point' ? [geometry.coordinates] : geometry.coordinates;
      points.forEach(([lon, lat], k) => {
        if (!Number.isFinite(lat) || !Number.isFinite(lon)) return;
        out.push({ id: `${id}-${k}`, kind: 'dot', at: { lat, lon }, style: { stroke: edge, strokeWidth: Number(look.width) || 2, strokeOpacity: look.opacity ?? 0.7, fill: look.fill_color ?? TURBO.fill, fillOpacity: look.fill_opacity ?? 0.3, radius: 6 }, tip, interactive: false });
      });
      return;
    }
    const area = AREAS.has(geometry.type);
    out.push({
      id,
      kind: 'geojson',
      geometry,
      style: area
        ? { stroke: edge, strokeWidth: Number(look.width) || 2, strokeOpacity: look.opacity ?? 0.7, fill: look.fill_color ?? TURBO.fill, fillOpacity: look.fill_opacity ?? 0.3 }
        : { stroke: edge, strokeWidth: Number(look.width) || 5, strokeOpacity: look.opacity ?? 0.6 },
      tip,
      interactive: false,
    });
  });
  return out;
}

/** A result's hover: "way 123 · building=yes · name=…". */
export function elementTip(feature) {
  const props = feature?.properties ?? {};
  const tags = Object.entries(props.tags ?? {}).slice(0, 4).map(([k, v]) => `${k}=${v}`);
  return [`${props.type ?? 'element'} ${props.id ?? ''}`.trim(), ...tags].join(' · ');
}

/** The kind a script's things are read as, from what its results are: points a tower, ways a road, areas buildings. */
export function kindFromElements(elements) {
  const types = new Set((elements?.features ?? []).map((one) => one?.geometry?.type));
  if ([...types].some((one) => AREAS.has(one))) return 'buildings';
  if ([...types].some((one) => one === 'LineString' || one === 'MultiLineString')) return 'road';
  return 'tower';
}
