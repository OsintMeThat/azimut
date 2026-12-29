// @vitest-environment happy-dom
/**
 * A video thread in Post, actually mounted: offered only for a video of two proofs or
 * more, from New post, the home's series card and Geo Proof's strip; laid out in the
 * order picked, its contact sheet on the recap, the clip or the link offered when the
 * video is too long for the platform, saved as a draft and handed to the extension
 * like any thread.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

vi.mock('konva', () => ({ default: {} }));

const { api } = vi.hoisted(() => ({
  api: { get: vi.fn(), put: vi.fn(async () => ({})), post: vi.fn(), del: vi.fn(async () => ({})) },
}));
vi.mock('../lib/api.js', () => ({ api }));

const bridge = vi.hoisted(() => ({ installed: null, handOffPost: null }));
vi.mock('../lib/extBridge.js', () => ({
  extensionVersion: () => bridge.installed,
  extensionOutdated: () => false,
  handOffPost: (...args) => bridge.handOffPost(...args),
  onPostLinkCaught: () => () => {},
  onPostHandoffReport: () => () => {},
}));

// the sheet and the map are drawn by the browser's canvas, which happy-dom has not: what is
// asked of them, and their filing, are the subject here
const sheets = vi.hoisted(() => ({ file: null, make: null, preview: null, film: null }));
vi.mock('./post/threadSheet.js', () => ({
  fileThreadSheet: (...args) => sheets.file(...args),
  makeRecapMap: (...args) => sheets.make(...args),
  makeRecapAnimation: (...args) => sheets.film(...args),
}));
vi.mock('../lib/recapMap.js', async (original) => ({
  ...(await original()),
  recapMapPreview: (...args) => sheets.preview(...args),
}));

const { caseState, prefs, templatesState, uiState } = await import('../lib/state.svelte.js');
const { default: PostComposer } = await import('./PostComposer.svelte');
const { EXTENSION_WINDOW_KEY } = await import('./post/extensionWindow.js');
const { VIDEO_THREAD_STARTERS } = await import('../lib/post.js');
const { recapKey, recapPlaces } = await import('../lib/recapMap.js');
const { videoSlides } = await import('../lib/videoThread.js');
const { sheetKey } = await import('../lib/proofSheet.js');

const CASE = { id: 'case-1', folders: [], entities: [] };
const VIDEO = 'media/convoy.mp4';
const SHEET = 'media/Convoy on the coast road contact sheet.jpg';
const MAP = 'media/Convoy on the coast road recap map.jpg';
const FILM = 'media/Convoy on the coast road animated map.mp4';
const CLIP = 'media/Convoy on the coast road 0m00s–0m07s.mp4';
const SOURCE = 'https://x.com/example/status/1';

const slideRow = (name, title, slide, extra = {}) => ({
  name, title, updated_at: '2026-11-08T10:00:00Z', png: `proofs/${name}.png`, thumb: null,
  video: VIDEO, video_title: 'Convoy on the coast road', slide, slides: 3, order: slide - 1, ...extra,
});
const sceneRow = (proof, title, moments, coords, extra = {}) => ({
  kind: 'proof', proof, proof_id: `e_${proof}`, title, moments, at: [], png: `proofs/${proof}.png`, state: 'proved',
  points: [{ lat: Number(coords.split(', ')[0]), lon: Number(coords.split(', ')[1]), coords, label: '' }],
  description: null, when: null, when_zone: null, ...extra,
});
const SCENES = {
  video: VIDEO,
  scenes: [
    sceneRow('bridge', 'Road bridge', [{ start: 0, end: 7 }], '48.850000, 2.350000', {
      description: 'The convoy crosses the road bridge south of the port',
      clip: { path: CLIP, start: 0, end: 7, size: 2_100_000, title: 'Convoy 0m00s–0m07s' },
    }),
    sceneRow('gate', 'Port gate', [{ start: 15, end: null }], '48.860000, 2.360000'),
    sceneRow('village', 'Hilltop village', [], '48.870000, 2.370000', { at: [40] }),
  ],
};
const MEDIA = [
  { path: VIDEO, kind: 'video', title: 'Convoy on the coast road', size: 48_000_000, source: { type: 'download', url: SOURCE, webpage_url: SOURCE } },
  { path: 'media/lone.mp4', kind: 'video', title: 'Lone clip', size: 1_000_000, source: { type: 'upload' } },
];
// a thread opens with no title: the analyst gives one, or its line drops
const RECAP = '1. [0:00–0:07] - 48.850000, 2.350000\n2. [0:15] - 48.860000, 2.360000\n3. 48.870000, 2.370000\n\n@GeoConfirmed';
const PLACES = [
  'The convoy crosses the road bridge south of the port\n[0:00–0:07]\n\n48.850000, 2.350000',
  'Port gate\n[0:15]\n\n48.860000, 2.360000',
  'Hilltop village\n\n48.870000, 2.370000',
];

let target;
let app;
let lists;

function answer(path) {
  if (path === `/api/cases/${CASE.id}`) return CASE;
  if (path.endsWith('/drafts')) return lists.drafts;
  if (path.endsWith('/proofs')) return lists.proofs;
  if (path.endsWith('/media')) return MEDIA;
  if (path.includes('/scenes?video=')) return lists.scenes[decodeURIComponent(path.split('video=')[1])] ?? { video: null, scenes: [] };
  if (path.includes('/inspect/probe')) return { kind: 'video', duration: lists.seconds };
  const draft = /\/drafts\/(.+)$/.exec(path);
  if (draft) return lists.saved[decodeURIComponent(draft[1])];
  if (path.includes('/entities/lookup')) return { entity: { id: 'e1', type: 'proof' } };
  if (path.includes('/entities')) return { items: [], next: null };
  return [];
}

const settle = async () => {
  for (let i = 0; i < 8; i += 1) await new Promise((resolve) => setTimeout(resolve, 0));
  flushSync();
};
const saved = async () => {
  await new Promise((resolve) => setTimeout(resolve, 850));
  await settle();
};
/** What a map of the video's places is made of for these choices, as a draft keeps it. */
const keyOf = (options) => recapKey(recapPlaces(videoSlides(lists.scenes[VIDEO]).slides), options);
/** What a proofs sheet of the video's proofs is made of as they stand, as a draft keeps it. */
const sheetKeyNow = () => sheetKey(videoSlides(lists.scenes[VIDEO]).slides);
/** The places as Geo Proof leaves them once `edit(row)` changed them, `rows` of them added. */
const caseMoves = (edit, rows = []) => {
  lists.scenes[VIDEO] = { ...SCENES, scenes: [...lists.scenes[VIDEO].scenes.map((row) => ({ ...row, ...edit(row) })), ...rows] };
};
const draftWrites = () => api.post.mock.calls.filter(([path]) => path.endsWith('/drafts'));
const mountPost = async () => {
  target = document.createElement('div');
  document.body.append(target);
  app = mount(PostComposer, { target });
  flushSync();
  await settle();
};
const home = () => target.querySelector('[data-testid="post-home"]');
const button = (root, name) => [...root.querySelectorAll('button')].find((b) => b.textContent.replace(/\s+/g, ' ').trim() === name);
const dialog = (name) => document.querySelector(`[role="dialog"][aria-label="${name}"]`);
const panel = () => target.querySelector('[data-testid="video-thread"]');
const posts = () => [...target.querySelectorAll('.tweet-block')].map((block) => ({
  num: block.querySelector('.tweet-num').textContent.trim(),
  label: block.querySelector('.tweet-head .label').textContent.trim(),
  text: block.querySelector('textarea')?.value ?? '',
}));
const toasts = () => uiState.toasts.map((t) => t.message);
const titleField = () => panel().querySelector('.vt-field input');
const recapPicture = () => panel().querySelector('[data-testid="recap-picture"]');
/** Recap first's picture: the proofs sheet, filed as the thread's recap carries it. */
async function pickSheet() {
  button(recapPicture(), 'Proofs sheet').click();
  await settle();
}
/** The recap map waiting on post 1 to be made, or null once one is made for the choices. */
const pendingMap = () => target.querySelector('[data-testid="recap-map-pending"]');
/** The proofs sheet waiting on its post to be made again, or null while the one it has is of the proofs as they are. */
const pendingSheet = () => target.querySelector('[data-testid="recap-sheet-pending"]');
const recapPicturePath = () => target.querySelector('.first-pics img')?.getAttribute('src') ?? null;
/** Copy all, from the bottom of the thread: the words copied, then the map made if it is to make. */
async function copyAll() {
  button(target, 'Copy all').click();
  await settle();
}
function clipboard() {
  const writeText = vi.fn(async () => {});
  vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } });
  return writeText;
}
function typeTitle(text) {
  titleField().value = text;
  titleField().dispatchEvent(new Event('input', { bubbles: true }));
  flushSync();
}

/** New post → Video thread → this video. */
async function startFromGallery(title = 'Convoy on the coast road') {
  await mountPost();
  button(home(), 'New post').click();
  await settle();
  [...dialog('New post').querySelectorAll('.np-card')][1].click();
  await settle();
  const row = [...dialog('Video thread').querySelectorAll('.vp-row')].find((one) => one.textContent.includes(title));
  row.click();
  await settle();
}

