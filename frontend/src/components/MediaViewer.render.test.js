// @vitest-environment happy-dom
import { afterEach, describe, expect, it } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { uiState } from '../lib/state.svelte.js';
import { closeUnderPlugins } from '../lib/overlayStack.js';
import MediaViewer from './MediaViewer.svelte';

/** A case file on the whole screen, walked with the arrows. */

const ITEMS = [
  { key: 'a', path: 'media/harbor.jpg', kind: 'image', name: 'harbor.jpg' },
  { key: 'b', path: 'media/departure.mp4', kind: 'video', name: 'departure.mp4', poster: '.thumbs/departure.jpg' },
  { key: 'c', path: 'media/radio.mp3', kind: 'audio', name: 'radio.mp3' },
];

let live = null;
let target = null;
let moved = [];
let closed = 0;

function show(props) {
  moved = [];
  closed = 0;
  target = document.createElement('div');
  document.body.append(target);
  live = mount(MediaViewer, {
    target,
    props: {
      caseId: 'case-a',
      items: ITEMS,
      onmove: (key) => moved.push(key),
      onclose: () => (closed += 1),
      ...props,
    },
  });
  flushSync();
}

const viewer = () => document.querySelector('.viewer');
const press = (key, init = {}) =>
  window.dispatchEvent(new KeyboardEvent('keydown', { key, cancelable: true, ...init }));

afterEach(() => {
  if (live) unmount(live);
  live = null;
  target?.remove();
  document.querySelectorAll('.viewer').forEach((node) => node.remove());
});

describe('the viewer', () => {
  it('shows nothing until a file is asked for', () => {
    show({ current: null });
    expect(viewer()).toBeNull();
  });

  it('draws a picture full screen, with its place in the list', () => {
    show({ current: 'a' });
    expect(viewer().querySelector('img').getAttribute('src')).toContain('media/harbor.jpg');
    expect(viewer().querySelector('.caption').textContent).toContain('harbor.jpg · 1/3');
  });

  it('plays a video with its controls, the list’s picture as the first frame', () => {
    show({ current: 'b' });
    const video = viewer().querySelector('video');
    expect(video.getAttribute('src')).toContain('media/departure.mp4');
    expect(video.hasAttribute('controls')).toBe(true);
    expect(video.hasAttribute('autoplay')).toBe(true);
    expect(video.getAttribute('poster')).toContain('.thumbs/departure.jpg');
  });

  it('stands a video paused at the moment it was opened at, and plays the next from the top', () => {
    show({ current: 'b', start: { key: 'b', time: 12.5 } });
    const video = viewer().querySelector('video');
    expect(video.hasAttribute('autoplay')).toBe(false);
    Object.defineProperty(video, 'duration', { configurable: true, value: 60 });
    video.dispatchEvent(new Event('loadedmetadata'));
    expect(video.currentTime).toBe(12.5);
    // another file of the list is not held to that moment
    unmount(live);
    show({ current: 'b', start: { key: 'c', time: 12.5 } });
    expect(viewer().querySelector('video').hasAttribute('autoplay')).toBe(true);
  });

  it('plays a sound', () => {
    show({ current: 'c' });
    expect(viewer().querySelector('audio').getAttribute('src')).toContain('media/radio.mp3');
  });

  it('walks the list with the arrows, round from either end', () => {
    show({ current: 'a' });
    press('ArrowRight');
    press('ArrowLeft');
    expect(moved).toEqual(['b', 'c']);
  });

  it('walks it with the buttons too', () => {
    show({ current: 'b' });
    viewer().querySelector('.nav.next').click();
    viewer().querySelector('.nav.prev').click();
    expect(moved).toEqual(['c', 'a']);
  });

  it('closes on Escape, Space, or a press beside the file', () => {
    show({ current: 'a' });
    press('Escape');
    press(' ');
    viewer().querySelector('img').click();
    viewer().click();
    expect(closed).toBe(3);
  });

  it('is not closed by the Space that opened it', () => {
    show({ current: 'a' });
    const opening = new KeyboardEvent('keydown', { key: ' ', cancelable: true });
    opening.preventDefault();
    window.dispatchEvent(opening);
    expect(closed).toBe(0);
  });

  it('leaves the arrows and Space to a pressed video', () => {
    show({ current: 'b' });
    const video = viewer().querySelector('video');
    video.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true, cancelable: true }));
    video.dispatchEvent(new KeyboardEvent('keydown', { key: ' ', bubbles: true, cancelable: true }));
    expect(moved).toEqual([]);
    expect(closed).toBe(0);
  });

  it('hides the arrows when there is nothing else to walk to', () => {
    show({ current: 'a', items: [ITEMS[0]] });
    expect(viewer().querySelector('.nav')).toBeNull();
    expect(viewer().querySelector('.caption').textContent.trim()).toBe('harbor.jpg');
  });
});

describe('opened for a plugin', () => {
  /** A plugin's panel as the host lays it: a root, its button and its field in a shadow root. */
  function panel() {
    const root = document.createElement('div');
    root.className = 'azimut-plugin-root';
    const inside = document.createElement('div');
    root.append(inside);
    document.body.append(root);
    inside.attachShadow({ mode: 'open' }).innerHTML = '<button>Follow</button>';
    const button = inside.shadowRoot.querySelector('button');
    return { root, key: (key) => button.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, composed: true, cancelable: true })) };
  }

  it('lies under the panel, which keeps every key pressed in it', () => {
    show({ current: 'a', underPlugins: true });
    const chat = panel();
    expect(viewer().classList.contains('under-plugins')).toBe(true);
    for (const key of ['Escape', ' ', 'ArrowRight']) chat.key(key);
    expect([closed, moved]).toEqual([0, []]);
    // the same keys anywhere else are the viewer's
    press('ArrowRight');
    press('Escape');
    expect([closed, moved]).toEqual([1, ['b']]);
    chat.root.remove();
  });

  it('closes before the plugin moves the app on', () => {
    show({ current: 'a', underPlugins: true });
    closeUnderPlugins();
    expect(closed).toBe(1);
  });

  it('leaves one the analyst opened over the panel, and theirs to close', () => {
    show({ current: 'a' });
    const chat = panel();
    expect(viewer().classList.contains('under-plugins')).toBe(false);
    closeUnderPlugins();
    expect(closed).toBe(0);
    chat.key('Escape');
    expect(closed).toBe(1);
    chat.root.remove();
  });
});

describe('another tool on screen', () => {
  afterEach(() => (uiState.tool = 'overview'));

  it('closes the file instead of leaving it over that tool', () => {
    uiState.tool = 'media';
    show({ current: 'a' });
    flushSync();
    expect(closed).toBe(0);
    uiState.tool = 'satellite';
    flushSync();
    expect(closed).toBe(1);
  });
});

describe('a file the browser cannot read', () => {
  it('says so instead of drawing a broken picture', () => {
    show({ current: 'a' });
    viewer().querySelector('img').dispatchEvent(new Event('error'));
    flushSync();
    expect(viewer().querySelector('img')).toBeNull();
    expect(viewer().querySelector('.unreadable').textContent).toBe('This browser cannot show this file.');
    expect(viewer().querySelector('.caption').textContent).toContain('harbor.jpg');
  });
});
