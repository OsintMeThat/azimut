<script>
  /** A card's picture: the entity's first photo, or its type's icon. */
  let { entity, size = 40 } = $props();
</script>
<span>{entity?.label?.[0] ?? '?'}</span>
