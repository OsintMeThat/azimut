import { api } from '../api.js';
import { caseState, reloadCase, toast } from '../state.svelte.js';
import { addedLayers } from './addedLayersState.svelte.js';
import { createMyLayersState } from '../../tools/satellite/state/myLayers.svelte.js';
import { createPlaceDeletionState } from '../../tools/satellite/state/placeDeletion.svelte.js';
import { deletedToast } from '../trash.js';

const shared = { api, layers: addedLayers, caseId: () => caseState.current?.id, notify: toast, reloadCase };

/** The session behind the one card being edited on a map: the layer's editor stays shut. */
export const quickLayer = createMyLayersState({ ...shared, quiet: true });

/** The card itself, `{ engine, name, key, at, offset }`: each map draws the one opened on it. */
let card = $state.raw(null);
/** Counts the presses, so one that was still reading its layer gives way to the next. */
let asked = 0;

/** Save what is still typed and put the card away; settles once all of it is saved. */
function shut() {
  card = null;
  quickLayer.leave();
  return quickLayer.whenSaved();
}

/**
 * One feature edited where it was pressed (`tools/satellite/LayerQuickEdit.svelte`), one at
 * a time across the maps.
 */
export const quickEdit = {
  get card() { return card; },
  /**
   * Read `row`'s layer and edit its feature `key`. `place()` is asked once it is read, and
   * takes the card pressed off its map: `{ engine, at, offset }`, or null when it closed
   * meanwhile, which edits nothing. Pressed again before that, the last press counts.
   */
  async open(row, key, place) {
    const turn = ++asked;
    await shut();
    if (turn !== asked) return false;
    await quickLayer.open(row);
    if (turn !== asked || quickLayer.editor?.name !== row.name) return false;
    quickLayer.select(key);
    const spot = quickLayer.selected ? place() : null;
    if (!spot) { quickLayer.leave(); return false; }
    card = { ...spot, name: row.name, key };
    return true;
  },
  close() {
    asked += 1;
    return shut();
  },
};

/** One editing session follows the analyst across all four map workspaces. */
export const personalLayers = createMyLayersState({ ...shared,
  // a card being edited saves first: the editor reads the layer with it
  beginSession: async (path) => { await quickEdit.close(); return api.post(`${path}/edit`, {}); } });
export const personalPlaceDeletion = createPlaceDeletionState({ api,
  caseId: () => caseState.current?.id, notify: toast, reloadCase, ondeleted: deletedToast,
  refresh: () => refreshLayer() });

/**
 * Read a layer again where it is being edited, after something else wrote to it: the
 * editor and the card. With no name, whichever layers they hold.
 */
export function refreshLayer(name = null) {
  return Promise.all([personalLayers, quickLayer]
    .filter((session) => session.editor && (name === null || session.editor.name === name)).map((session) => session.refresh()));
}
