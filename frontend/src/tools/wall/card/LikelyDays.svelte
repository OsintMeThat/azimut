<script>
  /**
   * The days a tie probably has, one press each: the sources' own, and today for what is only
   * known to be so now. Never put in by themselves, since a day filled in goes unread.
   */
  import { FILE_TYPES, fetchFileDates } from '../../../lib/fileDates.js';
  import { dateText, dayRead } from '../../../lib/wall/cardFacts.js';
  import { isoOf, today } from '../../../lib/wall/day.js';

  let {
    wall,
    /** What the tie rests on: ids of the case, or the entities just picked. */
    cites = [],
    value = '',
    /** Keep the hour a source gives, for what happened at one. */
    hour = false,
    /** Offer today, "start not known"; not for what happened once. */
    since = true,
    onpick,
  } = $props();

  /** Whose day it is, by the kind of date a file gives. */
  const WHOSE = { proof: 'the proof’s day', stated: 'the day stated for it', captured: 'the camera’s day', taken: 'the camera’s day', published: 'the day it was posted' };
  let read = $state.raw(new Map());

  const sources = $derived(cites.map((one) => (typeof one === 'string' ? wall.facts.scene.sources?.[one] ?? { id: one } : one)).filter(Boolean));
  const own = (source) => source.at ?? source.attrs?.published_at ?? source.attrs?.when ?? source.attrs?.year ?? '';

  $effect(() => {
    const { caseId } = wall.state;
    let live = true;
    for (const source of sources) {
      if (read.has(source.id) || (source.type && !FILE_TYPES.has(source.type))) continue;
      fetchFileDates(caseId, source.id).then((offers) => { if (live) read = new Map(read).set(source.id, offers); }, () => {});
    }
    return () => { live = false; };
  });

  const days = $derived.by(() => {
    const found = new Map();
    const add = (raw, whose) => {
      const kept = hour ? raw : raw.replace(/T[^/]*/g, '');
      if (kept && kept !== value && !found.has(kept)) found.set(kept, `${dateText(kept, { once: true }).replace(/^(on|in) /, '')}, ${whose}`);
    };
    for (const source of sources) {
      const offers = read.get(source.id) ?? [];
      for (const offer of offers.slice(0, 2)) add(offer.value, WHOSE[offer.kind] ?? 'the picture’s day');
      if (!offers.length && own(source)) add(String(own(source)), source.type === 'proof' ? 'the proof’s day' : 'the source’s day');
    }
    return [...found].map(([raw, words]) => ({ raw, words }));
  });
  const now = $derived(`${isoOf(today())}~`);
</script>

{#if days.length || (since && !dayRead(wall) && value !== now)}
  <div class="days" role="group" aria-label="Likely days">
    {#each days as day (day.raw)}<button type="button" onclick={() => onpick(day.raw)}>{day.words}</button>{/each}
    {#if since && !dayRead(wall) && value !== now}<button type="button" title="True today, and nobody knows since when" onclick={() => onpick(now)}>By today, start not known</button>{/if}
  </div>
{/if}

<style>
  .days { display: flex; flex-wrap: wrap; gap: 4px; }
  button { padding: 2px 8px; border: 1px dashed var(--border-strong); border-radius: 999px; color: var(--text-2); font-size: var(--fs-xs); line-height: 1.5; text-align: start; cursor: pointer; }
  button:hover { border-style: solid; color: var(--text-1); }
</style>
