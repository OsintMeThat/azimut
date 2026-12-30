<script>
  /**
   * What the Wall tab opens on: the ways to start one, each in one press, and the case's walls
   * with their picture. A case that already holds people and units offers them laid out by their
   * ties (`lib/wall/peopleStart.js`): the first wall is then never an empty one.
   */
  import ConfirmDialog from '../../components/ConfirmDialog.svelte';
  import ContextMenu from '../../components/ContextMenu.svelte';
  import Icon from '../../components/Icon.svelte';
  import { timeAgo } from '../../lib/analysisViews.js';
  import { touchesNothing } from '../../lib/deleteImpact.js';
  import { fileUrl } from '../../lib/fileUrl.js';
  import { caseState, toast } from '../../lib/state.svelte.js';
  import { deletedToast, RESTORABLE } from '../../lib/trash.js';
  import { caseHolds, fromTheCase } from '../../lib/wall/peopleStart.js';
  import { holdsKeys } from '../../lib/wall/keys.js';
  import { rowReadings } from '../../lib/wall/spec.js';
  import { copyWall } from './people/copyWall.js';
  import StartDrawing from './people/StartDrawing.svelte';
  import { followCase } from '../../lib/caseFollow.svelte.js';

  const follow = followCase(); // held still while the tool it stands in is hidden

  let {
    wall,
    /** Opens the box that reads a wall out of a file. */
    onbring = null,
  } = $props();

  const STARTS = [
    { view: 'people', title: 'People and links', says: 'Cards you place yourself, tied to each other.' },
    { view: 'orbat', title: 'Order of battle', says: 'Units under their commands, who leads them, where they are.' },
    { view: 'family', title: 'Family tree', says: 'Parents, children and couples.' },
  ];

  const list = $derived(wall.state.list);
  const caseId = $derived(wall.state.caseId);
  let held = $state(null);
  /** The start on its way: 'case', or a view. */
  let starting = $state(null);
  let menu = $state(null);
  /** The wall being named, and what is typed. */
  let naming = $state(null);
  let removing = $state(null);

  $effect(() => {
    const id = caseId;
    void follow.rev;
    if (!id) return;
    let live = true;
    caseHolds(id).then((answer) => live && (held = answer), () => live && (held = null));
    return () => (live = false);
  });
  // a name being typed, a menu, a question: each was about a wall of the case before
  $effect(() => {
    void caseId;
    naming = null;
    removing = null;
    menu = null;
  });
  const holds = $derived([
    held?.people && `${held.people} ${held.people === 1 ? 'person' : 'people'}`,
    held?.groups && `${held.groups} ${held.groups === 1 ? 'unit or group' : 'units and groups'}`,
  ].filter(Boolean).join(' and '));

  async function doing(go) {
    try {
      return await go();
    } catch (error) {
      toast(error.message, 'danger');
      return null;
    }
  }

  async function start(what, make) {
    if (starting) return;
    starting = what;
    await doing(make);
    starting = null;
  }
  const startEmpty = ({ view, title }) => start(view, () => wall.create({ title, view }));
  const startFromCase = () => start('case', async () => {
    const here = wall.mark();
    const title = caseState.current?.name || 'People and links';
    const spec = await fromTheCase(caseId);
    if (here()) await wall.create({ title, view: 'people', spec });
  });

  const name = (row) => { naming = { name: row.name, text: row.title }; };
  async function named() {
    const now = naming;
    if (!now) return;
    naming = null;
    await doing(() => wall.rename(now.text, now.name));
  }

  /** In one press, unless something else in the case leans on it: the dialog then says what. */
  async function askRemove(row) {
    const target = { caseId, named: [{ tool: 'wall', name: row.name }] };
    const here = wall.mark();
    const alone = await touchesNothing(target);
    // another case may have a wall of that name
    if (!here()) return;
    if (alone) await remove(row);
    else removing = { row, target };
  }
  async function remove(row) {
    removing = null;
    await doing(async () => deletedToast(caseId, await wall.remove(row.name), row.title));
  }

  function openMenu(event, row) {
    event.preventDefault();
    const box = event.currentTarget.getBoundingClientRect();
    const at = event.type === 'contextmenu' && event.clientX ? { x: event.clientX, y: event.clientY } : { x: box.left, y: box.bottom + 4 };
    menu = {
      at, title: row.title, items: [
        { label: 'Open', icon: 'wall', run: () => open(row) },
        { label: 'Rename', icon: 'edit', run: () => name(row) },
        { label: 'Make a copy', icon: 'copy', title: 'Same cards, its own layout: to try a theory on', run: () => void doing(() => copyWall(wall, row.name)) },
        'sep',
        { label: 'Delete', icon: 'trash', danger: true, title: 'The people, units and ties on it stay in the case', run: () => void askRemove(row) },
      ],
    };
  }
  const open = (row) => void doing(() => wall.open(row.name));

