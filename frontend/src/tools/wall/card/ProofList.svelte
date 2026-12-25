<script>
  /** The proofs something is seen in, as small pictures; each opens in Geo Proof. */
  import Icon from '../../../components/Icon.svelte';
  import { fileUrl } from '../../../lib/fileUrl.js';
  import { openEntity } from '../../../lib/navigate.js';
  import { toast } from '../../../lib/state.svelte.js';
  import { openSource } from '../../../lib/wall/openSource.js';

  let {
    caseId,
    /** Proof entities: `{ id, type, label, attrs: { spec, thumb } }`; one with no `spec` is read before it is opened. */
    proofs = [],
  } = $props();

  let failed = $state([]);
  const open = (proof) => (proof.attrs?.spec ? openEntity(proof) : openSource(caseId, proof).catch((e) => toast(e.message, 'danger')));
</script>

<ul class="proofs">
  {#each proofs as proof (proof.id)}
    <li>
      <button type="button" title={`Open “${proof.label}” in Geo Proof`} onclick={() => open(proof)}>
        <span class="shot">
          {#if proof.attrs?.thumb && !failed.includes(proof.id)}
            <img src={fileUrl(caseId, proof.attrs.thumb)} alt="" loading="lazy" onerror={() => (failed = [...failed, proof.id])} />
          {:else}<Icon name="proof" size={18} />{/if}
        </span>
        <span class="name" dir="auto">{proof.label}</span>
      </button>
    </li>
  {/each}
</ul>

<style>
  .proofs { display: grid; grid-template-columns: repeat(auto-fill, minmax(94px, 1fr)); gap: 8px; margin: 0; padding: 0; list-style: none; }
  button { display: grid; gap: 4px; width: 100%; text-align: start; cursor: pointer; }
  .shot { display: grid; place-items: center; overflow: hidden; aspect-ratio: 16 / 10; border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--bg-2); color: var(--text-3); }
  .shot img { width: 100%; height: 100%; object-fit: cover; }
  button:hover .shot, button:focus-visible .shot { border-color: var(--accent); }
  .name { display: -webkit-box; overflow: hidden; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; color: var(--text-2); font-size: var(--fs-xs); line-height: 1.3; overflow-wrap: anywhere; }
  button:hover .name { color: var(--text-1); }
</style>
