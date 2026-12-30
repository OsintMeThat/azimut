<script>
  /** The proofs a person, a unit or a vehicle is seen in, the last first; each opens in Geo Proof. */
  import { api } from '../lib/api.js';
  import ProofList from '../tools/wall/card/ProofList.svelte';
  import { followCase } from '../lib/caseFollow.svelte.js';

  const follow = followCase(); // held still while the tool it stands in is hidden

  let { caseId, entityId } = $props();

  let proofs = $state.raw([]);
  $effect(() => {
    void follow.rev;
    let live = true;
    api.get(`/api/cases/${encodeURIComponent(caseId)}/entities/${encodeURIComponent(entityId)}/proofs`)
      .then((found) => { if (live) proofs = found; }).catch(() => { if (live) proofs = []; });
    return () => { live = false; };
  });
</script>

{#if proofs.length}
  <div class="shown-in">
    <h4>Shown in{#if proofs.length > 1}<span>{proofs.length}</span>{/if}</h4>
    <ProofList {caseId} {proofs} />
  </div>
{/if}

<style>
  /* as the other groups of Connections, which start under a rule */
  .shown-in { display: grid; gap: 8px; padding: 7px 0; border-top: 1px solid var(--border); }
  h4 { display: flex; gap: 6px; margin: 0; color: var(--text-2); font-size: var(--fs-xs); font-weight: 600; }
  h4 span { color: var(--text-3); font-weight: 400; }
</style>
