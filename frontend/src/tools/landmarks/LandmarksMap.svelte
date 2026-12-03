<script>
  /**
   * The map of Landmarks: the area searched, where the camera could stand, and
   * the plan laid by hand over the imagery.
   *
   * With no area yet, a click puts a corner down; the first corner, Enter or
   * Done closes it. Once closed a corner is dragged to move it or right-clicked
   * to take it away, and Redraw starts over. While its map data loads, the
   * area's outline is dashed. An area that comes from elsewhere (a search
   * opened) brings the map over it once; one drawn or edited here does not.
   *
   * A result lays its heat under everything else: how many clues each place
   * matches, in levels (`lib/landmarks/heat.js`), the reading under the pointer
   * in the corner. Its spots are numbered marks; the one picked shows the way it
   * faces as a fan, and each clue as a ray to where the map has it (dashed out
   * along its band when the map has none). A place one clue short shows the
   * clue it misses, where it should stand.
   *
   * The coverage layer tints the tiles where the map is thin, so a miss there is
   * read for what it is.
   *
   * The plan laid by hand needs no data at all: the clues drawn from a point at
   * a heading (`lib/landmarks/laid.js`), the centre dragged to move it and the
   * ring's knob to turn it, in steps of five degrees (Shift for any). Each move
   * goes out through `onlaid` once the hand lets go; the wedges follow the hand
   * meanwhile, drawn on a surface of their own that holds no handle.
   *
   * The Layers button offers the base maps and the key-less reference layers,
   * as Find's map does.
   */
  import { onMount, untrack } from 'svelte';
  import { createSurface } from '../../lib/map/surface.js';
  import { turnFromKey, turnFromPress } from '../../lib/map/gestures.js';
  import { bearingToward, facingLabel, knobAt, screenNorth } from '../../lib/map/turnRing.js';
  import { layerInfo, LAYERS } from '../../lib/map/layerCatalog.js';
  import { fanOf } from '../../lib/horizon/find.js';
  import { api } from '../../lib/api.js';
  import { prefs, uiState } from '../../lib/state.svelte.js';
  import { decodeHeat, heatAt, heatLayer, heatPixels, heatUrl, levelLook, LOOKS, THIN_COLOUR, thinTint } from '../../lib/landmarks/heat.js';
  import {
    along,
    kindColour,
    layClues,
    metresTo,
    movedTo,
    planReach,
    reachOf,
    sector,
    spanOf,
    turnedTo,
    viewHalf,
  } from '../../lib/landmarks/laid.js';
  import { capital, cellLine, clueName, coverageTip, nameOf } from '../../lib/landmarks/explain.js';
  import { nearKey, picked, spotKey } from '../../lib/landmarks/spots.js';
  import { loadingEnded } from '../../lib/landmarks/api.js';
  import { createImageryState, FALLBACK_PROVIDER } from '../satellite/state/imagery.svelte.js';
  import MapSurface from '../satellite/MapSurface.svelte';
  import MapNavigation from '../horizon/MapNavigation.svelte';
  import MapLayersPanel from '../horizon/MapLayersPanel.svelte';
  import TurnGuide from '../../components/TurnGuide.svelte';
  import Icon from '../../components/Icon.svelte';

  let {
    /** The area searched, its corners `{ lat, lon }` (`[lat, lon]` pairs are read too); fewer than three is none yet. */
    area = null,
    /** The area drawn or changed, as corners `{ lat, lon }`. */
    onarea = () => {},
    /** The score's answer (the plan's Result JSON), or null. */
    result = null,
    clues = [],
    /** The spot or place picked, a key (`lib/landmarks/spots.js`), or null. */
    selected = null,
    onselect = () => {},
    /** The plan laid by hand, `{ lat, lon, heading }`, or null. */
    laid = null,
    /** The plan laid, moved or turned, or null to take it off. */
    onlaid = () => {},
    /** The coverage answer (`GET /api/landmarks/coverage/{id}`) to tint the thin tiles, or null for none. */
    coverage = null,
    /** The map data's loading, as `prepare` answers it, or null. */
    prepared = null,
  } = $props();

  /** The area's colour, Find's. */
  const AREA = '#f5a524';
  /** The fan of the way a place faces. */
  const FAN = '#e8eef7';
  /** What casts a line off the imagery under it. */
  const CASING = '#0b0d10';
  /** How far from the plan's centre its turning knob sits, in pixels. */
  const RING = 46;
  /** The key-less base maps, as Find's map offers them. */
  const MAP_BASES = [
    { id: 'esri-world-imagery', label: 'Satellite', title: 'Esri satellite imagery' },
    { id: 'opentopomap', label: 'Topographic', title: 'OpenTopoMap: contour lines and summit names' },
    { id: 'osm', label: 'Streets', title: 'OpenStreetMap' },
  ];
  /** The reference layers: borders, roads, railways and the rest, none of them asking for a key. */
  const REFERENCE = LAYERS.filter((layer) => layer.group === 'reference' && !layer.keyed);

  const imagery = createImageryState({ api });
  let providerId = $state(FALLBACK_PROVIDER);
  let engine = $state(null);
  let element = $state(null);
  let ready = $state(false);
  let refused = $state(false);
  let bearing = $state(0);
  let layersOpen = $state(false);
  let layersFolded = $state({});
  let on = $state(['boundaries']);
  let rotating = $state(null);

  /** Plain corners out of whatever the area is held as: a map is never handed a reactive proxy. */
  function pointsOf(list) {
    return (Array.isArray(list) ? list : [])
      .map((p) => (Array.isArray(p) ? { lat: Number(p[0]), lon: Number(p[1]) } : { lat: Number(p?.lat), lon: Number(p?.lon) }))
      .filter((p) => Number.isFinite(p.lat) && Number.isFinite(p.lon));
  }
  const corners = $derived(pointsOf(area));
  const clueList = $derived(($state.snapshot(clues) ?? []).filter(Boolean));
  const plan = $derived(
    laid && Number.isFinite(Number(laid.lat)) && Number.isFinite(Number(laid.lon))
      ? { lat: Number(laid.lat), lon: Number(laid.lon), heading: Number(laid.heading) || 0 }
      : null
  );
  const decoded = $derived(result?.heat ? decodeHeat(result.heat) : null);
  const of = $derived(Number(result?.of) || 0);
  const choice = $derived(picked(result, selected));
  const loading = $derived(Boolean(prepared && Number(prepared.tiles) > 0 && !loadingEnded(prepared.state)));

  // -- where the map opens --------------------------------------------------------

  /** Its area, else the plan laid, else where the app opens. */
  function homeView() {
    if (corners.length) {
      return { lat: corners.reduce((s, p) => s + p.lat, 0) / corners.length, lon: corners.reduce((s, p) => s + p.lon, 0) / corners.length, zoom: 11 };
    }
    if (plan) return { lat: plan.lat, lon: plan.lon, zoom: 14 };
    return { ...(prefs.homeView ?? { lat: 20, lon: 0, zoom: 2 }) };
  }
  const home = untrack(homeView);
  let view = $state(untrack(() => ({ ...home })));

  onMount(() => {
    imagery.loadProviders().catch(() => {
      /* the free basemap still draws; the menu simply has less to offer */
    });
    imagery.refreshUsage?.();
  });

  // -- the layers menu -------------------------------------------------------------

  const bases = $derived(MAP_BASES.filter((base) => imagery.find(base.id)));
  const baseIsImagery = $derived(imagery.find(providerId)?.imagery ?? true);
  const overlays = $derived(on.filter((id) => baseIsImagery || !layerInfo(id)?.imageryOnly));
  const layerRows = $derived(
    REFERENCE.map((layer) => ({
      id: layer.id,
      label: layer.label,
      group: layer.group,
      title: layer.imageryOnly && !baseIsImagery ? 'Only useful over satellite imagery' : layer.title,
      on: on.includes(layer.id),
      disabled: layer.imageryOnly && !baseIsImagery,
      toggle: () => (on = on.includes(layer.id) ? on.filter((id) => id !== layer.id) : [...on, layer.id]),
    }))
  );

  // -- the surfaces, made once in the order they stack ----------------------------

  let heat = null;
  let tiles = $state.raw(null);
  let outline = $state.raw(null);
  let spotLines = $state.raw(null);
  let planShapes = $state.raw(null);
  let handles = $state.raw(null);
  let spotMarks = $state.raw(null);
  let labels = $state.raw(null);

  $effect(() => {
    if (!engine || !ready) return;
    // the map it was asked of is the one torn down: the binding may have moved on by then
    const map = engine;
    const made = untrack(() => {
      heat = heatLayer(map);
      // each surface's layers are laid as it is first set, so they are set here in the order they stack
      const list = [createSurface(map), createSurface(map), createSurface(map), createSurface(map), createSurface(map), createSurface(map), createSurface(map)];
      for (const one of list) one.set([]);
      [tiles, outline, spotLines, planShapes, handles, spotMarks, labels] = list;
      return list;
    });
    untrack(frameFirst);
    return () => {
      for (const one of made) one.destroy();
      heat?.destroy();
      heat = null;
      tiles = outline = spotLines = planShapes = handles = spotMarks = labels = null;
    };
  });

  /** The map over the area once it is up, else over the plan, else over the spots. */
  function frameFirst() {
    knownArea = areaKey(corners);
    if (corners.length >= 3) fitTo(corners);
    else if (plan) engine.setView?.(plan, Math.max(engine.getZoom?.() ?? 14, 14));
    else if (result?.spots?.length) engine.fitPoints?.(result.spots, { padding: 40, maxZoom: 15 });
  }

  function fitTo(points) {
    if (!engine || points.length < 2) return;
    engine.fitBounds?.(
      {
        south: Math.min(...points.map((p) => p.lat)),
        north: Math.max(...points.map((p) => p.lat)),
        west: Math.min(...points.map((p) => p.lon)),
        east: Math.max(...points.map((p) => p.lon)),
      },
      { padding: 40 }
    );
  }

  /** Whether a point stands on screen. */
  function inView(point) {
    const box = engine?.viewBounds?.();
    if (!box) return true;
    const lon = box.west <= box.east ? point.lon >= box.west && point.lon <= box.east : point.lon >= box.west || point.lon <= box.east;
    return point.lat >= box.south && point.lat <= box.north && lon;
  }

  /** Bring a point on screen when it is off it, the zoom kept unless it is far out. */
  function bringIntoView(point) {
    if (!engine || inView(point)) return;
    engine.setView?.(point, Math.max(engine.getZoom?.() ?? 13, 13));
  }

  // -- the heat -------------------------------------------------------------------

  /** The heat on the map, or put aside to read the imagery under it. */
  let heatShown = $state(true);

  $effect(() => {
    const now = heatShown ? decoded : null;
    const count = of;
    if (!engine || !ready || !heat) return;
    untrack(() => {
      if (!now) heat.show(null, null);
      else heat.show(heatUrl(heatPixels(now, count)), now.bounds);
    });
  });

  /** The heat under the pointer, `{ matched, heading }`, or null. */
  let under = $state(null);
  $effect(() => {
    if (!engine || !ready) return;
    return engine.on('pointer-move', (at) => {
      const cell = decoded && heatShown ? heatAt(decoded, at) : null;
      if (cell?.matched === under?.matched && cell?.heading === under?.heading) return;
      under = cell && cell.matched > 0 ? cell : null;
    });
  });
  const reading = $derived(under ? cellLine(under, of) : '');

  // -- the coverage ---------------------------------------------------------------

  const thinTiles = $derived(
    (coverage?.tiles ?? [])
      .map((tile, index) => ({ tile, index, tint: thinTint(tile?.share) }))
      .filter(({ tile, tint }) => tint > 0 && Number(tile?.all) > 0 && Array.isArray(tile?.bounds) && tile.bounds.length === 4)
  );

  $effect(() => {
    const list = thinTiles;
    if (!tiles) return;
    untrack(() =>
      tiles.set(
        list.map(({ tile, index, tint }) => {
          const [south, west, north, east] = tile.bounds.map(Number);
          return {
            id: `thin-${index}`,
            kind: 'rect',
            bounds: { south, west, north, east },
            style: { stroke: THIN_COLOUR, strokeWidth: 0, strokeOpacity: 0, fill: THIN_COLOUR, fillOpacity: tint },
            tip: coverageTip(tile),
          };
        })
      )
    );
  });

  // -- the area ----------------------------------------------------------------------

  /** The corners being put down, while the area is drawn. */
  let drawn = $state([]);
  /** Drawing again over an area there is. */
  let redrawing = $state(false);
  const drawing = $derived(redrawing || corners.length < 3);
  /** A corner being dragged, `{ index, at }`, kept out of the state so nothing is laid again under the hand. */
  let dragged = null;

  $effect(() => {
    const list = drawing ? drawn : corners;
    const whole = !drawing && list.length >= 3;
    const dashed = loading && whole;
    if (!outline) return;
    untrack(() => {
      // a corner held keeps the outline it patched; the area changed comes back once it is let go
      if (dragged) return;
      if (list.length < 2) return outline.set([]);
      outline.set([
        {
          id: 'area',
          kind: whole ? 'polygon' : 'line',
          points: list,
          style: { stroke: AREA, strokeWidth: 2, ...(dashed ? { dash: [6, 4] } : {}), ...(whole ? { fill: AREA, fillOpacity: 0.06 } : {}) },
          interactive: false,
        },
      ]);
    });
  });

  // the corners: handles to drag once the area is closed, dots while it is drawn
  $effect(() => {
    const list = drawing ? drawn : corners;
    const closing = drawing && list.length >= 3;
    if (!handles) return;
    untrack(() =>
      handles.set(
        list.map((corner, index) => ({
          id: `corner-${index}`,
          kind: 'marker',
          at: corner,
          className: 'lm-corner',
          html: `<span${index === 0 && closing ? ' class="closes"' : ''}></span>`,
          size: [12, 12],
          zIndex: 540,
          ...(drawing
            ? {
                title: index === 0 && closing ? 'Close the area here' : '',
                onClick: index === 0 && closing ? closeArea : undefined,
              }
            : {
                title: 'Drag to move this corner, right-click to take it away',
                draggable: true,
                onDrag: (at) => {
                  dragged = { index, at };
                  outline?.patch('area', { points: corners.map((p, i) => (i === index ? at : p)) });
                },
                onDragEnd: letGo,
                onContextMenu: () => takeCorner(index),
              }),
        }))
      )
    );
  });

  /** The corners as a key, rounded to the millionth of a degree the store keeps them at. */
  const areaKey = (points) => points.map((p) => `${Math.round(p.lat * 1e6) / 1e6},${Math.round(p.lon * 1e6) / 1e6}`).join(';');
  /** The area the map last framed or sent: one that comes back as anything else came from elsewhere. */
  let knownArea = untrack(() => areaKey(corners));

  /** An area drawn or edited here, sent out: it comes back as the prop, and the map is left where the hand put it. */
  function sendArea(points) {
    knownArea = areaKey(points);
    onarea(points);
  }

  // an area from elsewhere (a search opened, a new one): the map comes over it once, a redraw under way let go
  $effect(() => {
    const now = corners;
    if (!engine || !ready) return;
    untrack(() => {
      const key = areaKey(now);
      if (key === knownArea) return;
      knownArea = key;
      if (now.length < 3 || dragged) return;
      drawn = [];
      redrawing = false;
      fitTo(now);
    });
  });

  function letGo() {
    const was = dragged;
    dragged = null;
    if (!was) return;
    sendArea(corners.map((p, i) => (i === was.index ? { lat: was.at.lat, lon: was.at.lon } : p)));
  }

  function takeCorner(index) {
    if (corners.length <= 3) return;
    sendArea(corners.filter((_, i) => i !== index));
  }

  function closeArea() {
    if (drawn.length < 3) return;
    const points = drawn.map((p) => ({ lat: p.lat, lon: p.lon }));
    drawn = [];
    redrawing = false;
    sendArea(points);
    fitTo(points);
  }

  /** Draw the area again; Cancel or Escape keeps the one there was. */
  function redraw() {
    drawn = [];
    redrawing = true;
  }

  function cancelDrawing() {
    drawn = [];
    redrawing = false;
  }

  function onclick(point) {
    if (drawing) drawn = [...drawn, { lat: point.lat, lon: point.lon }];
  }

  // -- the spots ---------------------------------------------------------------------

  /** A spot's colour: its level's on the heat. */
  const levelColour = (matched, total) => (levelLook(matched, total, 1) ?? LOOKS.at(-1)).colour;

  $effect(() => {
    const spots = result?.spots ?? [];
    const near = result?.all_but_one ?? [];
    const pick = choice;
    const list = clueList;
    if (!spotMarks) return;
    untrack(() => {
      const out = [];
      for (const [index, place] of near.entries()) {
        if (!Number.isFinite(place?.lat) || !Number.isFinite(place?.lon)) continue;
        const lit = pick?.list === 'near' && pick.index === index;
        out.push({
          id: `near-${index}`,
          kind: 'marker',
          at: { lat: place.lat, lon: place.lon },
          className: `lm-near${lit ? ' on' : ''}`,
          html: `<span style="--level:${LOOKS[1].colour}"></span>`,
          size: [14, 14],
          tip: `Matches all but ${nameOf(place.missing, list)}`,
          zIndex: lit ? 569 : 530,
          onClick: () => onselect(lit ? null : nearKey(index)),
        });
      }
      for (const [index, spot] of spots.entries()) {
        if (!Number.isFinite(spot?.lat) || !Number.isFinite(spot?.lon)) continue;
        const lit = pick?.list === 'spots' && pick.index === index;
        const facing = Number.isFinite(spot.heading) ? ` · facing ${facingLabel(spot.heading)}` : '';
        out.push({
          id: `spot-${index}`,
          kind: 'marker',
          at: { lat: spot.lat, lon: spot.lon },
          className: `lm-spot${lit ? ' on' : ''}`,
          html: `<span style="--level:${levelColour(spot.matched, spot.of ?? of)}">${index + 1}</span>`,
          size: [22, 22],
          tip: `${spot.matched} of ${spot.of ?? of}${facing}: a click shows why`,
          zIndex: lit ? 572 : Math.max(541, 568 - index),
          onClick: () => onselect(lit ? null : spotKey(index)),
        });
      }
      spotMarks.set(out);
    });
  });

  /** The way a place faces, as a fan, and its clues: rays to where the map has them, or dashed where it has none. */
  $effect(() => {
    const pick = choice;
    const list = clueList;
    if (!spotLines) return;
    untrack(() => spotLines.set(pick ? pickedShapes(pick, list) : []));
  });

  function pickedShapes({ list: which, place }, list) {
    const out = [];
    const heading = Number.isFinite(place.heading) ? place.heading : null;
    const found = which === 'spots' ? (place.clues ?? []).filter((one) => one?.ok && Array.isArray(one.at)) : [];
    const far = Math.max(400, ...found.map((one) => metresTo(place, { lat: one.at[0], lon: one.at[1] }) * 1.2));
    if (heading !== null) {
      const reach = found.length ? far : Math.min(planReach(list), 3000);
      out.push({
        id: 'fan',
        kind: 'polygon',
        points: fanOf(place, [{ centre: heading, half: viewHalf(list) }], reach)[0],
        style: { stroke: FAN, strokeWidth: 1, strokeOpacity: 0.6, dash: [4, 4], fill: FAN, fillOpacity: 0.06 },
        interactive: false,
      });
      out.push({ id: 'ahead', kind: 'line', points: [place, along(place, heading, reach)], style: { stroke: FAN, strokeWidth: 1, strokeOpacity: 0.6 }, interactive: false });
    }
    if (which === 'spots') {
      for (const one of found) {
        const at = { lat: one.at[0], lon: one.at[1] };
        const colour = kindColour(list.find((clue) => clue.id === one.id)?.kind);
        out.push({ id: `case-${one.id}`, kind: 'line', points: [place, at], style: { stroke: CASING, strokeWidth: 4, strokeOpacity: 0.45 }, interactive: false });
        out.push({ id: `ray-${one.id}`, kind: 'line', points: [place, at], style: { stroke: colour, strokeWidth: 2, strokeOpacity: 0.95 }, interactive: false });
        out.push({
          id: `at-${one.id}`,
          kind: 'dot',
          at,
          style: { stroke: CASING, strokeWidth: 1.5, strokeOpacity: 0.8, fill: colour, fillOpacity: 1, radius: 4.5 },
          tip: one.why || nameOf(one.id, list),
        });
      }
      // a clue the map has none of that way: dashed along its band, where to look on the imagery
      const had = new Set(found.map((one) => one.id));
      if (heading !== null) {
        for (const clue of list) {
          if (had.has(clue.id) || clue.side || !Number.isFinite(clue.bearing)) continue;
          const [near, farEdge] = reachOf(clue);
          const azimuth = heading + clue.bearing;
          out.push({
            id: `look-${clue.id}`,
            kind: 'line',
            points: [along(place, azimuth, Math.max(near, 20)), along(place, azimuth, farEdge)],
            style: { stroke: kindColour(clue.kind), strokeWidth: 1.5, strokeOpacity: 0.7, dash: [5, 5] },
            interactive: false,
          });
        }
      }
    } else if (heading !== null) {
      // the clue a place one short misses: where it should stand, to check on the imagery
      const clue = list.find((one) => one.id === place.missing);
      if (clue) {
        const [start, end] = spanOf(clue);
        const [near, farEdge] = reachOf(clue);
        const colour = kindColour(clue.kind);
        out.push({
          id: `missing-${clue.id}`,
          kind: 'polygon',
          points: sector(place, heading + start, heading + end, near, farEdge),
          style: { stroke: colour, strokeWidth: 1.5, strokeOpacity: 0.9, dash: [5, 4], fill: colour, fillOpacity: 0.12 },
          tip: `${capital(clueName(clue, list))}: check the imagery here`,
        });
      }
    }
    return out;
  }

  // a place picked in the list comes on screen
  let shownPick = null;
  $effect(() => {
    const pick = choice;
    const key = pick ? `${pick.list}:${pick.index}:${pick.place.lat}:${pick.place.lon}` : null;
    if (!engine || !ready || key === shownPick) return;
    shownPick = key;
    if (pick) untrack(() => bringIntoView(pick.place));
  });

  // -- the plan laid by hand --------------------------------------------------------

  /** The plan as the hand holds it while it moves or turns, else null. */
  let held = $state(null);
  const shown = $derived(held ?? plan);
  /** The clue labels on the map, by id, so a move only moves them. */
  let labelled = '';

  $effect(() => {
    const now = shown;
    const list = clueList;
    if (!planShapes || !labels) return;
    untrack(() => drawPlan(now, list));
  });

  function drawPlan(now, list) {
    if (!now || !list.length) {
      planShapes.set([]);
      labels.set([]);
      labelled = '';
      return;
    }
    const laidOut = layClues(list, now);
    const reach = planReach(list);
    const out = [
      {
        id: 'plan-fan',
        kind: 'polygon',
        points: fanOf(now, [{ centre: now.heading, half: viewHalf(list) }], reach)[0],
        style: { stroke: FAN, strokeWidth: 1, strokeOpacity: 0.45, dash: [4, 4], fill: FAN, fillOpacity: 0.04 },
        interactive: false,
      },
    ];
    for (const one of laidOut) {
      out.push({
        id: `wedge-${one.id}`,
        kind: 'polygon',
        points: one.wedge,
        style: {
          stroke: one.colour,
          strokeWidth: one.sure ? 2 : 1,
          strokeOpacity: 0.9,
          ...(one.none ? { dash: [5, 4] } : {}),
          fill: one.colour,
          fillOpacity: one.none ? 0.04 : 0.18,
        },
        interactive: false,
      });
      if (one.ray) {
        out.push({ id: `ray-case-${one.id}`, kind: 'line', points: one.ray, style: { stroke: CASING, strokeWidth: 3, strokeOpacity: 0.35 }, interactive: false });
        out.push({ id: `ray-${one.id}`, kind: 'line', points: one.ray, style: { stroke: one.colour, strokeWidth: 1, strokeOpacity: 0.75 }, interactive: false });
      }
      if (one.shape) {
        const closed = one.shape.kind === 'polygon';
        out.push({ id: `shape-case-${one.id}`, kind: closed ? 'polygon' : 'line', points: one.shape.points, style: { stroke: CASING, strokeWidth: 4, strokeOpacity: 0.45 }, interactive: false });
        out.push({
          id: `shape-${one.id}`,
          kind: closed ? 'polygon' : 'line',
          points: one.shape.points,
          style: { stroke: one.colour, strokeWidth: 2, strokeOpacity: 1, ...(closed ? { fill: one.colour, fillOpacity: 0.22 } : {}) },
          interactive: false,
        });
      }
      if (one.dot) {
        out.push({ id: `dot-${one.id}`, kind: 'dot', at: one.dot, style: { stroke: CASING, strokeWidth: 1.5, strokeOpacity: 0.8, fill: one.colour, fillOpacity: 1, radius: 4 }, interactive: false });
      }
    }
    planShapes.set(out);
    const key = laidOut.map((one) => `${one.id}:${one.kind}`).join('|');
    if (key === labelled) {
      for (const one of laidOut) labels.patch(`label-${one.id}`, { at: one.label });
      return;
    }
    labelled = key;
    labels.set(
      laidOut.map((one) => ({
        id: `label-${one.id}`,
        kind: 'marker',
        at: one.label,
        className: 'lm-label',
        html: `<span style="color:${one.colour}">${escapeText(clueName(list.find((c) => c.id === one.id), list).replace(/^the /i, ''))}</span>`,
        zIndex: 520,
      }))
    );
  }

  function escapeText(text) {
    return String(text).replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[ch]);
  }

  // a plan laid from the list comes on screen
  let shownPlan = null;
  $effect(() => {
    const now = plan;
    const key = now ? `${now.lat}:${now.lon}` : null;
    if (!engine || !ready || key === shownPlan) return;
    shownPlan = key;
    if (now && !held) untrack(() => bringIntoView(now));
  });

  /** Bumped as the map moves: what the ring's place on screen is read again on. */
  let frame = $state(0);
  $effect(() => {
    if (!engine || !ready) return;
    return engine.on('view-move', () => (frame += 1));
  });

  /** The ring on screen: its centre, which way north points there, and the knob. */
  const ring = $derived.by(() => {
    frame;
    const now = shown;
    if (!now || !engine || !ready || !engine.latLngToContainerPoint) return null;
    const centre = engine.latLngToContainerPoint(now);
    const north = screenNorth((lon, lat) => engine.latLngToContainerPoint({ lat, lon }), now.lon, now.lat);
    return { centre, north, knob: knobAt(centre, RING, now.heading, north), heading: now.heading };
  });

  /** The plan laid from the middle of the map, ahead up the screen. */
  function layHere() {
    if (!engine) return;
    const at = engine.camera?.() ?? view;
    const project = (lon, lat) => engine.latLngToContainerPoint({ lat, lon });
    const up = engine.latLngToContainerPoint ? (360 - screenNorth(project, at.lon, at.lat)) % 360 : 0;
    onlaid({ lat: at.lat, lon: at.lon, heading: Math.round(up) % 360 });
  }

  /** Where a pointer stands over the map, in its pixels. */
  function mapPixel(event) {
    const rect = engine.container.getBoundingClientRect();
    return { x: event.clientX - rect.left, y: event.clientY - rect.top };
  }

  /** The centre or the knob, held: the plan follows the hand and goes out once it is let go. */
  function hold(event, what) {
    if (event.button !== 0 || !plan || !engine?.container) return;
    event.preventDefault();
    event.stopPropagation();
    const start = plan;
    const grip = mapPixel(event);
    const from = engine.latLngToContainerPoint(start);
    const offset = { x: grip.x - from.x, y: grip.y - from.y };
    let moved = false;
    const move = (next) => {
      moved = true;
      const point = mapPixel(next);
      if (what === 'centre') {
        held = movedTo(start, engine.containerPointToLatLng({ x: point.x - offset.x, y: point.y - offset.y }));
      } else {
        const r = ring;
        if (r) held = turnedTo(start, bearingToward(r.centre, point, r.north, next.shiftKey));
      }
    };
    const end = () => {
      cleanup();
      const chosen = held;
      held = null;
      if (moved && chosen) onlaid(chosen);
    };
    const cancel = () => {
      cleanup();
      held = null;
    };
    const cleanup = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', end);
      window.removeEventListener('pointercancel', cancel);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', end);
    window.addEventListener('pointercancel', cancel);
  }

  /** The knob from the keyboard: arrows turn by five degrees, fifteen with Shift. */
  function turnKey(event) {
    const step = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1 }[event.key];
    if (!step || !plan) return;
    event.preventDefault();
    event.stopPropagation();
    onlaid(turnedTo(plan, plan.heading + step * (event.shiftKey ? 15 : 5)));
  }

  // -- turning the map, and the keys ------------------------------------------------

  // the same turn as every other map: a middle-drag, or Shift and the left button, about the grabbed point
  $effect(() => {
    if (!element || !engine || !ready) return;
    const surface = element;
    const map = engine;
    const down = (event) =>
      turnFromPress(map, event, {
        onPivot: (point) => (rotating = point),
        onEnd: () => (rotating = null),
      });
    surface.addEventListener('mousedown', down, true);
    return () => surface.removeEventListener('mousedown', down, true);
  });

  /** The map's keys while Landmarks is on screen: the turn from the keyboard over the map, and the area's while it is drawn. */
  function onWindowKey(event) {
    if (uiState.tool !== 'landmarks' || event.defaultPrevented) return;
    if (event.target?.closest?.('input, textarea, select, [contenteditable="true"]')) return;
    if (event.key === 'Escape' && layersOpen) {
      event.preventDefault();
      layersOpen = false;
      return;
    }
    if (drawing && (drawn.length || redrawing)) {
      if (event.key === 'Enter' && drawn.length >= 3) {
        event.preventDefault();
        closeArea();
        return;
      }
      if (event.key === 'Escape') {
        event.preventDefault();
        cancelDrawing();
        return;
      }
      if (event.key === 'Backspace' && drawn.length) {
        event.preventDefault();
        drawn = drawn.slice(0, -1);
        return;
      }
    }
    const container = engine?.container;
    if (container && (container.contains(event.target) || hovered(container))) turnFromKey(engine, event);
  }

  /** Whether the pointer is over an element; a page that cannot tell says no. */
  function hovered(node) {
    try {
      return Boolean(node.matches?.(':hover'));
    } catch {
      return false;
    }
  }
