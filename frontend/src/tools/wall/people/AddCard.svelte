<script>
  /**
   * The box that creates on the wall of people: a name and Enter, and the card stands where its
   * place is drawn, tied to the one picked in the words chosen. What is pressed on the wall
   * meanwhile says to whom, or where.
   *
   * The words are said of the new one ("is a child of"), but for a place, which has nothing to say
   * of who is there. With none the case has for the two, they are asked once both are on the wall.
   */
  import DateField from '../../../components/DateField.svelte';
  import { entityLabel } from '../../../lib/entityTypes.svelte.js';
  import { parseLooseDate } from '../../../lib/looseDate.js';
  import { typeOf } from '../../../lib/wall/making.js';
  import { MADE, MADE_MORE } from '../../../lib/wall/peopleCards.js';
  import { heldOf } from '../../../lib/wall/peopleFind.js';
  import { tieOffers } from '../../../lib/wall/peopleOffers.js';
  import MakeBox from '../make/MakeBox.svelte';
  import MakePanel from '../make/MakePanel.svelte';
  import Target from '../make/Target.svelte';

  let {
    wall,
    /** 'unit' or an entity type (`lib/wall/making.js`). */
    kind,
    /** What it is tied to: `{ id, type, label }`, `type` null for a note or a theory; null for a card of its own. */
    to = null,
    /** The box in the window its panel stands beside, null to dock it. */
    beside = null,
    name = $bindable(''),
    /** It opens on a list, whose text this is, or true for one to paste. */
    list = false,
    /** Whether the wall has another card to press. */
    pressable = false,
    /** The ids on the wall, and what shows one of them. */
    here,
    onshow,
    onkind,
    /** `(card, tie)` and `(lines, held, tie, onstep)`, `tie` being `{ to, turned, reading, when, words }` or null: they file it, and answer as `MakeBox` asks. */
    onadd,
    onlist,
    /** Called when it is to be tied to nobody after all. */
    onfree,
    onclose,
  } = $props();

  const KINDS = ['unit', ...MADE, ...MADE_MORE];

  let box = $state();
  export const leave = () => box?.close();
  export const ready = () => box?.ready();
  export const rests = () => box?.rests();

  const called = (one) => (one === 'unit' ? 'Unit' : entityLabel(one));
  const title = $derived.by(() => { const said = called(kind); return `New ${/^[A-Z]{2}/.test(said) ? said : said.toLowerCase()}`; });

  // -- what ties them ------------------------------------------------------------------------------

  let chosen = $state(null);
  let words = $state('');
  let when = $state('');
  const type = $derived(typeOf(kind));
  const loose = $derived(Boolean(to) && !to.type);
  /** A place is said of who is there, whichever of the two is new. */
  const turned = $derived(type === 'place' && Boolean(to?.type) && to.type !== 'place');
  const ends = $derived.by(() => { const one = { id: null, type, label: '' }; return turned ? { from: to, to: one } : { from: one, to }; });
  const isPlain = (row) => row.id === 'line' || (row.type === 'associated-with' && !row.nature);
  const offered = $derived(to ? tieOffers({ ...ends, loose }).rows.sort((a, b) => Number(isPlain(b)) - Number(isPlain(a))) : []);
  /** The case has no tie of its own between two such things. */
  const bare = $derived(Boolean(to) && !offered.length);
  const PLAIN = { id: 'line', kind: 'wall', words: '', side: 0 };
  const said = $derived.by(() => {
    if (!to) return null;
    if (words.trim()) { const { rows, own } = tieOffers({ ...ends, text: words, loose }); return rows[0] ?? own; }
    return offered.find((row) => row.id === chosen) ?? offered.find(isPlain) ?? (bare ? PLAIN : null);
  });
  const tie = $derived(to && { to, turned, reading: said, when: said?.moment ? when : null, words: words.trim() });
  function dayFirst({ reading, when: day }) {
    if (reading?.moment && (!day || parseLooseDate(day).error)) throw new Error('Give the day it was seen there first.');
  }

  // -- filing it -----------------------------------------------------------------------------------

  /** A name is filed as the box stood when it was entered, whatever is pressed before its turn. */
  const add = $derived.by(() => {
    const [file, how] = [onadd, tie];
    return async (card) => {
      if (how) dayFirst(how);
      return file(card, how);
    };
  });
  /** Tied to one, the lines are all of the kind asked for; on their own each is what its words look like. */
  const lists = $derived.by(() => {
    const [own, one] = [type, Boolean(to)];
    return {
      types: one ? [own] : [...MADE, ...MADE_MORE],
      how: one ? 'Each line is a card, tied the same way.' : 'Each line is a card of its own.',
      like: 'Rosa Kemper\nHalven Freight\nQM 4471',
      held: (lines) => heldOf(wall.state.caseId, lines.map((line) => ({ type: own, ...line }))),
      async add(lines, held, onstep) {
        if (tie) dayFirst(tie);
        return onlist(lines, held, tie, onstep);
      },
    };
  });
</script>

<MakePanel {beside} label={list ? 'Paste a list' : title} onclose={leave}>
  <MakeBox bind:this={box} bind:name caseId={wall.state.caseId} {kind} {title} unnamed={kind === 'person'} kinds={KINDS.filter((one) => one !== kind)} {onkind} exclude={to?.type ? [to.id] : []} {here} {onshow} fresh={wall.state.scene}
    {lists} {list} onadd={add} {onclose}>
    {#if to}
      <Target how="Tied to" entity={loose ? { type: 'note', label: to.label } : wall.entity(to.id)} name={to.label} onclear={onfree} />
      <div class="ways" role="group" aria-label="How they are tied">
        {#each offered as row (row.id)}
          <button type="button" class="way" class:on={said?.id === row.id} aria-pressed={said?.id === row.id} title={row.title} onclick={() => { chosen = row.id; words = ''; }}>{row.words}</button>
        {/each}
        <input class="input own" bind:value={words} maxlength="200" dir="auto" autocomplete="off" aria-label="How they are tied, in your words" placeholder={bare ? 'Write how they are tied' : 'or in your words'} />
      </div>
      {#if said?.kind === 'wall' && !loose}<p class="tip">The case has no such tie between these two: it stays a line of this wall.</p>{/if}
      {#if said?.moment}
        <div class="day"><span>Seen on</span><DateField value={when} label="Seen on which day" placeholder="dd/mm/yyyy, with the hour if known" calendar onchange={(value) => (when = value)} /></div>
      {/if}
    {/if}
    {#if pressable && !list}<p class="tip">{to ? 'Click another card to tie it to that one.' : 'Click a card to tie it to that one, or the ground to put it there.'}</p>{/if}
  </MakeBox>
</MakePanel>

<style>
  .ways { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; }
  .way { padding: 3px 8px; border: 1px solid var(--border); border-radius: var(--r-sm); color: var(--text-2); font-size: var(--fs-xs); cursor: pointer; }
  .way:hover { background: var(--bg-3); color: var(--text-1); }
  .way.on { border-color: var(--accent); background: var(--accent-soft); color: var(--text-1); }
  .own { flex: 1 1 130px; width: auto; min-width: 0; height: 26px; padding: 0 8px; font-size: var(--fs-xs); }
  .day { display: grid; grid-template-columns: auto minmax(0, 1fr); align-items: start; gap: 8px; color: var(--text-2); font-size: var(--fs-xs); }
  .day > span { line-height: 31px; }
  .tip { margin: -4px 0 0; color: var(--text-3); font-size: var(--fs-xs); line-height: 1.45; }
</style>