beforeEach(() => {
  vi.clearAllMocks();
  lists = {
    drafts: [],
    proofs: [
      slideRow('bridge', 'Road bridge', 1), slideRow('gate', 'Port gate', 2), slideRow('village', 'Hilltop village', 3),
      slideRow('lone', 'Lone place', 1, { video: 'media/lone.mp4', video_title: 'Lone clip', slides: 1 }),
    ],
    saved: {},
    scenes: { [VIDEO]: SCENES, 'media/lone.mp4': { video: 'media/lone.mp4', scenes: [sceneRow('lone', 'Lone place', [], '1.0, 2.0')] } },
    seconds: 95,
  };
  api.get.mockImplementation(async (path) => answer(path));
  api.post.mockImplementation(async (path, body) => {
    if (path.endsWith('/drafts')) return { name: body.title, title: body.title, draft: `.drafts/${body.title}.json` };
    return {};
  });
  sheets.file = vi.fn(async () => SHEET);
  sheets.make = vi.fn(async () => MAP);
  sheets.film = vi.fn(async () => FILM);
  sheets.preview = vi.fn(async () => ({ url: 'blob:preview', missing: 0, revoke: vi.fn() }));
  bridge.installed = null;
  bridge.handOffPost = vi.fn(async () => true);
  prefs.postTemplate = '';
  prefs.postKindTemplates = {};
  prefs.postMention = '@GeoConfirmed';
  prefs.postTarget = 'x';
  prefs.postPrefill = true;
  templatesState.post = [];
  templatesState.proof = [];
  prefs.proofTemplate = '';
  prefs.signatureHandle = '';
  uiState.toasts.splice(0);
  uiState.tool = 'post';
  uiState.postProof = null;
  uiState.postStart = null;
  caseState.current = CASE;
  localStorage.setItem(EXTENSION_WINDOW_KEY, 'not-now');
  vi.stubGlobal('open', vi.fn());
});

afterEach(() => {
  if (app) unmount(app);
  target?.remove();
  app = null;
  document.querySelectorAll('.overlay').forEach((node) => node.remove());
  caseState.current = null;
  uiState.tool = 'overview';
  uiState.postStart = null;
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe('where a thread is offered', () => {
  it('New post → Video thread lists only the videos with two proofs or more', async () => {
    await mountPost();
    button(home(), 'New post').click();
    await settle();
    [...dialog('New post').querySelectorAll('.np-card')][1].click();
    await settle();
    const rows = [...dialog('Video thread').querySelectorAll('.vp-row')].map((row) => row.textContent.replace(/\s+/g, ' ').trim());
    expect(rows).toEqual(['Convoy on the coast road 3 proofs']);
  });

  it('says so when no video has two proofs', async () => {
    lists.proofs = lists.proofs.slice(2);
    await mountPost();
    button(home(), 'New post').click();
    await settle();
    [...dialog('New post').querySelectorAll('.np-card')][1].click();
    await settle();
    expect(dialog('Video thread').querySelectorAll('.vp-row')).toHaveLength(0);
    expect(dialog('Video thread').textContent).toContain('No video has two proofs to post yet');
  });

  it('the home\'s series card offers it for two proofs or more, and keeps each proof one press away', async () => {
    await mountPost();
    const series = [...home().querySelectorAll('.ph-video')];
    expect(series.map((one) => one.querySelector('h5').textContent)).toEqual(['Convoy on the coast road', 'Lone clip']);
    expect(button(series[0], 'Video thread')).toBeTruthy();
    expect(series[0].querySelectorAll('.ph-chip')).toHaveLength(3);
    // a video of one proof: its proof waits, and no thread is offered
    expect(button(series[1], 'Video thread')).toBeUndefined();
    expect(series[1].querySelectorAll('.ph-chip')).toHaveLength(1);

    button(series[0], 'Video thread').click();
    await settle();
    expect(target.querySelector('.kind-chip').textContent.trim()).toBe('Video thread');
    expect(posts()[0].text).toBe(RECAP);
  });

  it('a video that turns out to hold fewer than two proofs to post is no thread', async () => {
    await mountPost();
    uiState.postStart = { kind: 'video', media: ['media/lone.mp4'], about: null };
    await settle();
    expect(toasts()).toContain('This video has fewer than two proofs to post. Each one can go out as a geolocation.');
    expect(target.querySelector('[data-testid="video-thread"]')).toBeNull();
    expect(draftWrites()).toHaveLength(0);
  });
});

describe('Recap first, as it opens', () => {
  it('lays out the places on a map, the video with its link, then a post per place', async () => {
    await startFromGallery();
    // named after neither the video nor a place: no name until the analyst gives one
    expect(target.querySelector('.title-input').value).toBe('');
    expect(panel().querySelector('.vt-title').textContent).toBe('Convoy on the coast road');
    expect(panel().querySelector('.vt-said').textContent.trim()).toBe('3 places');
    expect(panel().querySelector('.vt-order.on .vt-order-name').textContent).toBe('Recap first');
    expect(posts()).toEqual([
      { num: '1', label: 'Recap', text: RECAP },
      { num: '2', label: 'Video', text: `Source: ${SOURCE}` },
      { num: '3', label: 'Road bridge', text: PLACES[0] },
      { num: '4', label: 'Port gate', text: PLACES[1] },
      { num: '5', label: 'Hilltop village', text: PLACES[2] },
    ]);
    // places that stand apart: the map, previewed, made once the thread needs it; no sheet filed meanwhile
    expect(recapPicture().querySelector('[role="radio"][aria-checked="true"]').textContent).toBe('Map');
    expect(sheets.file).not.toHaveBeenCalled();
    expect(button(recapPicture(), 'Make the map')).toBeUndefined();
    expect(recapPicturePath()).toBeNull();
    expect(pendingMap().textContent.replace(/\s+/g, ' ').trim()).toBe('Recap map Download');
    expect(sheets.make).not.toHaveBeenCalled();
    // the recap's own Copy: its words, then its map
    const writeText = clipboard();
    button(target.querySelector('.tweet-block'), 'Copy').click();
    await settle();
    expect(writeText).toHaveBeenCalledWith(RECAP);
    expect(sheets.make).toHaveBeenCalledTimes(1);
    expect(sheets.make).toHaveBeenCalledWith(CASE.id, {
      video: VIDEO, slides: expect.any(Array), options: { background: 'satellite', scenes: false, line: false, signature: false, mark: false },
    });
    expect(recapPicturePath()).toContain(encodeURIComponent('recap map'));
    expect(pendingMap()).toBeNull();
    // its tiles were asked on that press: the preview shows them too
    expect(typeof sheets.preview.mock.calls.at(-1)[2].loadTile).toBe('function');
    // the fields a geolocation asks for are the places' own here
    for (const id of ['#pc-desc', '#pc-coords', '#pc-place', '#pc-date']) expect(target.querySelector(id), id).toBeNull();
    expect(target.querySelector('#pc-mention').value).toBe('@GeoConfirmed');
    expect(target.querySelector('#pc-source').value).toBe(SOURCE);
  });

  it('files the proofs sheet for the recap once it is picked', async () => {
    await startFromGallery();
    await pickSheet();
    // the sheet is filed for the recap, from the places in clip order
    expect(sheets.file).toHaveBeenCalledTimes(1);
    const [caseId, asked] = sheets.file.mock.calls[0];
    expect(caseId).toBe(CASE.id);
    expect(asked.video).toBe(VIDEO);
    expect(asked.slides.map((one) => one.name)).toEqual(['bridge', 'gate', 'village']);
    expect(target.querySelector('.first-pics img').getAttribute('src')).toContain(encodeURIComponent('contact sheet'));
  });

  it('saves itself as a video thread, each post carrying its files', async () => {
    await startFromGallery();
    clipboard();
    await copyAll();
    expect(sheets.make).toHaveBeenCalledTimes(1);
    await saved();
    const state = draftWrites().at(-1)[1].state;
    expect(state).toMatchObject({
      kind: 'video', video: VIDEO, order: ['recap', 'video', 'places'], first: 'recap', recap: 'map', map: MAP, mediaEnabled: false,
      mapOptions: { background: 'satellite', line: false, signature: false, mark: false },
      firstMedia: [MAP], firstMediaType: 'images', tweet1: RECAP,
      posts: VIDEO_THREAD_STARTERS[0].posts.map((one) => ({ ...one })),
    });
    expect(state.extraTweets.map((one) => [one.key, one.mediaType, one.mediaPaths])).toEqual([
      ['video', 'video', [VIDEO]],
      ['place:bridge', 'images', ['proofs/bridge.png']],
      ['place:gate', 'images', ['proofs/gate.png']],
      ['place:village', 'images', ['proofs/village.png']],
    ]);
    expect('clip' in state || 'link' in state || 'sheet' in state).toBe(false);
  });

  it('hands the whole thread to the extension, each post with its files', async () => {
    bridge.installed = '0.3.4';
    await startFromGallery();
    await pickSheet();
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText: vi.fn(async () => {}) } });
    target.querySelector('[data-guide="post.publish"]').click();
    await settle();
    const [message] = bridge.handOffPost.mock.calls[0];
    expect(message.posts).toEqual([
      { text: RECAP, files: [SHEET] },
      { text: `Source: ${SOURCE}`, files: [VIDEO] },
      { text: PLACES[0], files: ['proofs/bridge.png'] },
      { text: PLACES[1], files: ['proofs/gate.png'] },
      { text: PLACES[2], files: ['proofs/village.png'] },
    ]);
    expect(message.draft).toBe(draftWrites().at(-1)[1].title);
  });

  it('opens again as it was saved', async () => {
    lists.drafts = [{ name: 'Convoy', title: 'Convoy', target: 'x', kind: 'video', video: VIDEO, posts: 3 }];
    lists.saved = { Convoy: { title: 'Convoy', state: {
      kind: 'video', video: VIDEO, order: 'proof', first: 'place:bridge', posts: VIDEO_THREAD_STARTERS[2].posts,
      body: VIDEO_THREAD_STARTERS[2].body, mention: '@GeoConfirmed', source: SOURCE, target: 'bluesky',
      tweet1: 'My own words', tweet1Edited: true, firstMedia: ['proofs/bridge.png'], firstMediaType: 'images',
      mediaEnabled: false, mediaType: 'none',
      extraTweets: [
        { text: 'The video', mediaPaths: [VIDEO], mediaType: 'video', isMediaTweet: true, mediaTextIncludesPrefix: true, key: 'video' },
        { text: PLACES[1], mediaPaths: ['proofs/gate.png'], mediaType: 'images', isMediaTweet: true, mediaTextIncludesPrefix: true, key: 'place:gate' },
      ],
    } } };
    await mountPost();
    home().querySelector('.ph-open').click();
    await settle();
    expect(posts().map((p) => [p.num, p.label, p.text])).toEqual([
      ['1', 'Road bridge', 'My own words'], ['2', 'Video', 'The video'], ['3', 'Port gate', PLACES[1]],
    ]);
    expect(panel().querySelector('.vt-order.on .vt-order-name').textContent).toBe('Proof first');
    // opening writes nothing
    await saved();
    expect(draftWrites()).toHaveLength(0);
  });
});

