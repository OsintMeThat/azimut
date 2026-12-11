<script>
  /**
   * The OpenStreetMap country packs for the area, offered calmly in the Map data step: the countries the
   * area touches, the one covering most first, each with its size before anything is fetched, then its
   * progress with Stop, then its date once on this computer. Geofabrik's list is read only on the press
   * (download.geofabrik.de), a pack only on its own. Folded to a line until it matters: open when a clue
   * names a tag the map tiles don't carry, the reason said first. A pack on this computer can be removed,
   * its size said, once confirmed.
   */
  import { onDestroy, untrack } from 'svelte';
  import Icon from '../../components/Icon.svelte';
  import ConfirmDialog from '../../components/ConfirmDialog.svelte';
  import { PACK_HOST, PACK_POLL_MS, packLine, packsApi, sizeText } from '../../lib/landmarks/packs.js';

  let {
    /** The area, its corners. */
    area = [],
    /** A tag a clue names, which may need a pack. */
    tag = null,
    /** What reads and fetches the packs (lib/landmarks/packs.js), handed in by tests. */
    api = packsApi,
    /** A pack came onto this computer, or left it: what the area holds and the score are read again. */
    onchanged = () => {},
    later = setTimeout,
    cancel = clearTimeout,
  } = $props();

  let listed = $state(false);
  let packs = $state.raw([]);
  let says = $state('');
  let checking = $state(false);
  let failure = $state('');
  let open = $state(false);
  let poll = null;
  /** Gone once the step folds away: nothing is asked or armed after it. */
  let gone = false;
  /** Each lookup's number: an answer to one asked before another lands is dropped. */
  let asking = 0;

  const shown = $derived(open || Boolean(says));
  const areaKey = $derived(JSON.stringify(area));

  // what the disk says, for this area and the tag asked: no network
  $effect(() => {
    void areaKey;
    const asked = tag;
    untrack(() => void look({ tag: asked }));
  });
  onDestroy(() => {
    gone = true;
    cancel(poll);
  });

  async function look({ check = false, tag: asked = tag } = {}) {
    if (!(area?.length >= 3)) return;
    const mine = ++asking;
    try {
      const answer = await api.lookup(area, { check, tag: asked });
      if (gone || mine !== asking) return;
      listed = answer.listed;
      packs = answer.packs;
      says = answer.says;
      failure = '';
      follow();
    } catch (error) {
      if (gone || mine !== asking) return;
      // the press reads Geofabrik; without it, only what this computer keeps was read
      failure = error?.message || (check ? 'Geofabrik’s list could not be read' : 'The packs on this computer could not be read');
    }
  }

  /** The press: Geofabrik's list and the sizes read. */
  async function check() {
    checking = true;
    open = true;
    await look({ check: true });
    checking = false;
  }

  const merge = (id, state) => (packs = packs.map((pack) => (pack.id === id ? { ...pack, ...state, name: pack.name, megabytes: pack.megabytes ?? state.megabytes, share: pack.share } : pack)));

  async function download(id) {
    try {
      merge(id, await api.start(id));
      follow();
    } catch (error) {
      merge(id, { state: 'failed', reason: error?.message || 'the download could not start' });
    }
  }

  async function stop(id) {
    try {
      merge(id, await api.cancel(id));
    } catch {
      // the download ends on its own
    }
  }

  /** The pack asked to be removed, waiting for the analyst's word, and whether its removal is under way. */
  let removing = $state(null);
  let removeBusy = $state(false);

  async function remove() {
    const pack = removing;
    if (!pack || removeBusy) return;
    removeBusy = true;
    try {
      const now = await api.remove(pack.id);
      if (gone) return;
      merge(pack.id, now);
      failure = '';
      onchanged(pack.id);
    } catch (error) {
      if (!gone) failure = error?.message || 'The pack could not be removed';
    } finally {
      removeBusy = false;
      removing = null;
    }
  }

  /** Asks how the downloads go while one is under way. */
  function follow() {
    cancel(poll);
    if (gone || !packs.some((pack) => pack.state === 'downloading')) return;
    poll = later(async () => {
      for (const pack of packs.filter((one) => one.state === 'downloading')) {
        try {
          const now = await api.state(pack.id);
          if (gone) return;
          merge(pack.id, now);
          if (now.state === 'kept') onchanged(pack.id);
        } catch {
          // asked again next time
        }
      }
      follow();
    }, PACK_POLL_MS);
  }
</script>

