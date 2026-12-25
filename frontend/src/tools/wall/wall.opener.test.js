import { describe, expect, it } from 'vitest';
import { uiState } from '../../lib/state.svelte.js';
import { wallOpener } from './wall.opener.js';

const picture = (attrs) => ({ type: 'media', attrs });

describe('a picture of a wall in a note', () => {
  it('opens the wall at the day and in the reading it shows', () => {
    const entity = picture({ wall_spec: '.walls/ring.json', wall_day: '2016-09-03', wall_view: 'orbat' });
    expect(wallOpener.accepts(entity)).toBe(true);
    wallOpener.open(entity);
    expect(uiState.openWall).toEqual({ name: 'ring', day: '2016-09-03', view: 'orbat' });
    expect(uiState.tool).toBe('wall');
  });

  it('leaves every other picture to its own opener', () => {
    expect([picture({}), picture({ wall_spec: '' }), { type: 'proof', attrs: { wall_spec: '.walls/ring.json' } }].map(wallOpener.accepts)).toEqual([false, false, false]);
  });
});