</script>

<svelte:window onkeydown={onWindowKey} />

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="lm" class:drawing onpointerleave={() => (under = null)}>
  {#if view}
    <MapSurface
      bind:engine
      bind:element
      bind:view
      bind:bearing
      bind:ready
      bind:refused
      bind:providerId
      {imagery}
      {overlays}
      {home}
      resetToHome={false}
      chrome={false}
      imperial={prefs.units === 'imperial'}
      armed={drawing ? 'grid-drawing' : 'selecting'}
      controlsTop={60}
      {onclick}
    >
      <MapNavigation {engine} {view} {bearing} units={prefs.units === 'imperial' ? 'imperial' : 'metric'} active={false} listId="landmarks-suggestions" />
    </MapSurface>
  {/if}

  {#if rotating}
    <TurnGuide x={rotating.x} y={rotating.y} />
  {/if}

  {#if ring}
    <div class="lm-ring" aria-label="The plan laid on the map">
      <svg aria-hidden="true">
        <circle cx={ring.centre.x} cy={ring.centre.y} r={RING} />
        <line x1={ring.centre.x} y1={ring.centre.y} x2={ring.knob.x} y2={ring.knob.y} />
      </svg>
      <button
        type="button"
        class="lm-centre"
        style:left="{ring.centre.x}px"
        style:top="{ring.centre.y}px"
        aria-label="Move the plan"
        title="Drag to move the plan"
        onpointerdown={(event) => hold(event, 'centre')}
        onclick={(event) => event.stopPropagation()}
      ></button>
      <button
        type="button"
        class="lm-knob"
        style:left="{ring.knob.x}px"
        style:top="{ring.knob.y}px"
        aria-label={`Turn the plan, facing ${facingLabel(ring.heading)}`}
        title={`Facing ${facingLabel(ring.heading)}: drag to turn, Shift for any angle`}
        onpointerdown={(event) => hold(event, 'knob')}
        onclick={(event) => event.stopPropagation()}
        onkeydown={turnKey}
      ></button>
      {#if held}
        <span class="lm-facing" style:left="{ring.knob.x}px" style:top="{ring.knob.y}px">{facingLabel(ring.heading)}</span>
      {/if}
    </div>
  {/if}

  <div class="lm-tools">
    {#if !drawing}
      <button type="button" class="lm-tool" onclick={redraw} title="Draw the area again">
        <Icon name="mapArea" size={13} /><span>Redraw</span>
      </button>
    {/if}
    {#if plan}
      <button type="button" class="lm-tool" onclick={() => onlaid(null)} title="Take the plan off the map">
        <Icon name="x" size={13} /><span>Take the plan off</span>
      </button>
    {:else if clueList.length}
      <button type="button" class="lm-tool" onclick={layHere} title="Lay the clues on the map to move and turn them by hand">
        <Icon name="viewCone" size={13} /><span>Lay the plan</span>
      </button>
    {/if}
    {#if decoded}
      <button
        type="button"
        class="lm-tool square"
        class:off={!heatShown}
        aria-pressed={heatShown}
        onclick={() => (heatShown = !heatShown)}
        title={heatShown ? 'Hide the heat to read the imagery under it' : 'Show the heat again'}
        aria-label="Heat"
      >
        <Icon name={heatShown ? 'eye' : 'eyeOff'} size={14} />
      </button>
    {/if}
    {#if bases.length}
      <button
        type="button"
        class="lm-tool square"
        class:on={layersOpen}
        aria-expanded={layersOpen}
        aria-controls="lm-layers"
        onclick={() => (layersOpen = !layersOpen)}
        title="Base map and layers"
        aria-label="Map layers"
      >
        <Icon name="layers" size={14} />
      </button>
    {/if}
  </div>
  {#if layersOpen}
    <div class="lm-layers">
      <MapLayersPanel id="lm-layers" {bases} bind:providerId rows={layerRows} bind:folded={layersFolded} />
    </div>
  {/if}

  <div class="lm-foot">
    {#if drawing}
      <div class="lm-hint" role="status">
        <span>{drawn.length >= 3 ? 'Close it on its first corner, or press Done' : 'Click the map to put the area’s corners down'}</span>
        {#if drawn.length >= 3}
          <button type="button" class="btn btn-xs btn-primary" onclick={closeArea}>Done</button>
        {/if}
        {#if drawn.length || redrawing}
          <button type="button" class="btn btn-xs btn-ghost" onclick={cancelDrawing}>Cancel</button>
        {/if}
      </div>
    {:else if loading}
      <p class="lm-note" role="status">Loading the map data for this area</p>
    {/if}
    {#if reading}
      <p class="lm-note mono" aria-live="off">{reading}</p>
    {/if}
    {#if thinTiles.length}
      <p class="lm-note lm-thin" title={(coverage?.says ?? []).join(' ')}>
        <i style:background={THIN_COLOUR} aria-hidden="true"></i>Tinted where the map holds few of the buildings known
      </p>
    {/if}
  </div>
</div>

<style>
  /* the surface fills a flex box, as it does in every map tool */
  .lm {
    position: relative;
    display: flex;
    width: 100%;
    height: 100%;
    overflow: hidden;
  }
  /* the plan's handles: over the marks, under the zoom buttons (580, engine.css) */
  .lm-ring {
    position: absolute;
    inset: 0;
    z-index: 575;
    pointer-events: none;
  }
  .lm-ring svg {
    position: absolute;
    width: 100%;
    height: 100%;
    overflow: visible;
  }
  .lm-ring circle {
    fill: none;
    stroke: #ffffff;
    stroke-width: 1.5;
    stroke-opacity: 0.55;
    filter: drop-shadow(0 0 1px rgba(11, 13, 16, 0.9));
  }
  .lm-ring line {
    stroke: #ffffff;
    stroke-width: 1.5;
    stroke-opacity: 0.8;
    filter: drop-shadow(0 0 1px rgba(11, 13, 16, 0.9));
  }
  .lm-centre,
  .lm-knob {
    position: absolute;
    padding: 0;
    transform: translate(-50%, -50%);
    border-radius: 50%;
    pointer-events: auto;
    touch-action: none;
  }
  .lm-centre {
    width: 18px;
    height: 18px;
    border: 2px solid #ffffff;
    background: radial-gradient(circle, #ffffff 0 2.5px, rgba(11, 13, 16, 0.55) 3.5px);
    box-shadow: 0 0 0 1px #0b0d10, 0 1px 4px rgba(0, 0, 0, 0.5);
    cursor: move;
  }
  .lm-knob {
    width: 16px;
    height: 16px;
    border: 2px solid #ffffff;
    background: #f5a623;
    box-shadow: 0 0 0 1px #222222, 0 1px 4px rgba(0, 0, 0, 0.5);
    cursor: grab;
  }
  .lm-knob:active {
    cursor: grabbing;
  }
  .lm-centre:focus-visible,
  .lm-knob:focus-visible {
    outline: 2px solid #ffffff;
    outline-offset: 3px;
  }
  .lm-facing {
    position: absolute;
    transform: translate(12px, -150%);
    padding: 2px 7px;
    border-radius: 999px;
    background: rgba(0, 0, 0, 0.72);
    color: #ffffff;
    font-size: 11px;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
    pointer-events: none;
  }
  /* the tool's own controls, top right as Find's Layers button */
  .lm-tools {
    position: absolute;
    top: 8px;
    right: 8px;
    z-index: 700;
    display: flex;
    gap: 6px;
  }
  .lm-tool {
    display: flex;
    align-items: center;
    gap: 6px;
    height: 28px;
    padding: 0 10px;
    border: none;
    border-radius: var(--r-md);
    background: color-mix(in srgb, var(--bg-1) 88%, transparent);
    box-shadow: 0 0 0 1px var(--border);
    color: var(--text-1);
    font: inherit;
    font-size: var(--fs-xs);
    cursor: pointer;
  }
  .lm-tool.square {
    justify-content: center;
    width: 28px;
    padding: 0;
  }
  .lm-tool:hover,
  .lm-tool.on {
    color: var(--accent);
  }
  .lm-tool.off {
    color: var(--text-2);
  }
  .lm-tool:focus-visible {
    outline: none;
    box-shadow: inset 0 0 0 2px var(--accent);
  }
  .lm-layers {
    position: absolute;
    top: 42px;
    right: 8px;
    z-index: 700;
  }
  /* the words over the map, bottom left above the scale bar */
  .lm-foot {
    position: absolute;
    left: 10px;
    bottom: 34px;
    z-index: 650;
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 6px;
    max-width: calc(100% - 20px);
    pointer-events: none;
  }
  .lm-hint,
  .lm-note {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 0;
    padding: 4px 10px;
    border-radius: var(--r-md);
    background: color-mix(in srgb, var(--bg-1) 90%, transparent);
    box-shadow: 0 0 0 1px var(--border);
    color: var(--text-1);
    font-size: var(--fs-xs);
    line-height: 1.4;
  }
  .lm-hint {
    pointer-events: auto;
  }
  .lm-note.mono {
    font-variant-numeric: tabular-nums;
  }
  .lm-thin {
    color: var(--text-2);
  }
  .lm-thin i {
    flex: none;
    width: 14px;
    height: 8px;
    border-radius: 1px;
    opacity: 0.6;
  }
  .lm.drawing :global(.saved-mark-wrap) {
    pointer-events: none;
  }
  .lm :global(.lm-corner span) {
    display: block;
    width: 12px;
    height: 12px;
    border-radius: 50%;
    background: #f5a524;
    box-shadow: 0 0 0 2px #0b0d10;
    cursor: move;
  }
  .lm :global(.lm-corner span.closes) {
    box-shadow:
      0 0 0 2px #0b0d10,
      0 0 0 5px #f5a524;
    cursor: pointer;
  }
  .lm :global(.lm-spot span) {
    display: grid;
    place-items: center;
    width: 22px;
    height: 22px;
    border-radius: 50%;
    background: var(--level);
    color: #0b0d10;
    font-size: 12px;
    font-weight: 700;
    box-shadow: 0 0 0 2px #0b0d10;
    cursor: pointer;
  }
  .lm :global(.lm-spot.on span) {
    box-shadow:
      0 0 0 2px #0b0d10,
      0 0 0 5px var(--level);
  }
  .lm :global(.lm-near span) {
    display: block;
    width: 14px;
    height: 14px;
    border: 3px solid var(--level);
    border-radius: 50%;
    background: rgba(11, 13, 16, 0.55);
    box-sizing: border-box;
    box-shadow: 0 0 0 1px #0b0d10;
    cursor: pointer;
  }
  .lm :global(.lm-near.on span) {
    box-shadow:
      0 0 0 1px #0b0d10,
      0 0 0 4px var(--level);
  }
  .lm :global(.lm-label) {
    pointer-events: none;
  }
  .lm :global(.lm-label span) {
    display: block;
    font-size: 11px;
    font-weight: 600;
    white-space: nowrap;
    text-shadow:
      0 0 3px #0b0d10,
      0 0 2px #0b0d10;
  }
</style>
