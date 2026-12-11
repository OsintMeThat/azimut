/**
 * Reactive props for `LandmarksMap.render.test.js`: a prop the test changes after mounting (an area
 * opened from a saved search) only reaches the map through state, and runes only work in a
 * `.svelte.js` module.
 */
export function liveProps(initial) {
  const props = $state(initial);
  return props;
}
