/** A copy of a wall, opened, and once what a copy shares with the wall it came from. */
import { toast } from '../../../lib/state.svelte.js';

export async function copyWall(wall, name) {
  await wall.copy(name);
  toast('What you change about people and units changes on every wall.', 'info', 7000);
}
