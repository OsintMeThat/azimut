/**
 * Taking a crop of the map and filing it as a capture.
 *
 * Two roads reach the same place. Most basemaps are tiles, so the backend
 * stitches the frame at whatever zoom the output asks for. A widget basemap has
 * no tiles anyone may touch — Google's terms allow a user-taken screenshot and
 * nothing programmatic — so those pixels come from the browser extension
 * grabbing the tab. Everything either side of that one step is deliberately
 * identical: the same frame, the same two modes, the same filing.
 *
 * What the rules here are actually protecting is *provenance*. A capture is
 * evidence, and the questions it has to survive are "which imagery is this?"
 * and "where exactly?":
 *
 * - **The pixels name themselves.** Provenance is asked of the surface that
 *   drew them, not of the provider that was chosen — a billed basemap that
 *   stepped aside for the eco fallback must not be filed under the name of the
 *   one the analyst picked.
 * - **A refused capture stays untaken.** When the extension grab fails, nothing
 *   offers to file some other image instead: that is how an unregistered
 *   picture ends up wearing a capture's provenance.
 * - **Our own chrome leaves the frame first.** A tab grab sees the whole
 *   viewport, so the HUD, the controls and the reference windows are hidden for
 *   the shot. The marker is the exception, because the tile path burns one into
 *   its crop and a screen crop missing it would be the odd one out.
 * - **The frame has to fit the view.** A crop bigger than the map on screen has
 *   no pixels to come from, so it is refused with the reason rather than
 *   silently shrunk.
 *
 * The sizing arithmetic is `lib/captureSize.js`, the registration and crop maths
 * `lib/screenCrop.js`, and the extension handshake `lib/extBridge.js`. This
 * holds what shape the output is, which mode the button runs, and the acts.
 *
 * @param {object} deps
 * @param {object} deps.api the app's fetch wrapper
 * @param {(message: string, kind?: string, ms?: number) => void} deps.notify
 * @param {() => Promise<object>} deps.ensureCase the case to file into, made if needed
 * @param {() => Promise<any>} deps.reloadCase
 * @param {() => object|null} deps.engine the map, through the façade
 * @param {() => Element|null} deps.element the map container, for its rectangle
 * @param {() => {lat: number, lon: number, zoom: number}} deps.view where the camera is
 * @param {() => number} deps.bearing which way is up
 * @param {() => {style: string, at: object|null}} deps.marker the pin, if one was moved
 * @param {() => object|undefined} deps.basemap the provider the analyst chose
 * @param {() => number} deps.maxZoom the deepest zoom the *shown* provider has
 * @param {() => {provider: string, imageryDate: string|null, imageryExact?: boolean}} deps.provenance
 *   the pixels' own; `imageryExact` is false for a provider's estimate
 * @param {(rect: object|null) => void} deps.onRect the live marquee outline
 * @param {() => void} deps.onArm the map modes arming the marquee turns off
 * @param {() => number} [deps.tilt] the camera's tilt over the relief, 0 when flat
 * @param {() => number} [deps.reliefScale] how much taller the relief is drawn
 * @param {() => string|null} [deps.farProvider] who drew the far ground of a tilted
 *   view, when it is not the provider chosen (`lib/map/quotaGuard.js`)
 * @param {() => {ids: string[], names?: string[], credits?: string,
 *   paint?: (ctx: CanvasRenderingContext2D, frame: {rect: object, scale: number}) => void}|null} [deps.layered]
 *   what is laid over the imagery now, for a capture taken with its layers: the
 *   layers' ids, the analyst's own layers by name, the credits they owe, and the
 *   case's marks painted onto the picture
 */
import { clampSize, scaledCapture } from '../../../lib/captureSize.js';
import { captureTab, extensionVersion } from '../../../lib/extBridge.js';
import { frameFitsView, isRegistered, sourceRect } from '../../../lib/screenCrop.js';
import { startRectDrag } from '../../../lib/map/gestures.js';
import { isGround } from '../../../lib/map/basemap.js';
import { writtenZoom } from '../../../lib/map/view.js';
import { applyPrefs, prefs } from '../../../lib/state.svelte.js';
import { paintMarker } from '../../../lib/mapMarkers.js';

