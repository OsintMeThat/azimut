/**
 * A source opens where it lives: a proof in Geo Proof, a page in its tab, a picture or a video
 * in the viewer over the wall. The scene holds its card only, so the item is read first.
 */
import { api } from '../api.js';
import { viewerItem } from '../fileViewer.js';
import { openEntity } from '../navigate.js';

/** What the press says, by what the source is. */
const OPENS = {
  proof: 'Open the proof', note: 'Open the note', 'social-post': 'Open the post', publication: 'Open the document',
  bookmark: 'Open the page', capture: 'Look at it', media: 'Look at it', claim: 'Open the statement', person: 'Open Details',
};
export const opensAs = (source) => OPENS[source?.type] ?? 'Open it';

/** Open it; a file the viewer can draw is handed to `view` instead, over the wall. */
export async function openSource(caseId, source, { view = null } = {}) {
  const { entity } = await api.get(`/api/cases/${encodeURIComponent(caseId)}/entities/${encodeURIComponent(source.id)}/chain`);
  const item = view && viewerItem(entity, entity.attrs?.thumb ?? null);
  if (item) return view(item);
  return openEntity(entity, true);
}
