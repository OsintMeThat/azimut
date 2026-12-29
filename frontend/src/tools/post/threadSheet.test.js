import { describe, expect, it, vi } from 'vitest';
import { fileRecapMap, fileThreadSheet, makeRecapAnimation, makeRecapMap, recapSigning } from './threadSheet.js';
import { prefs, templatesState } from '../../lib/state.svelte.js';
import { videoTurn } from '../../lib/videoTurn.js';

/** A video thread's recap pictures, filed in Media through their own routes. */

const sent = (post) => {
  const [path, form] = post.mock.calls[0];
  return { path, video: form.get('video'), image: form.get('image') };
};

describe('filing a recap picture', () => {
  it('files the sheet drawn of the places, made from the video, and answers its path', async () => {
    const build = vi.fn(async () => new Blob(['sheet'], { type: 'image/jpeg' }));
    const post = vi.fn(async () => ({ path: 'media/convoy contact sheet.jpg' }));
    const slides = [{ name: 'a' }];
    expect(await fileThreadSheet('case 1', { video: 'media/convoy.mp4', slides }, { build, post })).toBe('media/convoy contact sheet.jpg');
    expect(build).toHaveBeenCalledWith(slides, { caseId: 'case 1' });
    expect(sent(post)).toMatchObject({ path: '/api/cases/case%201/scenes/sheet', video: 'media/convoy.mp4' });
  });

  it('files the map made, and says so when the case answers no path', async () => {
    const blob = new Blob(['map'], { type: 'image/jpeg' });
    const post = vi.fn(async () => ({ path: 'media/convoy recap map.jpg' }));
    expect(await fileRecapMap('case-1', { video: 'media/convoy.mp4', blob }, { post })).toBe('media/convoy recap map.jpg');
    const { path, video, image } = sent(post);
    expect([path, video, image.name, image.size]).toEqual(['/api/cases/case-1/scenes/map', 'media/convoy.mp4', 'recap-map.jpg', 3]);
    await expect(fileRecapMap('case-1', { video: 'media/convoy.mp4', blob }, { post: async () => ({}) })).rejects.toThrow('the map was not filed');
  });
});

describe('making the recap map', () => {
  const slide = (name, lat, lon) => ({ name, title: name, row: { points: [{ lat, lon }] } });
  const SLIDES = [slide('bridge', 16.05, 44.1), slide('gate', 16.21, 44.32)];
  const OPTIONS = { background: 'map', line: true, signature: false, mark: false };
  const signed = { providers: [{ id: 'osm', attribution: 'OSM' }], logo: null, style: null, handle: '@desk' };
  const blob = new Blob(['map'], { type: 'image/jpeg' });
  const towns = { towns: [{ name: 'Al Hazm', lat: 16.1, lon: 44.7, country: 'Yemen', population: 30_000 }], attribution: 'GeoNames' };
  const get = async () => towns;

  it('draws it whole for the choices asked, its tiles, towns and footage from the app, and files it made from the video', async () => {
    const build = vi.fn(async () => ({ blob, missing: 0, asked: 12 }));
    const post = vi.fn(async () => ({ path: 'media/convoy recap map.jpg' }));
    const [loadTile, hasTile, loadPicture] = [vi.fn(), vi.fn(), vi.fn()];
    const path = await makeRecapMap('case-1', { video: 'media/convoy.mp4', slides: SLIDES, options: OPTIONS }, {
      build, post, get, loadTile, hasTile, loadPicture, signing: async () => signed,
    });
    expect(path).toBe('media/convoy recap map.jpg');
    const [places, options, deps] = build.mock.calls[0];
    expect(places.map((one) => [one.number, one.name])).toEqual([[1, 'bridge'], [2, 'gate']]);
    expect(options).toBe(OPTIONS);
    expect(deps).toEqual({ ...signed, towns, loadTile, hasTile, loadPicture });
    expect(sent(post)).toMatchObject({ path: '/api/cases/case-1/scenes/map', video: 'media/convoy.mp4' });
  });

  it('files nothing when a tile did not come, or when the places have no map, and says why', async () => {
    const post = vi.fn(async () => ({ path: 'x' }));
    const holed = vi.fn(async () => ({ blob, missing: 3, asked: 40 }));
    await expect(makeRecapMap('case-1', { video: 'media/convoy.mp4', slides: SLIDES, options: OPTIONS }, {
      build: holed, post, get, signing: async () => signed,
    })).rejects.toThrow('3 of its 40 tiles did not load');
    const build = vi.fn();
    await expect(makeRecapMap('case-1', { video: 'media/convoy.mp4', slides: SLIDES.slice(0, 1), options: OPTIONS }, {
      build, post, get, signing: async () => signed,
    })).rejects.toThrow('these places have no map');
    expect(build).not.toHaveBeenCalled();
    expect(post).not.toHaveBeenCalled();
  });

  it('is made without the towns when they cannot be read, and with its scenes for places on one spot', async () => {
    const build = vi.fn(async () => ({ blob, missing: 0, asked: 12 }));
    const post = vi.fn(async () => ({ path: 'media/convoy recap map.jpg' }));
    const deps = { build, post, get: async () => { throw new Error('404'); }, signing: async () => signed };
    const spot = { video: 'media/convoy.mp4', slides: [SLIDES[0], slide('again', 16.05, 44.1)] };
    await makeRecapMap('case-1', { ...spot, options: { ...OPTIONS, scenes: true } }, deps);
    expect(build.mock.calls[0][2].towns).toBeNull();
    await expect(makeRecapMap('case-1', { ...spot, options: OPTIONS }, deps)).rejects.toThrow('these places have no map');
  });

  it('signs as the analyst\'s default proof style does, with what can be read', async () => {
    templatesState.proof = [{ id: 'pt_1', name: 'House', data: { signatureText: { anchor: 'bl' } } }];
    prefs.proofTemplate = 'pt_1';
    prefs.signatureHandle = '@desk';
    const logo = { width: 10, height: 10 };
    const get = vi.fn(async () => [{ id: 'osm' }]);
    expect(await recapSigning({ get, logo: async () => logo })).toEqual({
      providers: [{ id: 'osm' }], logo, style: { signatureText: { anchor: 'bl' } }, handle: '@desk',
    });
    expect(get).toHaveBeenCalledWith('/api/satellite/providers');
    // no logo and no catalogue: signed with the rest
    const none = await recapSigning({ get: async () => { throw new Error('offline'); }, logo: async () => { throw new Error('404'); } });
    expect([none.providers, none.logo, none.handle]).toEqual([[], null, '@desk']);
    templatesState.proof = [];
    prefs.proofTemplate = '';
    prefs.signatureHandle = '';
  });
});

