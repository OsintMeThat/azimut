<script>
  /**
   * A card's picture: the entity's first photo or crest, else the letters of its name (a "?" for
   * somebody nobody named yet), else its type's icon. `size` in pixels; with `fill` it takes the box it is put in, whatever its shape.
   */
  import Icon from '../../components/Icon.svelte';
  import { entityIcon } from '../../lib/entityIcon.js';
  import { entityFamily } from '../../lib/entityTypes.svelte.js';
  import { fileUrl } from '../../lib/fileUrl.js';
  import { caseState } from '../../lib/state.svelte.js';
  import { hueOf, initials, isUnknown } from '../../lib/wall/peopleFace.js';

  let { entity, size = 40, fill = false } = $props();

  /** A name says who these are; the others are told by what they are. */
  const NAMED = new Set(['person', 'organization', 'account']);
  let failed = $state(null);
  const type = $derived(entity?.type ?? 'person');
  const picture = $derived(entity?.picture && failed !== entity.picture ? entity.picture : null);
  const letters = $derived(isUnknown(entity) ? '?' : NAMED.has(type) ? initials(entity?.label) : '');
  const family = $derived(entityFamily(type) ?? 'actor');
</script>

<span
  class="face {type}"
  class:fill
  class:pictured={picture}
  style:--size="{size}px"
  style:--hue={hueOf(entity?.label)}
  style:--family="var(--graph-{family}, var(--text-2))"
  aria-hidden="true"
>
  {#if picture}
    <img src={fileUrl(caseState.current?.id, picture)} alt="" draggable="false" loading="lazy" decoding="async" onerror={() => (failed = entity.picture)} />
  {:else if letters}
    <span class="letters">{letters}</span>
  {:else}
    <Icon name={entityIcon(entity)} size={Math.max(12, Math.round(size * 0.52))} />
  {/if}
</span>

<style>
  .face {
    --tint: color-mix(in oklab, var(--family) 62%, hsl(var(--hue) 34% 46%));
    display: grid;
    place-items: center;
    flex: none;
    width: var(--size);
    height: var(--size);
    overflow: hidden;
    border-radius: var(--r-md);
    color: var(--tint);
    background: color-mix(in oklab, var(--tint) 17%, var(--bg-1));
    user-select: none;
    container-type: size;
  }
  .face.person,
  .face.account {
    border-radius: 50%;
  }
  .face.fill {
    width: 100%;
    height: 100%;
    border-radius: 0;
  }
  img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    /* a face is in the upper part of a portrait */
    object-position: 50% 22%;
  }
  /* a crest is read whole */
  .organization img {
    object-fit: contain;
    object-position: center;
    padding: 6%;
  }
  .letters {
    font-size: 40cqmin;
    font-weight: 650;
    letter-spacing: 0.01em;
    line-height: 1;
  }
  :global([data-theme='light']) .face {
    --tint: color-mix(in oklab, var(--family) 70%, hsl(var(--hue) 40% 32%));
  }
</style>
