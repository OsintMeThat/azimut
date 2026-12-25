<script>
  /** The third answer some questions take: the two of them stay, one beside the other. */
  let { answer = '', onanswer } = $props();
</script>

<button class:on={answer === 'both'} aria-pressed={answer === 'both'} title="Keep the two of them, one beside the other"
        onclick={() => onanswer?.('both')}>Keep both</button>

<style>
  button { align-self: flex-start; margin-top: 12px; padding: 4px 0; color: var(--text-2); font-size: var(--fs-sm); text-decoration: underline;
    text-decoration-color: var(--border-strong); text-underline-offset: 4px; }
  button:hover { color: var(--text-1); }
  button:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
  .on, .on:hover { color: var(--picked, var(--accent)); font-weight: 600; text-decoration: none; }
</style>
