import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { expect, it } from 'vitest';

// Past 20 MB of source svelte-check read 261 files out of 3,400 and still said "0 errors",
// a broken component included.
it('has svelte-check read every file, however much source there is', () => {
  const config = readFileSync(fileURLToPath(new URL('../../jsconfig.json', import.meta.url)), 'utf8');
  expect(config).toMatch(/"disableSizeLimit": true/);
});