describe('the thread\'s title', () => {
  it('is empty until the analyst gives one, never the video\'s name, and its line comes and goes with it', async () => {
    await startFromGallery();
    expect(titleField().value).toBe('');
    expect(titleField().placeholder).toMatch(/^Optional/);
    expect(posts()[0].text).toBe(RECAP);
    typeTitle('Convoy at dawn');
    expect(posts()[0].text).toBe(`Convoy at dawn\n\n${RECAP}`);
    await saved();
    expect(draftWrites().at(-1)[1].state.title).toBe('Convoy at dawn');
    // cleared, its line drops again
    typeTitle('');
    expect(posts()[0].text).toBe(RECAP);
    await saved();
    expect(draftWrites().at(-1)[1].state.title).toBe('');
  });

  it('a thread saved before it had one says the video\'s title, as it did', async () => {
    lists.drafts = [{ name: 'Convoy', title: 'Convoy', target: 'x', kind: 'video', video: VIDEO, posts: 2 }];
    lists.saved = { Convoy: { title: 'Convoy', state: {
      kind: 'video', video: VIDEO, order: 'video', first: 'video', posts: VIDEO_THREAD_STARTERS[1].posts,
      body: VIDEO_THREAD_STARTERS[1].body, mention: '@GeoConfirmed', source: SOURCE, target: 'x',
      tweet1: `Convoy on the coast road\n\n@GeoConfirmed\n\nSource: ${SOURCE}`, tweet1Edited: false,
      firstMedia: [VIDEO], firstMediaType: 'video', mediaEnabled: false, mediaType: 'none',
      extraTweets: [{ text: PLACES[1], mediaPaths: ['proofs/gate.png'], mediaType: 'images', isMediaTweet: true, mediaTextIncludesPrefix: true, key: 'place:gate' }],
    } } };
    await mountPost();
    home().querySelector('.ph-open').click();
    await settle();
    expect(titleField().value).toBe('Convoy on the coast road');
    expect(posts()[0].text).toBe(`Convoy on the coast road\n\n@GeoConfirmed\n\nSource: ${SOURCE}`);
    await saved();
    expect(draftWrites()).toHaveLength(0);
  });

  it('prints on no picture: the sheet and the map are asked for with the places alone', async () => {
    await startFromGallery();
    typeTitle('Convoy at dawn');
    clipboard();
    await copyAll();
    const [, map] = sheets.make.mock.calls[0];
    expect(Object.keys(map).sort()).toEqual(['options', 'slides', 'video']);
    expect(map.slides.map((one) => one.name)).toEqual(['bridge', 'gate', 'village']);
    expect(JSON.stringify(map.options)).not.toContain('Convoy at dawn');
    await pickSheet();
    const [, asked] = sheets.file.mock.calls[0];
    expect(Object.keys(asked).sort()).toEqual(['slides', 'video']);
  });
});

describe('the order', () => {
  it('changes where each post goes and keeps the words written on one', async () => {
    await startFromGallery();
    const gate = [...target.querySelectorAll('.tweet-block textarea')][3];
    gate.value = 'The gate, as I say it';
    gate.dispatchEvent(new Event('input', { bubbles: true }));
    flushSync();
    button(panel(), 'Video first The video, then a post per place').click();
    await settle();
    expect(posts().map((p) => p.label)).toEqual(['Video', 'Road bridge', 'Port gate', 'Hilltop village']);
    expect(posts()[0].text).toBe(`@GeoConfirmed\n\nSource: ${SOURCE}`);
    expect(posts()[2].text).toBe('The gate, as I say it');
    button(panel(), 'All in one One post with the places and their pictures').click();
    await settle();
    expect(posts()).toHaveLength(1);
    expect(posts()[0].text).toBe(`${RECAP}\n\nSource: ${SOURCE}`);
    // back where it started: the recap's words, and the place's as written
    button(panel(), 'Recap first The places on a map or the proofs sheet, then the video, then a post per place').click();
    await settle();
    expect(posts().map((p) => p.text)).toEqual([RECAP, `Source: ${SOURCE}`, PLACES[0], 'The gate, as I say it', PLACES[2]]);
  });

  it('offers a template\'s own order beside the four, and comes back to it with its words', async () => {
    templatesState.post = [{ id: 'po_own', name: 'Desk thread', data: {
      kind: 'video', order: ['recap', 'places', 'video'], body: '#scenes\n\nSource: #source', mediaEnabled: false,
      posts: [{ role: 'video', body: 'The full video' }, { role: 'place', body: '#timecode' }],
    } }];
    prefs.postKindTemplates = { video: 'po_own' };
    await startFromGallery();
    // the source on top, the video at the very end
    expect(posts().map((p) => p.label)).toEqual(['Recap', 'Road bridge', 'Port gate', 'Hilltop village', 'Video']);
    expect(posts()[0].text).toContain(`Source: ${SOURCE}`);
    expect(posts().at(-1).text).toBe('The full video');
    const own = panel().querySelector('.vt-order.on');
    expect(own.querySelector('.vt-order-name').textContent).toBe('Your order');
    expect(own.querySelector('.vt-order-words').textContent).toBe('The recap, then a post per place, then the video');
    button(panel(), 'Video first The video, then a post per place').click();
    await settle();
    expect(posts().map((p) => p.label)).toEqual(['Video', 'Road bridge', 'Port gate', 'Hilltop village']);
    button(panel(), 'Your order The recap, then a post per place, then the video').click();
    await settle();
    expect(posts().map((p) => p.label)).toEqual(['Recap', 'Road bridge', 'Port gate', 'Hilltop village', 'Video']);
    expect(posts()[0].text).toContain(`Source: ${SOURCE}`);
    expect(posts().at(-1).text).toBe('The full video');
    await saved();
    expect(draftWrites().at(-1)[1].state.order).toEqual(['recap', 'places', 'video']);
  });

  it('starts on the kind\'s default template, its order and its words', async () => {
    templatesState.post = [{ id: 'po_v', name: 'Desk thread', data: {
      kind: 'video', order: 'video', body: '#scenes', mention: '@Desk', mediaEnabled: false, extraTweets: [{ text: 'Follow for more' }],
      posts: [{ role: 'video', body: '#video by #mention' }, { role: 'place', body: '#timecode' }],
    } }];
    prefs.postKindTemplates = { video: 'po_v' };
    await startFromGallery();
    typeTitle('Convoy on the coast road');
    expect(posts().map((p) => p.text)).toEqual([
      'Convoy on the coast road by @Desk', '[0:00–0:07]', '[0:15]', '', 'Follow for more',
    ]);
  });
});

