<script>
  /**
   * Wall: the case's people and forces on one canvas, read three ways at one day.
   *
   * People is a free wall of cards tied to each other; Order of battle draws the same units as a
   * tree under their commands; Family tree does so for parents and couples. A case keeps as many
   * walls as wanted: what a card says is the case's and shows on all of them, where it lies and
   * what is folded is each wall's own (`lib/wall/spec.js`). The bar at the foot reads the whole
   * wall at another day (`lib/wall/day.js`).
   *
   * This file is only the room: the bar over it, the canvas of the reading on screen, the days,
   * and the panel of what is picked. `lib/wall/state.svelte.js` holds the open wall. A canvas
   * keeps clear of what floats over it by reading each panel's `data-over` (`camera.svelte.js`);
   * one standing under the bar takes its top from `--wall-top`. The page loaded again comes back
   * to the wall that was open in this tab of the browser.
   *
   * Whatever here waits (a drawing, another case, a wall read) knows which wall it was about, and
   * looks again before it does anything to the one open by then.
   */
  import { onDestroy, untrack } from 'svelte';
  import Icon from '../components/Icon.svelte';
  import NoCase from '../components/NoCase.svelte';
  import WallHome from './wall/WallHome.svelte';
  import WallBar from './wall/WallBar.svelte';
  import Ground from './wall/Ground.svelte';
  import People from './wall/People.svelte';
  import Orbat from './wall/Orbat.svelte';
  import Family from './wall/Family.svelte';
  import WallDays from './wall/WallDays.svelte';
  import WallCard from './wall/WallCard.svelte';
  import WallShare from './wall/WallShare.svelte';
  import WallPicture from './wall/WallPicture.svelte';
  import { holdsUnsaved } from '../lib/backButton.js';
  import { loadEntityTypes } from '../lib/entityTypes.svelte.js';
  import { fromPlugin, keyTarget, takesTyping } from '../lib/keyTarget.js';
  import { offerPuts, withdrawNote } from '../lib/noteHere.svelte.js';
  import { overlayHoldsKeys } from '../lib/overlayStack.js';
  import { loadRelationTypes } from '../lib/relations.svelte.js';
  import { caseState, registerCaseChangeGuard, toast, uiState } from '../lib/state.svelte.js';
  import { dayOf } from '../lib/wall/day.js';
  import { wallFigure } from '../lib/wall/figure.js';
  import { wallPicture, wallThumb } from '../lib/wall/picture.js';
  import { createWall } from '../lib/wall/state.svelte.js';

  let {
    /** The open wall's state, made here unless a test hands one in. */
    store = createWall(),
  } = $props();
  const wall = untrack(() => store);

  const caseId = $derived(caseState.current?.id ?? null);
  const CANVAS = { people: People, orbat: Orbat, family: Family };
  const Canvas = $derived(CANVAS[wall.state.spec.view] ?? People);
  const open = $derived(wall.state.status === 'ready' || wall.state.status === 'gone');

  /** What the canvas on screen answers: `{ reveal(id), fit(ids?), drawing(), … }`. */
  let canvas = $state.raw(null);
  // the wall shut, its canvas answers for nothing any more: the bar of the next one waits for its own
  $effect.pre(() => { if (!open) canvas = null; });
  /** 'share' | 'bring' | 'picture' | null */
  let dialog = $state(null);
  $effect(() => {
    void caseId;
    dialog = null;
  });
  let bar = $state(null);
  let barHeight = $state(0);

  void loadEntityTypes();
  void loadRelationTypes();
  const say = (error) => toast(error.message, 'danger');

  // a wall that could not be saved is asked about before the page or the case goes. The case is left
  // once what was being filed on the wall has landed, and stays when that is what cannot be saved
  onDestroy(holdsUnsaved('wall', () => wall.unsaved));
  onDestroy(registerCaseChangeGuard(async () => {
    const told = wall.unsaved;
    await wall.finish();
    if (!wall.unsaved || told) return true;
    toast('The wall could not be saved, so its case stays open.', 'warn');
    return false;
  }));

  // a case opened, left, or changed elsewhere
  $effect(() => {
    const id = caseId;
    void caseState.rev;
    untrack(async () => {
      const asked = Boolean(uiState.openWall);
      try {
        await wall.enter(id);
        if (wall.state.name) await wall.catchUp();
        else if (id && !asked) await comeBack(id);
      } catch (error) {
        say(error);
      }
    });
  });

  // -- the wall that was open before the page was loaded again -----------------------------

  const placeOf = (id) => `azimut-wall-open:${id}`;
  /** The browser may refuse to keep anything: the tab then opens on the case's walls. */
  function remembered(id, ...name) {
    try {
      if (!name.length) return sessionStorage.getItem(placeOf(id));
      if (name[0]) sessionStorage.setItem(placeOf(id), name[0]);
      else sessionStorage.removeItem(placeOf(id));
    } catch {
      // nothing kept
    }
    return null;
  }
  async function comeBack(id) {
    const name = remembered(id);
    if (!name || wall.state.caseId !== id || wall.state.name || wall.state.status !== 'idle') return;
    if (wall.state.list.some((row) => row.name === name)) await wall.open(name);
    else remembered(id, null);
  }
  $effect(() => {
    if (wall.state.status === 'ready' && wall.state.name) remembered(wall.state.caseId, wall.state.name);
    else if (wall.state.status === 'gone') remembered(wall.state.caseId, null);
  });
  // the wall as a picture, for the note being written beside it
  offerPuts('wall', () => (open && canvas?.drawing ? [wallFigure({ wall, draw: () => wallPicture({ wall, drawing: canvas.drawing(), theme: 'light' }) })] : []));
  onDestroy(() => {
    withdrawNote('wall');
    clearTimeout(quiet);
    void portray().finally(() => wall.leave({ anyway: true }));
  });

  // a wall opened from elsewhere (Files, the sidebar, a card's Details, its picture in a note), by
  // its name, at the day and in the reading that was shown there
  $effect(() => {
    const asked = uiState.openWall;
    const id = caseId;
    if (!asked || !id) return;
    untrack(async () => {
      uiState.openWall = null;
      const { name, pick, day, view } = typeof asked === 'string' ? { name: asked } : asked;
      try {
        await wall.enter(id);
        if (wall.state.caseId !== id || !(await wall.open(name))) return;
        if (view && view !== wall.state.spec.view) wall.look((spec) => { spec.view = view; });
        if (day) wall.setDay(dayOf(day));
        if (pick) wall.pick('entity', pick);
      } catch (error) {
        say(error);
      }
    });
  });

  // -- the picture its card in the list shows ----------------------------------------------

  let quiet = 0;
  /** What the last picture was made from, by wall. */
  let portrayed = { caseId: null, name: null, text: '' };
  const portrays = ({ caseId, name }) => portrayed.caseId === caseId && portrayed.name === name;
  function drawn() {
    if (!canvas?.drawing || !open) return null;
    const drawing = canvas.drawing();
    return drawing?.cards?.length ? { drawing, text: JSON.stringify([drawing.cards, drawing.edges?.length, uiState.theme]) } : null;
  }
  /** Draw the wall small and keep it, when what it shows changed since the last time. */
  async function portray() {
    const whose = { caseId: wall.state.caseId, name: wall.state.name };
    const now = whose.name && wall.state.status === 'ready' ? drawn() : null;
    if (!now || (portrays(whose) && portrayed.text === now.text)) return;
    portrayed = { ...whose, text: now.text };
    try {
      await wall.keepThumb(whose, await wallThumb({ wall, drawing: now.drawing, theme: uiState.theme }));
    } catch {
      // a card with no picture says its name: nothing the analyst has to hear about
    }
  }
  $effect(() => {
    void wall.saving.status;
    void wall.state.scene;
    void canvas;
    clearTimeout(quiet);
    if (!open) return;
    quiet = setTimeout(() => {
      // opened and only read: the picture it already has still holds
      const had = wall.state.list.find((row) => row.name === wall.state.name)?.thumb;
      if (!portrays(wall.state) && had && !wall.canUndo) portrayed = { caseId: wall.state.caseId, name: wall.state.name, text: drawn()?.text ?? '' };
      else void portray();
    }, 2500);
  });

  /** Back to the case's walls, the last picture on its way first. */
  async function home() {
    clearTimeout(quiet);
    const here = wall.mark();
    const id = wall.state.caseId;
    await Promise.race([portray(), new Promise((done) => setTimeout(done, 900))]);
    if (!here()) return;
    try {
      await wall.leave();
      if (wall.state.name) return;
      remembered(id, null);
      await wall.refresh();
    } catch (error) {
      say(error);
    }
  }

  async function rescue() {
    try {
      await wall.rescue();
    } catch (error) {
      say(error);
    }
  }

  /** The room's own keys. What a card or a line takes is its canvas's. */
  function onkeydown(event) {
    if (uiState.tool !== 'wall' || !open || event.defaultPrevented || overlayHoldsKeys() || fromPlugin(event)) return;
    // a menu or a box of the wall open over it has the keys first
    if (takesTyping(keyTarget(event)) || document.querySelector('.float-menu')) return;
    const chord = event.key.toLowerCase();
    if ((event.ctrlKey || event.metaKey) && !event.altKey && (chord === 'z' || chord === 'y')) {
      event.preventDefault();
      void (chord === 'y' || event.shiftKey ? wall.redo() : wall.undo());
    } else if (event.key === '/' && !event.ctrlKey && !event.metaKey && !event.altKey) {
      event.preventDefault();
      bar?.find();
    }
  }
