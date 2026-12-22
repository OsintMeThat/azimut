import { readFileSync } from 'node:fs';
import { afterEach, describe, expect, it } from 'vitest';
import { Window } from 'happy-dom';

/**
 * What a library exported for reading does when it is read (`engine/notes_html_assets/library.js`,
 * `engine/libraryexport.py`): its search through every page's words, loaded beside the page the
 * first time it is used, and the way on at the end of a page. Each case is a page of its own.
 */

const FRAME = readFileSync(new URL('../../../../src/azimut/engine/notes_html_assets/library.js', import.meta.url), 'utf8');
const PAGES = [
  { h: 'notes/ambush.html', t: 'Ambush on the road', w: 'Leads', x: 'The column was hit at the junction near the bridge.' },
  { h: 'notes/cote.html', t: "Côte d'Ivoire — résumé", w: 'Leads › Background', x: 'Plain words about Abidjan, by the junction.' },
  { h: 'notes/method.html', t: 'Method', w: 'Appendix', x: 'How we date things. The junction again, and the junction.' },
];
const FIND = '<div class="azlib-find"><input class="azlib-search" type="search"><div class="azlib-results" hidden></div></div>';

let window;
afterEach(async () => {
  await window?.happyDOM.close();
  window = null;
});

/** A page holding `body` and the frame's script, the words' script stood in for and each ask counted. */
async function page(body, { web = '' } = {}) {
  window = new Window({
    url: 'file:///library/index.html',
    settings: { enableJavaScriptEvaluation: true, suppressInsecureJavaScriptEnvironmentWarning: true },
  });
  window.document.write(`<!doctype html><html lang="en"${web ? ` data-web="${web}"` : ''}><head></head><body>${body}<script>${FRAME}</script></body></html>`);
  await window.happyDOM.waitUntilComplete();
  const asked = [];
  window.document.head.appendChild = (node) => {
    asked.push(node.getAttribute('src'));
    window.azLibrarySearch = window.pages || PAGES;
    setTimeout(() => node.onload());
    return node;
  };
  return { doc: window.document, asked };
}

async function type(input, words) {
  input.value = words;
  input.dispatchEvent(new window.Event('input', { bubbles: true }));
  await new Promise((done) => setTimeout(done, 200));
  await window.happyDOM.waitUntilComplete();
}

const key = (node, name) => node.dispatchEvent(new window.KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true }));

