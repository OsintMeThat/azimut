<script>
  /** Words typed one letter at a time, a caret after them; whole at once when `calm`. */
  let { text, every = 26, calm = false } = $props();
  let count = $state(0);

  $effect(() => {
    if (calm) return;
    count = 0;
    const timer = setInterval(() => {
      count += 1;
      if (count >= text.length) clearInterval(timer);
    }, every);
    return () => clearInterval(timer);
  });
</script>

<span>{calm ? text : text.slice(0, count)}</span><i></i>

<style>
  i {
    display: inline-block;
    width: 2px;
    height: 1.05em;
    margin-left: 1px;
    vertical-align: -0.15em;
    background: var(--accent);
    animation: caret 0.8s steps(2) infinite;
  }
  @keyframes caret {
    50% {
      opacity: 0;
    }
  }
</style>
