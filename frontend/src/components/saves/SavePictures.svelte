<script>
  /**
   * Up to five pictures across the top of the save panel: one large and four small, or one row of
   * those there are. A picture that cannot be read leaves its place to the others.
   */
  let { pictures = [], height = 122 } = $props();

  let gone = $state([]);
  const shown = $derived(pictures.filter((url) => !gone.includes(url)).slice(0, 5));
</script>

{#if shown.length}
  <div class="pictures" class:five={shown.length === 5} style:height="{height}px" aria-hidden="true">
    {#each shown as url (url)}
      <img src={url} alt="" decoding="async" onerror={() => (gone = [...gone, url])} />
    {/each}
  </div>
{/if}

<style>
  .pictures {
    display: grid;
    grid-auto-flow: column;
    grid-auto-columns: minmax(0, 1fr);
    gap: 2px;
    background: var(--bg-0);
  }
  .five {
    grid-auto-flow: row;
    grid-template-columns: 44fr 28fr 28fr;
    grid-template-rows: repeat(2, minmax(0, 1fr));
  }
  .five img:first-child {
    grid-row: span 2;
  }
  img {
    width: 100%;
    height: 100%;
    min-height: 0;
    object-fit: cover;
  }
</style>
