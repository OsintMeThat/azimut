<script>
  /**
   * The card of one person, unit, company, account, vehicle, place or file, at the day the wall
   * is read: what matters first for its type, each line edited where it stands and unfolded into
   * how it is known.
   */
  import { untrack } from 'svelte';
  import Icon from '../../../components/Icon.svelte';
  import { api } from '../../../lib/api.js';
  import { entityFields, entityLabel, hasImageGallery } from '../../../lib/entityTypes.svelte.js';
  import { gotoPoint, openEntity } from '../../../lib/navigate.js';
  import { caseState, fmtCoords, toast, uiState } from '../../../lib/state.svelte.js';
  import { keep, refuse } from '../../../lib/wall/cardActs.js';
  import { commandsOf, endOf, historyOfThing, noneOf, rowsOf, ruledOutOf, sideOf, sightRows, waitingOf } from '../../../lib/wall/cardFacts.js';
  import { offersFor } from '../../../lib/wall/cardOffers.js';
  import { holdsKeys } from '../../../lib/wall/keys.js';
  import { putter } from '../../../lib/wall/known.js';
  import { kitAt } from '../../../lib/wall/day.js';
  import { takeDraft } from '../../../lib/wall/drafts.js';
  import { echelonLabel } from '../../../lib/wall/echelon.js';
  import { isUnit } from '../../../lib/wall/peopleCards.js';
  import { armLabel, unitKind } from '../../../lib/wall/symbols.js';
  import { takeOff, takeOffWords } from '../../../lib/wall/takeOff.js';
  import { readPosition } from '../../../lib/wall/whereIs.js';
  import { sentence } from '../../../lib/wall/words.js';
  import Face from '../Face.svelte';
  import AddUnit from '../orbat/AddUnit.svelte';
  import DeleteOne from '../orbat/DeleteOne.svelte';
  import UnitSymbol from '../UnitSymbol.svelte';
  import CardPictures from './CardPictures.svelte';
  import ChangeForm from './ChangeForm.svelte';
  import FactRow from './FactRow.svelte';
  import Facts from './Facts.svelte';
  import HistoryLines from './HistoryLines.svelte';
  import InlineText from './InlineText.svelte';
  import KitForm from './KitForm.svelte';
  import KitRows from './KitRows.svelte';
  import ProofList from './ProofList.svelte';
  import SeenRows from './SeenRows.svelte';
  import SymbolPick from './SymbolPick.svelte';
  import TieForm from './TieForm.svelte';
  import FloatingMenu from '../../../components/FloatingMenu.svelte';

  let { wall, canvas = null, entity } = $props();

  const id = $derived(entity.id);
  const facts = $derived(wall.facts);
  const unit = $derived(isUnit(entity, wall.state.spec) || (entity.type === 'organization' && facts.units.has(entity.id)));
  const name = $derived(wall.nameOf(id));
  const side = $derived(sideOf(facts, wall.state.spec, id, wall.day));
  const rows = $derived(rowsOf(facts, id, wall.day));
  const ended = $derived(endOf(facts, id, wall.day));
  const waiting = $derived(waitingOf(facts, id));
  const ruledOut = $derived(ruledOutOf(facts, id));
  const kit = $derived(entity.type === 'organization' ? kitAt(facts, id, wall.day) : []);
  const dated = $derived(historyOfThing(facts, id).length > 0);
  const offers = $derived(offersFor(entity.type));
  const has = (key) => entityFields(entity.type).some((field) => field.key === key);

  /** The lines under each heading, in the order a card of this type is read. */
  const PARTS = {
    organization: [
      ['', ['part-of out', 'led-by out', 'based-at out']],
      ['Units under it', ['part-of in']],
      ['People', ['member-of in']],
    ],
    person: [
      ['', ['led-by in', 'member-of out', 'based-at out']],
      ['Family', ['partner-of out', 'parent-of in', 'parent-of out']],
    ],
    place: [['Based here', ['based-at in']]],
  };
  const parts = $derived.by(() => {
    const listed = (PARTS[entity.type] ?? []).map(([title, keys]) => ({
      title, keys, rows: keys.flatMap((key) => rows.filter((row) => `${row.states} ${row.way}` === key)),
    }));
    const taken = new Set(listed.flatMap((part) => part.rows));
    const rest = rows.filter((row) => !taken.has(row));
    return [...listed, { title: listed.length ? 'Other ties' : 'Ties', keys: [], rows: rest }];
  });
  /** What a unit is asked for even when nobody said it: the wall's gaps, answered where they are read. */
  const asked = $derived(unit && !ended ? ['part-of out', 'led-by out', 'based-at out'].filter((key) => !rows.some((row) => `${row.states} ${row.way}` === key)) : []);
  /** A place is asked for already known to be a base, or somewhere it was seen. */
  const offer = (key, kind = null) => ({ ...offers.find((one) => one.id === key), kind });
  const FIRST = 7;

  let open = $state(null);
  let whole = $state([]);
  /** The form somebody left here, with what was typed in it. */
  const draft = untrack(() => takeDraft(wall, entity.id));
  const left = (part) => (draft?.part === part ? draft : null);
  let form = $state.raw(left('tie')?.offer ?? null);
  let changing = $state(left('change')?.change ?? null);
  let counting = $state(Boolean(left('kit')));
  let picking = $state(null);
  let adding = $state(null);
  let symbolButton = $state();
  let addButton = $state();
  let underButton = $state();
  /** The button the box that adds units under this one floats by. */
  let under = $state(null);
  let deleting = $state(false);
  let proofs = $state.raw([]);
  let showRuledOut = $state(false);

  // the proofs it is seen in, each with its day and its places
  $effect(() => {
    const now = id;
    void caseState.rev;
    if (!entity.proofs) {
      proofs = [];
      return undefined;
    }
    let live = true;
    api.get(`/api/cases/${encodeURIComponent(wall.state.caseId)}/entities/${encodeURIComponent(now)}/proofs`)
      .then((found) => { if (live) proofs = found; }).catch(() => { if (live) proofs = []; });
    return () => { live = false; };
  });
  const sights = $derived(sightRows(facts, id, proofs));

  const toggle = (key) => (open = open === key ? null : key);
  function addTie(one) {
    adding = null;
    if (one.id === 'part-of in') under = addButton;
    else form = one;
  }
  /** What the box just filed is brought in view: on People, as cards of the wall. */
  function added(ids) {
    const put = putter(wall, canvas, id);
    if (put) told(put(...ids));
    else canvas?.reveal?.(ids[0]);
  }
  function details() {
    uiState.openBoardEntity = id;
    uiState.tool = 'board';
  }
  const told = (promise) => promise.catch((e) => toast(e.message, 'danger'));
  /** Where a place is, in any form the app reads; emptied, nobody knows. */
  function locate(text) {
    const { id: place, label } = entity;
    return wall.together(`Edited ${label}`, async (wall) => {
      const { lat, lon } = text ? await readPosition(text) : { lat: null, lon: null };
      return wall.patchEntity(place, { attrs: { lat, lon } });
    });
  }
  const proposal = (tie) => sentence(tie.states ?? '', wall.nameOf(tie.subject), tie.value ?? (tie.target ? wall.nameOf(tie.target) : ''), tie);
