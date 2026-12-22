<script module>
  /**
   * The pages drawn lately, by case and note, each with the text, the look and the state of the
   * case it was drawn from: a note opened again (Back, Previous, the tree) shows at once while
   * its text, and what it embeds, are the same. A few only, each a whole page with its pictures.
   */
  const KEPT = 8;
  const kept = new Map();

  function keptPage(key, text, look, rev) {
    const hit = kept.get(key);
    if (!hit || hit.text !== text || hit.look !== look || hit.rev !== rev) return '';
    kept.delete(key);
    kept.set(key, hit);
    return hit.html;
  }

  function keepPage(key, text, look, rev, html) {
    kept.delete(key);
    kept.set(key, { text, look, rev, html });
    while (kept.size > KEPT) kept.delete(kept.keys().next().value);
  }
</script>

<script>
  /**
   * A note read: the page its HTML export would write (`notes/html/preview`, the internal
   * edition, lighter pictures), drawn as a browser reads it (`HtmlPage.svelte`) and drawn
   * again when the text changes elsewhere. Until the page is on screen the place says it is
   * being drawn, a long note taking a few seconds. It says which line of the note is read at
   * the top (`onat`), opens at a line asked (`goLine`), hands up a link to another note
   * (`onnote`) and a double-click's line (`online`), so Write opens where the reader was.
   */
  import { onDestroy, untrack } from 'svelte';
  import { htmlPreview } from '../../lib/notes/preview.js';
  import { caseState } from '../../lib/state.svelte.js';
  import HtmlPage from './HtmlPage.svelte';

  let {
    caseId, note, title = '', text = '', look = null, line = null,
    onat = () => {}, onnote = () => {}, online = () => {}, onfind = () => {}, onfound = () => {}, onshown = () => {},
  } = $props();

  let html = $state('');
  let busy = $state(false);
  let error = $state('');
  let ready = $state(false);
  let view = $state(null);
  /** What the page being drawn is drawn from, to keep it once it comes. */
  let asked = null;

  const page = htmlPreview({
    onresult: (answer) => {
      html = answer.html;
      error = '';
      if (asked) keepPage(asked.key, asked.text, asked.look, asked.rev, answer.html);
    },
    onerror: (message) => { error = message; },
    onbusy: (flag) => { busy = flag; },
  });
  onDestroy(() => page.stop());

  // drawn when it opens, again a moment after its text changes (typed in another tab), at
  // once when the same text was drawn lately
  let lastText = null;
  let lastNote = null;
  $effect(() => {
    const request = { caseId, note, title, text, look, edition: 'internal', noteLinks: true };
    untrack(() => {
      const key = `${caseId}\n${note}`;
      const lookKey = JSON.stringify(look ?? null);
      if (note !== lastNote) {
        lastNote = note;
        lastText = null;
        ready = false;
      }
      const typed = lastText !== null && text !== lastText;
      lastText = text;
      const rev = caseState.rev;
      asked = { key, text, look: lookKey, rev };
      const known = keptPage(key, text, lookKey, rev);
      if (known) { html = known; return; }
      if (typed) page.ask(request);
      else void page.now(request);
    });
  });

  // the line it opens at, once the page is there
  $effect(() => {
    const ask = line;
    if (view && ask && Number.isInteger(ask.line)) untrack(() => view.goLine(ask.line));
  });

  /** Find words in the page (`HtmlPage.find`). */
  export function find(words, options) {
    view?.find(words, options);
  }

  /** Read the page from the block drawn from this line of the note. */
  export function goLine(at) {
    view?.goLine(at);
  }
</script>

<div class="read-page">
  {#if html}
    <HtmlPage bind:this={view} {html} label="The note, as it reads" {onat} {onnote} online={(at) => online(at)}
      onshown={() => { ready = true; onshown(); }} {onfind} {onfound} />
  {/if}
  {#if !ready || error}
    <div class="veil" role="status">
      <p>{error ? `Could not draw the note: ${error}` : busy || !html ? 'Drawing the note…' : 'Opening the page…'}</p>
      {#if !error}<p class="small">A long note with pictures takes a few seconds.</p>{/if}
    </div>
  {/if}
</div>

<style>
  .read-page { position: relative; flex: 1; min-width: 0; min-height: 0; display: flex; flex-direction: column; background: var(--bg-0); }
  .veil {
    position: absolute; inset: 0; z-index: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 4px;
    background: var(--bg-0); color: var(--text-2); font-size: var(--fs-sm);
  }
  .veil p { margin: 0; }
  .veil .small { color: var(--text-3); font-size: var(--fs-xs); }
</style>