describe('the recap map', () => {
  const radios = (name) => [...recapPicture().querySelectorAll(`[role="radiogroup"][aria-label="${name}"] [role="radio"]`)];
  const lastPreview = () => sheets.preview.mock.calls.at(-1);
  const check = (name) => [...recapPicture().querySelectorAll('label.rm-check')].find((one) => one.textContent.trim() === name).querySelector('input');

  it('is previewed on a plain ground, no tile asked for, until the analyst asks for the map', async () => {
    const fetchSpy = vi.fn(async () => new Response(new Blob()));
    vi.stubGlobal('fetch', fetchSpy);
    await startFromGallery();
    expect(sheets.preview).toHaveBeenCalled();
    const [places, options, deps] = lastPreview();
    // numbered as #scenes numbers them
    expect(places.map((one) => [one.number, one.name])).toEqual([[1, 'bridge'], [2, 'gate'], [3, 'village']]);
    expect(options).toEqual({ background: 'satellite', scenes: false, line: false, signature: false, mark: false });
    expect([deps.loadTile, deps.hasTile]).toEqual([null, null]);
    // its towns are the app's own: read with no press
    expect(api.get.mock.calls.some(([path]) => path.startsWith('/api/geo/towns?'))).toBe(true);
    expect(fetchSpy.mock.calls.some(([url]) => String(url).includes('/api/tiles'))).toBe(false);
    expect(recapPicture().querySelector('.rm-preview img').getAttribute('src')).toBe('blob:preview');

    button(recapPicture(), 'Show the map').click();
    await settle();
    expect(typeof lastPreview()[2].loadTile).toBe('function');
    expect(button(recapPicture(), 'Show the map')).toBeUndefined();
  });

  it('redraws the preview as a choice changes, files nothing for it, and makes the map again only for choices it was not made for', async () => {
    await startFromGallery();
    clipboard();
    await copyAll();
    expect(sheets.make).toHaveBeenCalledTimes(1);
    expect(posts()[0].text).toBe(RECAP);
    expect(recapPicturePath()).not.toBeNull();
    check('Line in video order').click();
    await settle();
    expect(lastPreview()[1]).toMatchObject({ line: true, background: 'satellite' });
    // the map on the recap was another: it waits to be made again, and nothing is filed for a choice
    expect(recapPicturePath()).toBeNull();
    expect(pendingMap()).not.toBeNull();
    expect(sheets.make).toHaveBeenCalledTimes(1);
    await saved();
    expect(draftWrites().at(-1)[1].state).toMatchObject({ firstMedia: [], map: MAP, mapKey: keyOf({}), mapOptions: { line: true } });
    // the choices it was made for again: the same map, nothing made
    check('Line in video order').click();
    await settle();
    expect(recapPicturePath()).toContain(encodeURIComponent('recap map'));
    await copyAll();
    expect(sheets.make).toHaveBeenCalledTimes(1);
    check('Line in video order').click();
    radios('Background').find((one) => one.textContent === 'Map').click();
    await settle();
    expect(lastPreview()[1]).toMatchObject({ line: true, background: 'map' });
    // picking a ground is a press for the map
    expect(typeof lastPreview()[2].loadTile).toBe('function');
    expect(sheets.make).toHaveBeenCalledTimes(1);
    // Download makes it for these choices, then downloads it
    button(pendingMap(), 'Download').click();
    await settle();
    expect(sheets.make).toHaveBeenCalledTimes(2);
    expect(sheets.make.mock.calls[1][1].options).toMatchObject({ line: true, background: 'map' });
    expect(toasts()).toContain('Media downloaded. Drag it into X.');
    await saved();
    expect(draftWrites().at(-1)[1].state).toMatchObject({
      recap: 'map', map: MAP, mapKey: keyOf({ line: true, background: 'map' }), mapOptions: { line: true, background: 'map' },
    });
  });

  it('is made on Publish and handed to the extension on the recap, once for the same choices', async () => {
    bridge.installed = '0.3.4';
    await startFromGallery();
    clipboard();
    target.querySelector('[data-guide="post.publish"]').click();
    await settle();
    expect(sheets.make).toHaveBeenCalledTimes(1);
    const [message] = bridge.handOffPost.mock.calls[0];
    expect(message.posts[0]).toEqual({ text: RECAP, files: [MAP] });
    target.querySelector('[data-guide="post.publish"]').click();
    await settle();
    expect(sheets.make).toHaveBeenCalledTimes(1);
    expect(bridge.handOffPost.mock.calls[1][0].posts[0].files).toEqual([MAP]);
  });

  it('says it is making the map, and opens the platform once it is made', async () => {
    let done;
    sheets.make = vi.fn(() => new Promise((resolve) => { done = resolve; }));
    await startFromGallery();
    clipboard();
    target.querySelector('[data-guide="post.publish"]').click();
    await settle();
    expect(pendingMap().textContent.trim()).toBe('Making the map…');
    expect(target.querySelector('[data-guide="post.publish"]').disabled).toBe(true);
    expect(window.open).not.toHaveBeenCalled();
    done(MAP);
    await settle();
    expect(pendingMap()).toBeNull();
    expect(recapPicturePath()).toContain(encodeURIComponent('recap map'));
    expect(window.open).toHaveBeenCalledTimes(1);
    expect(String(window.open.mock.calls[0][0])).toContain('x.com');
  });

  it('asks for a press to open the platform when the browser no longer lets the page open one', async () => {
    await startFromGallery();
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText: vi.fn(async () => {}) }, userActivation: { isActive: false } });
    target.querySelector('[data-guide="post.publish"]').click();
    await settle();
    expect(sheets.make).toHaveBeenCalledTimes(1);
    expect(window.open).not.toHaveBeenCalled();
    const said = uiState.toasts.find((one) => one.message === 'The recap map is made. Open X to post.');
    expect(said.action.label).toBe('Open X');
    said.action.onClick();
    expect(window.open).toHaveBeenCalledTimes(1);
  });

  it('stops what needs it when it cannot be made, says so, and offers a report', async () => {
    bridge.installed = '0.3.4';
    sheets.make = vi.fn(async () => { throw new Error('3 of its 40 tiles did not load'); });
    await startFromGallery();
    const writeText = clipboard();
    target.querySelector('[data-guide="post.publish"]').click();
    await settle();
    expect(bridge.handOffPost).not.toHaveBeenCalled();
    expect(window.open).not.toHaveBeenCalled();
    const said = uiState.toasts.find((one) => one.message === 'The recap map could not be made, so X was not opened.');
    expect(said.action.label).toBe('Copy report');
    said.action.onClick();
    await settle();
    expect(writeText.mock.calls.at(-1)[0]).toContain('Error: 3 of its 40 tiles did not load');
    expect(writeText.mock.calls.at(-1)[0]).toContain(`Video: ${VIDEO}`);
    // the words of Copy all are copied all the same; Download downloads nothing
    await copyAll();
    expect(toasts()).toContain('The posts are copied, but the recap map could not be made.');
    button(pendingMap(), 'Download').click();
    await settle();
    expect(toasts()).toContain('The recap map could not be made, so nothing was downloaded.');
    expect(toasts()).not.toContain('Media downloaded. Drag it into X.');
    expect(pendingMap()).not.toBeNull();
  });

  it('signs as the analyst\'s default proof style does', async () => {
    templatesState.proof = [{ id: 'pt_1', name: 'House', data: {
      signatureText: { anchor: 'bl', size: 28, color: '#ffffff' }, azimutMark: { anchor: 'bl', show: 'both', size: 28 },
    } }];
    prefs.proofTemplate = 'pt_1';
    prefs.signatureHandle = '@desk';
    await startFromGallery();
    expect(lastPreview()[1]).toMatchObject({ signature: true, mark: true });
    expect(lastPreview()[2]).toMatchObject({ handle: '@desk', style: templatesState.proof[0].data });
    check('Azimut mark').click();
    await settle();
    expect(lastPreview()[1]).toMatchObject({ signature: true, mark: false });
  });

  it('falls back to the proofs sheet for places too close together, and says so', async () => {
    lists.scenes[VIDEO] = { ...SCENES, scenes: SCENES.scenes.map((row) => ({
      ...row, points: [{ lat: 48.85, lon: 2.35, coords: '48.850000, 2.350000', label: '' }],
    })) };
    await startFromGallery();
    expect(recapPicture().querySelector('[data-testid="recap-fallback"]').textContent)
      .toBe('These places are too close together for a map, so the recap shows the proofs sheet.');
    expect(button(recapPicture(), 'Map').disabled).toBe(true);
    expect(sheets.file).toHaveBeenCalledTimes(1);
    expect(target.querySelector('.first-pics img').getAttribute('src')).toContain(encodeURIComponent('contact sheet'));
    expect(recapPicture().querySelector('.rm-preview')).toBeNull();
    await saved();
    expect('recap' in draftWrites().at(-1)[1].state).toBe(false);
  });

  it('puts a picture of each scene round the map, kept in the draft as a choice of the map', async () => {
    await startFromGallery();
    clipboard();
    radios('Recap picture').find((one) => one.textContent === 'With scenes').click();
    await settle();
    expect(radios('Recap picture').map((one) => [one.textContent, one.getAttribute('aria-checked')])).toEqual([
      ['Map', 'false'], ['With scenes', 'true'], ['Proofs sheet', 'false'],
    ]);
    const [, options, deps] = lastPreview();
    expect(options.scenes).toBe(true);
    expect(typeof deps.loadPicture).toBe('function');
    // picking it is a press for the map
    expect(typeof deps.loadTile).toBe('function');
    expect(sheets.make).not.toHaveBeenCalled();
    await copyAll();
    expect(sheets.make.mock.calls[0][1].options.scenes).toBe(true);
    await saved();
    expect(draftWrites().at(-1)[1].state).toMatchObject({ recap: 'map', map: MAP, mapOptions: { scenes: true } });
    // the map alone is another picture; the sheet leaves both
    radios('Recap picture').find((one) => one.textContent === 'Map').click();
    await settle();
    expect(lastPreview()[1].scenes).toBe(false);
    expect(pendingMap()).not.toBeNull();
    await pickSheet();
    expect(radios('Recap picture').find((one) => one.getAttribute('aria-checked') === 'true').textContent).toBe('Proofs sheet');
  });

  it('takes the scenes of places too close for a map', async () => {
    lists.scenes[VIDEO] = { ...SCENES, scenes: SCENES.scenes.map((row) => ({
      ...row, points: [{ lat: 48.85, lon: 2.35, coords: '48.850000, 2.350000', label: '' }],
    })) };
    await startFromGallery();
    const pick = button(recapPicture(), 'With scenes');
    expect([button(recapPicture(), 'Map').disabled, pick.disabled]).toEqual([true, false]);
    pick.click();
    await settle();
    expect(recapPicture().querySelector('[data-testid="recap-fallback"]')).toBeNull();
    expect(lastPreview()[1].scenes).toBe(true);
    expect(pendingMap()).not.toBeNull();
  });

  it('shows the scenes disabled past six places and says why, a draft that had them keeping its map', async () => {
    lists.scenes[VIDEO] = { ...SCENES, scenes: Array.from({ length: 7 }, (_, i) =>
      sceneRow(`place ${i + 1}`, `Place ${i + 1}`, [{ start: i * 5, end: i * 5 + 4 }], `48.8${i}0000, 2.3${i}0000`)) };
    lists.drafts = [{ name: 'Grown', title: 'Grown', target: 'x', kind: 'video', video: VIDEO, posts: 1, updated_at: '2026-11-10T10:00:00Z' }];
    lists.saved = { Grown: { title: 'Grown', state: {
      kind: 'video', video: VIDEO, order: 'recap', first: 'recap', posts: VIDEO_THREAD_STARTERS[0].posts, body: VIDEO_THREAD_STARTERS[0].body,
      mention: '@GeoConfirmed', source: SOURCE, target: 'x', tweet1: RECAP, tweet1Edited: false, mediaEnabled: false, mediaType: 'none',
      extraTweets: [], recap: 'map', mapOptions: { scenes: true },
    } } };
    await mountPost();
    home().querySelector('.ph-open').click();
    await settle();
    const pick = button(recapPicture(), 'With scenes');
    expect([pick.disabled, pick.title]).toEqual([true, 'Up to 6 places, and this video has 7']);
    expect(radios('Recap picture').find((one) => one.getAttribute('aria-checked') === 'true').textContent).toBe('Map');
    expect(lastPreview()[0]).toHaveLength(7);
    await saved();
    expect(draftWrites()).toHaveLength(0);
  });

  it('opens a thread saved with its map on the map, and one saved before maps on the sheet, to make again', async () => {
    const stateOf = (name, extra) => ({ title: name, state: {
      kind: 'video', video: VIDEO, order: 'recap', first: 'recap', posts: VIDEO_THREAD_STARTERS[0].posts, body: VIDEO_THREAD_STARTERS[0].body,
      mention: '@GeoConfirmed', source: SOURCE, target: 'x', tweet1: RECAP, tweet1Edited: false, mediaEnabled: false, mediaType: 'none',
      extraTweets: [], ...extra,
    } });
    lists.drafts = [
      { name: 'Mapped', title: 'Mapped', target: 'x', kind: 'video', video: VIDEO, posts: 1, updated_at: '2026-11-10T10:00:00Z' },
      { name: 'Older', title: 'Older', target: 'x', kind: 'video', video: VIDEO, posts: 1, updated_at: '2026-11-09T10:00:00Z' },
    ];
    lists.saved = {
      Mapped: stateOf('Mapped', {
        recap: 'map', map: MAP, mapKey: keyOf({ background: 'map', line: true }), mapOptions: { background: 'map', line: true },
        firstMedia: [MAP], firstMediaType: 'images',
      }),
      Older: stateOf('Older', { sheet: SHEET, firstMedia: [SHEET], firstMediaType: 'images' }),
    };
    await mountPost();
    [...home().querySelectorAll('.ph-open')][0].click();
    await settle();
    expect(pendingMap()).toBeNull();
    expect(recapPicturePath()).toContain(encodeURIComponent('recap map'));
    expect(lastPreview()[1]).toEqual({ background: 'map', scenes: false, line: true, signature: false, mark: false });
    // reopened, its tiles wait for a press again
    expect(lastPreview()[2].loadTile).toBeNull();
    // its map is the one its choices draw: it goes out as it is, nothing made
    clipboard();
    await copyAll();
    expect(sheets.make).not.toHaveBeenCalled();

    target.querySelector('.tool-header').querySelector('button[title="Back to the posts of this case"]').click();
    await settle();
    [...home().querySelectorAll('.ph-open')][1].click();
    await settle();
    expect(radios('Recap picture').find((one) => one.getAttribute('aria-checked') === 'true').textContent).toBe('Proofs sheet');
    // kept with no word of what it was drawn of: made again at a press, and not before
    expect(pendingSheet()).not.toBeNull();
    expect(target.querySelector('.first-pics')).toBeNull();
    await saved();
    expect(draftWrites()).toHaveLength(0);
    expect(sheets.file).not.toHaveBeenCalled();
  });
});

