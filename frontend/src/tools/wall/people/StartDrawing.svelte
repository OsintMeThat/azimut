<script>
  /** A small drawing of what a wall started so looks like. `kind`: 'case', 'people', 'orbat' or 'family'. */
  let { kind } = $props();
</script>

<svg viewBox="0 0 240 92" class={kind} aria-hidden="true" preserveAspectRatio="xMidYMid slice">
  {#snippet face(x, y, tint = 'var(--graph-actor)')}
    <g style:color={tint}>
      <rect {x} {y} width="26" height="32" rx="4" class="card" />
      <circle cx={x + 13} cy={y + 12} r="5.4" class="ink" />
      <path d="M{x + 3.5} {y + 28}a9.5 8.5 0 0 1 19 0z" class="ink" />
    </g>
  {/snippet}
  {#snippet unit(x, y, tint, cross = true)}
    <g style:color={tint}>
      <rect {x} {y} width="34" height="21" rx="1.5" class="card" />
      <path d={cross ? `M${x} ${y}l34 21m0-21l-34 21` : `M${x} ${y + 21}l34-21`} class="mark" />
    </g>
  {/snippet}
  {#if kind === 'orbat'}
    <path class="line" d="M120 35v10M44 57v-6h152v6M120 45v12" />
    {@render unit(103, 14, 'var(--side-friend)')}
    {@render unit(27, 57, 'var(--side-friend)', false)}
    {@render unit(103, 57, 'var(--side-friend)')}
    {@render unit(179, 57, 'var(--side-friend)', false)}
  {:else if kind === 'family'}
    <path class="line" d="M96 26h48M120 26v18M80 52v-8h80v8M120 44v8" />
    {@render face(70, 10)}
    {@render face(144, 10, 'var(--graph-place)')}
    {@render face(67, 52, 'var(--graph-place)')}
    {@render face(107, 52)}
    {@render face(147, 52, 'var(--graph-place)')}
  {:else}
    <path class="line" d="M69 34Q104 24 132 40M56 50Q66 72 92 73M166 45Q186 44 196 28M150 58Q150 74 178 75" />
    {@render face(43, 18)}
    {@render face(137, 24, kind === 'case' ? 'var(--accent)' : 'var(--graph-place)')}
    <g style:color="var(--graph-asset)"><rect x="92" y="63" width="42" height="20" rx="3" class="card" /><path d="M99 76h20v-7h-20zM119 76h7v-4l-3-3h-4" class="mark" /></g>
    <g style:color="var(--graph-place)"><circle cx="205" cy="20" r="11" class="card" /><circle cx="205" cy="20" r="3" class="ink" /></g>
    <g style:color="var(--graph-identifier)"><rect x="178" y="67" width="44" height="16" rx="8" class="card" /><circle cx="187" cy="75" r="4" class="ink" /><path d="M195 75h20" class="mark" /></g>
  {/if}
</svg>

<style>
  svg {
    display: block;
    width: 100%;
    height: 92px;
    border-bottom: 1px solid var(--border);
    background: var(--bg-0);
  }
  .card {
    fill: color-mix(in srgb, currentColor 15%, var(--bg-1));
    stroke: color-mix(in srgb, currentColor 65%, var(--bg-1));
    stroke-width: 1.2;
  }
  .ink {
    fill: color-mix(in srgb, currentColor 78%, var(--bg-1));
  }
  .mark {
    fill: none;
    stroke: currentColor;
    stroke-width: 1.3;
    stroke-linejoin: round;
  }
  .line {
    fill: none;
    stroke: var(--text-3);
    stroke-width: 1.4;
  }
</style>
