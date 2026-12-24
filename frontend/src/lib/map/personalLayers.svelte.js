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

/**
 * One feature edited where it was pressed (`tools/satellite/LayerQuickEdit.svelte`), one at
 * a time across the maps.
 */
export const quickEdit = {
  get card() { return card; },
  /**
   * Read `row`'s layer and edit its feature `key`. `place()` is asked once it is read, and
   * takes the card pressed off its map: `{ engine, at, offset }`, or null when it closed
   * meanwhile, which edits nothing.
   */
  async open(row, key, place) {
    await quickEdit.close();
    await quickLayer.open(row);
    if (quickLayer.editor?.name !== row.name) return false;
    quickLayer.select(key);
    const spot = quickLayer.selected ? place() : null;
    if (!spot) { quickLayer.leave(); return false; }
    card = { ...spot, name: row.name, key };
    return true;
  },
  /** Save what is still typed and put the card away; settles once all of it is saved. */
  close() {
    card = null;
    quickLayer.leave();
    return quickLayer.whenSaved();
  },
};

/** One editing session follows the analyst across all four map workspaces. */
export const personalLayers = createMyLayersState({ ...shared,
  // a card being edited saves first: the editor reads the layer with it
  beginSession: async (path) => { await quickEdit.close(); return api.post(`${path}/edit`, {}); } });
export const personalPlaceDeletion = createPlaceDeletionState({ api,
  caseId: () => caseState.current?.id, notify: toast, reloadCase, ondeleted: deletedToast,
  refresh: () => personalLayers.editor ? personalLayers.refresh() : Promise.resolve() });