describe('the recap is of the places as the case holds them', () => {
  const publish = () => target.querySelector('[data-guide="post.publish"]').click();
  const sent = () => bridge.handOffPost.mock.calls.at(-1)[0].posts;
  const asked = () => sheets.make.mock.calls.at(-1)[1].slides;
  /** A saved thread, its recap the first post, opened from the home. */
  async function openThread(extra) {
    lists.drafts = [{ name: 'Convoy', title: 'Convoy', target: 'x', kind: 'video', video: VIDEO, posts: 1 }];
    lists.saved = { Convoy: { title: 'Convoy', state: {
      kind: 'video', video: VIDEO, order: 'recap', first: 'recap', posts: VIDEO_THREAD_STARTERS[0].posts, body: VIDEO_THREAD_STARTERS[0].body,
      mention: '@GeoConfirmed', source: SOURCE, target: 'x', tweet1: RECAP, tweet1Edited: false, mediaEnabled: false, mediaType: 'none',
      extraTweets: [], ...extra,
    } } };
    await mountPost();
    home().querySelector('.ph-open').click();
    await settle();
  }
  beforeEach(() => { bridge.installed = '0.3.4'; });

  it.each([
    ['its time', (row) => (row.proof === 'gate' ? { moments: [{ start: 21, end: null }] } : {}), [], '2. [0:21] - 48.860000, 2.360000'],
    ['its point', (row) => (row.proof === 'gate' ? { points: [{ lat: 48.9, lon: 2.4, coords: '48.900000, 2.400000', label: '' }] } : {}), [],
      '2. [0:15] - 48.900000, 2.400000'],
    ['a place added', () => ({}), [sceneRow('pier', 'Pier', [{ start: 60, end: 70 }], '48.880000, 2.380000')], '4. [1:00–1:10] - 48.880000, 2.380000'],
  ])('makes the map again after a change of %s, the words with it', async (_what, edit, rows, line) => {
    await startFromGallery();
    const writeText = clipboard();
    publish();
    await settle();
    expect(sheets.make).toHaveBeenCalledTimes(1);
    caseMoves(edit, rows);
    const again = 'media/Convoy on the coast road recap map 2.jpg';
    sheets.make = vi.fn(async () => again);
    publish();
    await settle();
    expect(sheets.make).toHaveBeenCalledTimes(1);
    expect(asked()).toHaveLength(3 + rows.length);
    // the words copied, those handed over and the picture are of the same places
    expect(sent()[0]).toMatchObject({ files: [again] });
    expect(sent()[0].text).toContain(line);
    expect(writeText.mock.calls.at(-1)[0]).toContain(line);
    // and nothing more is made for places that did not move
    publish();
    await settle();
    expect(sheets.make).toHaveBeenCalledTimes(1);
  });

  it('shows them once Post is come back to, the words written on a post kept', async () => {
    await startFromGallery();
    const gate = [...target.querySelectorAll('.tweet-block')][3].querySelector('textarea');
    gate.value = 'The gate, as I say it';
    gate.dispatchEvent(new Event('input', { bubbles: true }));
    uiState.tool = 'proof';
    await settle();
    caseMoves((row) => (row.proof === 'gate' ? { moments: [{ start: 21, end: null }] } : {}));
    await settle();
    expect(posts()[0].text).toBe(RECAP);
    uiState.tool = 'post';
    await settle();
    expect(posts()[0].text).toContain('2. [0:21] - 48.860000, 2.360000');
    expect(posts()[3].text).toBe('The gate, as I say it');
    expect(sheets.preview.mock.calls.at(-1)[0][1].time).toBe('0:21');
  });

  it('makes the map of a draft kept without its key again at the press, its old file left in Media', async () => {
    await openThread({ recap: 'map', map: MAP, mapOptions: { background: 'satellite' }, firstMedia: [MAP], firstMediaType: 'images' });
    // opening writes nothing and makes nothing
    await saved();
    expect(draftWrites()).toHaveLength(0);
    expect(sheets.make).not.toHaveBeenCalled();
    expect(pendingMap()).not.toBeNull();
    const again = 'media/Convoy on the coast road recap map 2.jpg';
    sheets.make = vi.fn(async () => again);
    clipboard();
    publish();
    await settle();
    expect(sent()[0].files).toEqual([again]);
    expect(api.del).not.toHaveBeenCalled();
    await saved();
    expect(draftWrites().at(-1)[1].state).toMatchObject({ map: again, mapKey: keyOf({}) });
  });

  it('carries the proofs sheet once a map can no longer tell its places apart', async () => {
    const mapped = keyOf({});
    caseMoves(() => ({ points: [{ lat: 48.85, lon: 2.35, coords: '48.850000, 2.350000', label: '' }] }));
    await openThread({ recap: 'map', map: MAP, mapKey: mapped, mapOptions: {}, firstMedia: [MAP], firstMediaType: 'images' });
    expect(sheets.file).not.toHaveBeenCalled();
    clipboard();
    publish();
    await settle();
    expect(sheets.make).not.toHaveBeenCalled();
    expect(sent()[0].files).toEqual([SHEET]);
  });

  it('keeps no map in the draft of a thread that carries the sheet', async () => {
    await startFromGallery();
    clipboard();
    await copyAll();
    await saved();
    expect(draftWrites().at(-1)[1].state).toMatchObject({ recap: 'map', map: MAP, firstMedia: [MAP] });
    await pickSheet();
    await saved();
    const state = draftWrites().at(-1)[1].state;
    expect(state).toMatchObject({ sheet: SHEET, firstMedia: [SHEET] });
    expect(['recap', 'map', 'mapKey', 'mapOptions'].filter((key) => key in state)).toEqual([]);
    // the map picked again is the one made
    button(recapPicture(), 'Map').click();
    await copyAll();
    expect(recapPicturePath()).toContain(encodeURIComponent('recap map'));
    expect(sheets.make).toHaveBeenCalledTimes(1);
  });

  it('waits for the proofs sheet picked while the map is made, and stops when it could not be made', async () => {
    let made;
    let filed;
    sheets.make = vi.fn(() => new Promise((resolve) => { made = resolve; }));
    sheets.file = vi.fn(() => new Promise((resolve, reject) => { filed = { resolve, reject }; }));
    await startFromGallery();
    clipboard();
    publish();
    await settle();
    await pickSheet();
    made(MAP);
    await settle();
    // the map is made and the sheet is not: nothing leaves without its picture
    expect(bridge.handOffPost).not.toHaveBeenCalled();
    filed.reject(new Error('no canvas'));
    await settle();
    expect(bridge.handOffPost).not.toHaveBeenCalled();
    expect(window.open).not.toHaveBeenCalled();
    expect(toasts()).toContain('The proofs sheet could not be made, so X was not opened.');
    expect(target.querySelector('[data-guide="post.publish"]').disabled).toBe(false);
    // asked again, one sheet is drawn for the press and the thread goes with it
    publish();
    await settle();
    expect(sheets.file).toHaveBeenCalledTimes(2);
    filed.resolve(SHEET);
    await settle();
    expect(sent()[0].files).toEqual([SHEET]);
  });

  it('says so when its recap goes with no picture', async () => {
    await openThread({ sheet: SHEET, sheetKey: sheetKeyNow(), firstMedia: [], firstMediaType: 'none' });
    clipboard();
    publish();
    await settle();
    expect(sent()[0].files).toEqual([]);
    expect(toasts()).toContain('The recap has no picture');
  });
});

