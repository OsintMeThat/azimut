// @vitest-environment happy-dom
import { expect, it } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import MediaViewer from './MediaViewer.svelte';

/** The video on screen asked for again at another moment, as a plugin's `show` does. */

it('moves the video already on screen when it is asked for at another moment', () => {
  const props = $state({
    caseId: 'case-a',
    items: [{ key: 'b', path: 'media/departure.mp4', kind: 'video', name: 'departure.mp4' }],
    current: 'b',
    start: null,
  });
  const live = mount(MediaViewer, { target: document.body, props });
  flushSync();
  const video = document.querySelector('.viewer video');
  let paused = 0;
  video.pause = () => (paused += 1);
  Object.defineProperty(video, 'readyState', { configurable: true, value: 1 });
  Object.defineProperty(video, 'duration', { configurable: true, value: 60 });
  // playing for the analyst, then asked for at a moment
  props.start = { key: 'b', time: 45 };
  flushSync();
  expect([video.currentTime, paused]).toEqual([45, 1]);
  // moved along since, and the same moment asked for again
  video.currentTime = 3;
  props.start = { key: 'b', time: 45 };
  flushSync();
  expect([video.currentTime, paused]).toEqual([45, 2]);
  expect(document.querySelector('.viewer video')).toBe(video);
  unmount(live);
});
