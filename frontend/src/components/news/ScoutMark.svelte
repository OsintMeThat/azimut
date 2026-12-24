<script>
  /** Scout's own mark, as its panel wears it: Azimut's arrow standing on the ground it reads. */
  let { size = 23 } = $props();
</script>

<svg class="scout-mark" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
  <ellipse cx="12" cy="20.2" rx="9.8" ry="2.7" fill="none" stroke="currentColor" stroke-width="1.7" />
  <ellipse cx="12" cy="20.2" rx="3.2" ry=".95" fill="currentColor" opacity=".22" />
  <g class="needle">
    <path d="M12 .6 6.2 14.6 12 10.9Z" fill="currentColor" />
    <path d="M12 .6 17.8 14.6 12 10.9Z" fill="#e8a33d" />
  </g>
</svg>

<style>
  svg {
    display: block;
    flex: none;
    overflow: visible;
    /* a surface that follows the theme gives its own ink */
    color: var(--scout-ink, #e9e5dc);
  }
  .needle {
    transform-origin: 12px 20.2px;
  }
</style>
