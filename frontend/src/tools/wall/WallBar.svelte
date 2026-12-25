<script>
  /**
   * The bar over a wall: whose it is, how it is read, what to find or add, what was last done,
   * what is shown, and what leaves it.
   *
   * What a reading alone can do comes from its canvas (`{ takes, add, tools, levels, past, shows, legend,
   * more, zoom }`),
   * so a button is here only while something answers it. The zoom stands apart at the foot, where
   * a map has it. The panels are cards over the wall: the ground between them is still the wall's.
   */
  import BackButton from '../../components/BackButton.svelte';
  import FloatingMenu from '../../components/FloatingMenu.svelte';
  import Icon from '../../components/Icon.svelte';
  import { shortcut } from '../../lib/keys.js';
  import { toast } from '../../lib/state.svelte.js';
  import { holdsKeys } from '../../lib/wall/keys.js';
  import { rowReadings, VIEWS } from '../../lib/wall/spec.js';
  import WallGaps from './card/WallGaps.svelte';
  import { copyWall } from './people/copyWall.js';
  import FindBox from './people/FindBox.svelte';

  let {
    wall,
    canvas = null,
    /** How tall it stands, for what is placed under it. */
    height = $bindable(0),
    onhome,
    onshare,
    onpicture,
  } = $props();

  const held = $derived(wall.state);
  const view = $derived(held.spec.view);
  const show = $derived(held.spec.show);
  const failed = $derived(wall.saving.status === 'error');

  let finder = $state();
  export const find = (rest = null) => finder?.focus(rest);

  const say = (error) => toast(error.message, 'danger');
  const doing = (go) => Promise.resolve().then(go).catch(say);

  // -- its name, and the others ------------------------------------------------------------

  let naming = $state(null);
  let walls = $state(false);
  let wallsButton = $state();
  function name() {
    walls = false;
    naming = held.title;
  }
  function named() {
    const wanted = naming;
    naming = null;
    if (wanted !== null) void doing(() => wall.rename(wanted));
  }
  const go = (act) => {
    walls = false;
    void doing(act);
  };

  // -- find or add -------------------------------------------------------------------------

  /** The entities drawn by this reading now. */
  function here() {
    const drawn = canvas?.drawing?.().cards ?? [];
    return drawn.map((card) => wall.entity(card.id)).filter(Boolean);
  }
  /** Refused, the field says why and has the name back (`FindBox`). */
  async function found(row) {
    if (row.kind === 'here') {
      wall.pick('entity', row.entity.id);
      canvas?.reveal(row.entity.id);
    } else if (row.kind === 'many' && canvas?.list) {
      await canvas.list(row.lines);
    } else if (canvas?.place) {
      await canvas.place(row);
    } else if (row.kind === 'case') {
      await canvas?.add(row.entity.id);
    } else {
      const names = row.kind === 'many' ? row.lines.map(({ type, label, attrs }) => ({ type, label, attrs })) : [{ type: row.type, label: row.label, attrs: row.attrs }];
      await wall.together(names.length > 1 ? `Added ${names.length} cards` : `Added ${names[0].label}`, async (wall) => {
        for (const one of names) await canvas?.add((await wall.addEntity(one)).id, { on: wall });
      });
    }
  }

  // -- what is shown -----------------------------------------------------------------------

  let shows = $state(false);
  let showButton = $state();
  /** The tools said in words where the bar has the room, and here at any width. */
  const worded = $derived((canvas?.tools ?? []).filter((tool) => tool.words));
  const undrawn = $derived(show.sure ?? []);
  const LEVELS = [{ id: 'less', label: 'Simple' }, { id: 'usual', label: 'Usual' }, { id: 'all', label: 'Everything' }];
  const level = $derived(show.level ?? 'usual');
  const less = $derived((canvas?.shows ?? []).some((one) => (show[one.key] ?? one.on) !== one.on) || undrawn.length > 0 || Boolean(canvas?.levels && level !== 'usual') || Boolean(canvas?.past && show.past === false) || Boolean(canvas?.more?.length));
  const flip = (one) => wall.look((spec) => { spec.show[one.key] = !(spec.show[one.key] ?? one.on); });
  const flipSure = (value) => wall.look((spec) => {
    const now = spec.show.sure ?? [];
    spec.show.sure = now.includes(value) ? now.filter((one) => one !== value) : [...now, value];
  });
