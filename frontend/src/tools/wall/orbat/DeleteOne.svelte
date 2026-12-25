<script>
  /** Delete a unit or somebody from the case, asked once with what else names it. Undo brings it back. */
  import ConfirmDialog from '../../../components/ConfirmDialog.svelte';
  import { toast } from '../../../lib/state.svelte.js';
  import { RESTORABLE } from '../../../lib/trash.js';

  let { wall, id, name, onclose } = $props();

  let busy = $state(false);
  async function drop() {
    busy = true;
    try {
      await wall.drop(id, `Deleted ${name}`);
      if (wall.state.sel?.id === id) wall.pick(null);
      toast(`Deleted “${name}”. Undo brings it back.`, 'info');
    } catch (e) {
      toast(e.message, 'danger');
    }
    onclose();
  }
</script>

<ConfirmDialog title={`Delete “${name}”?`} message="It leaves the case, and every wall it is on." restorable={RESTORABLE} impact={{ caseId: wall.state.caseId, ids: [id] }}
  confirmLabel="Delete" tone="danger" {busy} onconfirm={drop} oncancel={onclose} />
