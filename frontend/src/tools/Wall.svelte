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
   * This file is only the room: the bar, the canvas of the reading on screen, the days, and the
   * panel of what is picked. `lib/wall/state.svelte.js` holds the open wall.
   */
  import { onDestroy, untrack } from 'svelte';
  import NoCase from '../components/NoCase.svelte';
  import WallHome from './wall/WallHome.svelte';
  import WallBar from './wall/WallBar.svelte';
  import People from './wall/People.svelte';
  import Orbat from './wall/Orbat.svelte';
  import Family from './wall/Family.svelte';
  import WallDays from './wall/WallDays.svelte';
  import WallCard from './wall/WallCard.svelte';
  import WallShare from './wall/WallShare.svelte';
  import WallPicture from './wall/WallPicture.svelte';
  import { createWall } from '../lib/wall/state.svelte.js';
  import { caseState, toast, uiState } from '../lib/state.svelte.js';

  let {
    /** The open wall's state, made here unless a test hands one in. */
    store = createWall(),
  } = $props();
  const wall = untrack(() => store);

  const caseId = $derived(caseState.current?.id ?? null);
  const CANVAS = { people: People, orbat: Orbat, family: Family };
  const Canvas = $derived(CANVAS[wall.state.spec.view] ?? People);

  /** What the canvas on screen answers: `{ reveal(id), fit(ids?), drawing() }`. */
  let canvas = $state.raw(null);
  /** 'share' | 'picture' | null */
  let dialog = $state(null);

  // a case opened, left, or changed elsewhere
  let shownCase;
  $effect(() => {
    const id = caseId;
    caseState.rev;
    untrack(async () => {
      try {
        if (shownCase !== undefined && shownCase !== id) await wall.leave();
        shownCase = id;
        await wall.refresh(id);
        if (wall.state.name) await wall.reload();
      } catch (e) {
        toast(e.message, 'danger');
      }
    });
  });
  onDestroy(() => void wall.leave());

  // a wall opened from elsewhere (Files, the sidebar, a card's Details), by its name
  $effect(() => {
    const asked = uiState.openWall;
    if (!asked || !caseId) return;
    untrack(() => {
      uiState.openWall = null;
      wall.state.caseId = caseId;
      const { name, pick } = typeof asked === 'string' ? { name: asked } : asked;
      void wall.open(name).then(() => pick && wall.pick('entity', pick));
    });
  });
</script>

{#if !caseId}
  <NoCase />
{:else if !wall.state.name}
  <WallHome {wall} />
{:else}
  <div class="wall" data-guide="tab.wall">
    <WallBar {wall} {canvas} onshare={() => (dialog = 'share')} onpicture={() => (dialog = 'picture')} />
    <div class="room" data-wall-room>
      <Canvas {wall} oncanvas={(answers) => (canvas = answers)} />
      <WallCard {wall} {canvas} />
    </div>
    <WallDays {wall} />
  </div>
  {#if dialog === 'share'}<WallShare {wall} onclose={() => (dialog = null)} />{/if}
  {#if dialog === 'picture'}<WallPicture {wall} {canvas} onclose={() => (dialog = null)} />{/if}
{/if}

<style>
  .wall {
    display: flex;
    flex-direction: column;
    height: 100%;
    min-height: 0;
  }
  .room {
    position: relative;
    flex: 1;
    min-height: 0;
    overflow: hidden;
  }
</style>
