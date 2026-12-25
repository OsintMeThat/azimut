<script>
  /**
   * A file or a pasted list brought in: read, compared with the case, decided line by line, then
   * written in one go. The case holds none of it before that, and one Undo takes all of it back.
   */
  import Icon from '../../../components/Icon.svelte';
  import { api } from '../../../lib/api.js';
  import { carriesOutsideFiles } from '../../../lib/drag.js';
  import { reloadCaseSoon, toast } from '../../../lib/state.svelte.js';
  import { workDone } from '../../../lib/supportAsk.svelte.js';
  import { many } from '../../../lib/wall/cardFacts.js';
  import { linesIn, textOf, whyNoList } from '../../../lib/wall/lines.js';
  import { asked, bringIn, broughtIn, kept, listFile, sending, undecided } from '../../../lib/wall/share.js';
  import { isBare } from '../../../lib/wall/spec.js';
  import LinesRead from '../orbat/LinesRead.svelte';
  import BringLines from './BringLines.svelte';
  import BringTable from './BringTable.svelte';

  let { wall, canvas = null, onclose } = $props();

  let file = $state.raw(null);
  /** What the server answered of it (`walls/bring/plan`). */
  let plan = $state.raw(null);
  /** How the analyst corrected its reading: `{ kind, roles, encoding, tab, day_first }`. */
  let reading = $state({});
  let matches = $state({});
  let choices = $state({});
  let sender = $state('');
  /** What was pasted instead of a file, as text that can still be corrected. */
  let pasted = $state('');
  /** 'drop' | 'list' | 'table' | 'lines' */
  let step = $state('drop');
  let where = $state('here');
  let busy = $state(false);
  let error = $state('');
  let over = $state(false);
  let picker = $state();

  const open = $derived(Boolean(wall.state.name));
  const list = $derived(step === 'list' ? linesIn(pasted) : null);
  const left = $derived(plan ? undecided(plan.lines, choices) : 0);
  const count = $derived(plan ? kept(plan.lines, choices) : 0);

  let turn = 0;
  async function read() {
    const mine = ++turn;
    busy = true;
    try {
      const at = `/api/cases/${encodeURIComponent(wall.state.caseId)}/walls/bring/plan`;
      const answer = await api.post(at, sending(file, asked({ reading, matches, sender: sender.trim() })));
      if (mine !== turn) return;
      plan = answer;
      error = '';
      // an answer given to a line that is gone, or is another question now, is not one
      const known = new Map(answer.lines.map((line) => [line.id, line]));
      choices = Object.fromEntries(Object.entries(choices).filter(([id, pick]) => known.get(id)?.choices.includes(pick)));
    } catch (e) {
      if (mine !== turn) return;
      error = e.message;
      if (!plan) file = null;
    } finally {
      if (mine === turn) busy = false;
    }
  }

  async function take(picked) {
    if (!picked || busy) return;
    [file, plan, reading, matches, choices, sender, error] = [picked, null, {}, {}, {}, '', ''];
    await read();
    if (!plan) return;
    sender = plan.sender;
    // an arrangement of its own is easier to read by itself than among another
    where = !open || (plan.layout && !isBare(wall.state.spec)) ? 'new' : 'here';
    step = plan.table ? 'table' : 'lines';
  }
  function again() {
    turn += 1;
    [file, plan, step, error, busy, pasted] = [null, null, 'drop', '', false, ''];
  }

  /** A list pasted over the box, or a file copied from a folder. */
  export function paste(event) {
    if (step !== 'drop' || busy) return;
    const text = textOf(event.clipboardData);
    if (!text.trim()) return event.clipboardData?.files?.[0] && void take(event.clipboardData.files[0]);
    event.preventDefault();
    [pasted, step, error] = [text, 'list', ''];
  }
  /** Into the box itself: a list of a page keeps the indents its plain text lost. */
  function pasteInto(event) {
    const [box, text] = [event.currentTarget, textOf(event.clipboardData)];
    if (!/\n./.test(text)) return;
    event.preventDefault();
    box.setRangeText(text, box.selectionStart, box.selectionEnd, 'end');
    pasted = box.value;
  }

  function match(line, id) {
    matches = { ...matches, [line.thing]: id };
    void read();
  }

  async function bring() {
    if (busy || left) return;
    busy = true;
    const before = wall.state.name;
    const back = () => ({ label: 'Undo', onClick: wall.undoLast(broughtIn(plan.file)) });
    let [made, landed, here] = [null, false, wall.mark()];
    try {
      if (where === 'new') made = await wall.create({ title: plan.title || 'Brought in', view: plan.view });
      here = wall.mark();
      const done = await bringIn(wall, file, { reading, matches, choices, digest: plan.digest, sender: sender.trim() }, plan.file, () => { landed = true; });
      const skipped = done.skipped.reduce((sum, row) => sum + row.count, 0);
      const { things, facts } = done.counts;
      const came = things || facts ? `Brought in ${many(things, 'new card')} and ${many(facts, 'tie')}` : 'On the wall, with nothing new for the case';
      toast([came, skipped && `${skipped} left out`].filter(Boolean).join(', '), 'ok', 6000, back());
      reloadCaseSoon();
      workDone();
      onclose?.();
      // a new wall goes to its first cards by itself
      if (!made) requestAnimationFrame(() => canvas?.fit?.());
    } catch (e) {
      if (landed) {
        // the case holds it, so the wall it came to stays, and the one press that takes it back
        // (one that was left meanwhile has said so itself)
        if (here()) toast(`Brought in, but not all of it could be put on the wall: ${e.message}`, 'warn', 8000, back());
        reloadCaseSoon();
        onclose?.();
        return;
      }
      // nothing came in, so the wall made for it goes too
      if (made && here()) {
        await wall.remove(made).catch(() => {});
        if (before) await wall.open(before).catch(() => {});
      }
      error = e.message;
      if (e.status === 409) await read();
    } finally {
      busy = false;
    }
  }

  function drop(event) {
    if (!carriesOutsideFiles(event)) return;
    event.preventDefault();
    over = false;
    void take(event.dataTransfer.files[0]);
  }