describe('the proofs sheet is of the proofs as they are', () => {
  const publish = () => target.querySelector('[data-guide="post.publish"]').click();
  const sent = () => bridge.handOffPost.mock.calls.at(-1)[0].posts;
  const AGAIN = 'media/Convoy on the coast road contact sheet 2.jpg';
  /** The gate's plate blurred in Geo Proof: its picture saved again under the same name. */
  const blurred = () => caseMoves((row) => (row.proof === 'gate' ? { thumb: 'media/.thumbs/blurred.jpg' } : {}));
  /** The thread on its proofs sheet, then the case moved while another tool was open. */
  async function sheetThen(moves) {
    await startFromGallery();
    await pickSheet();
    expect(sheets.file).toHaveBeenCalledTimes(1);
    uiState.tool = 'proof';
    await settle();
    moves();
    uiState.tool = 'post';
    await settle();
    sheets.file = vi.fn(async () => AGAIN);
  }
  /** A saved thread carrying its sheet, opened from the home. */
  async function openSheet(extra) {
    lists.drafts = [{ name: 'Convoy', title: 'Convoy', target: 'x', kind: 'video', video: VIDEO, posts: 1 }];
    lists.saved = { Convoy: { title: 'Convoy', state: {
      kind: 'video', video: VIDEO, order: 'recap', first: 'recap', posts: VIDEO_THREAD_STARTERS[0].posts, body: VIDEO_THREAD_STARTERS[0].body,
      mention: '@GeoConfirmed', source: SOURCE, target: 'x', tweet1: RECAP, tweet1Edited: false, mediaEnabled: false, mediaType: 'none',
      extraTweets: [], sheet: SHEET, firstMedia: [SHEET], firstMediaType: 'images', ...extra,
    } } };
    await mountPost();
    home().querySelector('.ph-open').click();
    await settle();
  }
  beforeEach(() => { bridge.installed = '0.3.4'; });

  it('is taken off once a proof is blurred, and made again when the thread goes', async () => {
    await sheetThen(blurred);
    // the sheet with the plate in clear is on no post, and nothing is filed for coming back
    expect(pendingSheet().textContent.replace(/\s+/g, ' ').trim()).toBe('Proofs sheet Make it now Download');
    expect(target.querySelector('.first-pics')).toBeNull();
    expect(sheets.file).not.toHaveBeenCalled();
    clipboard();
    publish();
    await settle();
    expect(sheets.file).toHaveBeenCalledTimes(1);
    expect(sheets.file.mock.calls[0][1].slides[1].row.thumb).toBe('media/.thumbs/blurred.jpg');
    expect(sent()[0].files).toEqual([AGAIN]);
    expect(api.del).not.toHaveBeenCalled();
    await saved();
    expect(draftWrites().at(-1)[1].state).toMatchObject({ sheet: AGAIN, sheetKey: sheetKeyNow(), firstMedia: [AGAIN] });
    // the same proofs, the same sheet
    publish();
    await settle();
    expect(sheets.file).toHaveBeenCalledTimes(1);
  });

  it('is made on its own press, to be seen before', async () => {
    await sheetThen(blurred);
    button(pendingSheet(), 'Make it now').click();
    await settle();
    expect(sheets.file).toHaveBeenCalledTimes(1);
    expect(pendingSheet()).toBeNull();
    expect(recapPicturePath()).toContain(encodeURIComponent('contact sheet 2'));
    expect(bridge.handOffPost).not.toHaveBeenCalled();
  });

  it('stays as it is while its proofs do, a place moved included', async () => {
    await sheetThen(() => caseMoves((row) => (row.proof === 'gate' ? { points: [{ lat: 48.9, lon: 2.4, coords: '48.900000, 2.400000', label: '' }] } : {})));
    expect(posts()[0].text).toContain('2. [0:15] - 48.900000, 2.400000');
    expect(pendingSheet()).toBeNull();
    expect(recapPicturePath()).toContain(encodeURIComponent('contact sheet.jpg'));
    clipboard();
    publish();
    await settle();
    expect(sheets.file).not.toHaveBeenCalled();
    expect(sent()[0].files).toEqual([SHEET]);
  });

  it('is made again when a proof changed while it was drawn', async () => {
    const drawn = [];
    sheets.file = vi.fn(() => new Promise((resolve) => { drawn.push(resolve); }));
    await startFromGallery();
    await pickSheet();
    clipboard();
    publish();
    await settle();
    blurred();
    caseState.rev += 1;
    await settle();
    drawn[0](SHEET);
    await settle();
    expect(bridge.handOffPost).not.toHaveBeenCalled();
    expect(toasts().some((said) => said.includes('could not be made'))).toBe(false);
    expect(drawn).toHaveLength(2);
    drawn[1](AGAIN);
    await settle();
    expect(sent()[0].files).toEqual([AGAIN]);
  });

  it('stops the thread when it cannot be made again, the old one left out', async () => {
    await sheetThen(blurred);
    sheets.file = vi.fn(async () => { throw new Error('no canvas'); });
    clipboard();
    publish();
    await settle();
    expect(bridge.handOffPost).not.toHaveBeenCalled();
    expect(toasts()).toContain('The proofs sheet could not be made, so X was not opened.');
    expect(target.querySelector('.first-pics')).toBeNull();
    expect(button(panel(), 'Try again')).toBeDefined();
  });

  it('is made again for a draft of an earlier build, and leaves a picture of the analyst\'s own', async () => {
    await openSheet({});
    sheets.file = vi.fn(async () => AGAIN);
    clipboard();
    publish();
    await settle();
    expect(sent()[0].files).toEqual([AGAIN]);

    unmount(app);
    target.remove();
    sheets.file.mockClear();
    await openSheet({ firstMedia: ['media/my own recap.jpg'] });
    expect(pendingSheet()).toBeNull();
    publish();
    await settle();
    expect(sheets.file).not.toHaveBeenCalled();
    expect(sent()[0].files).toEqual(['media/my own recap.jpg']);
  });

  it('shows a thread that went out with the sheet it went out with', async () => {
    await openSheet({ publish: { posted_at: '2026-11-10T10:05:00Z', site: 'x', url: null } });
    button(target, 'Write').click();
    await settle();
    expect(pendingSheet()).toBeNull();
    expect(recapPicturePath()).toContain(encodeURIComponent('contact sheet.jpg'));
  });
});

