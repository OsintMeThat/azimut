<script>
  /**
   * The frame reader Landmarks › Find everything reads with (engine/landmarks/framemodel.py): whether it is
   * on this machine, what it takes on the disk, and a press that deletes it. Read from the disk only: the
   * download itself is offered in Landmarks, where it is used.
   */
  import Icon from '../../components/Icon.svelte';
  import { api } from '../../lib/api.js';
  import { humanBytes } from '../../lib/workspace.js';

  let reader = $state(null);
  let busy = $state(false);
  let error = $state('');

  const kept = $derived(reader?.state === 'kept');

  $effect(() => {
    void read();
  });

  async function read() {
    try {
      reader = await api.get('/api/landmarks/reader');
    } catch (e) {
      error = e.message || 'Could not read the frame reader.';
    }
  }

  async function remove() {
    busy = true;
    error = '';
    try {
      reader = await api.del('/api/landmarks/reader');
    } catch (e) {
      error = e.message || 'Could not remove the frame reader.';
    } finally {
      busy = false;
    }
  }
</script>

<section class="group">
  <h3>Frame reader</h3>
  <div class="row">
    <div class="row-label">
      <span>IGN land-cover model</span>
      <span class="row-hint">
        {kept ? `${humanBytes(reader.bytes)} on this machine, used by Landmarks › Find everything.` : 'Not on this machine: Landmarks › Find everything offers it.'}
      </span>
    </div>
    {#if kept}
      <button class="btn btn-sm" disabled={busy} title="Delete it from this machine: Find everything reads by colour until it is downloaded again" onclick={remove}>
        <Icon name="trash" size={13} /> Remove
      </button>
    {/if}
  </div>
  {#if error}<p class="note bad">{error}</p>{/if}
</section>
