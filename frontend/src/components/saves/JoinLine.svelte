<script>
  /** One answer of a question, on a line: who it is, then what they have. */
  let { side, who, answer = '', title = '', struck = false, onanswer, children } = $props();
</script>

<button class="line" class:on={answer === side} class:no={Boolean(answer) && answer !== side} class:struck
        aria-pressed={answer === side} {title} onclick={() => onanswer?.(side)}>
  <small>{who[side]}</small>
  <span class="has" dir="auto">{@render children?.()}</span>
</button>

<style>
  .line { display: grid; grid-template-columns: minmax(58px, max-content) 1fr; align-items: baseline; gap: 16px; width: 100%; padding: 14px 0;
    border-top: 1px solid var(--border); text-align: left; }
  .line:last-child { border-bottom: 1px solid var(--border); }
  .line:hover small { color: var(--text-1); }
  .line:hover { background: color-mix(in srgb, var(--text-1) 3%, transparent); }
  .line:focus-visible { outline: 2px solid var(--accent); outline-offset: -1px; }
  small { max-width: 130px; overflow: hidden; color: var(--text-2); font-size: var(--fs-sm); text-overflow: ellipsis; white-space: nowrap; }
  .has { min-width: 0; overflow-wrap: anywhere; white-space: pre-wrap; }
  .on small, .on:hover small { color: var(--picked, var(--accent)); font-weight: 600; }
  .no .has { color: var(--text-3); }
  .no.struck .has { text-decoration: line-through; }
</style>
