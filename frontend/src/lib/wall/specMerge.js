/**
 * Carrying what was changed on one copy of a wall over to another.
 *
 * `carry(target, from, to)` makes on `target` the changes that led from `from` to `to`, and
 * leaves the rest of it alone. Undo is this, backwards: a step takes back its own cards without
 * moving the camera or the day chosen since. A wall saved from two tabs is this too: what was
 * done here is done again on what the other one kept.
 *
 * A list of ids is read as a set, a list of things carrying an `id` by those ids; `target` is
 * changed in place, so the canvas redraws only what moved.
 */
const plainObject = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);
const copy = (value) => (value === undefined ? undefined : JSON.parse(JSON.stringify(value)));
export const same = (a, b) => a === b || JSON.stringify(a) === JSON.stringify(b);

const byId = (list) => new Map(list.map((item) => [item.id, item]));
const named = (list) => list.every((item) => plainObject(item) && typeof item.id === 'string');
const flat = (list) => list.every((item) => typeof item !== 'object');

function carryNamed(target, from, to) {
  const was = byId(from);
  const now = byId(to);
  for (const id of was.keys()) {
    if (now.has(id)) continue;
    const at = target.findIndex((item) => item.id === id);
    if (at >= 0) target.splice(at, 1);
  }
  for (const [id, item] of now) {
    const held = target.find((entry) => entry.id === id);
    if (!was.has(id)) {
      if (!held) target.push(copy(item));
    } else if (held) carry(held, was.get(id), item);
  }
}

function carrySet(target, from, to) {
  // nobody else touched it: the order asked is the order kept
  const next = same(target, from) ? [...to] : [...target.filter((id) => !from.includes(id) || to.includes(id)), ...to.filter((id) => !from.includes(id) && !target.includes(id))];
  target.splice(0, target.length, ...next);
}

export function carry(target, from, to) {
  for (const key of new Set([...Object.keys(from ?? {}), ...Object.keys(to ?? {})])) {
    const [was, now] = [from?.[key], to?.[key]];
    if (same(was, now)) continue;
    const held = target[key];
    if (!(key in (to ?? {}))) delete target[key];
    else if (plainObject(was) && plainObject(now) && plainObject(held)) carry(held, was, now);
    else if ([was, now, held].every(Array.isArray) && [...was, ...now, ...held].length && named([...was, ...now, ...held])) carryNamed(held, was, now);
    else if ([was, now, held].every(Array.isArray) && flat([...was, ...now, ...held])) carrySet(held, was, now);
    else target[key] = copy(now);
  }
  return target;
}
