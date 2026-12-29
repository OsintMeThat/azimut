<script>
  /**
   * The GitHub token of one account or organisation. One that is kept says whose it is and its last
   * characters, with *Replace*; none, or one being replaced, is a field. `token` is what was typed:
   * it is kept by whoever asks GitHub with it, or here with `onkeep`, which answers whether it was.
   */
  import { SAVES_FIELDS } from '../../lib/savePlacesHelp.js';

  let {
    owner = '', kept = null, token = $bindable(''), replacing = $bindable(false), busy = false,
    onkeep = null, onforget = null,
  } = $props();

  const id = $props.id();
  const asked = $derived(!kept || replacing || Boolean(token));
  async function keep() {
    if (token.trim() && (await onkeep(token.trim()))) leave();
  }
  function leave() {
    [replacing, token] = [false, ''];
  }
</script>

{#if asked}
  <label for="{id}-token">{owner ? `Token for ${owner}` : 'Token'}</label>
  <div class="token-line">
    <input id="{id}-token" class="input" type="password" bind:value={token} spellcheck="false" autocomplete="new-password" maxlength="256"
           placeholder="github_pat_…" title={SAVES_FIELDS.token} aria-describedby="{id}-said"
           onkeydown={(event) => { if (onkeep && event.key === 'Enter') { event.preventDefault(); void keep(); } }} />
    {#if onkeep}
      <button class="btn btn-sm" type="button" title="Use this one from now on" disabled={!token.trim() || busy} onclick={keep}>Replace</button>
    {/if}
    {#if kept}<button class="btn btn-ghost btn-sm" type="button" title="Leave the token that is kept" disabled={busy} onclick={leave}>Cancel</button>{/if}
  </div>
  <p id="{id}-said">{SAVES_FIELDS.token}</p>
{:else}
  <div class="token-line kept">
    <span>GitHub token for {kept.owner} kept <code>{kept.hint}</code></span>
    <button class="btn btn-ghost btn-sm" type="button" title="Paste another token for {kept.owner}" disabled={busy} onclick={() => (replacing = true)}>Replace…</button>
    {#if onforget}
      <button class="btn btn-ghost btn-sm" type="button" title="Remove the token for {kept.owner} from this computer" disabled={busy} onclick={onforget}>Forget</button>
    {/if}
  </div>
{/if}

<style>
  label {
    display: block;
    margin: 8px 0 5px;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .token-line {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .token-line .input {
    flex: 1;
    min-width: 0;
  }
  .kept {
    flex-wrap: wrap;
    min-height: 34px;
    color: var(--text-1);
    font-size: var(--fs-sm);
  }
  .kept span {
    margin-right: 6px;
    overflow-wrap: anywhere;
  }
  code {
    color: var(--text-2);
    font-family: var(--font-mono);
    font-size: var(--fs-xs);
  }
  p {
    margin-top: 5px;
    color: var(--text-2);
    font-size: var(--fs-xs);
    line-height: 1.5;
  }
</style>
