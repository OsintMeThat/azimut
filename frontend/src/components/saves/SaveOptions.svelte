<script>
  /**
   * What is seldom touched about a case's saves: another password for the next ones, whether GitHub
   * is asked as the case opens, where they are, sharing this case alone, and stopping. Each says
   * what it leaves alone.
   */
  import { changeSavePassword, stopSaving, watchSaves } from '../../lib/savesApi.js';
  import { refreshSaves } from '../../lib/saves.svelte.js';
  import { placeSaid, sentence } from '../../lib/saveWords.js';
  import { toast } from '../../lib/state.svelte.js';
  import SavePassword from './SavePassword.svelte';

  let { caseId, state: now, onmoved, onshare, onsettings, onstopped } = $props();

  let password = $state('');
  let changing = $state(false);
  let stopping = $state(false);
  let busy = $state(false);
  let refused = $state('');

  async function act(work) {
    busy = true;
    refused = '';
    try {
      await work();
      return true;
    } catch (error) {
      refused = sentence(error.message);
      return false;
    } finally {
      busy = false;
    }
  }

  async function change() {
    if (!(await act(() => changeSavePassword(caseId, password)))) return;
    [changing, password] = [false, ''];
    toast('The next save takes the new password', 'ok');
  }

  async function watch(event) {
    const box = event.currentTarget;
    if (await act(() => watchSaves(caseId, box.checked))) await refreshSaves();
    else box.checked = !box.checked;
  }

  async function stop() {
    const where = placeSaid(now.place?.name); // gone from the state once stopped
    if (!(await act(() => stopSaving(caseId)))) return;
    await refreshSaves();
    toast(`Stopped. The saves are still ${where}`, 'ok');
    onstopped?.();
  }
</script>

<h3>Options</h3>

<section>
  <p class="name">Password</p>
  {#if changing}
    <form onsubmit={(event) => { event.preventDefault(); void change(); }}>
      <SavePassword bind:password label="For the next saves" warning="For a password you forgot. Whoever knew the old one can still open this case’s saves." />
      <div class="end">
        <button type="button" class="btn btn-sm" title="Keep the password as it is" onclick={() => (changing = false)}>Cancel</button>
        <button type="submit" class="btn btn-sm btn-primary" title="The next saves open with it" disabled={!password || busy}>Change it</button>
      </div>
    </form>
  {:else}
    <button class="btn btn-sm" title="Choose another one for the next saves" onclick={() => (changing = true)}>Another password…</button>
  {/if}
</section>

<section>
  <p class="name">Place</p>
  <p class="path" title={now.place?.where}>{now.place?.where}</p>
  <div class="row">
    <button class="btn btn-sm" title="Its folder moved, or its repository was renamed" onclick={onmoved}>The saves moved…</button>
    <button class="btn btn-sm btn-ghost" title="Your name on the saves, and when you are reminded" onclick={onsettings}>Name and reminder</button>
  </div>
  {#if now.place?.kind === 'github'}
    <label class="check" title="Asks GitHub each time you open this case, and at no other time by itself">
      <input type="checkbox" checked={now.watch} disabled={busy} onchange={watch} title="Asks GitHub each time you open this case, and at no other time by itself" />
      Look when this case opens
    </label>
  {/if}
</section>

<section>
  <p class="name">Share this case</p>
  <p class="note">It goes alone to a place of its own, under a new password. Your other cases stay where they are.</p>
  <button class="btn btn-sm" title="Choose a repository or a folder for this case alone" onclick={onshare}>Share this case…</button>
</section>

<section>
  <p class="name">Stop saving online</p>
  <p class="note">The saves stay {placeSaid(now.place?.name)}, and the password still opens them.</p>
  {#if stopping}
    <div class="row">
      <button class="btn btn-sm btn-danger" title="Follow those saves no more" disabled={busy} onclick={stop}>Stop now</button>
      <button class="btn btn-sm btn-ghost" title="Go on saving this case there" onclick={() => (stopping = false)}>Keep saving</button>
    </div>
  {:else}
    <button class="btn btn-sm" title="This case follows its saves no more" onclick={() => (stopping = true)}>Stop…</button>
  {/if}
</section>

{#if refused}<p class="refused" role="alert">{refused}</p>{/if}

<style>
  h3 {
    font-size: var(--fs-lg);
    font-weight: 600;
  }
  section {
    margin-top: 12px;
    padding-top: 12px;
    border-top: 1px solid var(--border);
  }
  p {
    color: var(--text-2);
    font-size: var(--fs-xs);
    line-height: 1.5;
    overflow-wrap: anywhere;
  }
  .name {
    margin-bottom: 6px;
    color: var(--text-1);
    font-size: var(--fs-sm);
  }
  .note,
  .path {
    margin-bottom: 8px;
  }
  .path {
    font-family: var(--font-mono);
  }
  .row,
  .end {
    display: flex;
    gap: 6px;
  }
  .end {
    justify-content: flex-end;
    margin-top: 10px;
  }
  .check {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-top: 10px;
    color: var(--text-1);
    font-size: var(--fs-sm);
  }
  .refused {
    margin-top: 12px;
    color: var(--danger);
  }
</style>