</script>

<header>
  <div class="who">
    {#if unit}
      <span class="symbol"><UnitSymbol {side} arm={entity.attrs?.arm ?? null} echelon={entity.attrs?.echelon ?? null} gone={Boolean(ended)} size={60} /></span>
    {:else}
      <Face {entity} size={60} />
    {/if}
    <div class="names">
      <h2><InlineText value={entity.label} label="Name" required="A card needs a name." onsave={(label) => wall.patchEntity(entity.id, { label })} /></h2>
      {#if name !== entity.label}<p class="then">Called <b dir="auto">{name}</b> at this day</p>{/if}
      {#if has('role')}
        <p><InlineText value={entity.attrs?.role ?? ''} label="Role" placeholder="Rank, job or role" onsave={(role) => wall.patchEntity(entity.id, { attrs: { role: role || null } })} /></p>
      {:else if unit}
        <p class="kind">{unitKind(entity.attrs?.arm, entity.attrs?.echelon) || [armLabel(entity.attrs?.arm), echelonLabel(entity.attrs?.echelon)].filter(Boolean).join(', ') || 'Unit'}</p>
      {:else}
        <p class="kind">{entityLabel(entity.type)}</p>
      {/if}
      {#if has('aliases')}
        <p class="aka"><InlineText value={entity.attrs?.aliases ?? ''} label="Other names" placeholder="Other names" onsave={(aliases) => wall.patchEntity(entity.id, { attrs: { aliases: aliases || null } })} /></p>
      {/if}
    </div>
    {#if unit && entity.picture}<Face {entity} size={34} />{/if}
  </div>
  {#if entity.type === 'place'}
    <div class="at"><span>Where is it?</span><InlineText value={entity.point ? fmtCoords(entity.point.lat, entity.point.lon) : ''} label="Where is it?" placeholder="Coordinates, or the link of a map" onsave={locate} /></div>
  {/if}
  {#if ended}
    <button type="button" class="ended" title="See how it is known" onclick={() => wall.pick('statement', ended.statement)}>
      {ended.words}{#if ended.target}{' '}<b dir="auto">{wall.nameOf(ended.target)}</b>{/if}{#if ended.on}{' '}{ended.on}{/if}
    </button>
  {/if}
  {#if entity.type === 'organization'}
    <div class="acts">
      <button type="button" class="btn btn-sm" bind:this={underButton} aria-haspopup="dialog" onclick={() => (under = under ? null : underButton)}><Icon name="plus" size={13} />Unit under it</button>
      <button type="button" class="btn btn-sm" bind:this={symbolButton} aria-haspopup="dialog" onclick={() => (picking = picking ? null : symbolButton)}><Icon name="edit" size={13} />Symbol</button>
    </div>
  {/if}
</header>

{#if entity.status === 'suggested' || waiting.length}
  <section class="part waiting" aria-label="Waiting for you">
    <h3>Proposed, not kept yet</h3>
    {#if entity.status === 'suggested'}
      <div class="proposal"><span>This card itself{entity.by ? `, by ${entity.by}` : ''}</span>
        <button type="button" class="btn btn-xs" onclick={() => told(wall.act(`Kept ${entity.label}`, async (at) => {
          const put = (status) => api.patch(`${at.case}/entities/${id}`, { status });
          return { value: await put('confirmed'), undo: () => put('suggested'), redo: () => put('confirmed') };
        }))}>Keep</button>
        <button type="button" class="btn btn-xs btn-ghost" onclick={() => told(wall.drop(id, `Dropped ${entity.label}`).then(() => wall.pick(null)))}>Drop</button>
      </div>
    {/if}
    {#each waiting as tie (tie.id)}
      <div class="proposal"><span dir="auto">{proposal(tie)}{tie.by ? `, by ${tie.by}` : ''}</span>
        <button type="button" class="btn btn-xs" onclick={() => told(keep(wall, tie))}>Keep</button>
        <button type="button" class="btn btn-xs btn-ghost" onclick={() => told(refuse(wall, tie))}>Drop</button>
      </div>
    {/each}
  </section>
{/if}

{#if hasImageGallery(entity.type)}<section class="part"><CardPictures {wall} {entity} /></section>{/if}

{#if form}
  {#key `${form.id} ${form.kind}`}<section class="part"><TieForm {wall} {id} offer={form} draft={form === draft?.offer ? draft : null} ondone={() => (form = null)} onclose={() => (form = null)} /></section>{/key}
{/if}

{#each parts as part (part.title)}
  {@const missing = part.title === '' ? asked : []}
  {#if part.rows.length || missing.length}
    <section class="part" aria-label={part.title || 'What it is part of'}>
      {#if part.title}<h3>{part.title}{#if part.rows.length > 1}<span>{part.rows.length}</span>{/if}</h3>{/if}
      {#each whole.includes(part.title) ? part.rows : part.rows.slice(0, FIRST) as row (row.key)}
        <FactRow {wall} {canvas} {row} bare={['Units under it', 'People', 'Based here'].includes(part.title)} open={open === row.key} ontoggle={() => toggle(row.key)} />
      {/each}
      {#if !whole.includes(part.title) && part.rows.length > FIRST}
        <button type="button" class="more" onclick={() => (whole = [...whole, part.title])}>{part.rows.length - FIRST} more</button>
      {/if}
      {#if missing.length && wall.state.scene.truncated}
        <p class="none" title="A wall reads 3,000 things at most">Not everything is read here.</p>
      {:else}{#each missing as key (key)}
        <button type="button" class="missing" onclick={() => (form = offer(key, key === 'based-at out' ? 'base' : null))}><span class="q" aria-hidden="true">?</span>{noneOf(key.split(' ')[0])}<small>Say it</small></button>
      {/each}{/if}
    </section>
  {/if}
{/each}

{#if offers.length}
  <section class="part tail">{#if canvas?.way}<button type="button" class="btn btn-sm btn-ghost" title="How it leads to another card, and the weakest tie on the way" onclick={() => canvas.way(id)}><Icon name="graph" size={13} />Way to…</button>{/if}<button type="button" class="btn btn-sm btn-ghost" bind:this={addButton} aria-haspopup="menu" aria-expanded={Boolean(adding)} onclick={() => (adding = adding ? null : addButton)}><Icon name="link" size={13} />Tie it to…</button></section>
{/if}

{#if entity.type === 'organization' && (unit || kit.length)}
  <section class="part" aria-label="Seen and lost">
    <h3>Seen and lost{#if !counting}<button type="button" class="add" title="Equipment seen with it, or lost" onclick={() => (counting = true)}><Icon name="plus" size={12} />Count</button>{/if}</h3>
    {#if counting}<KitForm {wall} unit={id} draft={left('kit')} ondone={() => (counting = false)} onclose={() => (counting = false)} />{/if}
    <KitRows {wall} unit={id} />
    {#if !kit.length && !counting}<p class="none">No equipment counted by this day.</p>{/if}
  </section>
{/if}

{#if sights.length}
  <section class="part" aria-label={entity.type === 'place' ? 'Seen here' : 'Seen'}>
    <h3>{entity.type === 'place' ? 'Seen here' : 'Seen'}{#if sights.length > 1}<span>{sights.length}</span>{/if}
      {#if offers.some((one) => one.id === 'based-at out')}<button type="button" class="add" title="A place and a day it was seen there" onclick={() => (form = offer('based-at out', 'seen'))}><Icon name="plus" size={12} />Seen</button>{/if}</h3>
    <SeenRows {wall} {id} rows={sights} />
  </section>
{/if}

{#if proofs.length}
  <section class="part" aria-label="Proofs"><h3>Shown in{#if proofs.length > 1}<span>{proofs.length}</span>{/if}</h3><ProofList caseId={wall.state.caseId} {proofs} /></section>
{/if}

<section class="part" aria-label="Facts">
  <Facts {wall} {entity} without={['role', 'aliases', 'echelon', 'arm']} first={{ person: ['born', 'died'], place: ['kind'] }[entity.type] ?? []} />
</section>

{#if dated || ['person', 'organization'].includes(entity.type)}
  <section class="part" aria-label="History">
    <h3>History
      {#if ['person', 'organization', 'account'].includes(entity.type) && !changing}<span class="adds">
        <button type="button" class="add" title="From a day on" onclick={() => (changing = 'named')}><Icon name="plus" size={12} />New name</button>
        {#if entity.type === 'organization' && !ended}<button type="button" class="add" title="Destroyed, merged or disbanded" onclick={() => (changing = 'ended')}><Icon name="plus" size={12} />Its end</button>{/if}
      </span>{/if}
    </h3>
    {#if changing}{#key changing}<ChangeForm {wall} {id} kind={changing} draft={left('change')?.change === changing ? draft : null} ondone={() => (changing = null)} onclose={() => (changing = null)} />{/key}{/if}
    {#if dated}<HistoryLines {wall} {id} />{:else if !changing}<p class="none">Nothing dated yet: give a tie its date and it lines up here.</p>{/if}
  </section>
{/if}

{#if ruledOut.length}
  <section class="part" aria-label="Ruled out">
    <button type="button" class="more" aria-expanded={showRuledOut} onclick={() => (showRuledOut = !showRuledOut)}>{ruledOut.length} ruled out</button>
    {#if showRuledOut}
      {#each ruledOut as tie (tie.id)}
        <button type="button" class="out" onclick={() => wall.pick(tie.kind, tie.id)} dir="auto">{proposal(tie)}</button>
      {/each}
    {/if}
  </section>
{/if}

<footer>
  <button type="button" class="btn btn-sm" onclick={details}><Icon name="info" size={13} />Open Details</button>
  {#if entity.point}<button type="button" class="btn btn-sm" onclick={() => (entity.type === 'place' ? openEntity(entity) : gotoPoint(entity.point.lat, entity.point.lon))}><Icon name="pin" size={13} />Show on the map</button>{/if}
  {#if ['media', 'capture', 'proof', 'note'].includes(entity.type)}<button type="button" class="btn btn-sm" onclick={() => openEntity(entity)}><Icon name="external" size={13} />Open it</button>{/if}
  {#if takeOffWords(wall, id)}<button type="button" class="btn btn-sm" title="It stays in the case" onclick={() => takeOff(wall, id)}><Icon name="eyeOff" size={13} />{takeOffWords(wall, id)}</button>{/if}
  <button type="button" class="btn btn-sm btn-ghost btn-danger" onclick={() => (deleting = true)}><Icon name="trash" size={13} />Delete from the case</button>
</footer>

{#if picking}<SymbolPick {wall} {entity} side={sideOf(facts, wall.state.spec, id, wall.day)} anchor={picking} onclose={() => (picking = null)} />{/if}
{#if adding}
  <FloatingMenu anchor={adding} width={236} label="Tie it to" onclose={() => (adding = null)}>
    <div use:holdsKeys>{#each offers as one (one.id)}<button type="button" class="fm-item" role="menuitem" onclick={() => addTie(one)}><span class="fm-grow">{one.label}</span></button>{/each}</div>
  </FloatingMenu>
{/if}
{#if under}<AddUnit wall={wall.drawn} by={id} anchor={under} {side} exclude={commandsOf(facts, id, wall.day)} here={() => Object.keys(facts.scene.entities)} onadded={added} onclose={() => (under = null)} />{/if}
{#if deleting}<DeleteOne {wall} {id} name={entity.label} onclose={() => (deleting = false)} />{/if}

<style>
  header { display: grid; gap: 9px; }
  .who { display: flex; align-items: flex-start; gap: 11px; padding-inline-end: 22px; }
  .symbol { margin: -4px 0; }
  .names { display: grid; flex: 1; gap: 1px; min-width: 0; }
  h2 { margin: 0; font-size: 1rem; font-weight: 650; line-height: 1.3; }
  header p { margin: 0; color: var(--text-2); font-size: var(--fs-sm); line-height: 1.35; }
  header p.aka { font-size: var(--fs-xs); }
  .then b { color: var(--text-1); }
  .ended { padding: 6px 9px; border-radius: var(--r-sm); background: var(--danger-soft); color: var(--text-1); font-size: var(--fs-sm); text-align: start; cursor: pointer; }
  .ended:hover { text-decoration: underline; }
  .acts { display: flex; flex-wrap: wrap; gap: 6px; }
  .at { display: grid; grid-template-columns: 96px minmax(0, 1fr); align-items: baseline; gap: 10px; font-size: var(--fs-sm); }
  .at > span { color: var(--text-2); font-size: var(--fs-xs); }
  .waiting { border: 1px dashed var(--border-strong); border-radius: var(--r-md); padding: 9px; margin-top: 12px; }
  .proposal { display: flex; align-items: center; gap: 6px; padding: 3px 0; font-size: var(--fs-sm); }
  .proposal span { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  h3 { display: flex; align-items: baseline; gap: 6px; margin: 0 0 4px; color: var(--text-2); font-size: var(--fs-xs); font-weight: 600; }
  h3 > span:not(.adds) { color: var(--text-3); font-weight: 400; }
  .adds { display: flex; gap: 10px; margin-inline-start: auto; }
  .add { display: inline-flex; align-items: center; gap: 3px; margin-inline-start: auto; padding: 0; color: var(--text-2); font-size: var(--fs-xs); font-weight: 500; cursor: pointer; }
  .add:hover { color: var(--accent); }
  .none { margin: 0; color: var(--text-3); font-size: var(--fs-xs); line-height: 1.4; }
  .missing { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 34px; padding: 0; color: var(--text-2); font-size: var(--fs-sm); text-align: start; cursor: pointer; }
  .missing .q { display: grid; flex: none; place-items: center; width: 26px; height: 26px; border: 1px dashed var(--border-strong); border-radius: 50%; color: var(--text-3); font-size: 12px; }
  .missing small { margin-inline-start: auto; color: var(--text-3); font-size: var(--fs-xs); }
  .missing:hover, .missing:hover small { color: var(--accent); }
  .more { padding: 3px 0; color: var(--text-2); font-size: var(--fs-xs); cursor: pointer; }
  .more:hover { color: var(--text-1); text-decoration: underline; }
  .out { display: block; width: 100%; padding: 4px 0; color: var(--text-3); font-size: var(--fs-sm); text-align: start; text-decoration: line-through; cursor: pointer; }
  .out:hover { color: var(--text-1); }
  .tail { display: flex; flex-direction: row-reverse; justify-content: flex-end; margin-inline-start: -8px; }
  footer { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--border); }
</style>
