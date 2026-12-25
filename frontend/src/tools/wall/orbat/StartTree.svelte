<script>
  /** A reading with nothing to draw yet: what it asks, and the one field that answers. */
  let { title, words, children } = $props();
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<section class="start" aria-label={title} onpointerdown={(event) => event.stopPropagation()}>
  <h2>{title}</h2>
  <p>{words}</p>
  <div class="box">{@render children()}</div>
</section>

<style>
  .start {
    position: absolute;
    top: 50%;
    left: 50%;
    display: grid;
    gap: 6px;
    width: min(420px, calc(100% - 32px));
    max-height: calc(100% - var(--wall-top, 60px) - 24px);
    transform: translate(-50%, calc(-50% + var(--wall-top, 60px) / 2));
    color: var(--text-1);
    text-align: center;
    cursor: default;
  }
  h2 { margin: 0; font-size: var(--fs-lg); font-weight: 650; }
  p { margin: 0; color: var(--text-2); font-size: var(--fs-sm); }
  .box {
    display: flex;
    flex-direction: column;
    max-height: 340px;
    min-height: 0;
    margin-top: 8px;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-lg);
    background: var(--bg-1);
    box-shadow: var(--shadow-1);
    text-align: start;
  }
</style>