</script>

<div class="bring" role="group" aria-label="Bring in a file"
     ondragover={(event) => { if (!carriesOutsideFiles(event)) return; event.preventDefault(); over = true; }}
     ondragleave={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) over = false; }} ondrop={drop}>
  {#if step === 'drop'}
    <div class="drop" class:over>
      <Icon name="download" size={28} />
      <strong>{busy ? 'Reading the file…' : 'Drop a file here'}</strong>
      <small>An Azimut wall, a table (CSV, TSV, XLSX), a family tree (GEDCOM) or FollowTheMoney</small>
      <button type="button" class="btn btn-primary" disabled={busy} onclick={() => picker.click()}>Choose a file</button>
      <button type="button" class="btn btn-ghost" disabled={busy} onclick={() => ([step, error] = ['list', ''])}>Or paste a list</button>
      {#if error}<p class="wrong" role="alert">{error}</p>{/if}
    </div>
    <p class="calm">It is compared with the case first. Nothing enters before you have seen it.</p>
  {:else if step === 'list'}
    <div class="list">
      <!-- svelte-ignore a11y_autofocus -->
      <textarea class="input" aria-label="The list" bind:value={pasted} spellcheck="false" dir="auto" autofocus onpaste={pasteInto}
                placeholder={'41st Mechanized Brigade\n    1st Battalion\n        A Company\n    2nd Battalion'}></textarea>
      {#if list}<LinesRead lines={list} />{:else}<p class="calm">{pasted.trim() ? whyNoList(pasted) : 'One name on each line. What is indented goes under the line above it.'}</p>{/if}
    </div>
    {#if error}<p class="wrong" role="alert">{error}</p>{/if}
    <footer>
      <button type="button" class="btn" onclick={again}>A file instead</button>
      <span class="room"></span>
      {#if list}<span>{many(list.length, 'line')}</span>{/if}
      <button type="button" class="btn btn-primary" disabled={busy || !list} onclick={() => take(listFile(list, wall.state.spec?.view === 'family'))}>Compare with the case</button>
    </footer>
  {:else}
    <header>
      <div class="named">
        <strong dir="auto">{plan.title || plan.file}</strong>
        <small dir="auto">{[plan.file, plan.word].filter(Boolean).join(' · ')}</small>
      </div>
      <label class="from">From<input class="input" bind:value={sender} maxlength="120" placeholder="Who sent it, if you know" autocomplete="off" /></label>
    </header>
    <div class="inner" class:busy>
      {#if step === 'table'}
        <BringTable table={plan.table} onchange={(change) => { reading = { ...reading, ...change }; void read(); }} />
      {:else}
        <BringLines caseId={wall.state.caseId} lines={plan.lines} left={plan.left} {choices} onchoose={(change) => (choices = { ...choices, ...change })} onmatch={match} />
      {/if}
    </div>
    {#if error}<p class="wrong" role="alert">{error}</p>{/if}
    <footer>
      <button type="button" class="btn" onclick={again}>Another file</button>
      {#if step === 'lines' && plan.table}<button type="button" class="btn" onclick={() => (step = 'table')}>Columns</button>{/if}
      {#if pasted}<button type="button" class="btn" onclick={() => (step = 'list')}>The list</button>{/if}
      <span class="room"></span>
      {#if step === 'table'}
        <span>{many(plan.table.total, 'line')}</span>
        <button type="button" class="btn btn-primary" disabled={busy || !plan.lines.length} onclick={() => (step = 'lines')}>Compare with the case</button>
      {:else}
        <span role="status">{left ? `${left} to decide` : count ? `${many(count, 'line')} to bring in` : 'Nothing new to bring in'}</span>
        {#if open}
          <div class="where" role="radiogroup" aria-label="Where it goes">
            {#each [['here', 'This wall'], ['new', 'A new wall']] as [id, label] (id)}
              <button type="button" role="radio" aria-checked={where === id} class:on={where === id} onclick={() => (where = id)}>{label}</button>
            {/each}
          </div>
        {/if}
        <button type="button" class="btn btn-primary" disabled={busy || left > 0 || (!count && where === 'here' && !plan.lines.length)} onclick={bring}>{busy ? 'Working…' : count || left ? 'Bring in' : 'Put on the wall'}</button>
      {/if}
    </footer>
  {/if}
  <input class="file" type="file" bind:this={picker} aria-label="File to bring in" tabindex="-1"
         onchange={(event) => { void take(event.currentTarget.files?.[0]); event.currentTarget.value = ''; }} />
</div>

<style>
  .bring {
    display: flex;
    flex: 1;
    flex-direction: column;
    gap: 12px;
    min-height: 0;
  }
  .drop {
    display: flex;
    flex: 1;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 8px;
    padding: 30px;
    border: 1px dashed var(--border-strong);
    border-radius: var(--r-lg);
    background: var(--bg-0);
    color: var(--text-2);
    text-align: center;
  }
  .drop.over {
    border-color: var(--accent);
    background: var(--accent-soft);
  }
  .drop strong {
    color: var(--text-1);
    font-size: var(--fs-lg);
    font-weight: 600;
  }
  .drop small {
    margin-bottom: 8px;
    font-size: var(--fs-sm);
  }
  .list {
    display: grid;
    flex: 1;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    align-items: start;
    gap: 14px;
    min-height: 0;
  }
  .list textarea {
    height: 100%;
    min-height: 240px;
    resize: none;
    font-size: var(--fs-sm);
    line-height: 1.5;
    white-space: pre;
  }
  .list .calm {
    align-self: center;
    padding: 0 30px;
    font-size: var(--fs-sm);
  }
  .calm {
    margin: 0;
    color: var(--text-2);
    font-size: var(--fs-xs);
    text-align: center;
  }
  .wrong {
    margin: 0;
    color: var(--danger);
    font-size: var(--fs-sm);
  }
  header {
    display: flex;
    flex: none;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: 10px 20px;
  }
  .named {
    flex: 1;
    min-width: 200px;
  }
  .named strong {
    display: block;
    color: var(--text-1);
    font-size: var(--fs-lg);
    font-weight: 650;
    overflow-wrap: anywhere;
  }
  .named small {
    color: var(--text-2);
    font-size: var(--fs-xs);
    overflow-wrap: anywhere;
  }
  .from {
    display: flex;
    align-items: center;
    gap: 8px;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .from input {
    width: 220px;
  }
  .inner {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    transition: opacity var(--motion-pop) var(--ease);
  }
  .inner.busy {
    opacity: 0.6;
  }
  footer {
    display: flex;
    flex: none;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
    padding-top: 10px;
    border-top: 1px solid var(--border);
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .room {
    flex: 1;
  }
  .where {
    display: flex;
    padding: 2px;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: var(--bg-0);
  }
  .where button {
    padding: 4px 11px;
    border: 0;
    border-radius: var(--r-sm);
    background: none;
    color: var(--text-2);
    font-size: var(--fs-xs);
    cursor: pointer;
  }
  .where button:hover {
    color: var(--text-1);
  }
  .where button.on {
    background: var(--bg-3);
    color: var(--text-1);
    font-weight: 600;
  }
  .file {
    position: absolute;
    width: 1px;
    height: 1px;
    opacity: 0;
    pointer-events: none;
  }
</style>
