/**
 * An order of battle ready to draw: which units are folded for the room there is, and the room
 * each force keeps through the days (`planOrbat`), then a day of it (`drawOrbat`).
 *
 * The plan is made again when the case, the wall's own choices or the window change; a day costs
 * only its drawing, so dragging the days stays smooth on a wall of hundreds.
 */
import { foldedOf, foldOrder, READABLE } from './orbatFold.js';
import { layoutOrbat, reserveOf } from './orbatLayout.js';
import { forcesAt, sample } from './orbatTree.js';

/** How many days are measured for the room a force needs. */
const DAYS = 40;

/** The days the wall's shape changes on, drawn as trees: `{ forests, full }`, `full` the one holding most. */
export function readDays(tree, spec, today) {
  const { turns } = tree;
  const days = [...new Set([...(turns.length ? [turns[0] - 1] : []), ...sample(turns, DAYS), today])];
  const forests = days.map((day) => forcesAt(tree, spec, day));
  let full = forests.at(-1);
  for (const forest of forests) if (forest.nodes.size > full.nodes.size) full = forest;
  return { forests, full };
}

/** `{ folded: Set, reserve }`. `room` is the canvas in pixels, `{ w, h }`, null to fold only what is folded by hand. */
export function planOrbat({ tree, days, lives, spec, opened = new Set(), room = null, sites = null }) {
  const fits = (folded) => {
    if (!room) return true;
    const { box } = layoutOrbat({ forest: days.full, tree, folded, sites });
    return !box || (box.w * READABLE <= room.w && box.h * READABLE <= room.h);
  };
  const folded = foldedOf({ order: room ? foldOrder(days.full, lives) : [], folds: spec.orbat.folds, opened, fits });
  return { folded, reserve: reserveOf({ forests: days.forests, tree, roots: spec.orbat.roots, folded, sites }) };
}

/** One day of the plan: `layoutOrbat`'s drawing and the `forest` it is of. */
export function drawOrbat({ tree, spec, plan, day, sites = null }) {
  const forest = forcesAt(tree, spec, day);
  return { forest, ...layoutOrbat({ forest, tree, folded: plan.folded, sites, reserve: plan.reserve }) };
}
