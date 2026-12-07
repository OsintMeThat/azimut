<script>
  /**
   * A row of choices that read as one control, Landmarks' only one: the mode, the tools, the lens, a
   * clue's distance. Each choice is pressed or not (`on`); one pressed at a time unless the caller says
   * otherwise by what it marks. `tone` 'accent' lights the choice in the accent (a tool out, a lens
   * ticked), 'raised' lifts it quietly (where the photo was taken from). Labels hide in a narrow bar
   * (`compact`), the icon and the title then saying it.
   */
  import Icon from '../../components/Icon.svelte';

  let {
    /** `{ id, label, short?, icon?, title?, disabled? }` in order: `short` shown in place of the label, which names it. */
    options = [],
    /** Whether a choice is pressed. */
    on = () => false,
    onpick = () => {},
    label = '',
    tone = 'accent',
    /** Icons alone, the label in the title. */
    compact = false,
    size = 'md',
  } = $props();
</script>

<div class="seg {tone} {size}" class:compact role="group" aria-label={label}>
  {#each options as option (option.id)}
    {@const pressed = on(option.id)}
    <button
      type="button"
      class:on={pressed}
      class:bare={compact && option.icon}
      aria-pressed={pressed}
      aria-label={option.label}
      title={option.title ?? option.label}
      disabled={option.disabled}
      onclick={() => onpick(option.id)}
    >
      {#if option.icon}<Icon name={option.icon} size={size === 'sm' ? 12 : 14} />{/if}
      {#if !compact || !option.icon}<span>{option.short ?? option.label}</span>{/if}
    </button>
  {/each}
</div>

<style>
  .seg {
    display: inline-flex;
    flex: none;
    align-items: center;
    gap: 2px;
    padding: 2px;
    border-radius: var(--r-lg);
    background: var(--bg-0);
    box-shadow: inset 0 0 0 1px var(--border);
  }
  .seg button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    height: 26px;
    min-width: 28px;
    padding: 0 10px;
    border: none;
    border-radius: var(--r-md);
    background: transparent;
    color: var(--text-2);
    font: inherit;
    font-size: var(--fs-xs);
    white-space: nowrap;
    cursor: pointer;
    transition:
      background var(--motion-hover) var(--ease),
      color var(--motion-hover) var(--ease);
  }
  .seg button.bare {
    padding: 0 7px;
  }
  .seg.sm button {
    height: 22px;
    min-width: 24px;
    padding: 0 8px;
  }
  .seg button:hover:not(:disabled) {
    color: var(--text-1);
    background: color-mix(in srgb, var(--text-1) 6%, transparent);
  }
  .seg button:focus-visible {
    outline: none;
    box-shadow: inset 0 0 0 2px var(--accent);
  }
  .seg button:disabled {
    opacity: 0.4;
    cursor: default;
  }
  .seg.accent button.on {
    color: var(--accent);
    background: var(--accent-soft);
  }
  .seg.raised button.on {
    color: var(--text-1);
    background: var(--bg-3);
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.35);
  }
</style>
