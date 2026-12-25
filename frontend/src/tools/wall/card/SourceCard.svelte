<script>
  /**
   * One source under a tie: what it is, who said it, when and what it is worth, or the witness who
   * told it, opened where it lives. Taking it off the tie leaves it in the case.
   */
  import Icon from '../../../components/Icon.svelte';
  import { entityIcon } from '../../../lib/entityIcon.js';
  import { fileUrl } from '../../../lib/fileUrl.js';
  import { formatTemporalValue } from '../../../lib/timeline.js';
  import { toast } from '../../../lib/state.svelte.js';
  import { byOf } from '../../../lib/wall/cardFacts.js';
  import { openSource, opensAs } from '../../../lib/wall/openSource.js';
  import { hueOf, initials } from '../../../lib/wall/peopleFace.js';

  let { caseId, source, onview = null, onremove = null } = $props();

  let failed = $state(false);
  const witness = $derived(source.type === 'person');
  const day = $derived(source.at ? formatTemporalValue(String(source.at).slice(0, 10)).label : '');
  const open = () => openSource(caseId, source, { view: onview }).catch((e) => toast(e.message, 'danger'));
</script>

<li class="source" style:--hue={hueOf(byOf(source) ?? source.label)}>
  {#if source.picture && !failed}
    <button type="button" class="picture" aria-label={`${opensAs(source)}: ${source.label}`} onclick={open}>
      <img src={fileUrl(caseId, source.picture)} alt="" loading="lazy" draggable="false" onerror={() => (failed = true)} />
    </button>
  {/if}
  <div class="body">
    {#if !source.picture || failed}
      <span class="mark" aria-hidden="true">{#if byOf(source)}{initials(byOf(source)).slice(0, 1)}{:else}<Icon name={entityIcon(source)} size={14} />{/if}</span>
    {/if}
    <div class="text">
      <span class="title">{#if witness}Told by{' '}{/if}<bdi>{source.label}</bdi></span>
      {#if !witness}<span class="who">{#if source.by}<b dir="auto">{source.by}</b>{/if}{#if day}<span>{day}</span>{/if}{#if !source.by && !day}<span>No author or date given</span>{/if}</span>{/if}
      <span class="acts">
        <button type="button" class="open" onclick={open}>{opensAs(source)}</button>
        {#if onremove}<button type="button" class="off" title="It stays in the case" onclick={onremove}>Take off</button>{/if}
      </span>
    </div>
    {#if source.reliability}<span class="grade" title={`Source reliability ${source.reliability}, from A to F`}>{source.reliability}</span>{/if}
  </div>
</li>

<style>
  .source { overflow: hidden; border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-2); list-style: none; }
  .picture { display: block; width: 100%; height: 96px; cursor: pointer; }
  .picture img { width: 100%; height: 100%; object-fit: cover; }
  .picture:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
  .body { display: flex; align-items: flex-start; gap: 9px; padding: 9px 10px; }
  .mark {
    display: grid; flex: none; place-items: center; width: 26px; height: 26px; border-radius: 50%;
    background: hsl(var(--hue) 26% 34%); color: #fff; font-size: 12px; font-weight: 650;
  }
  .text { display: grid; flex: 1; gap: 2px; min-width: 0; }
  .title { overflow-wrap: anywhere; color: var(--text-1); font-size: var(--fs-sm); line-height: 1.35; }
  .who { display: flex; flex-wrap: wrap; gap: 0 7px; color: var(--text-2); font-size: var(--fs-xs); }
  .who b { color: var(--text-1); font-weight: 600; overflow-wrap: anywhere; }
  .acts { display: flex; justify-content: space-between; gap: 8px; margin-top: 2px; }
  .acts button { padding: 0; font-size: var(--fs-xs); cursor: pointer; }
  .open { color: var(--info); }
  .off { color: var(--text-3); opacity: 0; transition: opacity var(--motion-hover) var(--ease); }
  .source:hover .off, .source:focus-within .off { opacity: 1; }
  .acts button:hover { text-decoration: underline; }
  .grade { flex: none; padding: 1px 6px; border-radius: var(--r-sm); background: var(--bg-3); color: var(--text-1); font-size: var(--fs-xs); font-weight: 650; }
  @media (hover: none) { .off { opacity: 1; } }
</style>
