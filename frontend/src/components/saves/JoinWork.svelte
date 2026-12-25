<script>
  /**
   * Somebody else saved this case while the analyst was working on it: what comes in by
   * itself, and the few things both changed, chosen one by one.
   */
  import { caseState } from '../../lib/state.svelte.js';
  import Modal from '../Modal.svelte';

  let { caseId = caseState.current?.id, onclose, onjoined } = $props();
</script>

<Modal title="Put together" {onclose}>
  <p>Reading both saves.</p>
  <button class="btn" title="Change nothing for now" onclick={() => onclose?.()}>Later</button>
</Modal>
