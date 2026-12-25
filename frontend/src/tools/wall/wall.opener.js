/**
 * A picture of a wall in a note opens the wall it was drawn from, at the day and in the reading
 * it shows. Loaded with the note (`lib/notes/openersLoaded.js`), so it stays light.
 */
import { registerOpener } from '../../lib/notes/openers.js';
import { uiState } from '../../lib/state.svelte.js';

/** The saved wall's name, the last segment of its path less `.json`. */
export function wallName(entity) {
  const spec = entity?.attrs?.wall_spec;
  return typeof spec === 'string' ? spec.split('/').pop().replace(/\.json$/, '') : '';
}

export const wallOpener = {
  accepts: (entity) => entity?.type === 'media' && Boolean(wallName(entity)),
  open: (entity) => {
    const { wall_day: day, wall_view: view } = entity.attrs;
    uiState.openWall = { name: wallName(entity), day: day || null, view: view || null };
    uiState.tool = 'wall';
  },
};

registerOpener('wall', wallOpener);