<section class="lm-packs" aria-label="OpenStreetMap country packs">
  {#if !shown}
    <button type="button" class="lm-packs-fold" aria-expanded="false" onclick={() => (open = true)} title="Every tag OpenStreetMap holds, past what the map tiles carry">
      <Icon name="download" size={12} />Every OpenStreetMap tag<Icon name="chevronDown" size={11} />
    </button>
  {:else}
    {#if says}<p class="lm-packs-says">{says}</p>{/if}
    {#if !listed}
      <p class="lm-packs-say">A country pack from Geofabrik holds every tag the map tiles leave out. Free, read on this computer.</p>
      <div class="lm-packs-acts">
        <button type="button" class="btn btn-sm" disabled={checking} aria-busy={checking} onclick={check}><Icon name="search" size={12} />Find the packs for this area</button>
      </div>
      <p class="lm-packs-quiet">Reads Geofabrik’s list of countries ({PACK_HOST}).</p>
    {:else}
      <ul class="lm-packs-list">
        {#each packs as pack (pack.id)}
          <li class="lm-pack" class:kept={pack.state === 'kept'}>
            <span class="lm-pack-name">{pack.name}</span>
            <span class="lm-pack-line">{packLine(pack)}</span>
            {#if pack.state === 'downloading'}
              <span class="lm-pack-bar" aria-hidden="true"><i style:width="{pack.progress ? Math.round((100 * pack.progress.bytes) / pack.progress.total) : 0}%"></i></span>
              <button type="button" class="btn btn-xs" onclick={() => stop(pack.id)}><Icon name="x" size={11} />Stop</button>
            {:else if pack.state === 'kept'}
              <Icon name="check" size={13} />
              <button type="button" class="lm-pack-remove" onclick={() => (removing = pack)} title="Delete it from this computer, and what was read of it"
                >Remove{pack.megabytes ? ` · ${sizeText(pack.megabytes)}` : ''}</button
              >
            {:else if !pack.tooBig && !pack.megabytes}
              <!-- its size first: a download is never pressed blind -->
              <button type="button" class="btn btn-xs" disabled={checking} onclick={check} title="Its size is said before anything is downloaded: read it from {PACK_HOST}"
                ><Icon name="search" size={11} />Find its size</button
              >
            {:else if !pack.tooBig}
              <button type="button" class="btn btn-xs" onclick={() => download(pack.id)} title="From {PACK_HOST}, kept under the workspace"
                ><Icon name="download" size={11} />{pack.state === 'failed' ? 'Try again' : 'Download'} · {sizeText(pack.megabytes)}</button
              >
            {/if}
          </li>
        {:else}
          <li class="lm-packs-quiet">No pack covers this area.</li>
        {/each}
      </ul>
      <button type="button" class="lm-packs-again" disabled={checking} onclick={check}>Check Geofabrik again</button>
    {/if}
    {#if failure}<p class="lm-packs-says">{failure}</p>{/if}
  {/if}
</section>

{#if removing}
  <ConfirmDialog
    title="Remove the {removing.name} pack?"
    message="Its tags are read no more until it is downloaded again."
    confirmLabel={removing.megabytes ? `Remove · ${sizeText(removing.megabytes)}` : 'Remove'}
    busyLabel="Removing…"
    busy={removeBusy}
    tone="danger"
    icon="trash"
    onconfirm={remove}
    oncancel={() => (removing = null)}
  />
{/if}

<style>
  .lm-packs {
    display: grid;
    gap: 6px;
    font-size: var(--fs-xs);
  }
  .lm-packs-fold {
    display: inline-flex;
    align-items: center;
    justify-self: start;
    gap: 6px;
    height: 24px;
    padding: 0 8px;
    border: none;
    border-radius: var(--r-md);
    background: transparent;
    color: var(--text-2);
    font: inherit;
    cursor: pointer;
  }
  .lm-packs-fold:hover {
    color: var(--text-1);
    background: color-mix(in srgb, var(--text-1) 6%, transparent);
  }
  .lm-packs-say,
  .lm-packs-says,
  .lm-packs-quiet {
    margin: 0;
    color: var(--text-2);
    line-height: 1.45;
  }
  .lm-packs-says {
    color: var(--warn);
  }
  .lm-packs-quiet {
    color: var(--text-3);
  }
  .lm-packs-acts {
    display: flex;
    gap: 6px;
  }
  .lm-packs-list {
    display: grid;
    gap: 4px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  .lm-pack {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px 10px;
    padding: 6px 8px;
    border-radius: var(--r-md);
    background: var(--bg-2);
  }
  .lm-pack-name {
    color: var(--text-1);
    font-weight: 600;
  }
  .lm-pack-line {
    flex: 1;
    min-width: 0;
    color: var(--text-2);
  }
  .lm-pack.kept :global(svg) {
    color: var(--ok);
  }
  .lm-pack-bar {
    flex-basis: 100%;
    order: 9;
    height: 4px;
    overflow: hidden;
    border-radius: 2px;
    background: var(--bg-3);
  }
  .lm-pack-bar i {
    display: block;
    height: 100%;
    background: var(--accent);
    transition: width var(--motion-move) var(--ease);
  }
  .lm-pack-remove {
    padding: 0 2px;
    border: none;
    background: transparent;
    color: var(--text-2);
    font: inherit;
    cursor: pointer;
  }
  .lm-pack-remove:hover {
    color: var(--danger);
  }
  .lm-packs-again {
    justify-self: start;
    padding: 0;
    border: none;
    background: transparent;
    color: var(--text-3);
    font: inherit;
    text-decoration: underline;
    cursor: pointer;
  }
  .lm-packs-again:hover:not(:disabled) {
    color: var(--text-1);
  }
</style>
