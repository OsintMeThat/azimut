import { expect, it } from 'vitest';

/**
 * A component calling a Svelte helper it never imported is no error to svelte-check, and only
 * fails once the line runs: a tab that lists nothing.
 */
const HELPERS = ['untrack', 'tick', 'onMount', 'onDestroy', 'getContext', 'setContext', 'mount', 'unmount', 'flushSync'];
const sources = import.meta.glob('../**/*.svelte', { query: '?raw', import: 'default', eager: true });

it('every component imports the Svelte helpers it calls', () => {
  const missing = [];
  for (const [path, source] of Object.entries(sources)) {
    const script = [...source.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map((found) => found[1]).join('\n')
      .replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|\s)\/\/.*$/gm, '');
    const imported = new Set([...script.matchAll(/import \{([^}]*)\} from 'svelte'/g)].flatMap((found) => found[1].split(',').map((name) => name.trim())));
    for (const name of HELPERS) {
      const own = new RegExp(`(function|const|let) ${name}\\b|[{,]\\s*${name}\\s*[,}]`).test(script);
      if (!imported.has(name) && !own && new RegExp(`(^|[^.\\w$])${name}\\(`, 'm').test(script)) missing.push(`${path}: ${name}`);
    }
  }
  expect(Object.keys(sources).length).toBeGreaterThan(100);
  expect(missing).toEqual([]);
});