describe('a recap that is not the first post', () => {
  const blocks = () => [...target.querySelectorAll('.tweet-block')];
  const inOrder = async () => {
    lists.drafts = [{ name: 'Convoy', title: 'Convoy', target: 'x', kind: 'video', video: VIDEO, posts: 2 }];
    lists.saved = { Convoy: { title: 'Convoy', state: {
      kind: 'video', video: VIDEO, title: '', order: ['video', 'recap', 'places'], first: 'video', posts: VIDEO_THREAD_STARTERS[0].posts,
      body: VIDEO_THREAD_STARTERS[0].body, mention: '@GeoConfirmed', source: SOURCE, target: 'x', tweet1: `Source: ${SOURCE}`, tweet1Edited: false,
      mediaEnabled: false, mediaType: 'none', firstMedia: [VIDEO], firstMediaType: 'video', recap: 'map', mapOptions: {},
      extraTweets: [{ key: 'recap', text: RECAP, mediaPaths: [], mediaType: 'none' }],
    } } };
    await mountPost();
    home().querySelector('.ph-open').click();
    await settle();
  };

  it('waits for its map on its own post, the video staying on the first', async () => {
    await inOrder();
    expect(blocks()[0].querySelector('[data-testid="recap-map-pending"]')).toBeNull();
    expect(blocks()[0].textContent).toContain('convoy.mp4');
    expect(blocks()[1].querySelector('[data-testid="recap-map-pending"]')).not.toBeNull();
    button(target, 'Preview').click();
    await settle();
    expect([...target.querySelectorAll('[data-testid="preview-post"]')].map((post) => !!post.querySelector('.tp-later')).slice(0, 2)).toEqual([false, true]);
  });

  it('has its map made by its own Copy, not by the video\'s', async () => {
    await inOrder();
    const writeText = clipboard();
    button(blocks()[0], 'Copy').click();
    await settle();
    expect(sheets.make).not.toHaveBeenCalled();
    button(blocks()[1], 'Copy').click();
    await settle();
    expect(writeText.mock.calls.at(-1)[0]).toBe(RECAP);
    expect(sheets.make).toHaveBeenCalledTimes(1);
    expect(blocks()[1].textContent).toContain('recap map.jpg');
  });
});

describe('the recap map, animated', () => {
  const animated = () => [...recapPicture().querySelectorAll('.rm-check')].find((one) => one.textContent.trim() === 'Animated').querySelector('input');
  const publish = () => target.querySelector('[data-guide="post.publish"]').click();
  /** A making that waits: `say` what it is at, `signal` it is stopped by, `done` and `fail` its end. */
  function slowly() {
    const held = {};
    sheets.film = vi.fn((_case, asked, { say, signal }) => new Promise((resolve, reject) => {
      Object.assign(held, { say, signal, done: () => resolve(FILM), fail: reject });
      signal.addEventListener('abort', () => reject(new DOMException('stopped', 'AbortError')));
    }));
    return held;
  }
  beforeEach(() => { bridge.installed = '0.3.4'; });

  it('is off until ticked, and then goes on the recap in place of the picture', async () => {
    await startFromGallery();
    clipboard();
    expect(animated().checked).toBe(false);
    animated().click();
    await settle();
    // nothing is made, nor asked of the network, for the tick
    expect(sheets.film).not.toHaveBeenCalled();
    expect(pendingMap().textContent).toContain('Animated recap map');
    publish();
    await settle();
    expect(sheets.make).not.toHaveBeenCalled();
    expect(sheets.film).toHaveBeenCalledTimes(1);
    const [caseId, asked] = sheets.film.mock.calls[0];
    expect(caseId).toBe(CASE.id);
    expect(asked).toMatchObject({ video: VIDEO, seconds: lists.seconds, options: { background: 'satellite', scenes: false } });
    expect(bridge.handOffPost.mock.calls[0][0].posts[0]).toEqual({ text: RECAP, files: [FILM] });
    // played in the column once made, loading nothing until it is pressed
    const film = recapPicture().querySelector('[data-testid="recap-film"]');
    expect(film.getAttribute('src')).toContain(encodeURIComponent('animated map'));
    expect(film.getAttribute('preload')).toBe('none');
    // kept for the same choices, and the picture is one press back
    publish();
    await settle();
    expect(sheets.film).toHaveBeenCalledTimes(1);
    await saved();
    expect(draftWrites().at(-1)[1].state).toMatchObject({ recap: 'map', animated: true, animation: FILM });
    expect('map' in draftWrites().at(-1)[1].state).toBe(false);
    animated().click();
    await settle();
    publish();
    await settle();
    expect(bridge.handOffPost.mock.calls.at(-1)[0].posts[0].files).toEqual([MAP]);
    await saved();
    const state = draftWrites().at(-1)[1].state;
    expect('animated' in state || 'animation' in state).toBe(false);
  });

  it('is made on its own press, says what it is at, and stops', async () => {
    const held = slowly();
    await startFromGallery();
    animated().click();
    await settle();
    button(recapPicture(), 'Make it now').click();
    await settle();
    held.say('Drawing place 2 of 3…', 45, 100);
    flushSync();
    expect(recapPicture().querySelector('[data-testid="recap-filming"]').textContent).toBe('Drawing place 2 of 3… 45%');
    expect(pendingMap().textContent.trim()).toBe('Making the animated map…');
    button(recapPicture(), 'Stop').click();
    await settle();
    expect(held.signal.aborted).toBe(true);
    // stopped by hand: nothing made in its place, nothing said, and it can be asked again
    expect(sheets.make).not.toHaveBeenCalled();
    expect(toasts().filter((one) => /could not/.test(one))).toEqual([]);
    expect(button(recapPicture(), 'Make it now')).toBeTruthy();
  });

  it('ends the press when stopped by hand: nothing goes out', async () => {
    slowly();
    await startFromGallery();
    clipboard();
    animated().click();
    await settle();
    publish();
    await settle();
    button(recapPicture(), 'Stop').click();
    await settle();
    expect(bridge.handOffPost).not.toHaveBeenCalled();
    expect(window.open).not.toHaveBeenCalled();
    expect(target.querySelector('[data-guide="post.publish"]').disabled).toBe(false);
  });

  it('leaves the recap its picture when it cannot be made, and says why', async () => {
    sheets.film = vi.fn(async () => { throw new Error('making a video needs ffmpeg'); });
    await startFromGallery();
    const writeText = clipboard();
    animated().click();
    await settle();
    publish();
    await settle();
    expect(bridge.handOffPost.mock.calls[0][0].posts[0].files).toEqual([MAP]);
    expect(recapPicture().querySelector('[data-testid="recap-refused"]').textContent)
      .toBe('Not animated: making a video needs ffmpeg. The recap carries the picture.');
    const said = uiState.toasts.find((one) => one.message === 'The animated map could not be made, so the recap carries the picture.');
    said.action.onClick();
    expect(writeText.mock.calls.at(-1)[0]).toContain('Animated recap map not made');
    // not tried again behind the analyst's back, only on their press
    publish();
    await settle();
    expect(sheets.film).toHaveBeenCalledTimes(1);
    sheets.film = vi.fn(async () => FILM);
    button(recapPicture(), 'Try again').click();
    await settle();
    expect(sheets.film).toHaveBeenCalledTimes(1);
    expect(recapPicture().querySelector('[data-testid="recap-film"]')).not.toBeNull();
  });

  it('is made again for a choice changed while it was made, and dropped when its post is left', async () => {
    const held = slowly();
    await startFromGallery();
    clipboard();
    animated().click();
    await settle();
    publish();
    await settle();
    const first = held.signal;
    [...recapPicture().querySelectorAll('.rm-check')].find((one) => one.textContent.trim() === 'Line in video order').querySelector('input').click();
    await settle();
    expect(first.aborted).toBe(true);
    expect(sheets.film).toHaveBeenCalledTimes(2);
    expect(sheets.film.mock.calls[1][1].options.line).toBe(true);
    unmount(app);
    app = null;
    expect(held.signal.aborted).toBe(true);
    await settle();
    expect(bridge.handOffPost).not.toHaveBeenCalled();
  });

  it('goes on however often a choice changes while it is made, and takes the sheet picked meanwhile', async () => {
    const held = slowly();
    await startFromGallery();
    clipboard();
    animated().click();
    await settle();
    publish();
    await settle();
    const line = () => [...recapPicture().querySelectorAll('.rm-check')].find((one) => one.textContent.trim() === 'Line in video order').querySelector('input');
    for (let i = 0; i < 5; i += 1) {
      line().click();
      await settle();
    }
    expect(sheets.film).toHaveBeenCalledTimes(6);
    expect(sheets.film.mock.calls.at(-1)[1].options.line).toBe(true);
    expect(bridge.handOffPost).not.toHaveBeenCalled();
    held.done();
    await settle();
    expect(bridge.handOffPost.mock.calls.at(-1)[0].posts[0].files).toEqual([FILM]);

    // another choice, and the sheet picked while its video is made: the sheet is what goes
    line().click();
    await settle();
    publish();
    await settle();
    await pickSheet();
    expect(held.signal.aborted).toBe(true);
    expect(bridge.handOffPost).toHaveBeenCalledTimes(2);
    expect(bridge.handOffPost.mock.calls.at(-1)[0].posts[0].files).toEqual([SHEET]);
  });

  it('says which places stay still, their proofs hiding part of the footage', async () => {
    const note = () => recapPicture().querySelector('[data-testid="recap-still"]')?.textContent.replace(/\s+/g, ' ').trim() ?? null;
    caseMoves((row) => ({ footage: `media/${row.proof}.jpg`, footage_held: row.proof === 'gate' }));
    await startFromGallery();
    button(recapPicture(), 'With scenes').click();
    await settle();
    expect(note()).toBeNull();
    animated().click();
    await settle();
    expect(note()).toBe('Place 2 stays still, as its proof hides or crops part of the footage.');
    caseMoves((row) => (row.proof === 'bridge' ? { footage_held: true } : {}));
    caseState.rev += 1;
    await settle();
    expect(note()).toBe('Places 1 and 2 stay still, as their proofs hide or crop part of the footage.');
  });

  it('opens again with its video, and an older draft without one as it was', async () => {
    const stateOf = (name, extra) => ({ title: name, state: {
      kind: 'video', video: VIDEO, order: 'recap', first: 'recap', posts: VIDEO_THREAD_STARTERS[0].posts, body: VIDEO_THREAD_STARTERS[0].body,
      mention: '@GeoConfirmed', source: SOURCE, target: 'x', tweet1: RECAP, tweet1Edited: false, mediaEnabled: false, mediaType: 'none',
      extraTweets: [], recap: 'map', mapOptions: { background: 'satellite' }, map: MAP, mapKey: keyOf({}), ...extra,
    } });
    const draft = (name) => ({ name, title: name, target: 'x', kind: 'video', video: VIDEO, posts: 1, updated_at: '2026-11-10T10:00:00Z' });
    lists.drafts = [draft('Animated'), draft('Older')];
    lists.saved = { Animated: stateOf('Animated', { animated: true, animation: FILM, animationKey: keyOf({}), firstMedia: [FILM], firstMediaType: 'video' }),
      Older: stateOf('Older', { firstMedia: [MAP], firstMediaType: 'images' }) };
    await mountPost();
    [...home().querySelectorAll('.ph-open')][0].click();
    await settle();
    expect(animated().checked).toBe(true);
    expect(pendingMap()).toBeNull();
    expect(recapPicture().querySelector('[data-testid="recap-film"]')).not.toBeNull();
    button(target, 'Posts').click();
    await settle();
    [...home().querySelectorAll('.ph-open')][1].click();
    await settle();
    expect(animated().checked).toBe(false);
    expect(recapPicturePath()).toContain(encodeURIComponent('recap map'));
    await saved();
    expect(draftWrites()).toHaveLength(0);
  });
});

