/**
 * What a plugin points at on the maps for a moment (`host.map.mark`, `host.map.unmark`):
 * a point, a ring round one, or a box over an area, with a word beside it.
 *
 * Never saved, and never part of anything the analyst keeps: the marks live in this
 * tab while their plugin does, and go when it is switched off or removed. Each map tab
 * (Satellite, Compare, Detect, Horizon's map, Landmarks) holds them from the moment its
 * map is up (`holdPluginMarks`, in `tools/satellite/MapSurface.svelte`), so they are
 * there whichever of them is on screen, and a map that opens later draws them at once.
 *
 * A point and a ring are page elements at their ground, the size of a button at every
 * zoom: they never swell while tiles load nor hide on the way. A box is drawn on the
 * ground it covers. None takes a press, so the map under them works as it did.
 *
 * The drawing is `lib/map/surface.js`'s, handed in by the map (`make`): the host that
 * keeps the marks loads with the app, and the map engine only with a map tab.
 */
export const MARK_KINDS = Object.freeze(['point', 'ring', 'box']);
/** How many marks one plugin keeps on the maps at once. */
export const MAX_MARKS = 200;
const ID_MAX = 80;
const LABEL_MAX = 80;
/** The accent the theme names, read when the box is drawn; its own amber otherwise. */
const ACCENT = '#e8a33d';

const finite = (value) => typeof value === 'number' && Number.isFinite(value);
const onEarth = (lat, lon) => finite(lat) && finite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180;

/** plugin id → Map(mark id → clean mark) */
const owned = new Map();
/** The maps holding the marks: `{ engine, make, surface, shown }`, the surface made with the first mark. */
const holds = new Set();

/**
 * A mark as a plugin gave it, checked and kept to what it may say, or null when it is
 * none: `{ id, kind, lat, lon }` for a point or a ring, `{ id, kind, bbox }` for a box,
 * `bbox` being `[south, west, north, east]`, and `label` in either.
 */
export function cleanMark(mark) {
  if (!mark || typeof mark !== 'object') return null;
  const id = typeof mark.id === 'number' && Number.isFinite(mark.id) ? String(mark.id) : mark.id;
  if (typeof id !== 'string' || !id.trim() || id.length > ID_MAX) return null;
  if (!MARK_KINDS.includes(mark.kind)) return null;
  const label = typeof mark.label === 'string' ? mark.label.trim().slice(0, LABEL_MAX) : '';
  if (mark.kind === 'box') {
    const box = Array.isArray(mark.bbox) ? mark.bbox : [];
    const [south, west, north, east] = box;
    if (box.length !== 4 || !onEarth(south, west) || !onEarth(north, east) || south > north || west > east) return null;
    return { id, kind: 'box', bbox: [south, west, north, east], label };
  }
  if (!onEarth(mark.lat, mark.lon)) return null;
  return { id, kind: mark.kind, lat: mark.lat, lon: mark.lon, label };
}

const escapeHtml = (text) => text.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const tag = (label) => (label ? `<span class="plugin-mark-label">${escapeHtml(label)}</span>` : '');

function accent() {
  const named = globalThis.getComputedStyle?.(document.documentElement)?.getPropertyValue('--accent')?.trim();
  return /^#[0-9a-f]{3,8}$/i.test(named ?? '') ? named : ACCENT;
}

/** What the maps draw for every plugin's marks, as `lib/map/surface.js` declares shapes. */
export function markShapes() {
  const shapes = [];
  const colour = accent();
  for (const [plugin, marks] of owned) {
    for (const mark of marks.values()) {
      const key = `${plugin}:${mark.id}`;
      if (mark.kind === 'box') {
        const [south, west, north, east] = mark.bbox;
        shapes.push({
          kind: 'rect', id: key, bounds: { south, west, north, east },
          style: { stroke: colour, strokeWidth: 2, fill: colour, fillOpacity: 0.08, interactive: false },
        });
        if (mark.label) {
          shapes.push({
            kind: 'marker', id: `${key}:label`, at: { lat: north, lon: west }, size: [0, 0],
            className: 'plugin-mark plugin-mark-corner', html: tag(mark.label),
          });
        }
        continue;
      }
      const size = mark.kind === 'ring' ? 34 : 14;
      shapes.push({
        kind: 'marker', id: key, at: { lat: mark.lat, lon: mark.lon }, size: [size, size],
        className: `plugin-mark plugin-mark-${mark.kind}`, html: tag(mark.label),
      });
    }
  }
  return shapes;
}

