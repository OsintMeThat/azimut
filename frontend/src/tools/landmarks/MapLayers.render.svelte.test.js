// @vitest-environment happy-dom
/** The Map data layers: every kind the map may hold, whatever the photo shows, one press each and one for all. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import MapLayers from './MapLayers.svelte';

/** A store with as little as the list reads: the switches pressed, what each layer holds. */
function fakeSearch(over = {}) {
  const search = $state({
    ready: true,
    loadedKinds: ['road', 'buildings'],
    layerKinds: [],
    seenOn: null,
    featureLayers: [],
    ...over,
  });
  search.toggleLayer = vi.fn((kind) => (search.layerKinds = search.layerKinds.includes(kind) ? search.layerKinds.filter((one) => one !== kind) : [...search.layerKinds, kind]));
  search.showAllLayers = vi.fn((on) => {
    search.layerKinds = on ? ['road', 'rail', 'water', 'buildings', 'trees', 'field', 'worship', 'tower'] : [];
    search.seenOn = on;
  });
  search.setSeen = vi.fn((on) => (search.seenOn = on));
  return search;
}

let live = null;
function show(search) {
  const target = document.createElement('div');
  document.body.append(target);
  live = { component: mount(MapLayers, { target, props: { search } }), target };
  flushSync();
}

afterEach(() => {
  if (live) unmount(live.component);
  live?.target.remove();
  live = null;
});

const rows = () => [...document.querySelectorAll('button.lm-layer')];
const row = (name) => rows().find((one) => one.textContent.includes(name));

describe('the Map data layers', () => {
  it('list every kind the map may hold and the roads seen from space, the photo’s or not, off until pressed', () => {
    show(fakeSearch());
    expect(rows().map((one) => one.querySelector('.lm-layer-name').textContent)).toEqual([
      'Roads',
      'Railways',
      'Water',
      'Buildings',
      'Trees',
      'Fields',
      'Places of worship',
      'Towers and masts',
      'Roads seen from space',
    ]);
    expect(rows().map((one) => one.getAttribute('aria-pressed'))).toEqual(['false', 'false', 'false', 'false', 'false', 'false', 'false', 'false', 'true']);
    // a kind the data loaded lacks says it comes with the next load
    expect(row('Trees').title).toMatch(/not loaded yet/);
    expect(row('Buildings').title).toMatch(/whatever the photo shows/);
  });

  it('switch one kind on a press and say how many, or how many are in view for a kind too many to draw at once', () => {
    const search = fakeSearch();
    show(search);
    row('Buildings').click();
    flushSync();
    expect(search.toggleLayer).toHaveBeenCalledWith('buildings');
    expect(row('Buildings').getAttribute('aria-pressed')).toBe('true');
    search.featureLayers = [{ key: 'kind:buildings', kind: 'buildings', data: { status: 'done', total: 130987, inView: 3757, features: [] } }];
    flushSync();
    expect(row('Buildings').querySelector('.lm-layer-count').textContent).toBe('3,757 in view');
    search.featureLayers = [{ key: 'kind:buildings', kind: 'buildings', data: { status: 'done', total: 130987, inView: 21071, truncated: true, features: new Array(20000) } }];
    flushSync();
    expect(row('Buildings').querySelector('.lm-layer-count').textContent).toBe('20,000 of 21,071 in view');
    expect(row('Buildings').querySelector('.lm-layer-count').title).toMatch(/zoom in/);
    search.featureLayers = [{ key: 'kind:buildings', kind: 'buildings', data: { status: 'done', total: 1604, inView: null, features: [] } }];
    flushSync();
    expect(row('Buildings').querySelector('.lm-layer-count').textContent).toBe('1,604');
    search.featureLayers = [{ key: 'kind:buildings', kind: 'buildings', data: { status: 'lacking', megabytes: 12 } }];
    flushSync();
    expect(row('Buildings').querySelector('.lm-layer-count').textContent).toBe('not loaded');
    // the roads seen from space are the store's switch too
    row('Roads seen from space').click();
    flushSync();
    expect(search.setSeen).toHaveBeenCalledWith(false);
  });

  it('show everything with one press, and hide it all with the next', () => {
    const search = fakeSearch();
    show(search);
    const all = document.querySelector('button.lm-layers-all');
    expect(all.getAttribute('aria-pressed')).toBe('false');
    all.click();
    flushSync();
    expect(search.showAllLayers).toHaveBeenLastCalledWith(true);
    expect(rows().every((one) => one.getAttribute('aria-pressed') === 'true')).toBe(true);
    expect(all.getAttribute('aria-pressed')).toBe('true');
    all.click();
    flushSync();
    expect(search.showAllLayers).toHaveBeenLastCalledWith(false);
    expect(rows().every((one) => one.getAttribute('aria-pressed') === 'false')).toBe(true);
  });
});
