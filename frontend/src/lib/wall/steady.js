/**
 * Values made again at every turn of the days, kept the same object while they say the same, so
 * that a day redraws only the cards it changes (`Orbat.svelte`).
 */

/** Whether two plain values say the same. An entity or any other object made once is met as itself. */
export function alike(a, b, depth = 4) {
  if (Object.is(a, b)) return true;
  if (!depth || typeof a !== 'object' || typeof b !== 'object' || !a || !b || Array.isArray(a) !== Array.isArray(b)) return false;
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length && keys.every((key) => alike(a[key], b[key], depth - 1));
}

/**
 * `steady()` answers how to keep a `Map(id → value)`: each value the one given last time while it
 * is alike, and the map itself while nothing in it changed.
 */
export function steady() {
  let kept = new Map();
  return (entries) => {
    const next = new Map();
    const before = kept.keys();
    let changed = false;
    for (const [id, value] of entries) {
      const was = kept.get(id);
      const same = was !== undefined && alike(was, value);
      changed ||= !same || before.next().value !== id;
      next.set(id, same ? was : value);
    }
    if (changed || next.size !== kept.size) kept = next;
    return kept;
  };
}
