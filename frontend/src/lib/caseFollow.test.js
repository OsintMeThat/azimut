import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';

/** Which tools wait to be in front before reading the case again (`followCase`), and which may not. */

describe('the tools that only list the case', () => {
  const read = (path) => readFileSync(new URL(`../${path}.svelte`, import.meta.url), 'utf8');
  // the effects each still follows while hidden, and why
  const WHILE_HIDDEN = {
    'tools/Satellite': 1, // the layer open for editing, which Compare edits too
    'tools/Notebook': 1, // its libraries, which an open note draws from
  };
  it.each([
    'tools/Timeline', 'tools/Board', 'tools/Graph', 'tools/Files', 'tools/MediaLibrary', 'tools/Detect', 'tools/Horizon',
    'tools/Compare', 'tools/MapPlate', 'tools/Landmarks', 'tools/landmarks/LandmarksMap', 'tools/Notebook', 'tools/Satellite',
    'tools/ReverseSearch', 'tools/overview/ToGeolocate', 'tools/overview/NoteTasks', 'tools/wall/WallHome',
    'components/EntityDetails', 'components/EntityImages', 'components/EntitySummary', 'components/ShownIn', 'components/SheetHome',
  ])('%s waits to be in front', (path) => {
    const source = read(path);
    expect(source).toContain('const follow = followCase();');
    const following = source.match(/\bcaseState\.rev\b/g) ?? [];
    expect(following).toHaveLength(WHILE_HIDDEN[path] ?? 0);
  });

  it('are told which tool they stand in by the app', () => {
    expect(read('App')).toContain('<ToolHost tool={tool.id} component={ToolComponent} />');
  });
});
