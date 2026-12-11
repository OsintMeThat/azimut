<script>
  /**
   * Open a search the case keeps: one labelled button in the header, as Find's. Each search shows its
   * photo's picture, its name, when it was saved and how many clues matched at best; opening one lays
   * its photo, clues and area in place of the setup on screen, and one goes to the Trash from its row.
   * The pictures are read from the case's files each time the menu opens.
   */
  import Icon from '../../components/Icon.svelte';
  import { api } from '../../lib/api.js';
  import { fileUrl } from '../../lib/fileUrl.js';
  import { searchedWhen, searchThumbs } from '../../lib/horizon/find.js';
  import { summaryText } from './state.svelte.js';

  let {
    /** The case's searches (api/landmarks.py rows), newest first. */
    searches = [],
    /** The search on show, by name. */
    current = null,
    /** The open case's id, or null: the button waits for one. */
    caseId = null,
    onopen = () => {},
    onremove = () => {},
  } = $props();

  let open = $state(false);
  let root = $state(null);
  let thumbs = $state.raw(new Map());

  async function readThumbs() {
    if (!caseId) return;
    const asked = caseId;
    try {
      const media = await api.get(`/api/cases/${encodeURIComponent(asked)}/media`);
      if (asked === caseId) thumbs = searchThumbs(media);
    } catch {
      // the rows show without their pictures
    }
  }
  function toggle() {
    open = !open;
    if (open) readThumbs();
  }
  function close(event) {
    if (open && root && !root.contains(event.target)) open = false;
  }
  function onKey(event) {
    if (open && event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      open = false;
    }
  }
  function pick(run) {
    open = false;
    run();
  }
  const tone = (row) => (!row.of ? 'quiet' : row.best === row.of ? 'all' : 'some');
</script>

<svelte:window onpointerdown={close} onkeydown={onKey} />

<div class="lm-sm" bind:this={root}>
  <button
    type="button"
    class="btn btn-sm"
    onclick={toggle}
    disabled={!caseId}
    aria-haspopup="menu"
    aria-expanded={open}
    title={caseId ? 'Open a search kept in this case' : 'Open a case to keep searches'}
    aria-label="Open a search"
  >
    <Icon name="folderOpen" size={13} /><span>Open</span>
  </button>
  {#if open}
    <div class="lm-sm-menu card" role="menu">
      <p class="lm-sm-head">Searches in this case <span class="lm-sm-count">{searches.length}</span></p>
      <div class="lm-sm-list">
        {#each searches as row (row.name)}
          {@const thumb = row.picture ? (thumbs.get(row.picture) ?? null) : null}
          <div class="lm-sm-row" class:current={current === row.name}>
            <button type="button" role="menuitem" class="lm-sm-open" onclick={() => pick(() => onopen(row.name))}>
              <span class="lm-sm-thumb">
                {#if thumb && caseId}<img src={fileUrl(caseId, thumb)} alt="" loading="lazy" />{:else}<Icon name="flag" size={16} />{/if}
              </span>
              <span class="lm-sm-text">
                <span class="lm-sm-title">{row.title || row.name}</span>
                <small>{[searchedWhen(row.updated_at ?? row.created_at), row.clues ? `${row.clues} clue${row.clues === 1 ? '' : 's'}` : ''].filter(Boolean).join(' · ')}</small>
                <span class="lm-sm-end {tone(row)}">{summaryText(row)}</span>
              </span>
            </button>
            <button type="button" class="lm-sm-x" onclick={() => onremove(row.name)} title="Move this search to the Trash" aria-label="Delete {row.title || row.name}">
              <Icon name="trash" size={12} />
            </button>
          </div>
        {:else}
          <p class="lm-sm-empty">No search yet</p>
        {/each}
      </div>
    </div>
  {/if}
</div>

<style>
  .lm-sm {
    position: relative;
    display: inline-flex;
    align-items: center;
  }
  .lm-sm-menu {
    position: absolute;
    top: calc(100% + 4px);
    right: 0;
    z-index: 30;
    display: flex;
    flex-direction: column;
    gap: 2px;
    width: 360px;
    max-width: calc(100vw - 32px);
    padding: 6px;
    box-shadow: var(--shadow-2);
    animation: lm-drop var(--motion-pop) var(--ease-out);
  }
  @keyframes lm-drop {
    from {
      opacity: 0;
      transform: translateY(calc(var(--motion-shift) * -1));
    }
  }
  .lm-sm-head {
    margin: 2px 6px 4px;
    color: var(--text-2);
    font-size: var(--fs-xs);
    font-weight: 600;
    letter-spacing: 0.05em;
    text-transform: uppercase;
  }
  .lm-sm-count {
    margin-left: 4px;
    color: var(--text-3);
    font-weight: 500;
  }
  .lm-sm-list {
    display: flex;
    flex-direction: column;
    gap: 4px;
    max-height: min(460px, 70vh);
    overflow-y: auto;
  }
  .lm-sm-row {
    display: flex;
    align-items: center;
    gap: 4px;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: var(--bg-2);
    transition:
      border-color var(--motion-hover) var(--ease),
      background var(--motion-hover) var(--ease);
  }
  .lm-sm-row:hover,
  .lm-sm-row:focus-within {
    border-color: var(--accent);
    background: var(--bg-3);
  }
  .lm-sm-row.current {
    border-color: color-mix(in srgb, var(--accent) 60%, var(--border));
    background: color-mix(in srgb, var(--accent) 12%, var(--bg-2));
  }
  .lm-sm-open {
    display: flex;
    flex: 1;
    align-items: center;
    gap: 10px;
    min-width: 0;
    padding: 6px;
    border: 0;
    background: none;
    color: var(--text-1);
    font: inherit;
    text-align: left;
    cursor: pointer;
  }
  .lm-sm-open:focus-visible {
    outline: none;
  }
  .lm-sm-thumb {
    display: grid;
    flex: none;
    place-items: center;
    width: 64px;
    height: 48px;
    overflow: hidden;
    border-radius: var(--r-sm);
    background: var(--bg-0);
    color: var(--text-3);
  }
  .lm-sm-thumb img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  .lm-sm-text {
    display: flex;
    flex: 1;
    flex-direction: column;
    align-items: flex-start;
    gap: 1px;
    min-width: 0;
  }
  .lm-sm-title,
  .lm-sm-text small {
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .lm-sm-title {
    color: var(--text-1);
    font-size: var(--fs-sm);
    font-weight: 600;
  }
  .lm-sm-text small {
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
  .lm-sm-end {
    margin-top: 2px;
    padding: 0 6px;
    border-radius: 999px;
    background: var(--bg-3);
    color: var(--text-2);
    font-size: 11px;
    line-height: 18px;
    white-space: nowrap;
  }
  .lm-sm-end.quiet {
    color: var(--text-3);
  }
  .lm-sm-end.all {
    background: var(--ok-soft);
    color: var(--ok);
    font-weight: 600;
  }
  .lm-sm-x {
    display: grid;
    flex: none;
    place-items: center;
    width: 24px;
    height: 24px;
    margin-right: 6px;
    border: none;
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-2);
    cursor: pointer;
  }
  .lm-sm-x:hover {
    color: var(--text-1);
    background: color-mix(in srgb, var(--text-1) 9%, transparent);
  }
  .lm-sm-empty {
    margin: 4px 6px 6px;
    color: var(--text-2);
    font-size: var(--fs-sm);
  }
</style>
