<script>
  /** A reading with nothing on it yet: what it is about, and the buttons that start it. */
  import Icon from '../../../components/Icon.svelte';

  let {
    title, words,
    /** `[{ id, label, icon, busy, run }]`, the first the one most walls start by. */
    starts,
  } = $props();
</script>

<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<section class="begin" aria-label="Start this wall" onpointerdown={(event) => event.stopPropagation()} ondblclick={(event) => event.stopPropagation()}>
  <h2>{title}</h2>
  <p>{words}</p>
  <div class="starts">
    {#each starts as one, i (one.id)}
      <button type="button" class="btn" class:btn-primary={!i} disabled={one.busy} aria-busy={one.busy} onclick={(event) => one.run(event)}><Icon name={one.icon} size={15} />{one.label}</button>
    {/each}
  </div>
</section>

<style>
  .begin {
    position: absolute;
    top: 50%;
    left: 50%;
    display: grid;
    justify-items: center;
    gap: 6px;
    width: min(560px, calc(100% - 40px));
    transform: translate(-50%, calc(-50% + var(--wall-top, 60px) / 2));
    color: var(--text-1);
    text-align: center;
    cursor: default;
  }
  h2 { margin: 0; font-size: var(--fs-lg); font-weight: 650; }
  p { margin: 0 0 12px; color: var(--text-2); font-size: var(--fs-sm); }
  .starts { display: flex; flex-wrap: wrap; justify-content: center; gap: 10px; }
  .starts .btn { padding: 8px 15px; }
</style>