describe('the search', () => {
  it('loads every page\'s words once, from beside the cover or a page, and fetches nothing', async () => {
    const { doc, asked } = await page(`<header data-root="">${FIND}</header>`);
    const input = doc.querySelector('.azlib-search');
    input.dispatchEvent(new window.Event('focus'));
    await type(input, 'junction');
    await type(input, 'bridge');
    expect(asked).toEqual(['notes/assets/search.js']);
    const onPage = await page(`<nav class="azlib-bar" data-root="../">${FIND}</nav>`);
    await type(onPage.doc.querySelector('.azlib-search'), 'junction');
    expect(onPage.asked).toEqual(['../notes/assets/search.js']);
    expect(onPage.doc.querySelector('.azlib-hit').getAttribute('href')).toBe('../notes/method.html');
    expect(FRAME).not.toMatch(/fetch\(|XMLHttpRequest|WebSocket|sendBeacon|https?:\/\/|innerHTML/);
  });

  it('finds the pages holding every word, case and accents aside, those naming it in their title first', async () => {
    const { doc } = await page(`<header data-root="">${FIND}</header>`);
    const input = doc.querySelector('.azlib-search');
    await type(input, 'JUNCTION');
    // the most mentions first
    expect([...doc.querySelectorAll('.azlib-hit')].map((hit) => hit.getAttribute('href')))
      .toEqual(['notes/method.html', 'notes/ambush.html', 'notes/cote.html']);
    await type(input, 'junction bridge');
    expect([...doc.querySelectorAll('.azlib-hit b')].map((title) => title.textContent)).toEqual(['Ambush on the road']);
    await type(input, 'cote resume');
    const hit = doc.querySelector('.azlib-hit');
    expect(hit.querySelector('b').textContent).toBe("Côte d'Ivoire — résumé");
    expect(hit.querySelector('small').textContent).toBe('Leads › Background');
    await type(input, 'abidjan');
    expect(doc.querySelector('.azlib-hit mark').textContent).toBe('Abidjan');
    expect(doc.querySelector('.azlib-results').hidden).toBe(false);
  });

  it('says when nothing is found, chooses with the arrows, opens the one chosen on Enter and hides on Escape', async () => {
    const { doc } = await page(`<header data-root="">${FIND}</header>`);
    const opened = [];
    window.location.assign = (address) => opened.push(address);
    const input = doc.querySelector('.azlib-search');
    await type(input, 'nowhere at all');
    expect(doc.querySelector('.azlib-none').textContent).toBe('Nothing found.');
    await type(input, 'junction');
    key(input, 'ArrowDown');
    key(input, 'ArrowDown');
    expect([...doc.querySelectorAll('.azlib-hit')].map((hit) => hit.getAttribute('aria-selected')))
      .toEqual(['false', 'true', 'false']);
    key(input, 'Enter');
    await window.happyDOM.waitUntilComplete();
    expect(opened.map((address) => address.split('/').pop())).toEqual(['ambush.html']);
    key(input, 'Escape');
    expect(doc.querySelector('.azlib-results').hidden).toBe(true);
  });

  it('marks the word found where folding changes a text\'s length, Hangul spelled out', async () => {
    const { doc } = await page(`<header data-root="">${FIND}</header>`);
    window.pages = [{ h: 'notes/ko.html', t: '보고서', w: '', x: `${'가나다라마바사 '.repeat(30)}항구 근처에서 검색어를 찾았다.` }];
    const input = doc.querySelector('.azlib-search');
    await type(input, '검색어');
    expect(doc.querySelector('.azlib-hit mark').textContent).toBe('검색어');
  });
});

describe('the way on', () => {
  const bar = (prev, next) => `<nav class="azlib-bar" data-root="../">${prev}${next}</nav><main><p>Words.</p></main>`;
  const PREV = '<a class="azlib-prev" rel="prev" href="ambush.html" title="Ambush on the road">Previous</a>';
  const NEXT = '<a class="azlib-next" rel="next" href="method.html" title="Method">Next</a>';

  it('ends a page with the pages before and after it, by their titles', async () => {
    const { doc } = await page(bar(PREV, NEXT));
    const end = doc.querySelector('nav.azlib-end');
    expect(end.parentElement).toBe(doc.body);
    expect([...end.querySelectorAll('a')].map((link) => [link.getAttribute('href'), link.textContent]))
      .toEqual([['ambush.html', 'PreviousAmbush on the road'], ['method.html', 'NextMethod']]);
    const first = await page(bar('<span class="azlib-prev" aria-disabled="true">Previous</span>', NEXT));
    const steps = [...first.doc.querySelector('nav.azlib-end').children];
    expect(steps.map((step) => step.tagName)).toEqual(['SPAN', 'A']);
  });

  it('leaves alone a map page, whose bar stands over its map, and the page of a note left out', async () => {
    const mapped = await page(`${bar(PREV, NEXT)}<div class="az-mappage"></div>`, { web: 'map' });
    expect(mapped.doc.querySelector('.azlib-end')).toBeNull();
    expect(mapped.doc.documentElement.classList.contains('azlib-paged')).toBe(true);
    // a note asking to be a map page that holds no map reads as an article
    const article = await page(bar(PREV, NEXT), { web: 'map' });
    expect(article.doc.querySelector('.azlib-end')).not.toBeNull();
    expect(article.doc.documentElement.classList.contains('azlib-paged')).toBe(false);
    const gone = await page(`${bar(PREV, NEXT)}<main class="azlib-gone"><p>This note is not in this export.</p></main>`);
    expect(gone.doc.querySelector('.azlib-end')).toBeNull();
  });
});
