// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

const made = vi.hoisted(() => []);
vi.mock('../../lib/map/addedLayer.js', () => ({
  createAddedLayer: vi.fn((engine, options) => {
    const layer = { options, set: vi.fn(async () => {}), filter: vi.fn(), destroy: vi.fn(), interactive: vi.fn(),
      floor: () => null, takeCard: vi.fn(() => ({ at: [2, 48], offset: 22 })), stackUnder: vi.fn(), hide: vi.fn(), hideNames: vi.fn(), reveal: vi.fn(), feature: vi.fn(), drawn: vi.fn(async () => {}) };
    made.push(layer);
    return layer;
  }),
}));
// the editor every map shares, reduced to what a map reads off it and tells it
const editor = vi.hoisted(() => ({ claim: null, landed: null }));
// the card edited in place, and the session behind it with one feature picked
const quick = vi.hoisted(() => ({ open: null, close: null }));
const session = vi.hoisted(() => ({}));
vi.mock('../../lib/map/personalLayers.svelte.js', () => ({ personalLayers: editor, quickEdit: quick, quickLayer: session }));
const cards = vi.hoisted(() => []);
vi.mock('../../lib/map/mapCard.js', () => ({ openMapCard: vi.fn((map, options) => {
  const card = { map, ...options, move: vi.fn(), remove: vi.fn(() => options.element.remove()) };
  document.body.append(options.element);
  cards.push(card);
  return card;
}) }));
import AddedLayersOverlay from './AddedLayersOverlay.svelte';

let landings = $state.raw([]);
let dragging = $state.raw(null);
let edited = $state.raw(null);
let sketch = $state.raw(null);
let naming = $state.raw(null);
Object.defineProperties(editor, { landings: { get: () => landings }, dragging: { get: () => dragging }, editor: { get: () => edited },
  sketch: { get: () => sketch }, naming: { get: () => naming } });
let card = $state.raw(null);
Object.defineProperty(quick, 'card', { get: () => card });
quick.open = vi.fn();
quick.close = vi.fn(async () => { card = null; });
const FEATURE = { type: 'Feature', geometry: { type: 'Point', coordinates: [2, 48] }, properties: { key: 'k', name: 'Gate', group: 'g' } };
const form = $state({ name: 'Gate', description: '', colour: '#0072b2', symbol: 'pin', group: 'g', date: '', bearing: '', links: [], provenance: '', confidence: '' });
Object.assign(session, { editor: { name: 'front', title: 'Front' }, features: [FEATURE], selected: FEATURE, selection: ['k'], groups: [], icons: {},
  form, formChanged: false, loading: false, pending: 0, canUndo: false, cursor: null, undo: vi.fn(), saveForm: vi.fn(), draft: {} });
editor.claim = vi.fn((landing) => { landing.claimed = true; });
editor.landed = vi.fn();

let held = null;
afterEach(() => { if (held) unmount(held); held = null; made.length = 0; cards.length = 0; card = null; landings = []; dragging = null; edited = null; sketch = null; naming = null; vi.clearAllMocks(); });
const settle = async () => { for (let i = 0; i < 10; i += 1) await Promise.resolve(); flushSync(); };