</script>

<div class="home">
  <section aria-labelledby="wall-start">
    <div class="top">
      <h2 id="wall-start">Start a wall</h2>
      {#if onbring}<button type="button" class="btn btn-ghost btn-sm" title="A spreadsheet, a link chart or an order of battle made elsewhere" onclick={onbring}><Icon name="inbox" size={13} />Bring in a file</button>{/if}
    </div>
    <p class="for">Who is tied to whom, who commands what, and since when: read it on any day, and trace each fact to its source.</p>
    <div class="starts">
      {#if holds}
        <button type="button" class="start whole" disabled={Boolean(starting)} aria-busy={starting === 'case'} onclick={startFromCase} data-guide="wall.fromCase">
          <StartDrawing kind="case" />
          <strong>{starting === 'case' ? 'Laying it out…' : 'From this case'}</strong>
          <small>{holds}, laid out by their ties.</small>
        </button>
      {/if}
      {#each STARTS as one (one.view)}
        <button type="button" class="start" disabled={Boolean(starting)} aria-busy={starting === one.view} onclick={() => startEmpty(one)}>
          <StartDrawing kind={one.view} />
          <strong>{one.title}</strong>
          <small>{one.says}</small>
        </button>
      {/each}
    </div>
  </section>

  {#if wall.state.error}<p class="wrong" role="alert"><Icon name="alert" size={14} />{wall.state.error}</p>{/if}

  {#if list.length}
    <section aria-labelledby="wall-list">
      <h2 id="wall-list">Walls of this case</h2>
      <ul class="walls">
        {#each list as row (row.name)}
          {@const readings = rowReadings(row)}
          {@const { view } = readings[0]}
          <li class="one" oncontextmenu={(event) => openMenu(event, row)}>
            <button type="button" class="open" onclick={() => open(row)} aria-label="Open {row.title}">
              <span class="picture" class:bare={!row.thumb}>
                {#if row.thumb}
                  <img src="{fileUrl(caseId, row.thumb)}?v={encodeURIComponent(row.updated_at ?? '')}" alt="" loading="lazy" draggable="false" />
                {:else}
                  <Icon name={view.icon} size={26} />
                {/if}
              </span>
            </button>
            <div class="foot">
              {#if naming?.name === row.name}
                <div class="naming" use:holdsKeys>
                  <input class="input" aria-label="Name of the wall" maxlength="200" bind:value={naming.text} onblur={named}
                    onkeydown={(event) => {
                      if (event.key === 'Enter') { event.preventDefault(); void named(); }
                      if (event.key === 'Escape') { event.stopPropagation(); naming = null; }
                    }} />
                </div>
              {:else}
                <span class="name" title={row.title} dir="auto">{row.title}</span>
                <span class="meta"><Icon name={view.icon} size={12} />{view.label} · {readings.map((one) => one.words).join(', ')} · {timeAgo(row.updated_at)}</span>
              {/if}
              <button type="button" class="more" title="Rename, copy or delete" aria-label="More on {row.title}" aria-haspopup="menu" onclick={(event) => openMenu(event, row)}>
                <Icon name="more" size={15} />
              </button>
            </div>
          </li>
        {/each}
      </ul>
    </section>
  {/if}
</div>

<ContextMenu {menu} label="Wall" onclose={() => (menu = null)} />
{#if removing}
  <ConfirmDialog title="Delete “{removing.row.title}”?" message="The people, units and ties on it stay in the case." impact={removing.target}
    restorable={RESTORABLE} confirmLabel="Delete" icon="trash" onconfirm={() => remove(removing.row)} oncancel={() => (removing = null)} />
{/if}

<style>
  .home {
    height: 100%;
    overflow: auto;
    display: flex;
    flex-direction: column;
    gap: 30px;
    padding: 26px max(20px, calc((100% - 1180px) / 2)) 40px;
  }
  h2 {
    margin: 0 0 4px;
    font-size: var(--fs-md);
    font-weight: 700;
  }
  .top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }
  .for {
    margin: 0 0 14px;
    color: var(--text-3);
    font-size: var(--fs-sm);
  }
  .starts {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
    gap: 12px;
  }
  .start {
    display: grid;
    align-content: start;
    justify-items: start;
    gap: 3px;
    padding: 0 0 13px;
    overflow: hidden;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: var(--bg-1);
    color: var(--text-1);
    text-align: left;
    cursor: pointer;
    transition: border-color var(--motion-hover) var(--ease), transform var(--motion-press) var(--ease), box-shadow var(--motion-hover) var(--ease);
  }
  .start:hover:not(:disabled) {
    border-color: var(--accent);
    box-shadow: var(--shadow-1);
  }
  .start:active:not(:disabled) {
    transform: scale(0.99);
  }
  .start:disabled:not([aria-busy='true']) {
    opacity: 0.55;
  }
  .start strong {
    margin: 10px 14px 0;
    font-size: var(--fs-md);
    font-weight: 650;
  }
  .start small {
    margin: 0 14px;
    color: var(--text-3);
    font-size: var(--fs-sm);
    line-height: 1.4;
  }
  .whole {
    border-color: color-mix(in srgb, var(--accent) 55%, var(--border));
    background: color-mix(in srgb, var(--accent) 5%, var(--bg-1));
  }
  .wrong {
    display: flex;
    align-items: center;
    gap: 7px;
    margin: 0;
    color: var(--danger);
    font-size: var(--fs-sm);
  }
  .walls {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
    gap: 14px;
    margin: 10px 0 0;
    padding: 0;
    list-style: none;
  }
  .one {
    position: relative;
    overflow: hidden;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: var(--bg-1);
    transition: border-color var(--motion-hover) var(--ease), box-shadow var(--motion-hover) var(--ease);
  }
  .one:hover,
  .one:focus-within {
    border-color: var(--border-strong);
    box-shadow: var(--shadow-1);
  }
  .open {
    display: block;
    width: 100%;
    padding: 0;
    cursor: pointer;
  }
  /* the whole card opens it, its menu and its name apart */
  .open::after {
    content: '';
    position: absolute;
    inset: 0;
  }
  .picture {
    display: grid;
    place-items: center;
    aspect-ratio: 16 / 10;
    border-bottom: 1px solid var(--border);
    background: var(--bg-0);
    color: var(--text-3);
  }
  .picture img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  .foot {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    align-items: center;
    gap: 2px 6px;
    min-height: 56px;
    padding: 9px 8px 10px 12px;
  }
  .naming {
    position: relative;
    z-index: 1;
    grid-row: span 2;
    min-width: 0;
  }
  .name {
    overflow: hidden;
    color: var(--text-1);
    font-size: var(--fs-md);
    font-weight: 600;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .meta {
    grid-row: 2;
    display: flex;
    align-items: center;
    gap: 5px;
    overflow: hidden;
    color: var(--text-3);
    font-size: var(--fs-xs);
    white-space: nowrap;
  }
  .more {
    position: relative;
    z-index: 1;
    grid-column: 2;
    grid-row: 1 / span 2;
    display: grid;
    place-items: center;
    width: 28px;
    height: 28px;
    border-radius: var(--r-sm);
    color: var(--text-3);
    cursor: pointer;
  }
  .more:hover,
  .more:focus-visible {
    background: var(--bg-3);
    color: var(--text-1);
  }
</style>
