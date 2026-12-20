<script>
  /**
   * A note read: the page its HTML export would write (`notes/html/preview`, the internal
   * edition, lighter pictures), drawn as a browser reads it (`HtmlPage.svelte`) and drawn
   * again when the text changes elsewhere. It says which line of the note is read at the
   * top (`onat`), opens at a line asked (`goLine`), hands up a link to another note
   * (`onnote`) and a double-click's line (`online`), so Write opens where the reader was.
   */
  import { onDestroy, untrack } from 'svelte';
  import { htmlPreview } from '../../lib/notes/preview.js';
  import HtmlPage from './HtmlPage.svelte';

  let {
    caseId, note, title = '', text = '', look = null, line = null,
    onat = () => {}, onnote = () => {}, online = () => {},
  } = $props();

  let html = $state('');
  let busy = $state(false);
  let error = $state('');
  let view = $state(null);

  const page = htmlPreview({
    onresult: (answer) => { html = answer.html; error = ''; },
    onerror: (message) => { error = message; },
    onbusy: (flag) => { busy = flag; },
  });
  onDestroy(() => page.stop());

  // drawn when it opens, and again a moment after its text changes (typed in another tab)
  let lastText = null;
  $effect(() => {
    const request = { caseId, note, title, text, look, edition: 'internal' };
    untrack(() => {
      const typed = lastText !== null && text !== lastText;
      lastText = text;
      if (typed) page.ask(request);
      else void page.now(request);
    });
  });

  // the line it opens at, once the page is there
  $effect(() => {
    const at = line;
    if (view && Number.isInteger(at)) untrack(() => view.goLine(at));
  });

  /** Read the page from the block drawn from this line of the note. */
  export function goLine(at) {
    view?.goLine(at);
  }
</script>

<div class="read-page">
  {#if html}
    <HtmlPage bind:this={view} {html} label="The note, as it reads" {onat} {onnote} online={(at) => online(at)} />
  {/if}
  {#if !html || error}
    <p class="said" role="status">{error ? `Could not draw the note: ${error}` : busy ? 'Drawing the note…' : ''}</p>
  {/if}
</div>

<style>
  .read-page { position: relative; flex: 1; min-width: 0; min-height: 0; display: flex; flex-direction: column; background: var(--bg-0); }
  .said { margin: auto; color: var(--text-3); font-size: var(--fs-sm); }
</style>