/** Two frames drawn, or a moment in a tab out of sight, which draws none. */
function nextFrames() {
  return new Promise((resolve) => {
    const late = setTimeout(resolve, 120);
    requestAnimationFrame(() =>
      requestAnimationFrame(() => {
        clearTimeout(late);
        resolve();
      })
    );
  });
}

/** Draw `shapes` on one map: a map that never held a mark is left without the layer. */
function draw(hold, shapes) {
  if (!hold.surface) {
    if (!shapes.length) return;
    hold.surface = hold.make(hold.engine);
    if (!hold.shown) hold.surface.visible(false);
    for (const guard of hold.guards.splice(0)) guard();
  }
  hold.surface.set(shapes);
}

function redraw() {
  const shapes = markShapes();
  for (const hold of holds) draw(hold, shapes);
}

/** Lay or move a plugin's mark. False for a mark that is none, or one past `MAX_MARKS`. */
export function markFor(plugin, mark) {
  const clean = cleanMark(mark);
  if (!clean) return false;
  const marks = owned.get(plugin) ?? new Map();
  if (!marks.has(clean.id) && marks.size >= MAX_MARKS) return false;
  marks.set(clean.id, clean);
  owned.set(plugin, marks);
  redraw();
  return true;
}

/** Take one of a plugin's marks off, or all of them with no id. True when one went. */
export function unmarkFor(plugin, id) {
  const marks = owned.get(plugin);
  if (!marks?.size) return false;
  if (id === undefined || id === null) {
    owned.delete(plugin);
  } else if (!marks.delete(String(id))) {
    return false;
  } else if (!marks.size) {
    owned.delete(plugin);
  }
  redraw();
  return true;
}

/** Every mark of a plugin that stopped. */
export function dropMarksOf(plugin) {
  if (owned.delete(plugin)) redraw();
}

/**
 * A map tab's map holds the plugins' marks from now on: those laid already are drawn
 * on it at once. `make` is `createSurface` (lib/map/surface.js), or a stand-in in the
 * tests. Answers `{ visible(on), leftOut(source), release() }`: hidden while the map is
 * grabbed for a capture, left out of the pictures `source` takes of itself, and let go
 * with the map.
 */
export function holdPluginMarks(engine, { make }) {
  const hold = { engine, make, surface: null, shown: true, guards: [] };
  let asked = true; // what the map tab asked for
  let pictures = 0; // pictures being taken now, which may overlap
  const apply = () => {
    const shown = asked && !pictures;
    if (shown === hold.shown) return;
    hold.shown = shown;
    hold.surface?.visible(shown);
  };
  holds.add(hold);
  draw(hold, markShapes());
  return {
    visible(on) {
      asked = Boolean(on);
      apply();
    },
    /**
     * `source.snapshot` (the flat map's façade, or the globe's) takes its picture
     * without the marks: a box is drawn on the map's own canvas, which a comparison or
     * a capture copies whole.
     */
    leftOut(source) {
      const guard = () => {
        const take = source.snapshot;
        source.snapshot = async (...options) => {
          const drawn = owned.size > 0;
          pictures += 1;
          apply();
          try {
            // the globe hears of a hidden layer from the flat map's next frame
            if (drawn) await nextFrames();
            return await take.apply(source, options);
          } finally {
            pictures -= 1;
            apply();
          }
        };
      };
      // a map that never held a mark takes its pictures as it always did
      if (hold.surface) guard();
      else hold.guards.push(guard);
    },
    release() {
      if (!holds.delete(hold)) return;
      hold.surface?.destroy();
    },
  };
}
