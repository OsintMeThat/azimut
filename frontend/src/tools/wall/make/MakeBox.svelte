<script>
  /**
   * The box that creates: a name, Enter, and it stands on the wall. The size and the kind of a unit
   * are read off its name ("54th Mechanized Brigade") and ticked before it is filed.
   *
   * The field is free for the next name at once and each waits its turn to be filed, so a brigade
   * is typed in one go; a name that was refused comes back in the field. What the case already
   * holds comes second: a name that looks like one of its own is asked about, and the rest of them
   * are behind a line at the foot. A list pasted is read with its indents and shown as it will be
   * filed, before it is.
   */
  import { onDestroy, onMount, tick, untrack } from 'svelte';
  import DateField from '../../../components/DateField.svelte';
  import Icon from '../../../components/Icon.svelte';
  import { fetchAllEntities } from '../../../lib/catalog.js';
  import { carriesOutsideFiles } from '../../../lib/drag.js';
  import { entityLabel, typeIcon } from '../../../lib/entityTypes.svelte.js';
  import { toast } from '../../../lib/state.svelte.js';
  import { ECHELONS, fold, rankOf } from '../../../lib/wall/echelon.js';
  import { holdsKeys } from '../../../lib/wall/keys.js';
  import { linesIn, textOf, whyNoList } from '../../../lib/wall/lines.js';
  import { asksOf, holding, isUnitKind, likely, namedLike, readName, typeOf } from '../../../lib/wall/making.js';
  import { linesWords } from '../../../lib/wall/orbatLines.js';
  import { unknownName } from '../../../lib/wall/peopleFace.js';
  import { ARMS } from '../../../lib/wall/symbols.js';
  import { SIDES } from '../../../lib/wall/spec.js';
  import Face from '../Face.svelte';
  import LinesRead from '../orbat/LinesRead.svelte';
  import UnitSymbol from '../UnitSymbol.svelte';

  let {
    caseId,
    /** 'force' | 'unit' | an entity type (`lib/wall/making.js`). */
    kind = 'unit',
    title = '',
    /** The name in its field: what it opens with, and what is typed. */
    name: query = $bindable(''),
    /** Somebody seen and not named yet can be made of it. */
    unnamed = false,
    /** What else it can make, entity types or 'unit', and `onkind(kind)` to turn it to one. */
    kinds = [],
    onkind = null,
    /** The ones it cannot be, by id. */
    exclude = [],
    /** The ids already on the wall: a function, asked when the case's own are listed. */
    here = () => [],
    /** Whose side a unit is on, for its symbol. */
    side = null,
    /** Somebody of a family: when they were born and died. */
    dated = false,
    /** What the case's list may have changed with: anything new here has it read again. */
    fresh = null,
    /**
     * Files `{ id?, label, attrs, side?, crest? }`, `side` and `crest` (a file) for a force. It answers
     * false when nothing was added after all, 'last' when the box has nothing more to ask.
     */
    onadd,
    /** Called with the id of one already on the wall, to be shown where it is. */
    onshow = null,
    /**
     * What a pasted list does: `{ held(lines), add(lines, held, onstep) }`, `add` answering as `onadd`
     * does; null for a box that asks for one. `types` are what its lines may be, one of the box's own
     * kind when there are none, and `how` and `like` what is said of it and shown in its empty field.
     */
    lists = null,
    /** It opens on a list to paste rather than on a name: true, or the text pasted already. */
    list = false,
    /** What the next name is, said once one was added: "Now its units." */
    next = 'Type the next one.',
    /** Whether something is typed or pasted and not filed yet. */
    dirty = $bindable(false),
    /** Out of sight, with all that is typed in it. */
    aside = false,
    onclose,
    /** Where it goes, between the name and what it is. */
    children,
  } = $props();

  const type = $derived(typeOf(kind));
  const unit = $derived(isUnitKind(kind));
  let box = $state();
  let error = $state('');
  let last = $state('');
  let filing = $state(false);
  /** A list on its way to the case. */
  let listing = $state(false);
  /** The names entered and not filed yet, each with what the box asked for when it was. */
  let waiting = $state.raw([]);
  const typed = $derived(query.trim());
  $effect(() => { dirty = Boolean(typed) || Boolean(pasted) || (waiting.length > 0 && !filing); });

  // -- what it is ----------------------------------------------------------------------------------

  /** What was ticked by hand, over what the name says: `{ arm?, echelon? }`, null for ticked off. */
  let chosen = $state.raw({});
  let extra = $state.raw({});
  let whose = $state('unknown');
  /** The crest of a new force: `{ file, url }`. */
  let crest = $state.raw(null);
  let crestInput = $state();
  let allArms = $state(false);
  let allKinds = $state(false);
  const attrs = $derived.by(() => {
    const said = { ...readName(typed, kind), ...(unit ? chosen : {}), ...extra };
    return Object.fromEntries(Object.entries(said).filter(([, value]) => value !== null && value !== ''));
  });
  const USUAL = ['infantry', 'mechanized', 'motorized', 'armour', 'recon', 'artillery', 'airdefence'];
  const arms = $derived(allArms ? ARMS : ARMS.filter(({ key }) => USUAL.includes(key) || key === attrs.arm));
  const flip = (key, value) => { chosen = { ...chosen, [key]: attrs[key] === value ? null : value }; };
  const pictureOf = (files) => [...(files ?? [])].find((file) => file.type.startsWith('image/'));
  function wear(file) {
    if (crest) URL.revokeObjectURL(crest.url);
    crest = file ? { file, url: URL.createObjectURL(file) } : null;
  }
  onDestroy(() => wear(null));

  // -- filing it ------------------------------------------------------------------------------------

  /** File a name in its turn; the field is free for the next one. */
  function add(what) {
    waiting = [...waiting, { ...what, ...(kind === 'force' && !what.id ? { side: whose, ...(crest && { crest: crest.file }) } : {}), was: query, to: onadd, type, not: exclude }];
    query = '';
    [chosen, extra] = [{}, {}];
    wear(null);
    hand('input');
    return file();
  }
  function create(asks = true) {
    if (typed) return void add({ label: typed, attrs, asks });
    hand('.name');
  }
  let filed = Promise.resolve();
  const file = () => (filing ? filed : (filed = fileAll()));
  async function fileAll() {
    filing = true;
    error = '';
    let more;
    try {
      while (waiting.length && !gone) {
        const [{ id, label, attrs: said, asks, to, not, type: wanted, side: on, crest: worn }] = waiting;
        const known = asks ? await takes(label, said, wanted, not) : id;
        if (gone) throw new Error(`${label} was not added: its wall was left first.`);
        more = await to({ ...(known ? { id: known } : {}), label, attrs: said, ...(on && { side: on }), ...(worn && { crest: worn }) });
        again();
        last = more === false ? '' : label;
        waiting = waiting.slice(1);
      }
    } catch (e) {
      const [{ was }, ...rest] = waiting;
      if (gone) toast(e.message, 'danger');
      error = e.message;
      // the one refused is corrected where it was typed, unless the next is being typed there
      if (!query) [query, waiting] = [was, rest];
    } finally {
      filing = false;
    }
    if (error) leaving = false;
    else if (leaving || (more === 'last' && !typed && pasted === null)) onclose();
  }
  /** Whether another name is typed or waits its turn. */
  export const busy = () => Boolean(typed) || waiting.length > 1;
  let leaving = false;
  /** Shut the box, once what was entered is filed. */
  export function close() {
    query = '';
    if (filing || listing) leaving = true;
    else onclose();
  }
  // the wall it was adding to is gone, or drawn otherwise: what still waits is said, not filed elsewhere
  let gone = false;
  onDestroy(() => {
    gone = true;
    const left = waiting.slice(filing ? 1 : 0).map((one) => one.label);
    if (left.length) toast(`Not added: ${left.join(', ')}.`, 'danger');
  });

  let pressed = 0;
  const PAUSE = 700;
  /** Once nobody is typing in the field: a question asked then takes no key of the next name. */
  export async function rests() {
    while (typed && !gone && Date.now() - pressed < PAUSE) await new Promise((done) => setTimeout(done, 60));
  }

  // -- what the case already holds --------------------------------------------------------------------

  /** The case's own of this type, read once for as long as nothing here changed. */
  let rows = $state.raw([]);
  let reading = null;
  let readFor = null;
  function read(wanted = type) {
    if (reading && readFor === wanted) return reading;
    readFor = wanted;
    const mine = (reading = fetchAllEntities(caseId, { types: [wanted] }).then((all) => all.filter((row) => row.status !== 'suggested')));
    // asked again next time: with no answer, a name the case has would be filed twice
    mine.catch(() => { if (reading === mine) reading = null; });
    return mine;
  }
  const again = () => { reading = null; reads += 1; };
  let reads = $state(0);
  $effect(() => {
    void fresh; void reads;
    const wanted = type;
    let still = true;
    untrack(() => { reading = null; read(wanted).then((all) => { if (still) rows = all; }, () => {}); });
    return () => (still = false);
  });
  const listed = $derived.by(() => {
    void rows;
    const held = new Set(untrack(here));
    return rows.filter((row) => !exclude.includes(row.id)).map((row) => ({ ...row, here: held.has(row.id) }));
  });
  const near = $derived(likely(listed, typed));
  let picking = $state(false);
  const MOST = 60;
  const others = $derived(listed.filter((row) => !row.here));
  const found = $derived(picking ? holding(others, typed) : []);
  const take = (row) => (row.here && onshow ? onshow(row.id) : void add({ id: row.id, label: row.label, attrs: {} }));

  /**
   * The one of the case that Enter takes by its very name, or null for a new one. Each battalion
   * has its A Company, so a small unit of another command is another unit; a larger one is asked
   * about, as moved.
   */
  async function takes(label, said, wanted, not = exclude) {
    const name = fold(label);
    const known = (await read(wanted)).filter((row) => name && fold(row.label) === name && !not.includes(row.id));
    if (!known.length) return null;
    const there = (await lists?.held([{ label, attrs: said, under: null }]))?.[0]?.id;
    const small = said.echelon && rankOf(said.echelon) < rankOf('regiment');
    return there ?? (known.length === 1 && !small ? known[0].id : null);
  }
  /** What Enter would take, said on its button before it is pressed. */
  let taken = $state.raw(null);
  $effect(() => {
    const [label, said, wanted] = [typed, attrs, type];
    taken = null;
    if (!label) return undefined;
    let still = true;
    const wait = setTimeout(() => void takes(label, said, wanted).then((id) => { if (still) taken = id; }, () => {}), 200);
    return () => { still = false; clearTimeout(wait); };
  });

  // -- a list ------------------------------------------------------------------------------------

  /** The text pasted, null while names are typed one by one. */
  let pasted = $state.raw(untrack(() => (list === true ? '' : list || null)));
  let held = $state.raw([]);
  let done = $state(0);
  const types = $derived(lists?.types ?? [type]);
  const lines = $derived(pasted ? linesIn(pasted, types) : null);
  $effect(() => {
    held = [];
    if (!lines) return undefined;
    let still = true;
    lists.held(lines).then((answer) => { if (still) held = answer; }, () => {});
    return () => { still = false; };
  });
  const hand = (what) => void tick().then(() => box?.querySelector(what)?.focus({ preventScroll: true }));
  function paste(event) {
    if (pasted !== null) return;
    const picture = kind === 'force' && pictureOf(event.clipboardData?.files);
    if (picture) {
      event.preventDefault();
      event.stopPropagation();
      return void wear(picture);
    }
    const text = textOf(event.clipboardData);
    // a field of one line would run them together
    if (text.split(/\r\n?|\n/).filter((line) => line.trim()).length < 2) return;
    event.preventDefault();
    event.stopPropagation();
    if (!lists) return void (error = 'One name at a time here.');
    error = '';
    pasted = text;
    hand(linesIn(text, types) ? '.go' : 'textarea');
  }
  function leaveList() {
    if (list) return void close();
    pasted = null;
    error = '';
    hand('input');
  }
  async function addAll() {
    if (listing || !lines) return;
    listing = true;
    error = '';
    done = 0;
    const all = lines;
    try {
      await filed;
      const known = await lists.held(all);
      if (gone) return void toast('The list was not added: its wall was left first.', 'danger');
      const more = await lists.add(all, known, (count) => (done = count));
      again();
      last = `${all.length} ${type === 'person' ? 'people' : 'units'}`;
      if (leaving || list || (more === 'last' && !typed)) return void onclose();
      pasted = null;
      hand('input');
    } catch (e) {
      error = e.message;
    } finally {
      listing = false;
    }
  }

  // -- keys --------------------------------------------------------------------------------------

  /** The keyboard is back in the field: something was pressed on the wall to say where the next one goes. */
  export const ready = () => hand(pasted === null ? '.name' : 'textarea');
  // turned to a list from the bar, or back to a name, with the name kept
  let turned = untrack(() => list);
  $effect(() => {
    if (list === turned) return;
    turned = list;
    untrack(() => { pasted = list === true ? '' : list || null; error = ''; });
    hand(!list ? '.name' : typeof list === 'string' ? '.go' : 'textarea');
  });
  // turned to another kind, it goes on with the name
  let was = untrack(() => kind);
  $effect(() => {
    if (kind === was) return;
    was = kind;
    untrack(() => { [chosen, extra, allArms, allKinds] = [{}, {}, false, false]; });
    hand('.name');
  });
  onMount(() => hand(!list ? '.name' : lines ? '.go' : 'textarea'));

  function key(event) {
    if (event.isComposing) return;
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      const all = [...box.querySelectorAll('.held')];
      const at = all.indexOf(event.target);
      if (!all.length || (at < 0 && !event.target.matches('.name'))) return;
      event.preventDefault();
      const to = event.key === 'ArrowDown' ? all[at + 1] : at > 0 ? all[at - 1] : at === 0 ? box.querySelector('.name') : null;
      to?.focus();
    } else if (event.key === 'Enter' && pasted === null && event.target.tagName === 'INPUT') {
      event.preventDefault();
      event.stopPropagation();
      create();
    }
  }
