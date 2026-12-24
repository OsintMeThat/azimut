<script>
  /** The case's walls, and how to start one. */
  let { wall } = $props();
</script>
{#each wall.state.list as row (row.name)}<button onclick={() => wall.open(row.name)}>{row.title}</button>{/each}
<button onclick={() => wall.create()}>New wall</button>
