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

const { personalLayers, quickEdit, quickLayer } = await import('./personalLayers.svelte.js');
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