describe('a video too long for the platform', () => {
  it('offers the clip a place cut, and the video post carries it', async () => {
    lists.seconds = 25 * 60;
    await startFromGallery();
    const over = panel().querySelector('[data-testid="video-over"]');
    expect(over.textContent).toContain('This video runs 25:00, and X takes 20 minutes from a free account.');
    over.querySelector('.vt-choice').click();
    await settle();
    expect(panel().querySelector('[data-testid="video-over"]')).toBeNull();
    expect(panel().querySelector('[data-testid="video-instead"]').textContent).toContain('the clip of Road bridge');
    await saved();
    const state = draftWrites().at(-1)[1].state;
    expect(state.clip).toBe(CLIP);
    expect(state.extraTweets[0]).toMatchObject({ key: 'video', mediaPaths: [CLIP], mediaType: 'video' });
    // and back to the whole video
    button(panel(), 'Post the whole video').click();
    await settle();
    expect(panel().querySelector('[data-testid="video-over"]')).not.toBeNull();
  });

  it('offers the link when no place has a clip, and never cuts on its own', async () => {
    lists.seconds = 25 * 60;
    lists.scenes[VIDEO] = { ...SCENES, scenes: SCENES.scenes.map(({ clip, ...row }) => row) };
    await startFromGallery();
    const over = panel().querySelector('[data-testid="video-over"]');
    expect(over.textContent).toContain('Cut for the post, in Geo Proof\'s Scene tab, makes one.');
    button(over, 'Post the link instead').click();
    await settle();
    expect(posts()[1]).toMatchObject({ label: 'Video link', text: `Source: ${SOURCE}` });
    expect(api.post.mock.calls.some(([path]) => path.includes('/clip'))).toBe(false);
  });

  it('says nothing for a video that fits, and reads the limit of the platform picked', async () => {
    lists.seconds = 15 * 60;
    await startFromGallery();
    expect(panel().querySelector('[data-testid="video-over"]')).toBeNull();
    button(target, 'Bluesky').click();
    await settle();
    expect(panel().querySelector('[data-testid="video-over"]').textContent).toContain('Bluesky takes 10 minutes.');
  });
});

describe('a proof of the thread renamed elsewhere', () => {
  it('carries its place\'s words and picture to the new name', async () => {
    const gate = (key, png) => ({
      text: 'The gate, as I say it', mediaPaths: [png], mediaType: 'images', isMediaTweet: true,
      mediaTextIncludesPrefix: true, key, edited: true,
    });
    lists.drafts = [{ name: 'Convoy', title: 'Convoy', target: 'x', kind: 'video', video: VIDEO, posts: 3 }];
    lists.saved = { Convoy: { title: 'Convoy', state: {
      kind: 'video', video: VIDEO, order: 'proof', first: 'place:bridge', posts: VIDEO_THREAD_STARTERS[2].posts,
      body: VIDEO_THREAD_STARTERS[2].body, mention: '@GeoConfirmed', source: SOURCE, target: 'x',
      tweet1: 'My own words', tweet1Edited: true, firstMedia: ['proofs/bridge.png'], firstMediaType: 'images',
      mediaEnabled: false, mediaType: 'none',
      extraTweets: [
        { text: 'The video', mediaPaths: [VIDEO], mediaType: 'video', isMediaTweet: true, mediaTextIncludesPrefix: true, key: 'video' },
        gate('place:gate', 'proofs/gate.png'),
      ],
    } } };
    await mountPost();
    home().querySelector('.ph-open').click();
    await saved();

    // Geo Proof renames the gate's proof: the draft is rewritten on disk, and its video's places say so
    const state = lists.saved.Convoy.state;
    lists.saved.Convoy = { title: 'Convoy', state: {
      ...state, extraTweets: [state.extraTweets[0], gate('place:East gate', 'proofs/East gate.png')],
    } };
    lists.scenes[VIDEO] = { ...SCENES, scenes: SCENES.scenes.map((row) => (row.proof === 'gate'
      ? { ...row, proof: 'East gate', title: 'East gate', png: 'proofs/East gate.png' } : row)) };
    caseState.rev += 1;
    await settle();

    // laid out again: the words written for the place stay on it, under its new name
    button(panel(), 'Video first The video, then a post per place').click();
    await settle();
    expect(posts()[2]).toMatchObject({ label: 'East gate', text: 'The gate, as I say it' });
    await saved();
    const written = draftWrites().at(-1)[1].state;
    expect(written.extraTweets.find((one) => one.key === 'place:East gate'))
      .toMatchObject({ text: 'The gate, as I say it', mediaPaths: ['proofs/East gate.png'] });
    expect(JSON.stringify(written)).not.toContain('place:gate');
  });
});