describe('making the recap map as a video', () => {
  const slide = (name, lat, lon) => ({ name, title: name, row: { points: [{ lat, lon }] } });
  const ASKED = { video: 'media/convoy.mp4', slides: [slide('bridge', 16.05, 44.1), slide('gate', 16.21, 44.32)], options: { background: 'map' }, seconds: 61 };
  const beats = [{ seconds: 1, tween: [0, 1] }];
  /** The app, keeping the pictures it is sent. */
  const app = ({ ffmpeg = true } = {}) => {
    const calls = [];
    return {
      calls,
      get: vi.fn(async (path) => (path === '/api/settings/ffmpeg' ? { available: ffmpeg } : { towns: [], attribution: null })),
      post: vi.fn(async (path, form) => { calls.push([path, form]); return path.endsWith('/pictures') ? { staged: 'token' } : { path: 'media/convoy recap map.mp4' }; }),
      del: vi.fn(async () => ({})),
      signing: async () => ({ providers: [] }),
    };
  };
  const animate = vi.fn(async (places, options, { pictures }) => {
    await pictures.add('tweens', new Blob(['t'], { type: 'image/jpeg' }));
    await pictures.add('frames', new Blob(['f'], { type: 'image/jpeg' }));
    return { beats, seconds: 1 };
  });

  it('sends what it draws and files the video made from the thread\'s own', async () => {
    const server = app();
    const say = vi.fn();
    expect(await makeRecapAnimation('case 1', ASKED, { say }, { animate, ...server })).toBe('media/convoy recap map.mp4');
    const [places, options, deps] = animate.mock.calls[0];
    expect(places.map((one) => one.number)).toEqual([1, 2]);
    expect(options).toBe(ASKED.options);
    expect(deps).toMatchObject({ caseId: 'case 1', video: 'media/convoy.mp4', length: 61, say });
    const [path, form] = server.calls.at(-1);
    expect(path).toBe('/api/cases/case%201/scenes/animation');
    expect([form.get('video'), form.get('staged'), JSON.parse(form.get('beats'))]).toEqual(['media/convoy.mp4', 'token', beats]);
    expect(server.del).not.toHaveBeenCalled();
  });

  it('says so, and draws nothing, without ffmpeg or for places with no map', async () => {
    animate.mockClear();
    const server = app({ ffmpeg: false });
    await expect(makeRecapAnimation('case-1', ASKED, {}, { animate, ...server })).rejects.toThrow(/needs ffmpeg/);
    await expect(makeRecapAnimation('case-1', { ...ASKED, slides: ASKED.slides.slice(0, 1) }, {}, { animate, ...app() })).rejects.toThrow('these places have no map');
    expect([animate.mock.calls.length, server.post.mock.calls.length]).toEqual([0, 0]);
  });

  it('waits for a Map plate being exported, one video at a time', async () => {
    animate.mockClear();
    const plate = await videoTurn();
    const say = vi.fn();
    const made = makeRecapAnimation('case-1', ASKED, { say }, { animate, ...app() });
    await vi.waitFor(() => expect(say).toHaveBeenCalledWith('Waiting for the Map plate export…'));
    expect(animate).not.toHaveBeenCalled();
    plate();
    await made;
    expect(animate).toHaveBeenCalledTimes(1);
  });

  it('has a plate wait for it in turn, until it is filed or has failed', async () => {
    const waiting = vi.fn();
    for (const failing of [false, true]) {
      let plate;
      const drawing = (...args) => {
        plate = videoTurn({ waiting });
        if (failing) throw new Error('no more disk');
        return animate(...args);
      };
      await makeRecapAnimation('case-1', ASKED, {}, { animate: drawing, ...app() }).catch(() => {});
      (await plate)();
    }
    expect(waiting).toHaveBeenCalledTimes(2);
  });

  it('files nothing once stopped, and has the app forget the pictures it was sent', async () => {
    const stopper = new AbortController();
    const server = app();
    const stopped = async (places, options, { pictures, signal }) => {
      for (let i = 0; i < 12; i += 1) await pictures.add('tweens', new Blob(['t'], { type: 'image/jpeg' }));
      stopper.abort();
      signal.throwIfAborted();
    };
    await expect(makeRecapAnimation('case-1', ASKED, { signal: stopper.signal }, { animate: stopped, ...server })).rejects.toMatchObject({ name: 'AbortError' });
    expect(server.calls.map(([path]) => path)).toEqual(['/api/cases/case-1/map-plates/export/pictures']);
    expect(server.del).toHaveBeenCalledWith('/api/cases/case-1/map-plates/export/pictures/token');
  });
});
