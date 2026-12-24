// @vitest-environment happy-dom
/**
 * A feature edited on its card: the layer is read with no session of its own, each edit is
 * dated to the day the map shows, and the layer's editor opens on what the card saved.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

const mocks = vi.hoisted(() => ({
  api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), put: vi.fn(), del: vi.fn() },
  layers: { rows: [], edited: vi.fn(), toggle: vi.fn(), setTime: vi.fn(), time: vi.fn(() => ({ at: '2026-03-04' })) },
}));
vi.mock('../api.js', () => ({ api: mocks.api }));
vi.mock('./addedLayersState.svelte.js', () => ({ addedLayers: mocks.layers }));

const { personalLayers, quickEdit, quickLayer, refreshLayer } = await import('./personalLayers.svelte.js');
const { caseState, uiState } = await import('../state.svelte.js');

const ROW = { name: 'front', title: 'Front', editable: true, enabled: true };
const pin = (key, properties = {}) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [2, 48] }, properties: { key, name: key, ...properties } });
const PATH = '/api/cases/case/map-layers/front';
const spot = () => ({ engine: 'map', at: [2, 48], offset: 22 });
let row, features;

beforeEach(async () => {
  await quickEdit.close();
  personalLayers.close();
  vi.clearAllMocks();
  caseState.current = { id: 'case', name: 'Case' };
  uiState.toasts.splice(0);
  row = { ...ROW };
  features = [pin('a'), pin('b')];
  mocks.api.get.mockImplementation(async () => ({ layer: row, document: { features }, groups: [], icons: {} }));
  mocks.api.post.mockImplementation(async (path) => path.endsWith('/edit')
    ? { layer: row, document: { features }, groups: [], checkpoint: 'c' } : { layer: row, document: { features } });
  mocks.api.patch.mockImplementation(async (path, body) => {
    const key = path.split('/').at(-1);
    const { at, ...changes } = body;
    features = features.map((one) => (one.properties.key === key ? { ...one, properties: { ...one.properties, ...changes } } : one));
    return { layer: { ...row, sha256: 'new' }, marker: features.find((one) => one.properties.key === key) };
  });
});

describe('a feature edited on its card', () => {
  it('reads the layer without opening its editor, and takes the card that was pressed', async () => {
    const place = vi.fn(spot);
    expect(await quickEdit.open(ROW, 'a', place)).toBe(true);
    expect(mocks.api.get).toHaveBeenCalledWith(`${PATH}/edit`);
    expect(mocks.api.post).not.toHaveBeenCalled();
    expect(quickEdit.card).toEqual({ engine: 'map', at: [2, 48], offset: 22, name: 'front', key: 'a' });
    expect(quickLayer.selected.properties.key).toBe('a');
    expect(personalLayers.editor).toBeNull();
  });

  it('edits nothing when the card closed meanwhile, or the feature is gone', async () => {
    expect(await quickEdit.open(ROW, 'a', () => null)).toBe(false);
    expect([quickEdit.card, quickLayer.editor]).toEqual([null, null]);
    const place = vi.fn(spot);
    expect(await quickEdit.open(ROW, 'gone', place)).toBe(false);
    expect(place).not.toHaveBeenCalled();
  });

  it('says why a layer could not be read', async () => {
    mocks.api.get.mockRejectedValueOnce(new Error('This layer is gone'));
    expect(await quickEdit.open(ROW, 'a', spot)).toBe(false);
    expect(uiState.toasts.map((toast) => toast.message)).toContain('This layer is gone');
    expect(quickEdit.card).toBeNull();
  });

  it('leaves a layer followed over time on the day shown, and dates its edits there', async () => {
    row = { ...ROW, track: { on: true, precision: 'day', zone: 'UTC' } };
    await quickEdit.open(ROW, 'a', spot);
    expect(mocks.layers.setTime).not.toHaveBeenCalled();
    quickLayer.setStatus('destroyed');
    await quickLayer.whenSaved();
    expect(mocks.api.post).toHaveBeenCalledWith(`${PATH}/selection`, { keys: ['a'], changes: { status: 'destroyed' }, at: '2026-03-04' });
  });

  it('gives the edits of one card one moment, on a layer dated to the minute', async () => {
    vi.useFakeTimers({ now: new Date('2026-03-04T10:00:00Z'), toFake: ['Date'] });
    try {
      // the store answers with the minute it is, as long as nobody moved the cursor
      mocks.layers.time.mockImplementation(() => ({ at: new Date().toISOString().slice(0, 16) + 'Z', chosen: false }));
      row = { ...ROW, track: { on: true, precision: 'time', zone: 'UTC' } };
      await quickEdit.open(ROW, 'a', spot);
      quickLayer.setStatus('damaged');
      vi.setSystemTime(new Date('2026-03-04T10:07:00Z'));
      quickLayer.setStatus('destroyed');
      await quickLayer.whenSaved();
      const moments = mocks.api.post.mock.calls.map(([, body]) => body.at);
      expect(moments[0]).toMatch(/^2026-03-04T10:00/);
      expect(moments[1]).toBe(moments[0]);
    } finally {
      vi.useRealTimers();
      mocks.layers.time.mockReset().mockReturnValue({ at: '2026-03-04' });
    }
  });

  it('closes on words still typed without a red word of its own', async () => {
    await quickEdit.open(ROW, 'a', spot);
    quickLayer.form.name = 'Gate';
    // leaving the field and closing the card come from one press of Escape
    const saving = quickLayer.saveForm();
    await quickEdit.close();
    await saving;
    expect(features[0].properties.name).toBe('Gate');
    expect(uiState.toasts.filter((toast) => toast.kind === 'danger')).toEqual([]);
  });

  it('never puts refused words over newer ones when they are tried again', async () => {
    await quickEdit.open(ROW, 'a', spot);
    Object.assign(quickLayer.form, { name: 'First', description: 'By the road' });
    mocks.api.patch.mockRejectedValueOnce(new Error('The disk is full'));
    await quickEdit.close();
    await quickLayer.whenSaved();
    const toast = uiState.toasts.find((one) => one.action);
    features = [pin('a', { name: 'Second' }), pin('b')];
    toast.action.onClick();
    await quickLayer.whenSaved();
    expect(mocks.api.patch).toHaveBeenLastCalledWith(`${PATH}/markers/a`, { description: 'By the road' });
  });

  it('leaves the switches of the Map alone', async () => {
    mocks.layers.rows = [{ ...ROW, enabled: false }];
    await quickEdit.open(ROW, 'a', spot);
    expect(mocks.layers.toggle).not.toHaveBeenCalled();
    await quickEdit.close();
    await personalLayers.open(ROW);
    expect(mocks.layers.toggle).toHaveBeenCalledOnce();
    mocks.layers.rows = [];
  });

  it('opens once when pressed twice while the layer is read, on the last press', async () => {
    const answers = [];
    mocks.api.get.mockImplementation(() => new Promise((resolve) => { answers.push(() => resolve({ layer: row, document: { features }, groups: [], icons: {} })); }));
    const first = quickEdit.open(ROW, 'a', spot);
    await vi.waitFor(() => expect(answers).toHaveLength(1));
    const second = quickEdit.open(ROW, 'b', spot);
    await vi.waitFor(() => expect(answers).toHaveLength(2));
    answers.forEach((answer) => answer());
    expect(await Promise.all([first, second])).toEqual([false, true]);
    expect(quickEdit.card.key).toBe('b');
    expect(quickLayer.selected.properties.key).toBe('b');
  });

  it('opens nothing once something else closed it while the layer was read', async () => {
    let answer;
    mocks.api.get.mockImplementation(() => new Promise((resolve) => { answer = () => resolve({ layer: row, document: { features }, groups: [], icons: {} }); }));
    const opening = quickEdit.open(ROW, 'a', spot);
    await vi.waitFor(() => expect(answer).toBeTypeOf('function'));
    quickEdit.close();
    answer();
    expect(await opening).toBe(false);
    expect([quickEdit.card, quickLayer.editor]).toEqual([null, null]);
  });

  it('undoes its own change, never what a program added to the layer meanwhile', async () => {
    await quickEdit.open(ROW, 'a', spot);
    const was = features[0];
    features = [{ ...was, properties: { ...was.properties, status: 'damaged' } }, features[1], pin('scout')];
    mocks.api.post.mockImplementationOnce(async () => ({ layer: row, document: { features }, groups: [{ id: 'theirs', name: 'Theirs' }],
      changed: { was: [was], now: ['a'], groups: [{ id: 'theirs', name: 'Theirs' }] } }));
    quickLayer.setStatus('damaged');
    await quickLayer.whenSaved();
    expect(quickLayer.features.map((one) => one.properties.key)).toEqual(['a', 'b', 'scout']);
    quickLayer.undo();
    await quickLayer.whenSaved();
    expect(mocks.api.post).toHaveBeenLastCalledWith(`${PATH}/revert`, { put: [was], drop: [] });
  });

  it('is read again when something else writes to its layer', async () => {
    await quickEdit.open(ROW, 'a', spot);
    features = [pin('a', { name: 'Renamed by a program' }), pin('b')];
    await refreshLayer('other');
    expect(quickLayer.form.name).toBe('a');
    await refreshLayer('front');
    expect(quickLayer.form.name).toBe('Renamed by a program');
  });

  it('offers again the words the layer refused as it closed', async () => {
    await quickEdit.open(ROW, 'a', spot);
    quickLayer.form.description = 'Seen from the road';
    mocks.api.patch.mockRejectedValueOnce(new Error('The disk is full'));
    await quickEdit.close();
    const toast = uiState.toasts.find((one) => one.action);
    expect(toast.message).toBe('What you typed in “a” is not saved');
    toast.action.onClick();
    await quickLayer.whenSaved();
    expect(mocks.api.patch).toHaveBeenLastCalledWith(`${PATH}/markers/a`, { description: 'Seen from the road' });
    expect(features[0].properties.description).toBe('Seen from the road');
  });

  it('saves what is still typed as it closes', async () => {
    await quickEdit.open(ROW, 'a', spot);
    quickLayer.form.name = 'Gate';
    await quickEdit.close();
    expect(mocks.api.patch).toHaveBeenCalledWith(`${PATH}/markers/a`, { name: 'Gate' });
    expect(mocks.layers.edited).toHaveBeenCalledWith('case', expect.objectContaining({ sha256: 'new' }));
    expect(quickEdit.card).toBeNull();
    // no session was opened, so none is finished
    expect(mocks.api.post).not.toHaveBeenCalled();
  });

  it('moves to the next feature pressed once the last one is saved', async () => {
    await quickEdit.open(ROW, 'a', spot);
    quickLayer.form.name = 'Gate';
    await quickEdit.open(ROW, 'b', spot);
    expect(mocks.api.patch.mock.invocationCallOrder[0]).toBeLessThan(mocks.api.get.mock.invocationCallOrder.at(-1));
    expect(quickEdit.card.key).toBe('b');
    expect(quickLayer.form.name).toBe('b');
  });

  it('is saved and put away before the layer opens in its editor', async () => {
    await quickEdit.open(ROW, 'a', spot);
    quickLayer.form.name = 'Gate';
    let saved;
    mocks.api.patch.mockImplementationOnce(() => new Promise((resolve) => { saved = () => resolve({ layer: row, marker: pin('a', { name: 'Gate' }) }); }));
    const opening = personalLayers.open(ROW);
    await vi.waitFor(() => expect(saved).toBeTypeOf('function'));
    expect(quickEdit.card).toBeNull();
    expect(mocks.api.post).not.toHaveBeenCalled();
    saved();
    await opening;
    expect(mocks.api.post).toHaveBeenCalledWith(`${PATH}/edit`, {});
    expect(personalLayers.editor.name).toBe('front');
  });
});