</script>

<svelte:window {onkeydown} onpagehide={() => wall.closing()} />

{#if !caseId}
  <NoCase icon="wall" what="lay out its people and forces, and how they are tied" />
{:else if !open && wall.state.status !== 'opening'}
  <WallHome {wall} onbring={() => (dialog = 'bring')} />
{:else}
  <div class="wall" data-guide="tab.wall">
    <div class="room" data-wall-room style:--wall-top="{barHeight + 22}px">
      <Ground />
      {#if open}
        <WallBar bind:this={bar} bind:height={barHeight} {wall} {canvas} onhome={home} onshare={() => (dialog = 'share')} onpicture={() => (dialog = 'picture')} />
        <Canvas {wall} oncanvas={(answers) => (canvas = answers)} onfind={(rest) => bar?.find(rest)} />
        <div class="beside" hidden={canvas?.asking}><WallCard {wall} {canvas} /></div>
        {#if wall.state.status === 'gone'}
          <div class="gone" role="alertdialog" aria-label="This wall was deleted elsewhere">
            <Icon name="trash" size={18} />
            <h3>This wall was deleted elsewhere</h3>
            <p>The people, units and ties on it are still in the case.</p>
            <div class="answers">
              <button type="button" class="btn" onclick={home}>All walls</button>
              <button type="button" class="btn btn-primary" onclick={rescue}>Keep it as a new wall</button>
            </div>
          </div>
        {/if}
      {:else}
        <p class="opening" role="status">Opening the wall…</p>
      {/if}
    </div>
    {#if open}<WallDays {wall} />{/if}
  </div>
  {#if dialog === 'picture'}<WallPicture {wall} {canvas} onclose={() => (dialog = null)} />{/if}
{/if}
<!-- one brought in with no wall open opens on its own: the box stays over the change -->
{#if caseId && (dialog === 'share' || dialog === 'bring')}
  <WallShare {wall} {canvas} start={dialog === 'bring' ? 'bring' : 'send'} onclose={() => (dialog = null)} />
{/if}

<style>
  .wall {
    display: flex;
    flex-direction: column;
    height: 100%;
    min-height: 0;
  }
  .beside {
    display: contents;
  }
  .beside[hidden] {
    display: none;
  }
  .room {
    position: relative;
    flex: 1;
    min-height: 0;
    overflow: hidden;
    background: var(--bg-0);
    container: wall-room / inline-size;
  }
  .opening {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    margin: 0;
    color: var(--text-3);
    font-size: var(--fs-sm);
    /* a wall that opens at once never shows it */
    animation: late 0.2s 0.35s backwards;
  }
  @keyframes late {
    from { opacity: 0; }
  }
  .gone {
    position: absolute;
    z-index: 40;
    top: 50%;
    left: 50%;
    display: grid;
    justify-items: center;
    gap: 8px;
    width: min(380px, calc(100% - 32px));
    padding: 22px;
    transform: translate(-50%, -50%);
    border: 1px solid var(--border-strong);
    border-radius: var(--r-lg);
    background: var(--bg-1);
    box-shadow: var(--shadow-2);
    color: var(--text-2);
    font-size: var(--fs-sm);
    text-align: center;
  }
  .gone h3 {
    margin: 0;
    color: var(--text-1);
    font-size: var(--fs-md);
  }
  .gone p {
    margin: 0;
  }
  .answers {
    display: flex;
    gap: 8px;
    margin-top: 8px;
  }
</style>