/** How long the plugin a view is filed for has for its last word: the button waits meanwhile. */
export const LAST_WORD_MS = 10_000;

/** Standard output sizes for the centred button, named by what they are for. */
export const PRESETS = [
  { id: '1200x675', label: 'Tweet 16:9', w: 1200, h: 675 },
  { id: '1080x1080', label: 'Square', w: 1080, h: 1080 },
  { id: '1200x630', label: 'OG card', w: 1200, h: 630 },
  { id: '1280x800', label: 'Wide', w: 1280, h: 800 },
  { id: 'custom', label: 'Custom', w: 0, h: 0 },
];

/** Marquee aspect lock (width / height); null drags free-form. */
export const RATIOS = [
  { id: 'free', label: 'Free', r: null },
  { id: '16:9', label: '16:9', r: 16 / 9 },
  { id: '4:3', label: '4:3', r: 4 / 3 },
  { id: '1:1', label: '1:1', r: 1 },
];

/** Below this, a drag is a slipped click rather than a box. */
const MIN_DRAG_PX = 12;

export function createCaptureState({
  api,
  notify,
  ensureCase,
  reloadCase,
  engine,
  element,
  view,
  bearing,
  marker,
  basemap,
  maxZoom,
  provenance,
  onRect,
  onArm,
  tilt = () => 0,
  reliefScale = () => 1,
  farProvider = () => null,
  layered = () => null,
  // the mode the main button starts on: an area drawn on the map, the owner's usual capture
  startMode = 'select',
}) {
  let preset = $state('1200x675');
  let customW = $state(1200);
  let customH = $state(675);
  let ratio = $state('free');
  // 1 = the view's own zoom, 2 = one zoom deeper, 'max' = the provider's deepest.
  let resolution = $state(1);
  // The button runs whichever mode was used last, so this *is* that memory. It starts on
  // Capture an area; the centred frame is one choice away in the arrow's menu.
  let mode = $state(startMode === 'center' ? 'center' : 'select'); // 'center' | 'select'
  let menuOpen = $state(false); // the mode/size/ratio/resolution popover
  let armed = $state(false); // marquee: drag a box on the map to capture it
  let busy = $state(false);
  let hiding = $state(false); // our chrome, out of the way of a tab grab
  let extGate = $state(false); // the "you need the extension" explainer
  let shotOpen = $state(false); // the paste/drop fallback dialog

  /**
   * The two ticks, the scale bar and north arrow and the layers on the map, kept
   * in settings.json rather than here.
   *
   * Every other option in this menu is answered per session — a size, a ratio,
   * a resolution are decided for the shot being taken. These two are a house
   * style: an analyst who wants a scale bar wants it on every capture, and
   * ticking it again each morning would be the feature failing. So the store
   * holds no copy of them. `prefs` is the one, filled from settings.json before
   * any tool reads it, and a click writes both at once.
   */
  async function setTick(pref, key, on) {
    const want = !!on;
    if (want === prefs[pref]) return;
    prefs[pref] = want; // the tick answers the click, not the round trip
    try {
      applyPrefs(await api.put('/api/settings/prefs', { [key]: want }));
    } catch {
      // The capture still carries what is ticked; only the remembering failed,
      // and saying so is worth one line rather than undoing their click.
      notify('That tick could not be saved, so it lasts this session only', 'warn');
    }
  }

  /**
   * What is laid over the imagery, when the capture is asked to carry it (the
   * Layers on the map tick, kept in settings like the scale bar's): null when it
   * is not, or when nothing is laid there and the imagery is all there is to take.
   * A widget basemap is grabbed from the screen, which these do not reach.
   */
  function laidNow() {
    if (!prefs.captureLayers || widget) return null;
    const laid = layered();
    return laid?.ids?.length ? laid : null;
  }

  /** The chosen output size in px. Custom is clamped to what the backend takes. */
  const size = $derived.by(() => {
    if (preset === 'custom') return [clampSize(customW), clampSize(customH)];
    const chosen = PRESETS.find((entry) => entry.id === preset);
    return [chosen.w, chosen.h];
  });

  const lock = $derived(RATIOS.find((entry) => entry.id === ratio)?.r ?? null);
  /** A widget basemap is captured from screen pixels — it has no tiles to stitch. */
  const widget = $derived(!!basemap()?.widget);
  /** View-only basemaps keep the map but not the button. A widget is *not* one:
   *  it captures the same way through the same button, from other pixels. */
  const blocked = $derived(basemap()?.capturable === false && !widget);

  /** One frame of this tab as a drawable image, through the extension. The
   *  frame is exactly the viewport, so registration is the viewport aspect
   *  check — a mismatch means browser zoom mid-flight or a foreign frame, and
   *  both are refusals. */
  async function tabFrame() {
    const dataUrl = await captureTab();
    const img = new window.Image();
    await new Promise((resolve, reject) => {
      img.onload = resolve;
      img.onerror = () => reject(new Error('unreadable frame from the extension'));
      img.src = dataUrl;
    });
    if (!isRegistered(img.naturalWidth, img.naturalHeight, window.innerWidth, window.innerHeight)) {
      throw new Error('the captured frame does not match this view. Try again');
    }
    return img;
  }

  /** Map a rect in map-container CSS px onto the captured frame and render it at
   *  exactly `outW`×`outH` (default: the native source pixels). Source pixels
   *  are usually denser than CSS px, so a requested size is a supersampled
   *  downscale rather than a blur-up. */
  async function cropFrame(img, rect, outW, outH) {
    const src = sourceRect(rect, {
      mapRect: element().getBoundingClientRect(),
      viewportWidth: window.innerWidth,
      videoWidth: img.naturalWidth,
      videoHeight: img.naturalHeight,
    });
    if (!src) {
      throw new Error(
        'the frame runs past the captured area. Resize the window or pick a smaller size'
      );
    }
    const { sx, sy, sw, sh } = src;
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(outW ?? sw);
    canvas.height = Math.round(outH ?? sh);
    const ctx = canvas.getContext('2d');
    ctx.imageSmoothingQuality = 'high';
    ctx.drawImage(img, sx, sy, sw, sh, 0, 0, canvas.width, canvas.height);
    return canvas;
  }

  /** A frame larger than the map on screen has no pixels to come from. */
  function tooBig(rect) {
    const error = new Error(
      `The ${Math.round(rect.w)}×${Math.round(rect.h)} frame is bigger than the map view. ` +
        'Pick a smaller size or enlarge the window'
    );
    error.warn = true;
    return error;
  }

  /** File a screenshot blob as a capture. `framed` records whether the
   *  coordinates are the centre of a registered crop or just the map view at
   *  filing time — the backend keeps that distinction in provenance. `quiet`
   *  leaves the saying to whoever asked (a view put in a note). */
  async function fileScreenshot(blob, framedOn, framed, { quiet = false } = {}) {
    const here = view();
    const owner = await ensureCase();
    const form = new FormData();
    form.append('image', blob, 'screenshot.png');
    form.append('lat', String(framedOn ? framedOn.lat : here.lat));
    form.append('lon', String(framedOn ? framedOn.lon : here.lon));
    form.append('zoom', String(here.zoom));
    form.append('bearing', String(bearing()));
    form.append('provider', basemap().id);
    form.append('framed', String(!!framed));
    form.append('scale_north', String(prefs.captureScaleNorth));
    const result = await api.post(`/api/cases/${owner.id}/satellite/screenshot`, form);
    await reloadCase();
    if (!quiet) {
      notify(
        framed
          ? 'Screen crop captured & filed (attribution burned in)'
          : 'Screenshot filed as a capture (attribution burned in)',
        'ok'
      );
    }
    return result;
  }

  /** The widget road's work: the tab grabbed with our chrome out of it, cropped
   *  to the frame and filed. Throws what stopped it. */
  async function grabAndFile(framedOn, rect, { quiet = false } = {}) {
    if (!frameFitsView(rect, element().getBoundingClientRect())) throw tooBig(rect);
    hiding = true;
    try {
      // let the hidden chrome actually leave the composited frame
      await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
      await new Promise((r) => setTimeout(r, 60));
      const img = await tabFrame();
      const canvas = await cropFrame(img, rect, Math.round(rect.w), Math.round(rect.h));
      const blob = await new Promise((r) => canvas.toBlob(r, 'image/png'));
      return await fileScreenshot(blob, framedOn, true, { quiet });
    } finally {
      hiding = false;
    }
  }

  /** The widget arm: grab the tab, crop it to the frame, file it. */
  async function widgetCapture(framedOn, rect) {
    if (!extensionVersion()) {
      extGate = true;
      return;
    }
    busy = true;
    try {
      await grabAndFile(framedOn, rect);
    } catch (e) {
      if (e.warn) {
        notify(e.message, 'warn', 7000);
      } else if (e.needsActivation) {
        // one-time per tab: the browser only lets the extension screenshot a tab
        // it has been invoked on (activeTab) — not an error, a step
        notify(
          'One-time step: click the Azimut Capture icon in the toolbar ' +
            '(or press Alt+Shift+A), then press Capture again',
          'warn',
          10000
        );
      } else {
        notify(`Capture failed: ${e.message}`, 'danger', 7000);
      }
    } finally {
      busy = false;
    }
  }

  /**
   * The tilted arm: a view leaning over the relief has no straight-down frame
   * to stitch, so what is filed is the picture the map drew, cropped to the
   * frame, with the tilt beside the bearing. It reads the map's own canvas,
   * so nothing of our chrome can be in it and no extension is needed.
   *
   * Only the imagery on its relief is drawn into it, as the stitched road files
   * only the imagery, unless the capture is asked to carry the layers on the map
   * (`layeredCapture`): then names, borders and the analyst's layers are each
   * credited on the image. The zoom goes with its fraction, which over relief is
   * part of the camera.
   */
  async function obliqueCapture(framedOn, rect) {
    busy = true;
    try {
      await renderAndFile(framedOn, rect);
      notify('Tilted view captured & filed', 'ok');
    } catch (e) {
      if (e.warn) notify(e.message, 'warn', e.loading ? 6000 : 7000);
      else notify(`Capture failed: ${e.message}`, 'danger', 6000);
    } finally {
      busy = false;
    }
  }

  /**
   * The capture taken with its layers: the map as drawn, imagery and all that is
   * laid on it, flat or tilted, each source credited on the picture and the layers
   * recorded with it, so it is never taken for the imagery alone. Drawn at the
   * screen's own resolution.
   */
  async function layeredCapture(framedOn, rect, laid) {
    busy = true;
    try {
      await renderAndFile(framedOn, rect, { laid });
      notify('Captured with its layers & filed', 'ok');
    } catch (e) {
      if (e.warn) notify(e.message, 'warn', e.loading ? 6000 : 7000);
      else notify(`Capture failed: ${e.message}`, 'danger', 6000);
    } finally {
      busy = false;
    }
  }

  /** The analyst's own marker on a picture of the map, where a stitched capture burns it:
   *  on the pin moved, or on the frame's middle. */
  function paintPin(ctx, framedOn, rect, scale) {
    const pin = marker();
    if (pin.style !== 'pin' && pin.style !== 'crosshair') return;
    const at = pin.at ? engine().latLngToContainerPoint(pin.at) : { x: rect.x + rect.w / 2, y: rect.y + rect.h / 2 };
    if (!Number.isFinite(at?.x) || !Number.isFinite(at?.y)) return;
    paintMarker(ctx, (at.x - rect.x) * scale, (at.y - rect.y) * scale, pin.style, { scale });
  }

  /** The tilted road's work: the map's own drawing cropped to the frame and
   *  filed. `reuse` cites a view already filed in this very state. `laid`, what is
   *  laid over the imagery (`laidNow`), takes the map as drawn, flat or tilted,
   *  rather than the imagery alone. `held` is a view asked for rather than seen
   *  (`fileView`). Throws what stopped it. */
  async function renderAndFile(framedOn, rect, { reuse = false, laid = null, held = null } = {}) {
    const stopIfRefused = () => {
      const reason = held?.refused();
      if (reason) throw new Error(reason);
    };
    stopIfRefused();
    const box = element().getBoundingClientRect();
    if (!frameFitsView(rect, box)) throw tooBig(rect);
    const pixels = provenance();
    // with its layers, the map as drawn: on the globe what it lays on the ground
    // and stands on it too, as a plate's capture takes it
    const { canvas: drawn, complete } = await engine().snapshot(laid ? { laid: true } : { keep: (id) => isGround(id) });
    if (!complete) {
      const error = new Error('The map is still loading. Capture again once it has settled');
      error.warn = true;
      error.loading = true;
      throw error;
    }
    const scale = drawn.width / box.width;
    const crop = document.createElement('canvas');
    crop.width = Math.round(rect.w * scale);
    crop.height = Math.round(rect.h * scale);
    const ctx = crop.getContext('2d');
    ctx.drawImage(drawn, rect.x * scale, rect.y * scale, crop.width, crop.height, 0, 0, crop.width, crop.height);
    if (laid) {
      // the case's marks are the page's own elements, not the map's: painted on
      laid.paint?.(ctx, { rect, scale });
      paintPin(ctx, framedOn, rect, scale);
    }
    const blob = await new Promise((resolve) => crop.toBlob(resolve, 'image/png'));
    const owner = held ? { id: held.caseId } : await ensureCase();
    const form = new FormData();
    const pitch = tilt();
    form.append('image', blob, laid ? 'layers.png' : 'tilted.png');
    form.append('lat', String(framedOn.lat));
    form.append('lon', String(framedOn.lon));
    form.append('zoom', String(writtenZoom(engine().exactZoom?.() ?? view().zoom, true)));
    form.append('bearing', String(bearing()));
    form.append('pitch', String(pitch));
    form.append('exaggeration', String(reliefScale()));
    if (laid) {
      form.append('layers', JSON.stringify(laid.ids));
      if (laid.names?.length) form.append('layer_names', JSON.stringify(laid.names));
      if (laid.credits) form.append('credits', laid.credits);
      // the heights were drawn whenever the 3D view drew, tilted or not
      if (engine().globe) form.append('relief', 'true');
      // looking straight down, a bar can state the ground the picture covers
      if (!pitch && prefs.captureScaleNorth) {
        form.append('scale_north', 'true');
        form.append('device_scale', String(scale));
      }
    }
    form.append('provider', pixels.provider);
    const far = farProvider();
    if (far) form.append('far_provider', far);
    if (engine().drewReliefFallback?.()) form.append('relief_fallback', 'true');
    // A frame centred on the view is the camera's own: its centre's height
    // goes with it, so the view opens again with the eye where it stood.
    const height = engine().centreElevation?.();
    const centred = Math.abs(rect.x + rect.w / 2 - box.width / 2) < 1 && Math.abs(rect.y + rect.h / 2 - box.height / 2) < 1;
    if (centred && Number.isFinite(height)) form.append('elevation', String(Math.round(height)));
    if (pixels.imageryDate) {
      form.append('imagery_date', pixels.imageryDate);
      form.append('imagery_exact', String(pixels.imageryExact ?? true));
    }
    if (reuse) form.append('reuse', 'true');
    // the form names the camera as it is now: still the one drawn, or nothing is filed
    stopIfRefused();
    if (held?.before) {
      const late = Symbol('late');
      const word = await Promise.race([held.before(), new Promise((resolve) => setTimeout(() => resolve(late), LAST_WORD_MS))]);
      if (word === late) throw new Error('The plugin did not answer in time, so nothing was filed');
      if (word !== true) throw new Error('It was called off meanwhile, so nothing was filed');
    }
    const result = await api.post(`/api/cases/${owner.id}/satellite/oblique`, form);
    if (!result?.reused) await reloadCase();
    return result;
  }

  /**
   * The single capture path. `framedOn` is the `{ lat, lon }` the crop is framed
   * on; `baseW`/`baseH` are its size at the current view zoom, then scaled to
   * the chosen output resolution. `rectCss` is the same frame as a rectangle in
   * map-container px — only the widget road needs it, since it crops screen
   * pixels rather than stitching tiles.
   */
  async function take(framedOn, baseW, baseH, rectCss) {
    if (busy) return;
    if (widget) return widgetCapture(framedOn, rectCss);
    const laid = laidNow();
    if (laid) return layeredCapture(framedOn, rectCss, laid);
    if (tilt() > 0) return obliqueCapture(framedOn, rectCss);
    busy = true;
    try {
      const result = await stitchAndFile(framedOn, baseW, baseH);
      notify(...stitchedWords(result));
    } catch (e) {
      notify(`Capture failed: ${e.message}`, 'danger', 6000);
    } finally {
      busy = false;
    }
  }

  /** What a stitched capture says once filed: a hole or an upscaled tile is
   *  provenance, so it is said rather than smoothed over. */
  function stitchedWords(result) {
    return [
      result.tiles_missing
        ? `Captured with ${result.tiles_missing} missing tile(s). No imagery was available there`
        : result.tiles_upscaled
          ? `Captured. ${result.tiles_upscaled} tile(s) were upscaled from a lower zoom and recorded in provenance`
          : 'Satellite crop captured & filed',
      result.tiles_missing || result.tiles_upscaled ? 'warn' : 'ok',
    ];
  }

  /** The tile road's work: the frame stitched at the chosen resolution and
   *  filed. `reuse` cites a capture already filed in this very state. Throws
   *  what stopped it. */
  async function stitchAndFile(framedOn, baseW, baseH, { reuse = false } = {}) {
    const facade = engine();
    const here = view();
    const { zoom, width, height, mult } = scaledCapture(
      baseW,
      baseH,
      resolution,
      here.zoom,
      maxZoom()
    );
    const pin = marker();
    let markerX = 0;
    let markerY = 0;
    let markerLat = framedOn.lat;
    let markerLon = framedOn.lon;
    if (pin.at) {
      markerLat = pin.at.lat;
      markerLon = pin.at.lon;
      // offset from the crop centre in container px (rotation already folded
      // in), scaled up to the output pixel size
      const middle = facade.latLngToContainerPoint(framedOn);
      const point = facade.latLngToContainerPoint(pin.at);
      markerX = Math.round((point.x - middle.x) * mult);
      markerY = Math.round((point.y - middle.y) * mult);
    }
    // The pixels' own provenance, asked of the surface that drew them.
    const pixels = provenance();
    const owner = await ensureCase();
    const result = await api.post(`/api/cases/${owner.id}/satellite/capture`, {
      lat: framedOn.lat,
      lon: framedOn.lon,
      zoom,
      width,
      height,
      provider: pixels.provider,
      bearing: bearing(),
      marker_style: pin.style,
      marker_x: markerX,
      marker_y: markerY,
      marker_lat: markerLat,
      marker_lon: markerLon,
      // the second date on a capture: when the imagery itself was acquired. A
      // pinned Sentinel-2 window is that date outright; every other provider's
      // is Esri's best-effort estimate, or nothing.
      imagery_date: pixels.imageryDate,
      imagery_exact: pixels.imageryExact ?? true,
      scale_north: prefs.captureScaleNorth,
      ...(reuse ? { reuse: true } : {}),
    });
    if (!result?.reused) await reloadCase();
    return result;
  }

  /** A note waiting for the area the analyst drags: `{ resolve, reject }`, or null. */
  let forNote = null;

  /** The note's wait ends without an area: Escape, another map mode, or Cancel. */
  function dropNote(reason) {
    const pending = forNote;
    forNote = null;
    pending?.reject(reason);
  }

  /**
   * An area of the map for a note: the marquee is armed, and the box the analyst
   * drags is filed through whichever road this basemap takes, as the Capture
   * button's box is. A view already filed in this very state is cited again
   * rather than filed twice. Resolves `{ entity, fresh, width, height }` once the
   * box is drawn; rejects with a sentence when no picture can be had, and with an
   * AbortError when the wait is called off (Escape, Cancel, another mode).
   */
  function takeForNote({ signal } = {}) {
    if (busy) return Promise.reject(new Error('A capture is already running. Try again in a moment'));
    if (blocked) return Promise.reject(new Error('This basemap is for viewing only. Switch to imagery to put it in a note'));
    if (widget && !extensionVersion()) {
      extGate = true;
      return Promise.reject(new Error('Google views are captured through the Azimut Capture extension'));
    }
    dropNote(called('Another area was asked for'));
    return new Promise((resolve, reject) => {
      const mine = { resolve, reject };
      forNote = mine;
      menuOpen = false;
      if (!armed) {
        armed = true;
        onArm();
      }
      signal?.addEventListener('abort', () => {
        if (forNote !== mine) return;
        forNote = null;
        armed = false;
        onRect(null);
        reject(called('No area was drawn'));
      }, { once: true });
    });
  }

  function called(words) {
    return Object.assign(new Error(words), { name: 'AbortError' });
  }

  /** The box drawn for a note, filed: `{ entity, fresh, width, height }`. */
  async function fileForNote(framedOn, rect) {
    busy = true;
    try {
      let result;
      const laid = laidNow();
      if (widget) result = await grabAndFile(framedOn, rect, { quiet: true });
      else if (laid || tilt() > 0) result = await renderAndFile(framedOn, rect, { reuse: true, laid });
      else {
        result = await stitchAndFile(framedOn, Math.round(rect.w), Math.round(rect.h), { reuse: true });
        const [words, kind] = stitchedWords(result);
        if (kind === 'warn') notify(words, 'warn', 6000);
      }
      if (!result?.entity?.id) throw new Error('The capture was filed, but could not be found');
      return { entity: result.entity, fresh: !result.reused, width: Math.round(rect.w), height: Math.round(rect.h) };
    } catch (e) {
      if (e.needsActivation) {
        throw new Error('One-time step: click the Azimut Capture icon in the toolbar (or press Alt+Shift+A), then try again');
      }
      throw e;
    } finally {
      busy = false;
    }
  }

  /**
   * The tilted view on screen filed as the tilted Capture files it, for a plugin
   * (`lib/plugins/capture.js`): framed on its middle at `width`×`height` CSS pixels, or
   * as much of that as the map shows, the imagery on its relief alone and no pin. A map
   * still loading is waited for again, `tries` times in all. It goes to `caseId` alone.
   * `refused()` says why the view is no longer the one asked for, before it is drawn and
   * again before it is filed, and `before()`, the last word, files nothing unless true
   * within `LAST_WORD_MS`.
   * Resolves Azimut's answer; throws what stopped it.
   */
  async function fileView({ caseId, width = 1200, height = 675, tries = 3, refused = () => null, before = null } = {}) {
    if (busy) throw new Error('A capture is already running. Try again in a moment');
    if (widget || blocked) throw new Error('This basemap cannot be captured in 3D. Pick an imagery source');
    if (!(tilt() > 0)) throw new Error('The map is not tilted');
    const box = element().getBoundingClientRect();
    const fit = Math.min(1, box.width / width, box.height / height);
    const w = Math.floor(width * fit);
    const h = Math.floor(height * fit);
    const rect = { x: (box.width - w) / 2, y: (box.height - h) / 2, w, h };
    busy = true;
    try {
      for (let left = tries; ; left -= 1) {
        try {
          return await renderAndFile(engine().camera(), rect, { held: { caseId, refused, before } });
        } catch (e) {
          if (!e.loading || left <= 1) throw e;
        }
      }
    } finally {
      busy = false;
    }
  }

  /** The centred button: the chosen preset, framed on the map centre. */
  function takeCentered() {
    const [w, h] = size;
    const box = element().getBoundingClientRect();
    return take(engine().camera(), w, h, {
      x: (box.width - w) / 2,
      y: (box.height - h) / 2,
      w,
      h,
    });
  }

  function toggleSelect() {
    armed = !armed;
    if (armed) {
      menuOpen = false;
      onArm();
    } else {
      onRect(null);
      dropNote(called('No area was drawn'));
    }
    return armed;
  }

  function finishSelect(dragged) {
    onRect(null);
    if (!dragged) return;
    const w = Math.abs(dragged.x1 - dragged.x0);
    const h = Math.abs(dragged.y1 - dragged.y0);
    if (w < MIN_DRAG_PX || h < MIN_DRAG_PX) return; // a slipped click, not a box
    // A tilted view shows sky, which holds no ground: a box whose middle is sky
    // is filed on the ground under its bottom edge, the nearest it shows.
    const middle = (dragged.x0 + dragged.x1) / 2;
    const framedOn =
      engine().containerPointToLatLng({ x: middle, y: (dragged.y0 + dragged.y1) / 2 }) ??
      engine().containerPointToLatLng({ x: middle, y: Math.max(dragged.y0, dragged.y1) });
    if (!framedOn) {
      notify('That box shows only sky. Draw it over the ground', 'warn', 6000);
      return;
    }
    armed = false; // one box per arm — re-arm to draw another
    const rect = { x: Math.min(dragged.x0, dragged.x1), y: Math.min(dragged.y0, dragged.y1), w, h };
    if (forNote) {
      // the box a note asked for goes to the note, not to a capture of its own
      const pending = forNote;
      forNote = null;
      fileForNote(framedOn, rect).then(pending.resolve, pending.reject);
      return;
    }
    take(framedOn, Math.round(w), Math.round(h), rect);
  }

  return {
    get preset() {
      return preset;
    },
    set preset(value) {
      preset = value;
    },
    get customW() {
      return customW;
    },
    set customW(value) {
      customW = value;
    },
    get customH() {
      return customH;
    },
    set customH(value) {
      customH = value;
    },
    get ratio() {
      return ratio;
    },
    set ratio(value) {
      ratio = value;
    },
    get resolution() {
      return resolution;
    },
    set resolution(value) {
      resolution = value;
    },
    // Read and written straight through to the preference, so the tick a second
    // map tab shows is the same one this tab just set.
    get scaleNorth() {
      return prefs.captureScaleNorth;
    },
    set scaleNorth(value) {
      setTick('captureScaleNorth', 'capture_scale_north', value);
    },
    /** Whether a capture carries the layers on the map, kept in settings like the scale bar's tick. */
    get layers() {
      return prefs.captureLayers;
    },
    set layers(value) {
      setTick('captureLayers', 'capture_layers', value);
    },
    get mode() {
      return mode;
    },
    set mode(value) {
      mode = value;
    },
    get menuOpen() {
      return menuOpen;
    },
    set menuOpen(value) {
      menuOpen = value;
    },
    get extGate() {
      return extGate;
    },
    set extGate(value) {
      extGate = value;
    },
    get shotOpen() {
      return shotOpen;
    },
    set shotOpen(value) {
      shotOpen = value;
    },
    get armed() {
      return armed;
    },
    get busy() {
      return busy;
    },
    /** Our chrome is hidden mid-grab, so it cannot land in the crop. */
    get hiding() {
      return hiding;
    },
    get size() {
      return size;
    },
    get lock() {
      return lock;
    },
    get widget() {
      return widget;
    },
    get blocked() {
      return blocked;
    },

    /**
     * The main button. It runs whichever mode was last used, which is what
     * `mode` remembers. A widget basemap needs the extension before any frame
     * is drawn — gate there and explain, rather than half-working.
     */
    run() {
      if (blocked || busy) return;
      if (widget && !extensionVersion()) {
        extGate = true;
        return;
      }
      if (mode === 'select') toggleSelect();
      else takeCentered();
    },

    toggleSelect,

    takeForNote,
    fileView,

    /** Put the marquee away because another map mode took the left button.
     *  Unlike `toggleSelect`, this claims nothing back: the mode arming is the
     *  one saying what else it turns off. */
    disarm() {
      dropNote(called('No area was drawn'));
      if (!armed) return;
      armed = false;
      onRect(null);
    },

    /** Left-drag on the map, while the marquee is armed. */
    startSelect(e) {
      const facade = engine();
      if (!armed || e.button !== 0 || !facade) return;
      startRectDrag(facade, e, {
        ratio: lock,
        onChange: (rect) => onRect(rect),
        onDone: finishSelect,
      });
    },

    /** The whole map view as a PNG blob, for the paste/drop dialog's preview.
     *  Null if the extension refused — that path still takes a pasted image. */
    async grabView() {
      try {
        const img = await tabFrame();
        const box = element().getBoundingClientRect();
        const canvas = await cropFrame(img, { x: 0, y: 0, w: box.width, h: box.height });
        return await new Promise((resolve) => canvas.toBlob(resolve, 'image/png'));
      } catch (e) {
        notify(
          `Screen capture unavailable (${e.message}). Paste a screenshot instead`,
          'warn',
          6000
        );
        return null;
      }
    },

    /** File what the dialog holds, at the map view rather than a registered frame. */
    async fileBlob(blob) {
      try {
        await fileScreenshot(blob, null, false);
        return true;
      } catch (e) {
        notify(`Could not file the screenshot: ${e.message}`, 'danger', 6000);
        return false;
      }
    },
  };
}
