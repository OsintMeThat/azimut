import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { INSTALL_WARNING, PLUGIN_HELP, SCOUT_HELP } from './pluginHelp.js';

const TAB = readFileSync(new URL('../tools/settings/PluginsTab.svelte', import.meta.url), 'utf8');

describe('what Settings › Plugins says on hover', () => {
  it('says one short clause per control, in the terse register of the app', () => {
    for (const [key, text] of Object.entries(PLUGIN_HELP)) {
      expect(text, key).toMatch(/^[A-Z]/);
      expect(text, key).not.toMatch(/\.$/);
      expect(text, key).not.toContain('—');
      expect(text.length, key).toBeLessThanOrEqual(90);
    }
  });

  it('has no text left that no control shows', () => {
    for (const key of Object.keys(PLUGIN_HELP)) expect(TAB, key).toContain(`HELP.${key}`);
  });

  it('titles every control of the tab', () => {
    const markup = TAB.slice(TAB.indexOf('</script>'));
    const controls = tags(markup, /<(input|button|select|summary|a)\b/g);
    expect(controls.length).toBeGreaterThanOrEqual(4);
    for (const control of controls) expect(control, control).toMatch(/\btitle=/);
  });

  it('warns before an install, saying once that only the maintainer\'s signed plugins install', () => {
    expect(INSTALL_WARNING).toMatch(/runs code on this computer/);
    expect(INSTALL_WARNING).toMatch(/only plugins signed by its maintainer\.$/);
    expect(TAB).toContain('INSTALL_WARNING');
    // said in the warning alone: no hover or note repeats it
    for (const text of Object.values(PLUGIN_HELP)) expect(text).not.toMatch(/sign|trust/i);
    expect(TAB.slice(TAB.indexOf('</script>'))).not.toMatch(/signed|trust/);
  });
});

describe('what Scout\'s bubble says on hover', () => {
  const BUBBLE = readFileSync(new URL('../components/ScoutBubble.svelte', import.meta.url), 'utf8');

  it('titles every control, with no text left that none shows', () => {
    for (const [key, text] of Object.entries(SCOUT_HELP)) {
      expect(BUBBLE, key).toContain(`title={HELP.${key}}`);
      expect(text, key).toMatch(/^[A-Z][^—]{5,88}[^.]$/);
    }
    const markup = BUBBLE.slice(BUBBLE.indexOf('</script>'), BUBBLE.indexOf('<style>'));
    for (const control of tags(markup, /<(input|button|a)\b/g)) expect(control, control).toMatch(/\btitle=/);
  });
});

/** Every opening tag a pattern starts, whole: braces hold `=>` without ending the tag. */
function tags(markup, start) {
  const found = [];
  for (const match of markup.matchAll(start)) {
    let depth = 0;
    let end = match.index;
    for (; end < markup.length; end += 1) {
      const char = markup[end];
      if (char === '{') depth += 1;
      else if (char === '}') depth -= 1;
      else if (char === '>' && depth === 0) break;
    }
    found.push(markup.slice(match.index, end + 1));
  }
  return found;
}
