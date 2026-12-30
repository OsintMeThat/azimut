<script>
  /** One tool, and its name for what stands in it (`followCase`, lib/caseFollow.svelte.js). */
  import { untrack } from 'svelte';
  import { hostTool } from '../lib/caseFollow.svelte.js';

  let { tool, component: Tool } = $props();
  untrack(() => hostTool(tool));
</script>

<Tool />
