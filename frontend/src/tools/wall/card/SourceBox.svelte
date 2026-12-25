<script>
  /** The box a source is found in: anything of the case a statement may cite, a witness included, or the link of a page. */
  import { entityTypes } from '../../../lib/entityTypes.svelte.js';
  import { relationOptions } from '../../../lib/relations.svelte.js';
  import PickOne from './PickOne.svelte';

  let { caseId, anchor, exclude = [], label, onpick, onclose } = $props();

  const citable = $derived(entityTypes().filter((entry) => relationOptions('claim', entry.type, 'claim').some((one) => one.type === 'cites' && one.direction === 'out')).map((entry) => entry.type));
</script>

<PickOne {caseId} {anchor} types={citable} make={[]} links {exclude} order="-created" {label} placeholder="A post, a file, a witness, or a link…" {onpick} {onclose} />
