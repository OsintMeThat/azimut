<script>
  /** A People wall with nobody on it: one field, and the case's own people when it has some. */
  import Icon from '../../../components/Icon.svelte';
  import { caseHolds, fromTheCase } from '../../../lib/wall/peopleStart.js';
  import FindBox from './FindBox.svelte';

  let {
    caseId, takes, onpick, onall,
    /** Called with what was typed after the first name, when its card takes the place of this box (`FindBox`). */
    onrest = null,
    /** What the case is counted again for: an undo empties the wall before it is done with the case. */
    fresh = null,
  } = $props();

  let held = $state(null);
  let laying = $state(false);
  $effect(() => {
    void fresh;
    let live = true;
    caseHolds(caseId).then((answer) => live && (held = answer), () => {});
    return () => (live = false);
  });
  const count = $derived((held?.people ?? 0) + (held?.groups ?? 0));

  async function all() {
    laying = true;
    // who holds the wall waits for it, and sees whether it is still that wall
    await onall(fromTheCase(caseId));
    laying = false;
  }
</script>

<section class="empty-wall" aria-label="Start this wall">
  <h3>Who is this wall about?</h3>
  <p>Type a name and press Enter: a person, a unit, an account, a plate, a place.</p>
  <div class="box"><FindBox {caseId} {takes} floating={false} placeholder="Name of the first card" label="Name of the first card" {onpick} {onrest} /></div>
  {#if count > 1}
    <button type="button" class="btn" disabled={laying} aria-busy={laying} onclick={all}>
      <Icon name="wand" size={14} />{laying ? 'Laying them out…' : `Lay out the ${count} people and units of the case`}
    </button>
  {/if}
</section>

<style>
  .empty-wall {
    position: absolute;
    top: 50%;
    left: 50%;
    display: grid;
    justify-items: center;
    gap: 8px;
    width: min(430px, calc(100% - 40px));
    max-height: calc(100% - var(--wall-top, 60px) - 24px);
    transform: translate(-50%, calc(-50% + var(--wall-top, 60px) / 2));
    text-align: center;
  }
  h3 {
    margin: 0;
    font-size: var(--fs-lg);
    font-weight: 650;
  }
  p {
    margin: 0 0 6px;
    color: var(--text-2);
    font-size: var(--fs-sm);
  }
  .box {
    width: 100%;
    min-height: 0;
    padding: 3px;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-md);
    background: var(--bg-1);
    box-shadow: var(--shadow-1);
    text-align: left;
  }
  .box:focus-within {
    border-color: var(--accent);
  }
  .box :global(.offers) {
    max-height: 240px;
    border-top: 1px solid var(--border);
  }
  .btn {
    margin-top: 6px;
  }
</style>
