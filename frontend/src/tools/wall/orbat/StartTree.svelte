<script>
  /**
   * A reading with nothing to draw yet: what it asks, and the one field that answers. Once the
   * first name is drawn the field alone stands under it for as long as more is typed, and a
   * moment after: names typed one after the other all find it there.
   */
  let {
    title, words,
    /** Whether the reading still has nothing to draw. */
    asks,
    /** Whether something is typed in the field, or on its way to the case. */
    busy = false,
    children,
  } = $props();

  const WAITS = 1500;
  let waits = $state(false);
  $effect(() => {
    if (asks || busy) {
      waits = true;
      return undefined;
    }
    const over = setTimeout(() => (waits = false), WAITS);
    return () => clearTimeout(over);
  });
</script>

{#if asks || busy || waits}
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <section class="start" class:under={!asks} aria-label={title} onpointerdown={(event) => event.stopPropagation()}
    onkeydowncapture={(event) => { if (event.key === 'Escape') waits = false; }}
    onfocusout={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) waits = false; }}>
    {#if asks}
      <h2>{title}</h2>
      <p>{words}</p>
    {/if}
    <div class="box">{@render children()}</div>
  </section>
{/if}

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
  .under {
    top: auto;
    bottom: 12px;
    transform: translateX(-50%);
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