describe('the layers drawn on a map', () => {
  it('redraws an edited layer in place, and builds it again only when what it is built for changes', async () => {
    const props = $state({ layers: [{ name: 'front', title: 'Front', editable: true, sha256: 'a', hidden: [], categories: [] }] });
    const engine = { impl: { once: (event, run) => run() } };
    const drawing = vi.fn(async () => ({ type: 'FeatureCollection', features: [] }));
    held = mount(AddedLayersOverlay, { target: document.body, props: {
      engine, caseId: 'case', drawing, get layers() { return props.layers; } } });
    await settle();
    expect(made).toHaveLength(1);
    expect(made[0].options.history).toBe(false);
    // an edit: new bytes, same layer
    props.layers = [{ ...props.layers[0], sha256: 'b' }];
    await settle();
    expect(made).toHaveLength(1);
    expect(made[0].destroy).not.toHaveBeenCalled();
    expect(made[0].set).toHaveBeenCalledTimes(2);
    expect(drawing).toHaveBeenCalledTimes(2);
    // switched to tracked: the past needs engine layers of its own
    props.layers = [{ ...props.layers[0], sha256: 'c', track: { on: true } }];
    await settle();
    expect(made).toHaveLength(2);
    expect(made[0].destroy).toHaveBeenCalled();
    expect(made[1].options.history).toBe(true);
  });

  it('opens no card on the layer being edited, whose clicks pick in the editor, and gives them back after', async () => {
    const rows = [{ name: 'front', title: 'Front', editable: true, sha256: 'a', hidden: [], categories: [] },
      { name: 'other', title: 'Other', editable: true, sha256: 'b', hidden: [], categories: [] }];
    held = mount(AddedLayersOverlay, { target: document.body, props: {
      engine: { impl: { once: (event, run) => run() } }, caseId: 'case', drawing: vi.fn(async () => ({ type: 'FeatureCollection', features: [] })), layers: rows } });
    await settle();
    const [front, other] = made;
    expect(front.interactive).toHaveBeenLastCalledWith(true);
    edited = { name: 'front' }; await settle();
    expect(front.interactive).toHaveBeenLastCalledWith(false);
    expect(other.interactive).toHaveBeenLastCalledWith(true);
    edited = null; await settle();
    expect(front.interactive).toHaveBeenLastCalledWith(true);
  });

  describe('a card edited in place', () => {
    const rows = [{ name: 'front', title: 'Front', editable: true, sha256: 'a', hidden: [], categories: [] },
      { name: 'theirs', title: 'Theirs', editable: false, sha256: 'b', hidden: [], categories: [] }];
    async function shown(extra = {}) {
      const engine = { impl: { once: (event, run) => run() } };
      const props = $state({ layers: rows, interactive: true });
      const calls = { onedit: vi.fn(), onremovefeature: vi.fn(), oncopyfeature: vi.fn() };
      held = mount(AddedLayersOverlay, { target: document.body, props: { engine, caseId: 'case', ...calls, ...extra,
        drawing: vi.fn(async () => ({ type: 'FeatureCollection', features: [] })),
        get layers() { return props.layers; }, get interactive() { return props.interactive; } } });
      await settle();
      return { engine, props, ...calls };
    }
    const control = (root, name) => [...root.querySelectorAll('button')].find((one) => (one.getAttribute('aria-label') ?? one.textContent.trim()) === name);
    const pressed = (layer, properties) => layer.options.card(properties, { lat: 48, lon: 2 }, FEATURE.geometry);

    it('turns the card pressed into the feature sheet, only for a layer of the analyst\'s own', async () => {
      const { engine, onedit } = await shown();
      expect(control(pressed(made[1], { name: 'Post', index: 0 }), 'Edit feature')).toBeUndefined();
      const edit = control(pressed(made[0], { name: 'Gate', key: 'k' }), 'Edit feature');
      expect(edit.textContent).toBe('Edit');
      edit.click();
      expect(onedit).not.toHaveBeenCalled();
      const [row, key, place] = quick.open.mock.calls[0];
      expect([row.name, key]).toEqual(['front', 'k']);
      expect(place()).toEqual({ engine, at: [2, 48], offset: 22 });
      expect(made[0].takeCard).toHaveBeenCalledWith('k');
      made[0].takeCard.mockReturnValueOnce(null);
      expect(place()).toBeNull();
    });

    it('shows on the map it was pressed on alone, and follows the marker', async () => {
      const { engine } = await shown();
      card = { engine: { impl: {} }, name: 'front', key: 'k', at: [2, 48], offset: 22 };
      await settle();
      expect(cards).toHaveLength(0);
      card = { engine, name: 'front', key: 'k', at: [2, 48], offset: 22 };
      await settle();
      expect(cards).toHaveLength(1);
      expect(cards[0]).toMatchObject({ map: engine.impl, at: [2, 48], offset: 22 });
      expect(cards[0].move).toHaveBeenCalledWith([2, 48]);
      const sheet = cards[0].element;
      expect(sheet.querySelector('[aria-label="Feature name"]').value).toBe('Gate');
      // its day in plain sight, and nothing that closes the sheet alone
      expect(sheet.querySelector('.day-row').textContent).toContain('Day');
      expect(sheet.querySelector('[aria-label="Clear the selection"]')).toBeNull();
      expect(sheet.querySelector('.saved').textContent).toBe('Saved in Front');
    });

    it('says when what it holds is not saved', async () => {
      const { engine } = await shown();
      session.formChanged = true;
      card = { engine, name: 'front', key: 'k', at: [2, 48], offset: 22 };
      await settle();
      expect(cards[0].element.querySelector('.saved').textContent).toBe('Not saved yet');
      session.formChanged = false;
    });

    it('takes the keyboard as it opens, leaves the field typed in on Escape, and hands the keyboard to the map', async () => {
      const { engine } = await shown();
      const canvas = document.createElement('canvas');
      canvas.tabIndex = 0;
      document.body.append(canvas);
      engine.impl.getCanvas = () => canvas;
      card = { engine, name: 'front', key: 'k', at: [2, 48], offset: 22 };
      await settle();
      const sheet = cards[0].element;
      expect(document.activeElement).toBe(sheet);
      const name = sheet.querySelector('[aria-label="Feature name"]');
      const left = vi.fn();
      name.addEventListener('blur', left);
      name.focus();
      name.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
      expect(left).toHaveBeenCalledBefore(quick.close);
      await settle();
      expect(document.activeElement).toBe(canvas);
      canvas.remove();
    });

    it('closes on Escape, on a press elsewhere on the map, with a tool in hand and with its layer', async () => {
      const { engine, props } = await shown();
      const open = async () => { card = { engine, name: 'front', key: 'k', at: [2, 48], offset: 22 }; await settle(); quick.close.mockClear(); };
      await open();
      cards.at(-1).element.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
      expect(quick.close).toHaveBeenCalledOnce();
      await open();
      cards.at(-1).onclose();
      expect(quick.close).toHaveBeenCalledOnce();
      await open();
      props.interactive = false; await settle();
      expect(quick.close).toHaveBeenCalled();
      props.interactive = true; await settle();
      await open();
      props.layers = [rows[1]]; await settle();
      expect(quick.close).toHaveBeenCalled();
      expect(cards.at(-1).remove).toHaveBeenCalled();
    });

    it('hands over to the layer\'s editor, or takes the feature out, once the card is saved', async () => {
      const { engine, onedit, onremovefeature } = await shown();
      card = { engine, name: 'front', key: 'k', at: [2, 48], offset: 22 };
      await settle();
      control(cards[0].element, 'Open the layer').click();
      expect(onedit).not.toHaveBeenCalled();
      await settle();
      expect(quick.close).toHaveBeenCalledBefore(onedit);
      expect(onedit).toHaveBeenCalledWith(expect.objectContaining({ name: 'front' }), 'k');
      card = { engine, name: 'front', key: 'k', at: [2, 48], offset: 22 };
      await settle();
      control(cards[1].element, 'Feature actions').click(); await settle();
      [...document.querySelectorAll('.float-menu .fm-item')].find((one) => one.textContent.includes('Remove from the layer')).click();
      await settle();
      expect(onremovefeature).toHaveBeenCalledWith(expect.objectContaining({ name: 'front' }), 'k');
    });
  });

  describe('an edit let go on the map', () => {
    const pin = (lon) => ({ type: 'FeatureCollection', features: [{ type: 'Feature', geometry: { type: 'Point', coordinates: [lon, 48] }, properties: { key: 'k', index: 0 } }] });
    const where = (call) => call[0].features[0].geometry.coordinates;
    async function drawn(read = pin(2)) {
      const props = $state({ layers: [{ name: 'front', title: 'Front', editable: true, sha256: 'a', hidden: [], categories: [] }] });
      const drawing = vi.fn(async () => read);
      held = mount(AddedLayersOverlay, { target: document.body, props: {
        engine: { impl: { once: (event, run) => run() } }, caseId: 'case', drawing, get layers() { return props.layers; } } });
      await settle();
      return { props, drawing, layer: made[0] };
    }

    it('holds a carried name off its layer alone, and lets it back with the data that writes it where it landed', async () => {
      const { layer } = await drawn();
      expect(made[0].options.id).toBe('front');
      naming = { name: 'front', key: 'k' };
      await settle();
      expect(layer.hideNames).toHaveBeenLastCalledWith(['k']);
      expect(layer.hide).not.toHaveBeenCalledWith(['k']);
      const landing = { name: 'front', keys: ['k'], properties: { label_at: [3, 48] }, saved: false, sha: null };
      layer.hideNames.mockClear();
      landings = [landing]; naming = { ...naming, landing };
      await settle();
      expect(layer.set.mock.calls.at(-1)[0].features[0].properties.label_at).toEqual([3, 48]);
      expect(layer.set.mock.calls.at(-1)[1].heldNames).toEqual([]);
      // the copy waits for the data, never shown back where it was meanwhile
      expect(layer.hideNames).not.toHaveBeenCalled();
      expect(editor.landed).toHaveBeenCalledWith(landing);
    });

    it('is drawn where it landed at once, the dragged copies going once it is on screen', async () => {
      const { layer } = await drawn();
      dragging = { name: 'front', keys: ['k'], offset: [1, 0] };
      await settle();
      expect(layer.hide).toHaveBeenLastCalledWith(['k']);
      const landing = { name: 'front', keys: ['k'], offset: [1, 0], saved: false, sha: null };
      landings = [landing]; dragging = { ...dragging, landing };
      await settle();
      expect(where(layer.set.mock.calls.at(-1))).toEqual([3, 48]);
      // let back with the data that puts it there, never before it
      expect(layer.set.mock.calls.at(-1)[1].held).toEqual([]);
      expect(layer.hide).toHaveBeenLastCalledWith(['k']);
      expect(editor.claim).toHaveBeenCalledWith(landing);
      expect(layer.drawn).toHaveBeenCalled();
      expect(editor.landed).toHaveBeenCalledWith(landing);
    });

    it('stops drawing a saved one once a read of the layer holds it, never moving it twice', async () => {
      const { props, drawing, layer } = await drawn();
      const landing = { name: 'front', keys: ['k'], offset: [1, 0], saved: false, sha: null };
      landings = [landing];
      await settle();
      drawing.mockResolvedValue(pin(3));
      landing.saved = true; landing.sha = 'b';
      props.layers = [{ ...props.layers[0], sha256: 'b' }];
      await settle();
      landings = [];
      await settle();
      expect(where(layer.set.mock.calls.at(-1))).toEqual([3, 48]);
    });

    it('goes back when the layer refuses it, or saves it without changing anything', async () => {
      const { layer } = await drawn();
      const refused = { name: 'front', keys: ['k'], offset: [1, 0], saved: false, sha: null };
      landings = [refused];
      await settle();
      landings = [];
      await settle();
      expect(where(layer.set.mock.calls.at(-1))).toEqual([2, 48]);
      const same = { name: 'front', keys: ['k'], offset: [0, 0], properties: { bearing: 90 }, saved: false, sha: null };
      landings = [same];
      await settle();
      expect(layer.set.mock.calls.at(-1)[0].features[0].properties.bearing).toBe(90);
      // the layer as this map read it: the save changed nothing it does not already draw
      same.saved = true; same.sha = 'a';
      landings = [];
      await settle();
      expect(layer.set.mock.calls.at(-1)[0].features[0].properties.bearing).toBeUndefined();
    });

    it('keeps an area being reshaped off the map, and brings it back where it landed, never at its old shape', async () => {
      const { layer } = await drawn();
      edited = { name: 'front' };
      sketch = { key: 'k', type: 'Polygon' };
      await settle();
      expect(layer.hide).toHaveBeenLastCalledWith(['k']);
      const shape = { type: 'Polygon', coordinates: [[[0, 0], [1, 0], [1, 1], [0, 0]]] };
      const landing = { name: 'front', keys: ['k'], geometry: shape, saved: false, sha: null };
      layer.hide.mockClear();
      landings = [landing]; dragging = { name: 'front', keys: ['k'], offset: null, landing }; sketch = null;
      await settle();
      expect(layer.hide).not.toHaveBeenCalled();
      expect(layer.set.mock.calls.at(-1)[0].features[0].geometry).toBe(shape);
      expect(layer.set.mock.calls.at(-1)[1].held).toEqual([]);
      expect(editor.landed).toHaveBeenCalledWith(landing);
    });

    it('draws a pin or a shape just added at once, until a read of the layer holds it', async () => {
      const { props, drawing, layer } = await drawn();
      const added = { type: 'Feature', geometry: { type: 'Point', coordinates: [5, 48] }, properties: { key: '$new-1' } };
      const landing = { name: 'front', keys: [], feature: added, saved: false, sha: null };
      landings = [landing];
      await settle();
      expect(layer.set.mock.calls.at(-1)[0].features.map((one) => one.properties.key)).toEqual(['k', '$new-1']);
      landing.saved = true; landing.sha = 'b';
      const read = pin(2); read.features.push({ ...added, properties: { key: 'm1', index: 1 } });
      drawing.mockResolvedValue(read);
      props.layers = [{ ...props.layers[0], sha256: 'b' }];
      landings = [];
      await settle();
      expect(layer.set.mock.calls.at(-1)[0].features.map((one) => one.properties.key)).toEqual(['k', 'm1']);
    });

    it('lets the dragged copies go when the map goes', async () => {
      await drawn();
      const landing = { name: 'front', keys: ['k'], offset: [1, 0], saved: false, sha: null };
      landings = [landing];
      await settle();
      editor.landed.mockClear();
      unmount(held); held = null;
      expect(editor.landed).toHaveBeenCalledWith(landing);
    });
  });
});