</script>

<div class="bar" data-over="top" bind:clientHeight={height} data-guide="wall.bar">
  <div class="panel whose">
    <BackButton label="Walls" title="Back to the walls of this case" onclick={onhome} />
    <span class="rule"></span>
    {#if naming !== null}
      <span use:holdsKeys>
        <input class="naming" bind:value={naming} maxlength="200" aria-label="Name of the wall" onblur={named}
          onkeydown={(event) => {
            if (event.key === 'Enter') { event.preventDefault(); named(); }
            if (event.key === 'Escape') { event.stopPropagation(); naming = null; }
          }} />
      </span>
    {:else}
      <button type="button" class="title" title="Rename “{held.title}”" onclick={name}><span dir="auto">{held.title}</span></button>
    {/if}
    <button type="button" class="act" bind:this={wallsButton} title="Other walls, and a copy of this one" aria-label="Other walls, and a copy of this one"
      aria-haspopup="menu" aria-expanded={walls} onclick={() => (walls = !walls)}><Icon name="chevronDown" size={14} /></button>
  </div>

  <div class="panel readings" role="group" aria-label="How the wall is read" data-guide="wall.readings">
    {#each VIEWS as one (one.id)}
      <button type="button" class="reading" class:on={view === one.id} aria-pressed={view === one.id} title={one.label}
        onclick={() => view !== one.id && wall.look((spec) => { spec.view = one.id; })}>
        <Icon name={one.icon} size={14} /><span>{one.label}</span>
      </button>
    {/each}
  </div>

  {#if canvas?.takes?.length}
    <div class="panel finder" data-guide="wall.find">
      <FindBox bind:this={finder} caseId={held.caseId} takes={canvas.takes} held={canvas.list ? null : undefined} {here} onpick={found} />
    </div>
  {/if}

  <div class="panel acts">
    <button type="button" class="act" disabled={!wall.canUndo} title={wall.canUndo ? `Undo: ${wall.undoLabel} (${shortcut('Ctrl+Z')})` : 'Nothing to undo'} aria-label="Undo" onclick={() => wall.undo()}><Icon name="undo" size={15} /></button>
    <button type="button" class="act" disabled={!wall.canRedo} title={wall.canRedo ? `Redo: ${wall.redoLabel} (${shortcut('Ctrl+Shift+Z')})` : 'Nothing to redo'} aria-label="Redo" onclick={() => wall.redo()}><Icon name="redo" size={15} /></button>
    {#if canvas?.levels || canvas?.past || canvas?.shows?.length || canvas?.legend}
      <button type="button" class="act" class:on={less} bind:this={showButton} title="What is shown" aria-label="What is shown" aria-haspopup="dialog" aria-expanded={shows}
        onclick={() => (shows = !shows)}><Icon name="eye" size={15} /></button>
    {/if}
    {#if canvas?.tools?.length}
      <span class="rule"></span>
      {#each canvas.tools as tool (tool.id)}
        <button type="button" class="act" class:worded={tool.words} class:on={tool.on} title={tool.title} aria-label={tool.name ?? tool.title} aria-pressed={tool.on} disabled={tool.disabled} onclick={(event) => doing(() => tool.run(event))}>
          <Icon name={tool.icon} size={15} />{#if tool.words}<span>{tool.words}</span>{/if}
        </button>
      {/each}
    {/if}
  </div>

  <span class="apart"></span>

  {#if failed}
    <button type="button" class="panel unsaved" title={wall.saving.error} onclick={() => wall.retrySave()}><Icon name="alert" size={14} />Not saved. Retry</button>
  {/if}
  <div class="gaps"><WallGaps {wall} {canvas} /></div>
  <div class="panel out">
    <button type="button" class="act wide" title="A picture of the wall, for a note or a post" onclick={onpicture} data-guide="wall.picture"><Icon name="image" size={15} /><span>Picture</span></button>
    <button type="button" class="act wide" title="Hand the wall over, or bring one in" onclick={onshare} data-guide="wall.share"><Icon name="external" size={14} /><span>Share</span></button>
  </div>
</div>

{#if canvas?.zoom}
  <div class="panel zoom" role="group" aria-label="Zoom">
    <button type="button" class="act" title="Zoom in (+)" aria-label="Zoom in" onclick={() => canvas.zoom(1.25)}><Icon name="plus" size={15} /></button>
    <button type="button" class="act" title="Zoom out (-)" aria-label="Zoom out" onclick={() => canvas.zoom(0.8)}><Icon name="minus" size={15} /></button>
    <button type="button" class="act" title="See the whole wall (0)" aria-label="See the whole wall" onclick={() => canvas.fit()}><Icon name="maximize" size={14} /></button>
  </div>
{/if}

{#if walls}
  <FloatingMenu anchor={wallsButton} width={270} label="Walls" onclose={() => (walls = false)}>
    <button type="button" class="fm-item" role="menuitem" title="To try a theory on: this one stays as it is" onclick={() => go(() => copyWall(wall))}>
      <Icon name="copy" size={14} /><span class="fm-grow two">Make a copy<small>Same cards, its own layout</small></span></button>
    <button type="button" class="fm-item" role="menuitem" onclick={name}><Icon name="edit" size={14} /><span class="fm-grow">Rename</span></button>
    <button type="button" class="fm-item" role="menuitem" onclick={() => go(() => wall.create({ title: VIEWS.find((one) => one.id === view)?.label ?? 'Wall', view }))}><Icon name="plus" size={14} /><span class="fm-grow">New wall</span></button>
    {#if held.list.length > 1}
      <div class="fm-sep" role="separator"></div>
      <div class="fm-head">Other walls</div>
      {#each held.list.filter((row) => row.name !== held.name).slice(0, 30) as row (row.name)}
        <button type="button" class="fm-item" role="menuitem" onclick={() => go(() => wall.open(row.name))}>
          <Icon name={rowReadings(row)[0].view.icon} size={14} /><span class="fm-grow" dir="auto">{row.title}</span>
        </button>
      {/each}
    {/if}
  </FloatingMenu>
{/if}

{#if shows}
  <FloatingMenu anchor={showButton} width={264} role="dialog" label="What is shown" onclose={() => (shows = false)}>
    {#if canvas?.levels}
      <div class="levels" role="radiogroup" aria-label="How much is shown">
        {#each LEVELS as one (one.id)}
          <button type="button" role="radio" aria-checked={level === one.id} class:on={level === one.id} title={canvas.levels[one.id]} onclick={() => wall.look((spec) => { spec.show.level = one.id; })}>{one.label}</button>
        {/each}
      </div>
    {/if}
    {#if canvas?.past}
      {@const on = show.past !== false}
      <button type="button" class="fm-item" role="menuitemcheckbox" aria-checked={on} title="What ended before the day read, drawn faint with its years" onclick={() => wall.look((spec) => { spec.show.past = !on; })}>
        <span class="tick">{#if on}<Icon name="check" size={13} />{/if}</span><span class="fm-grow">Past ties</span>
      </button>
    {/if}
    {#if (canvas?.levels || canvas?.past) && (canvas?.legend || canvas?.shows?.length)}<div class="fm-sep" role="separator"></div>{/if}
    {#if canvas?.legend}
      <div class="fm-head">How sure a tie is</div>
      {#each canvas.legend as one (one.value)}
        {@const drawn = !undrawn.includes(one.value)}
        <button type="button" class="fm-item sure" class:off={!drawn} aria-pressed={drawn} title={drawn ? 'Drawn. Press to leave them out' : 'Left out. Press to draw them'} onclick={() => flipSure(one.value)}>
          <svg width="34" height="10" aria-hidden="true"><line x1="1" y1="5" x2="33" y2="5" class="sample s{one.value}" /></svg>
          <span class="fm-grow">{one.label}</span><span class="count">{one.count}</span>
          <Icon name={drawn ? 'eye' : 'eyeOff'} size={13} />
        </button>
      {/each}
      {#if canvas.shows?.length}<div class="fm-sep" role="separator"></div>{/if}
    {/if}
    {#each canvas?.shows ?? [] as one (one.key)}
      {@const on = show[one.key] ?? one.on}
      <button type="button" class="fm-item" role="menuitemcheckbox" aria-checked={on} title={one.title} onclick={() => flip(one)}>
        <span class="tick">{#if on}<Icon name="check" size={13} />{/if}</span><span class="fm-grow">{one.label}</span>
      </button>
    {/each}
    {#if worded.length}
      <div class="fm-sep" role="separator"></div>
      {#each worded as tool (tool.id)}
        <button type="button" class="fm-item" disabled={tool.disabled} onclick={(event) => { shows = false; void doing(() => tool.run(event)); }}><Icon name={tool.icon} size={14} /><span class="fm-grow">{tool.words}</span></button>
      {/each}
    {/if}
    {#if canvas?.more?.length}
      <div class="fm-sep" role="separator"></div>
      {#each canvas.more as one (one.label)}
        <button type="button" class="fm-item" onclick={() => { shows = false; void doing(one.run); }}><Icon name={one.icon} size={14} /><span class="fm-grow">{one.label}</span></button>
      {/each}
    {/if}
  </FloatingMenu>
{/if}

<style>
  .levels {
    display: flex;
    gap: 2px;
    margin: 2px 2px 6px;
    padding: 2px;
    border-radius: var(--r-md);
    background: var(--bg-2);
  }
  .levels button {
    flex: 1;
    height: 26px;
    border-radius: var(--r-sm);
    color: var(--text-2);
    font-size: var(--fs-xs);
    cursor: pointer;
  }
  .levels button:hover {
    color: var(--text-1);
  }
  .levels .on {
    background: var(--bg-3);
    color: var(--text-1);
    font-weight: 600;
    box-shadow: var(--shadow-1);
  }
  .two small {
    display: block;
    color: var(--text-3);
    font-size: 11px;
  }
  .bar {
    position: absolute;
    z-index: 30;
    top: 12px;
    right: 12px;
    left: 12px;
    display: flex;
    align-items: center;
    gap: 8px;
    /* between its panels the ground is the wall's */
    pointer-events: none;
  }
  .panel,
  .gaps {
    pointer-events: auto;
  }
  .panel {
    display: flex;
    flex: none;
    align-items: center;
    height: 36px;
    padding: 2px;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: color-mix(in srgb, var(--bg-1) 92%, transparent);
    box-shadow: var(--shadow-1);
  }
  .rule {
    flex: none;
    width: 1px;
    height: 18px;
    margin: 0 3px;
    background: var(--border);
  }
  .whose {
    flex: 0 1 auto;
    min-width: 0;
  }
  .whose :global(.back) {
    border-color: transparent;
    background: transparent;
  }
  .whose :global(.back:hover) {
    background: var(--bg-3);
  }
  .title,
  .naming {
    min-width: 0;
    height: 28px;
    padding: 0 7px;
    border-radius: var(--r-sm);
    color: var(--text-1);
    font-size: var(--fs-sm);
    font-weight: 650;
  }
  .title {
    flex: 0 1 auto;
    max-width: 190px;
    cursor: text;
  }
  .title span {
    display: block;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .title:hover,
  .title:focus-visible {
    background: var(--bg-3);
  }
  .naming {
    width: 190px;
    border: 1px solid var(--accent);
    background: var(--bg-0);
    outline: none;
  }
  .act {
    display: inline-flex;
    flex: none;
    align-items: center;
    justify-content: center;
    gap: 6px;
    min-width: 30px;
    height: 30px;
    border-radius: var(--r-sm);
    color: var(--text-2);
    font-size: var(--fs-sm);
    font-weight: 500;
    cursor: pointer;
    transition: background var(--motion-hover) var(--ease), color var(--motion-hover) var(--ease);
  }
  .act:hover:not(:disabled),
  .act[aria-expanded='true'] {
    background: var(--bg-3);
    color: var(--text-1);
  }
  .act:disabled {
    opacity: 0.35;
    cursor: default;
  }
  .act.on {
    color: var(--accent);
  }
  .act.wide {
    padding: 0 10px;
    color: var(--text-1);
  }
  .act.worded {
    padding: 0 8px;
  }
  .reading {
    position: relative;
    display: inline-flex;
    align-items: center;
    gap: 6px;
    height: 30px;
    padding: 0 10px;
    border-radius: var(--r-sm);
    color: var(--text-2);
    font-size: var(--fs-sm);
    font-weight: 500;
    white-space: nowrap;
    cursor: pointer;
    transition: background var(--motion-hover) var(--ease), color var(--motion-hover) var(--ease);
  }
  .reading:hover {
    color: var(--text-1);
  }
  .reading.on {
    background: var(--bg-3);
    color: var(--text-1);
  }
  .reading.on::after {
    content: '';
    position: absolute;
    right: 8px;
    bottom: 1px;
    left: 8px;
    height: 2px;
    border-radius: 2px;
    background: var(--accent);
  }
  .reading.on :global(svg) {
    color: var(--accent);
  }
  .finder {
    flex: 0 1 220px;
    min-width: 130px;
    padding: 0 2px;
  }
  .finder:focus-within {
    border-color: var(--accent);
  }
  .finder > :global(.find) {
    flex: 1;
  }
  .apart {
    flex: 1;
  }
  .gaps {
    display: flex;
  }
  .gaps :global(.btn) {
    height: 36px;
    padding: 0 11px;
    border-radius: var(--r-md);
    background: color-mix(in srgb, var(--bg-1) 92%, transparent);
    box-shadow: var(--shadow-1);
    font-size: var(--fs-sm);
  }
  .unsaved {
    gap: 6px;
    padding: 0 11px;
    border-color: color-mix(in srgb, var(--danger) 55%, var(--border));
    color: var(--danger);
    font-size: var(--fs-sm);
    cursor: pointer;
  }
  .zoom {
    position: absolute;
    z-index: 25;
    bottom: 12px;
    left: 12px;
    flex-direction: column;
    height: auto;
  }
  .tick {
    flex: none;
    width: 14px;
    color: var(--accent);
  }
  .sure.off {
    color: var(--text-3);
  }
  .count {
    color: var(--text-3);
    font-variant-numeric: tabular-nums;
  }
  .sample {
    stroke: var(--text-1);
    stroke-width: 2;
  }
  .sample.s0 {
    stroke-width: 1.4;
    opacity: 0.6;
  }
  .sample.s3 {
    stroke-width: 2.6;
  }
  .sample.s2 {
    stroke-width: 1.4;
  }
  .sample.s1 {
    stroke-dasharray: 4 3.5;
    stroke-width: 1.6;
  }
  .sample.s-1 {
    stroke: var(--danger);
    stroke-dasharray: 4 3.5;
    stroke-width: 1.6;
  }
  .off .sample {
    opacity: 0.4;
  }
  @container wall-room (max-width: 1500px) {
    .act.worded {
      padding: 0;
    }
    .act.worded span {
      display: none;
    }
  }
  @container wall-room (max-width: 1270px) {
    .act.wide span {
      display: none;
    }
    .act.wide {
      padding: 0;
    }
    .title {
      max-width: 150px;
    }
  }
  @container wall-room (max-width: 1130px) {
    .reading:not(.on) span {
      display: none;
    }
    .bar {
      gap: 6px;
    }
  }
  @container wall-room (max-width: 900px) {
    .reading span,
    .whose :global(.back span) {
      display: none;
    }
    .title {
      max-width: 100px;
    }
  }
</style>
