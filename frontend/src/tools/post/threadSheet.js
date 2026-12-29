/**
 * A video thread's recap pictures, drawn in the browser and filed in the case's Media so
 * the thread's first post carries them like any picture: copied, downloaded, or attached
 * by the extension. The contact sheet is drawn from its places' saved pictures
 * (`lib/proofSheet.js`, `POST /scenes/sheet`); the recap map is drawn whole when the
 * thread needs its picture (`lib/recapMap.js`, `POST /scenes/map`), and so is the same
 * map as a short video, for an analyst who asked for it (`lib/recapAnimation.js`, `POST
 * /scenes/animation`). The same picture filed again is the file already there.
 */
import { api } from '../../lib/api.js';
import { loadImage } from '../../lib/composer.js';
import { myLogoUrl } from '../../lib/myLogo.js';
import { plateExport } from '../../lib/plate/exportRun.svelte.js';
import { buildProofSheet } from '../../lib/proofSheet.js';
import { defaultProofTemplate } from '../../lib/proofTemplates.js';
import { footageLoader } from '../../lib/recap/footage.js';
import { loadType } from '../../lib/recap/type.js';
import { buildRecapMap, hasAppTile, loadAppTile, mapKind, recapPlaces, recapTowns } from '../../lib/recapMap.js';
import { prefs, templatesState } from '../../lib/state.svelte.js';

/** Draw and file the sheet of `slides`, made from `video`. Answers its case path. */
export async function fileThreadSheet(caseId, { video, slides = [] }, { build = buildProofSheet, post = api.post } = {}) {
  const blob = await build(slides, { caseId });
  const form = new FormData();
  form.append('video', video);
  form.append('image', blob, 'contact-sheet.jpg');
  const answer = await post(`/api/cases/${encodeURIComponent(caseId)}/scenes/sheet`, form);
  if (typeof answer?.path !== 'string' || !answer.path) throw new Error('the sheet was not filed');
  return answer.path;
}

/** File the recap map drawn of `video`'s places. Answers its case path. */
export async function fileRecapMap(caseId, { video, blob }, { post = api.post } = {}) {
  const form = new FormData();
  form.append('video', video);
  form.append('image', blob, 'recap-map.jpg');
  const answer = await post(`/api/cases/${encodeURIComponent(caseId)}/scenes/map`, form);
  if (typeof answer?.path !== 'string' || !answer.path) throw new Error('the map was not filed');
  return answer.path;
}

/**
 * What signs a recap map as it stands now: the analyst's default proof style, their logo
 * and their handle, and the imagery catalogue for its credit. The type is loaded first.
 */
export async function recapSigning({ get = api.get, logo = () => loadImage(myLogoUrl()) } = {}) {
  const [providers, picture] = await Promise.all([get('/api/satellite/providers').catch(() => []), logo().catch(() => null), loadType()]);
  return {
    providers: Array.isArray(providers) ? providers : [],
    logo: picture,
    style: defaultProofTemplate(templatesState.proof, prefs.proofTemplate)?.data ?? null,
    handle: prefs.signatureHandle ?? '',
  };
}

/**
 * Draw the recap map of `slides` whole with these `options` (`recapMap.mapOptions`), its
 * ground's tiles asked of the app, its scenes' pictures read from the case, and file it as
 * made from `video`. Answers its case path. Throws when it cannot be drawn whole: no map
 * for these places, or a tile that did not come, which would leave a hole in the picture.
 * A scene whose picture does not come keeps its place on the map, and towns that cannot be
 * read are left out.
 */
export async function makeRecapMap(caseId, { video, slides, options }, {
  build = buildRecapMap, post = api.post, get = api.get, loadTile = loadAppTile, hasTile = hasAppTile, signing = recapSigning,
  loadPicture = footageLoader(caseId, video),
} = {}) {
  const places = recapPlaces(slides);
  if (!mapKind(places, options)) throw new Error('these places have no map');
  const [signed, towns] = await Promise.all([signing(), recapTowns(places, get).catch(() => null)]);
  const { blob, missing, asked } = await build(places, options, { ...signed, towns, loadPicture, loadTile, hasTile });
  if (missing) throw new Error(`${missing} of its ${asked} tiles did not load`);
  return fileRecapMap(caseId, { video, blob }, { post });
}

/** What a computer with no ffmpeg reads: the app's own words for a Map plate's video. */
const NO_FFMPEG = 'making a video needs ffmpeg; the release binaries bring it, a pip install needs it on PATH';

/** File the animation whose pictures were sent under `staged`, made from `video`. Answers its case path. */
async function fileAnimation(caseId, { video, staged, beats, signal }, post) {
  const form = new FormData();
  form.append('video', video);
  form.append('staged', staged);
  form.append('beats', JSON.stringify(beats));
  const answer = await post(`/api/cases/${encodeURIComponent(caseId)}/scenes/animation`, form, signal ? { signal } : undefined);
  if (typeof answer?.path !== 'string' || !answer.path) throw new Error('the video was not filed');
  return answer.path;
}

/**
 * Make the recap map of `slides` move (`lib/recapAnimation.js`) and file it as made from
 * `video`, which runs `seconds`. Answers its case path.
 *
 * `say(words, done, total)` is told what it is doing, and `signal` stops it: nothing is
 * filed then, and the pictures sent so far are let go. One at a time on the machine: a
 * Map plate being exported is waited for. Throws, in words the composer can show, where
 * the still it stands for would be refused, with no ffmpeg, or when the video cannot be read.
 */
export async function makeRecapAnimation(caseId, { video, slides, options, seconds = null }, { say = () => {}, signal = undefined } = {}, {
  animate = null, post = api.post, get = api.get, del = api.del, loadTile = loadAppTile, hasTile = hasAppTile, signing = recapSigning,
  loadPicture = footageLoader(caseId, video), pause = () => new Promise((resolve) => setTimeout(resolve, 500)),
} = {}) {
  const check = () => { if (signal?.aborted) throw new DOMException('the animation was stopped', 'AbortError'); };
  const places = recapPlaces(slides);
  if (!mapKind(places, options)) throw new Error('these places have no map');
  const ffmpeg = await get('/api/settings/ffmpeg').catch(() => null);
  if (ffmpeg?.available === false) throw new Error(NO_FFMPEG);
  while (plateExport.running) {
    say('Waiting for the Map plate export…');
    await pause();
    check();
  }
  const [{ animateRecapMap }, { stagedPictures }] = await Promise.all([
    animate ? { animateRecapMap: animate } : import('../../lib/recapAnimation.js'), import('../../lib/plate/exportPlate.js'),
  ]);
  const [signed, towns] = await Promise.all([signing(), recapTowns(places, get).catch(() => null)]);
  check();
  const pictures = stagedPictures(caseId, { signal, post, del });
  try {
    const { beats } = await animateRecapMap(places, options, {
      ...signed, towns, loadPicture, loadTile, hasTile, pictures, caseId, video, length: seconds, say, check,
    });
    return await pictures.finish({ video, beats }, fileAnimation);
  } catch (error) {
    pictures.drop();
    throw error;
  }
}