</script>

{#snippet known(row)}
  <button type="button" class="held" onclick={() => take(row)}>
    {#if type === 'organization' && (row.attrs?.arm || row.attrs?.echelon)}<UnitSymbol side={side ?? 'unknown'} arm={row.attrs.arm ?? null} echelon={row.attrs.echelon ?? null} size={28} />{:else}<Face entity={row} size={26} />{/if}
    <span class="what"><b dir="auto">{row.label}</b><small>{row.here ? 'On the wall' : 'In the case, not on this wall'}</small></span>
    <span class="does">{row.here && onshow ? 'Show it' : 'Put it here'}</span>
  </button>
{/snippet}

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="make" class:aside bind:this={box} use:holdsKeys onkeydowncapture={key} onpastecapture={paste} oninput={() => { leaving = false; pressed = Date.now(); }}
  ondragover={(event) => { if (kind === 'force' && carriesOutsideFiles(event)) { event.preventDefault(); event.stopPropagation(); } }}
  ondrop={(event) => { const picture = kind === 'force' && carriesOutsideFiles(event) && pictureOf(event.dataTransfer?.files); if (picture) { event.preventDefault(); event.stopPropagation(); wear(picture); } }}>
  <header><h2>{pasted !== null ? 'Paste a list' : title}</h2><button type="button" class="off" title="Close, Esc" aria-label="Close" onclick={close}><Icon name="x" size={14} /></button></header>
  {#if pasted !== null}
    <p class="how">{lists.how ?? (type === 'person' ? 'What is indented is a child of the line above it.' : 'What is indented goes under the line above it.')}</p>
    <textarea class="input" rows={lines ? 5 : 8} spellcheck="false" aria-label="The list" placeholder={lists.like ?? (type === 'person' ? 'Rosa Kemper\n  Anna Kemper\n  Paul Kemper' : '3rd Brigade\n  1st Battalion\n  2nd Tank Battalion\n    A Company')} bind:value={pasted}></textarea>
    {@render children?.()}
    {#if lines}<LinesRead {lines} {held} {side} />{:else if pasted.trim()}<p class="how" role="status">{whyNoList(pasted)}</p>{/if}
    <footer>
      <button type="button" class="btn btn-primary go" disabled={listing || !lines} onclick={addAll}>{listing ? `Adding ${Math.min(done + 1, lines?.length ?? 1)} of ${lines?.length ?? 1}` : lines ? linesWords(lines, held, lists.types ? null : type) : 'Add them'}</button>
      <button type="button" class="btn btn-ghost" disabled={listing} onclick={leaveList}>Cancel</button>
    </footer>
  {:else}
    <input class="input name" bind:value={query} autocomplete="off" spellcheck="false" dir="auto" maxlength="300" aria-label="Name" placeholder={namedLike(kind)} />
    {#if near.length && !picking}
      <div class="near" role="group" aria-label="Is it this one?"><h3>Is it this one?</h3>{#each near as row (row.id)}{@render known(row)}{/each}</div>
    {/if}
    {@render children?.()}
    {#if kind === 'force'}
      <div class="sides" role="radiogroup" aria-label="Whose side it is on">
        {#each SIDES as one (one.id)}
          <button type="button" role="radio" aria-checked={whose === one.id} class:on={whose === one.id} title="On this wall" onclick={() => (whose = one.id)}><UnitSymbol side={one.id} size={34} /><span>{one.label}</span></button>
        {/each}
      </div>
      <div class="crest">
        {#if crest}
          <img src={crest.url} alt="Its crest" /><button type="button" class="btn btn-sm btn-ghost" onclick={() => wear(null)}>Take it off</button>
        {:else}
          <button type="button" class="btn btn-sm" title="From the computer. Drop it here, or paste it" onclick={() => crestInput.click()}><Icon name="image" size={14} />Add a crest</button>
        {/if}
        <input bind:this={crestInput} type="file" accept="image/*" hidden aria-label="A crest from the computer" onchange={(event) => { wear(pictureOf(event.currentTarget.files)); event.currentTarget.value = ''; }} />
      </div>
    {:else if kind === 'unit'}
      <div class="arms" role="group" aria-label="What it does">
        {#each arms as one (one.key)}
          <button type="button" class:on={attrs.arm === one.key} aria-pressed={attrs.arm === one.key} title={one.label} onclick={() => flip('arm', one.key)}><UnitSymbol side={side ?? 'unknown'} arm={one.key} size={34} /><span>{one.label.replace(' infantry', '')}</span></button>
        {/each}
        {#if !allArms}<button type="button" class="rest" title="The other kinds" onclick={() => (allArms = true)}><Icon name="plus" size={16} /><span>More</span></button>{/if}
      </div>
      <div class="chips" role="group" aria-label="How big it is">
        {#each ECHELONS as one (one.key)}
          <button type="button" class="pick" class:on={attrs.echelon === one.key} aria-pressed={attrs.echelon === one.key} onclick={() => flip('echelon', one.key)}>{one.label}</button>
        {/each}
      </div>
    {:else}
      {#each asksOf(kind) as field (field.key)}
        <label class="asked">{field.label}<input class="input" value={extra[field.key] ?? attrs[field.key] ?? ''} placeholder={field.like} dir="auto" oninput={(event) => (extra = { ...extra, [field.key]: event.currentTarget.value.trim() })} /></label>
      {/each}
    {/if}
    {#if dated}
      <div class="two">
        {#each [['born', 'Born'], ['died', 'Died']] as [name, label] (name)}
          <div class="asked"><span>{label}</span><DateField value={extra[name] ?? ''} reading={false} {label} placeholder="1984 or dd/mm/yyyy" onchange={(value) => (extra = { ...extra, [name]: value })} /></div>
        {/each}
      </div>
    {/if}
    <footer>
      <button type="button" class="btn btn-primary" onclick={() => create()}>{taken ? 'Take the one of the case' : 'Create'}<kbd>Enter</kbd></button>
      {#if taken}<button type="button" class="btn btn-ghost" title="It has the same name and is not the same one" onclick={() => create(false)}>Create another</button>
      {:else if waiting.length > 1}<p class="done" role="status">Adding {waiting.length} names…</p>
      {:else if last && !typed && !error}<p class="done" role="status"><Icon name="check" size={13} /><span><b dir="auto">{last}</b> added. {next}</span></p>{/if}
    </footer>
    {#if kinds.length || others.length || unnamed}
      <div class="more">
        {#if unnamed && !typed}<button type="button" class="fold" title="Rename the card once you know" onclick={() => void add({ label: unknownName(listed), attrs, asks: false })}><Icon name="help" size={12} />The name is not known yet</button>{/if}
        {#if kinds.length}
          <button type="button" class="fold" class:on={allKinds} aria-expanded={allKinds} onclick={() => (allKinds = !allKinds)}><Icon name="chevronRight" size={12} />It is something else</button>
          {#if allKinds}
            <div class="chips">{#each kinds as one (one)}<button type="button" class="pick" onclick={() => onkind(one)}><Icon name={one === 'unit' ? 'shield' : typeIcon(one)} size={12} />{one === 'unit' ? 'Unit' : entityLabel(one)}</button>{/each}</div>
          {/if}
        {/if}
        {#if others.length}
          <button type="button" class="fold" class:on={picking} aria-expanded={picking} onclick={() => (picking = !picking)}><Icon name="chevronRight" size={12} />Take one the case already has ({others.length})</button>
          {#if picking}
            <div class="holds" role="group" aria-label="In the case, not on this wall">
              {#each found.slice(0, MOST) as row (row.id)}{@render known(row)}{/each}
              {#if found.length > MOST}<p class="how">{found.length - MOST} more. Type a part of the name.</p>{:else if !found.length}<p class="how">None of them has that name.</p>{/if}
            </div>
          {/if}
        {/if}
      </div>
    {/if}
  {/if}
  {#if error}
    <p class="bad" role="alert">{error}</p>
    {#if waiting.length}<p class="how">Not added yet: <bdi>{waiting.map((one) => one.label).join(', ')}</bdi>. <button type="button" class="btn btn-xs" onclick={file}>Try again</button></p>{/if}
  {/if}
</div>

<style>
  .make { display: flex; flex-direction: column; gap: 10px; min-height: 0; padding: 10px 12px 12px; font-size: var(--fs-sm); }
  .aside { display: none; }
  header { display: flex; align-items: center; justify-content: space-between; margin: -2px -4px -2px 0; }
  h2 { margin: 0; overflow: hidden; font-size: var(--fs-md); font-weight: 650; text-overflow: ellipsis; white-space: nowrap; }
  h3 { margin: 0; color: var(--text-2); font-size: var(--fs-xs); font-weight: 500; }
  .off { display: grid; flex: none; place-items: center; width: 26px; height: 26px; border-radius: var(--r-sm); color: var(--text-2); cursor: pointer; }
  .off:hover { background: var(--bg-3); color: var(--text-1); }
  .name { height: 38px; padding: 0 11px; font-size: 15px; }
  textarea { min-height: 92px; resize: vertical; font-family: var(--font-mono, monospace); font-size: var(--fs-xs); line-height: 1.5; white-space: pre; tab-size: 4; }
  .near, .holds { display: grid; gap: 4px; }
  .holds { max-height: 210px; overflow-y: auto; }
  .held { display: flex; align-items: center; gap: 9px; width: 100%; padding: 5px 8px; border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--bg-2); color: var(--text-1); text-align: start; cursor: pointer; }
  .held:hover, .held:focus-visible { border-color: var(--border-strong); background: var(--bg-3); }
  .what { display: grid; flex: 1; min-width: 0; }
  .what b, .what small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .what b { font-weight: 600; }
  small { color: var(--text-2); font-size: 11px; }
  .does { flex: none; color: var(--accent); font-size: 11px; }
  .arms, .sides { display: grid; grid-template-columns: repeat(4, 1fr); gap: 3px; }
  .arms button, .sides button { display: grid; align-content: start; justify-items: center; gap: 2px; padding: 5px 2px; border: 1px solid transparent; border-radius: var(--r-sm); color: var(--text-2); font-size: 10.5px; line-height: 1.2; text-align: center; cursor: pointer; }
  .arms .rest { align-content: center; gap: 6px; }
  .arms button:hover, .sides button:hover, .pick:hover { background: var(--bg-3); color: var(--text-1); }
  .arms .on, .sides .on, .pick.on { border-color: var(--accent); background: var(--accent-soft); color: var(--text-1); }
  .crest { display: flex; align-items: center; gap: 8px; }
  .crest img { width: 44px; height: 44px; padding: 3px; border: 1px solid var(--border-strong); border-radius: var(--r-sm); background: var(--bg-2); object-fit: contain; }
  .chips { display: flex; flex-wrap: wrap; gap: 4px; }
  .pick { display: inline-flex; align-items: center; gap: 4px; padding: 3px 8px; border: 1px solid var(--border); border-radius: var(--r-sm); color: var(--text-2); font-size: var(--fs-xs); cursor: pointer; }
  .asked { display: grid; gap: 4px; color: var(--text-2); font-size: var(--fs-xs); }
  .two { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }
  footer { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; min-height: 32px; }
  footer kbd { margin-inline-start: 4px; padding: 0 5px; border: 1px solid color-mix(in srgb, currentColor 34%, transparent); border-radius: 3px; font: 10px var(--font-mono); line-height: 15px; }
  p { margin: 0; font-size: var(--fs-xs); }
  .how { color: var(--text-2); }
  .bad { color: var(--danger); }
  .done { display: flex; flex: 1; align-items: center; gap: 6px; min-width: 120px; color: var(--text-2); line-height: 1.3; }
  .done :global(svg) { flex: none; color: var(--ok); }
  .done b { color: var(--text-1); }
  .more { display: grid; gap: 7px; padding-top: 9px; border-top: 1px solid var(--border); }
  .fold { display: flex; align-items: center; gap: 5px; color: var(--text-2); font-size: var(--fs-xs); text-align: start; cursor: pointer; }
  .fold:hover { color: var(--text-1); }
  .fold :global(svg) { flex: none; transition: transform var(--motion-hover) var(--ease); }
  .fold.on :global(svg) { transform: rotate(90deg); }
</style>
