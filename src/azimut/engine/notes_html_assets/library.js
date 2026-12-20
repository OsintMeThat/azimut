/* A library exported for reading (engine/libraryexport.py): the search through every page's
   words, and the way on at the end of a page. A plain script, read from the disk as from a
   server: it fetches nothing, and loads the words (search.js) beside it the first time the
   search is used. */
(function () {
  'use strict';
  const doc = document;
  const MAX_HITS = 30;
  const WAIT = 120;
  const SNIPPET = 160;
  const fold = (text) => String(text || '').normalize('NFD').replace(/\p{M}+/gu, '').toLowerCase();
  let pages = null;
  let loading = null;

  /** Every page's words, loaded once; each folded once so a search ignores case and accents. */
  function load(root) {
    if (pages) return Promise.resolve(pages);
    if (!loading) {
      loading = new Promise((resolve) => {
        const script = doc.createElement('script');
        script.src = `${root}notes/assets/search.js`;
        script.onload = () => {
          const read = Array.isArray(window.azLibrarySearch) ? window.azLibrarySearch : [];
          pages = read.map((page) => ({ ...page, title: fold(page.t), words: fold(page.x) }));
          resolve(pages);
        };
        script.onerror = () => { pages = []; resolve(pages); };
        doc.head.appendChild(script);
      });
    }
    return loading;
  }

  /** The pages holding every word asked, those naming it in their title first, then the most mentions. */
  function find(query) {
    const words = fold(query).split(/\s+/).filter(Boolean);
    if (!words.length || !pages) return [];
    const hits = [];
    for (const page of pages) {
      if (!words.every((word) => page.title.includes(word) || page.words.includes(word))) continue;
      let score = 0;
      for (const word of words) {
        if (page.title.includes(word)) score += 1000;
        for (let at = page.words.indexOf(word), seen = 0; at >= 0 && seen < 200; seen += 1) {
          score += 1;
          at = page.words.indexOf(word, at + word.length);
        }
      }
      hits.push({ page, score, words });
    }
    hits.sort((a, b) => b.score - a.score);
    return hits.slice(0, MAX_HITS);
  }

  /**
   * Where a place in a page's folded words is in its words as written. Folding keeps a Latin text's
   * length; one it changes (Hangul, which it spells out, or a text written decomposed) is read once,
   * letter by letter, the first time one of its places is asked.
   */
  function written(page, at) {
    const text = page.x || '';
    if (page.words.length === text.length) return at;
    if (!page.places) {
      page.places = [];
      let index = 0;
      for (const char of text) {
        for (let left = fold(char).length; left > 0; left -= 1) page.places.push(index);
        index += char.length;
      }
    }
    return page.places[at] ?? text.length;
  }

  /** The words round the first one found, each word asked marked. */
  function snippet(page, words, into) {
    const first = Math.min(...words.map((word) => page.words.indexOf(word)).filter((at) => at >= 0));
    const text = page.x || '';
    if (!Number.isFinite(first)) {
      into.textContent = text.slice(0, SNIPPET);
      return;
    }
    const start = Math.max(0, written(page, first) - 50);
    const piece = (start ? '…' : '') + text.slice(start, start + SNIPPET) + (start + SNIPPET < text.length ? '…' : '');
    const folded = Array.from(piece, (char) => fold(char));
    const flat = folded.join('');
    const marked = new Array(folded.length).fill(false);
    for (const word of words) {
      for (let at = flat.indexOf(word); at >= 0; at = flat.indexOf(word, at + word.length)) {
        let offset = 0;
        folded.forEach((part, index) => {
          if (offset + part.length > at && offset < at + word.length) marked[index] = true;
          offset += part.length;
        });
      }
    }
    let run = '';
    let inside = false;
    const chars = Array.from(piece);
    const flush = () => {
      if (!run) return;
      if (inside) {
        const mark = doc.createElement('mark');
        mark.textContent = run;
        into.append(mark);
      } else into.append(run);
      run = '';
    };
    chars.forEach((char, index) => {
      if (marked[index] !== inside) {
        flush();
        inside = marked[index];
      }
      run += char;
    });
    flush();
  }

  function show(box, hits, root, query) {
    box.textContent = '';
    if (!hits.length) {
      const none = doc.createElement('p');
      none.className = 'azlib-none';
      none.textContent = query.trim() ? 'Nothing found.' : '';
      box.append(none);
    }
    for (const { page, words } of hits) {
      const link = doc.createElement('a');
      link.className = 'azlib-hit';
      link.href = root + page.h;
      link.setAttribute('role', 'option');
      const title = doc.createElement('b');
      title.textContent = page.t;
      title.dir = 'auto';
      link.append(title);
      if (page.w) {
        const where = doc.createElement('small');
        where.textContent = page.w;
        link.append(where);
      }
      const said = doc.createElement('span');
      said.dir = 'auto';
      snippet(page, words, said);
      link.append(said);
      box.append(link);
    }
    box.hidden = !query.trim();
  }

  function wire(finder) {
    const input = finder.querySelector('.azlib-search');
    const box = finder.querySelector('.azlib-results');
    if (!input || !box) return;
    const holder = finder.closest('[data-root]');
    const root = holder ? holder.getAttribute('data-root') || '' : '';
    let timer = 0;
    let chosen = -1;
    const choose = (step) => {
      const hits = [...box.querySelectorAll('.azlib-hit')];
      if (!hits.length) return;
      chosen = (chosen + step + hits.length) % hits.length;
      hits.forEach((hit, index) => hit.setAttribute('aria-selected', String(index === chosen)));
      hits[chosen].scrollIntoView({ block: 'nearest' });
    };
    let shown = null;
    const run = () => load(root).then(() => {
      chosen = -1;
      shown = input.value;
      show(box, find(input.value), root, input.value);
    });
    input.addEventListener('focus', () => { load(root); });
    input.addEventListener('input', () => {
      clearTimeout(timer);
      timer = setTimeout(run, WAIT);
    });
    input.addEventListener('keydown', (event) => {
      if (event.key === 'ArrowDown') { event.preventDefault(); choose(1); }
      else if (event.key === 'ArrowUp') { event.preventDefault(); choose(-1); }
      else if (event.key === 'Escape') { box.hidden = true; }
      else if (event.key === 'Enter') {
        event.preventDefault();
        clearTimeout(timer);
        // the hit chosen with the arrows, among those shown for these words; else the first found
        const open = () => {
          const hit = box.querySelectorAll('.azlib-hit')[Math.max(0, chosen)];
          if (hit) window.location.assign(hit.href);
        };
        if (shown === input.value && !box.hidden) open();
        else run().then(open);
      }
    });
    doc.addEventListener('click', (event) => {
      if (!finder.contains(event.target)) box.hidden = true;
    });
  }

  /** At the end of a page, the pages before and after it in reading order, by their titles; none on a
   * map page, which the map fills, whose bar then stands over it. */
  function wayOn() {
    const bar = doc.querySelector('.azlib-bar');
    if (!bar || doc.querySelector('.azlib-gone')) return;
    if (doc.querySelector('.az-mappage')) {
      doc.documentElement.classList.add('azlib-paged');
      return;
    }
    const steps = [['prev', 'Previous'], ['next', 'Next']].map(([kind, said]) => {
      const link = bar.querySelector(`a.azlib-${kind}`);
      if (!link) return doc.createElement('span');
      const step = doc.createElement('a');
      step.className = `azlib-${kind}`;
      step.rel = kind;
      step.href = link.getAttribute('href');
      const label = doc.createElement('small');
      label.textContent = said;
      const title = doc.createElement('span');
      title.textContent = link.title;
      title.dir = 'auto';
      step.append(label, title);
      return step;
    });
    if (!steps.some((step) => step.tagName === 'A')) return;
    const nav = doc.createElement('nav');
    nav.className = 'azlib-end';
    nav.setAttribute('aria-label', 'Reading order');
    nav.append(...steps);
    doc.body.append(nav);
  }

  doc.querySelectorAll('.azlib-find').forEach(wire);
  wayOn();
}());
