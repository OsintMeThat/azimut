<script>
  /**
   * What the case can do with the address of a web page, read off the case and the address alone
   * (`lib/notes/sources.js`): cite the item it already filed for it, or else keep the link as a
   * bookmark or download the post, which is the one press here that reaches the network.
   */
  import { onDestroy } from 'svelte';
  import { lookupSource, citeOffer, bookmarkOffer, downloadOffer } from '../lib/notes/sources.js';
  import Icon from './Icon.svelte';

  let {
    caseId,
    /** The address, as `sourceAddress` reads it. */
    address,
    /** What is cited, for the titles. */
    where = 'Cite it',
    /** `(offer)`, one of `lib/notes/sources.js`, still to `put()`. */
    onpick = () => {},
    lookup = lookupSource,
  } = $props();

  let answer = $state(null);
  let error = $state('');
  let asked = 0;
  /** Enter pressed before the case has answered. */
  let taken = false;

  const ready = $derived(answer?.url === address);
  const found = $derived(ready ? answer.found ?? [] : []);

  let timer = null;
  $effect(() => {
    const wanted = address;
    const ask = (asked += 1);
    error = '';
    taken = false;
    clearTimeout(timer);
    timer = setTimeout(async () => {
      try {
        const result = await lookup(caseId, wanted);
        if (ask !== asked) return;
        answer = { ...result, url: wanted };
        if (taken) take();
      } catch (problem) {
        if (ask === asked) error = problem.message || 'The link could not be read';
      }
    }, 200);
  });
  onDestroy(() => { clearTimeout(timer); asked = -1; });

  /** The first offer, for Enter. */
  export function take() {
    taken = !ready;
    if (ready) onpick(found.length ? citeOffer(found[0]) : bookmarkOffer(caseId, answer));
  }
</script>

{#if error}
  <p class="said bad">{error}</p>
{:else if ready && found.length}
  <p class="said">Already in the case</p>
  {#each found.slice(0, 3) as entity (entity.id)}
    <button type="button" class="fm-item" title={where} onclick={() => onpick(citeOffer(entity))}>
      <Icon name={entity.type === 'bookmark' ? 'bookmark' : entity.attrs?.kind === 'video' ? 'video' : 'image'} size={13} />
      <span class="fm-grow">Cite “{entity.label}”</span>
    </button>
  {/each}
{:else if ready}
  <p class="said" title={answer.url}>{answer.title}</p>
  <button type="button" class="fm-item" title="Keep the link in the case and cite it, without fetching the page"
    onclick={() => onpick(bookmarkOffer(caseId, answer))}>
    <Icon name="bookmark" size={13} /><span class="fm-grow">Bookmark</span><small>offline</small>
  </button>
  <button type="button" class="fm-item" title="Download the post into the case, with its hash and date, and cite it"
    onclick={() => onpick(downloadOffer(caseId, answer.url))}>
    <Icon name="download" size={13} /><span class="fm-grow">Download</span>
  </button>
{:else}
  <p class="said">Looking in the case…</p>
{/if}

<style>
  .said { margin: 2px 6px; color: var(--text-3); font-size: var(--fs-xs); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .said.bad { color: var(--danger); white-space: normal; }
  small { color: var(--text-3); font-size: var(--fs-xs); }
</style>
