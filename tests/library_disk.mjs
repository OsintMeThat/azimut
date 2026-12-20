// A library export opened from the disk, as its reader opens it (`engine/libraryexport.py`):
// run by `tests/test_library_export.py` with the unzipped folder and what to look for.
//
//   node tests/library_disk.mjs <spec.json> <firefox|chromium>...
//
// The spec names the folder (`root`, the one holding index.html), a word the search finds and the
// page it is on, a page showing pictures, a page whose mention of another note opens it, and the
// page Next opens from another.
// Every request that is not a file is refused and counted: the export must fetch nothing.
// Firefox runs as a stock one does: Playwright's build lets pages read their neighbours
// (`security.fileuri.strict_origin_policy` false), which a reader's Firefox never does.
// Prints one JSON line per browser and exits 1 when anything failed.
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { pathToFileURL } from 'node:url';

const require = createRequire(new URL('../frontend/package.json', import.meta.url));
const { firefox, chromium } = require('playwright');

const spec = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const engines = { firefox, chromium };
const options = { firefox: { firefoxUserPrefs: { 'security.fileuri.strict_origin_policy': true } }, chromium: {} };
const at = (relative) => pathToFileURL(`${spec.root}/${relative}`).href;
let failed = false;

async function run(name) {
  const problems = [];
  const browser = await engines[name].launch({ headless: true, ...options[name] });
  try {
    const page = await browser.newPage();
    const fetched = [];
    await page.route('**/*', (route) => {
      const url = route.request().url();
      if (url.startsWith('file:')) return route.continue();
      fetched.push(url);
      return route.abort();
    });
    page.on('console', (message) => {
      const text = message.text();
      // the one refusal asked for: whether the browser lets a page read its neighbour
      if (/content.security.policy|refused|blocked/i.test(text) && !text.includes('README.txt')) {
        problems.push(`console: ${text.slice(0, 200)}`);
      }
    });
    page.on('pageerror', (error) => problems.push(`script error: ${error.message}`));
    const pictures = async () => page.evaluate(() => Promise.all([...document.images].map(
      (image) => image.decode().then(() => image.naturalWidth, () => 0))));
    const check = (ok, said) => { if (!ok) problems.push(said); };

    // the cover
    await page.goto(at('index.html'));
    check(await page.locator('h1').textContent() === spec.title, 'the cover names the library');
    const listed = await page.locator('.azlib-notes a').count();
    check(listed === spec.pages, `the cover lists ${spec.pages} pages, not ${listed}`);
    // as a stock browser: a page cannot fetch its neighbour, so nothing may rely on it
    const reads = await page.evaluate(async () => {
      try { await (await fetch('README.txt')).text(); return true; } catch { return false; }
    });
    check(!reads, 'the browser lets a page read its neighbours, as no stock one does');

    // the search, from the cover: its words load on first use and the hit opens its page
    await page.fill('.azlib-cover .azlib-search', spec.search.query);
    const hit = page.locator('.azlib-cover .azlib-hit').first();
    await hit.waitFor({ timeout: 5000 });
    check((await hit.locator('mark').count()) > 0, 'the search marks the word it found');
    await hit.click();
    await page.waitForURL(at(spec.search.page));

    // a page: the reader and the frame ran, every picture and face is drawn
    await page.goto(at(spec.pictures));
    check(await page.evaluate(() => document.documentElement.classList.contains('az-js')), 'the reader ran');
    const drawn = await pictures();
    check(drawn.length > 0 && drawn.every((width) => width > 0), `pictures drawn: ${JSON.stringify(drawn)}`);
    check(await page.locator('.azlib-end').count() === 1, 'the way on is at the end of the page');
    const faces = await page.evaluate(async () => {
      await document.fonts.ready;
      return [...document.fonts].map((face) => face.status);
    });
    check(faces.every((status) => status !== 'error'), `faces: ${faces.join(',')}`);

    // a mention of another note of the library opens its page
    await page.goto(at(spec.mention.from));
    await page.locator(`a.az-ref[href="${spec.mention.href}"]`).first().click();
    await page.waitForURL(at(spec.mention.to));

    // Next in reading order, and the search from a page
    await page.goto(at(spec.next.from));
    await page.locator('.azlib-bar a.azlib-next').click();
    await page.waitForURL(at(spec.next.to));
    await page.fill('.azlib-bar .azlib-search', spec.search.query);
    await page.locator('.azlib-bar .azlib-hit').first().waitFor({ timeout: 5000 });

    check(fetched.length === 0, `fetched: ${fetched.join(' ')}`);
    return { browser: name, ok: problems.length === 0, problems, pictures: drawn.length };
  } catch (error) {
    problems.push(String(error.message || error).split('\n')[0]);
    return { browser: name, ok: false, problems };
  } finally {
    await browser.close();
  }
}

for (const name of process.argv.slice(3)) {
  const said = await run(name);
  failed ||= !said.ok;
  console.log(JSON.stringify(said));
}
process.exit(failed ? 1 : 0);
