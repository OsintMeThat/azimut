/**
 * A wall as a picture in a note: its page filed as a PNG of the case, which remembers the wall,
 * the day and the reading it shows, so that the note opens the wall there (`wall.opener.js`).
 */
import { api } from '../api.js';
import { readingOffer } from '../notes/readingFigure.js';
import { plateToPng, pngBlob } from '../plateExport.js';
import { reloadCase } from '../state.svelte.js';
import { isoOf } from './day.js';

/** The same drawing is the same picture: a second press cites the one filed before. */
async function keyOf(text) {
  const sum = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return [...new Uint8Array(sum)].map((byte) => byte.toString(16).padStart(2, '0')).join('');
}

/** The wall a picture is of, taken before it is drawn: another may be open by the time it is. */
export function shownNow(wall) {
  const { caseId, name, spec } = wall.state;
  return { caseId, name, day: isoOf(wall.day), view: spec.view, here: wall.mark() };
}

/** File `page` (`wallPicture`) with the wall it was drawn from (`shownNow`). Answers the note's `keep`. */
export async function fileWall({ wall, page, signal, of = shownNow(wall), post = api.post, toPng = plateToPng, reload = reloadCase }) {
  const { caseId, name, day, view, here } = of;
  const png = pngBlob(await toPng(page.svg, { width: page.width, height: page.height }));
  const key = await keyOf(page.svg);
  // the picture names the wall as it is saved: what was moved a moment ago is saved first
  if (here()) await wall.retrySave();
  const form = new FormData();
  form.append('frame', png, 'wall.png');
  for (const [field, value] of Object.entries({ filename: page.filename, day, view, key, reuse: 'true' })) form.append(field, value);
  const filed = await post(`/api/cases/${encodeURIComponent(caseId)}/walls/${encodeURIComponent(name)}/figure`, form, signal ? { signal } : undefined);
  // the note finds the picture among the case's files, and this one is new
  await reload();
  return { entity: { id: filed.entity }, label: page.title, fresh: !filed.reused, width: page.width, height: page.height };
}

/** The wall offered to a pinned note. `draw()` answers its page, asked when it is put. */
export function wallFigure({ wall, draw, ...how }) {
  return readingOffer({
    label: 'This wall as a picture',
    hint: 'Its picture at the day it is read, which opens the wall there',
    keep: async ({ signal }) => {
      const of = shownNow(wall);
      return fileWall({ wall, of, page: await draw(), signal, ...how });
    },
  });
}
