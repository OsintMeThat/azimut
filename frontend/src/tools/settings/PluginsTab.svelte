<script>
  /**
   * Settings › Plugins: the plugins on this computer, a switch each, Install a plugin…
   * and Remove.
   *
   * A plugin runs code here with Azimut's own rights, so an install asks first, in one
   * plain sentence, and switches the plugin on once it is in. Only a plugin signed by a
   * key Azimut trusts runs (src/azimut/pluginsign.py): the server refuses any other, and
   * this tab says why. A switch takes effect at
   * once on both sides: the server loads or stops it (src/azimut/plugins.py), and the tab
   * mounts or unmounts its UI (lib/plugins/host.svelte.js). A plugin replaced after its
   * Python ran waits for a restart, and says so. One installed with pip is removed with
   * pip. The settings backup carries none of it.
   *
   * A newer version the startup check found is one press for a plugin on the project's
   * site. The full Scout is not there, and says where its new zip comes from instead: the
   * public one would replace it. Scout's bubble (components/ScoutBubble.svelte), hidden
   * from its own card, is shown again here.
   */
  import { onMount } from 'svelte';
  import Icon from '../../components/Icon.svelte';
  import ConfirmDialog from '../../components/ConfirmDialog.svelte';
  import { api } from '../../lib/api.js';
  import { applyPrefs, prefs, toast, updatesState } from '../../lib/state.svelte.js';
  import { pluginsState, syncPlugins } from '../../lib/plugins/host.svelte.js';
  import { FULL_HOW, INSTALL_WARNING, PLUGIN_HELP as HELP } from '../../lib/pluginHelp.js';
  import { scoutStands } from '../../lib/scoutOffer.js';

  /** The newer version the startup check found, by plugin id. One installed since is not behind. */
  const newer = $derived(new Map((updatesState.app?.plugins ?? []).map((one) => [one.id, one])));

  let picker = $state();
  /** The zip an install asks about. */
  let picked = $state(null);
  /** `{ file, said }`: the zip whose id is installed already, and what the server said. */
  let replacing = $state(null);
  /** The plugin a remove asks about. */
  let removing = $state(null);
  /** 'install', or the id of the plugin being switched or removed. */
  let busy = $state('');

  onMount(() => {
    syncPlugins();
  });

  // a newer version installed since the check is no longer one to mark
  $effect(() => {
    const app = updatesState.app;
    const left = (app?.plugins ?? []).filter((one) =>
      pluginsState.list.some((plugin) => plugin.id === one.id && plugin.version === one.current));
    if (pluginsState.list.length && left.length < (app?.plugins ?? []).length) updatesState.app = { ...app, plugins: left };
  });

  function choose(event) {
    const file = event.currentTarget.files?.[0];
    event.currentTarget.value = '';
    if (file) picked = file;
  }

  /** What a plugin just installed or switched on came to, said once. */
  function report(plugin) {
    if (!plugin) return;
    if (plugin.restart) toast(`Restart Azimut to load ${plugin.name} ${plugin.version}`, 'info', 8000);
    else if (plugin.error) toast(`${plugin.name} did not load: ${plugin.error}`, 'warn', 8000);
    else if (plugin.loaded) toast(`${plugin.name} is on`, 'ok');
  }

  async function install(file, replace = false) {
    picked = null;
    replacing = null;
    busy = 'install';
    const form = new FormData();
    form.append('file', file);
    form.append('enable', 'true');
    if (replace) form.append('replace', 'true');
    try {
      const answer = await api.post('/api/plugins/install', form);
      await syncPlugins({ listing: answer });
      report(answer.plugins.find((plugin) => plugin.id === answer.installed));
    } catch (error) {
      if (error.status === 409) replacing = { file, said: error.message };
      else toast(`Could not install the plugin: ${error.message}`, 'danger', 8000);
    } finally {
      busy = '';
    }
  }

  /** The new version from the project's site, over this one. */
  async function update(plugin) {
    busy = plugin.id;
    try {
      const answer = await api.post(`/api/plugins/${plugin.id}/download`);
      await syncPlugins({ listing: answer });
      report(answer.plugins.find((item) => item.id === plugin.id));
    } catch (error) {
      toast(`Could not update ${plugin.name}: ${error.message}`, 'danger', 8000);
    } finally {
      busy = '';
    }
  }

  async function showBubble(box) {
    const on = box.checked;
    try {
      applyPrefs(await api.put('/api/settings/prefs', { scout_bubble: on }));
    } catch (error) {
      box.checked = !on;
      toast(`Could not save preferences: ${error.message}`, 'danger');
    }
  }

  async function toggle(plugin, box) {
    const on = box.checked;
    busy = plugin.id;
    try {
      const answer = await api.post(`/api/plugins/${plugin.id}/${on ? 'enable' : 'disable'}`);
      await syncPlugins({ listing: answer });
      if (on) report(answer.plugins.find((item) => item.id === plugin.id));
    } catch (error) {
      // the box goes back to what the server holds, which is what it said before
      box.checked = !on;
      toast(`Could not switch ${plugin.name} ${on ? 'on' : 'off'}: ${error.message}`, 'danger');
    } finally {
      busy = '';
    }
  }

  async function remove(plugin) {
    removing = null;
    busy = plugin.id;
    try {
      await syncPlugins({ listing: await api.del(`/api/plugins/${plugin.id}`) });
      toast(`${plugin.name} removed`, 'ok');
    } catch (error) {
      toast(`Could not remove ${plugin.name}: ${error.message}`, 'danger');
    } finally {
      busy = '';
    }
  }

  const sentence = (text) => `${text.charAt(0).toUpperCase()}${text.slice(1)}`;
</script>

<section class="group" data-guide="settings.plugins-install">
  <h3>Plugins</h3>
  <p class="note">A plugin adds to Azimut on this computer. None comes with it.</p>
  <button class="btn btn-sm" disabled={busy === 'install'} title={HELP.install} onclick={() => picker?.click()}>
    <Icon name="upload" size={13} /> Install a plugin…
  </button>
  <input type="file" hidden accept=".zip,application/zip" bind:this={picker} onchange={choose} title={HELP.install} />
</section>

<section class="group" data-guide="settings.plugins-list">
  {#if !pluginsState.list.length}
    <p class="empty">No plugins installed.</p>
  {:else}
    <ul class="plugins">
      {#each pluginsState.list as plugin (plugin.id)}
        {@const failed = pluginsState.failed[plugin.id]}
        {@const next = newer.get(plugin.id)}
        <li class="row" aria-label={`Plugin ${plugin.name}`}>
          <div class="row-label">
            <span class="named">
              <b>{plugin.name}</b>
              {#if plugin.version}<span class="version">{plugin.version}</span>{/if}
              {#if plugin.source === 'pip'}<span class="source" title={HELP.pip}>pip</span>{/if}
            </span>
            {#if plugin.description}<span class="row-hint">{plugin.description}</span>{/if}
            {#if next && next.current === plugin.version}
              <span class="status next">
                {next.latest} is out.
                {#if next.download}
                  <button class="btn btn-sm" disabled={busy === plugin.id} title={HELP.update} onclick={() => update(plugin)}>
                    {busy === plugin.id ? 'Updating…' : 'Update'}
                  </button>
                  {#if next.url}<a href={next.url} title={HELP.page} target="_blank" rel="noreferrer">Its page</a>{/if}
                {:else}
                  {FULL_HOW}
                {/if}
              </span>
            {/if}
            {#if plugin.status}<span class="status">{plugin.status}</span>{/if}
            {#if plugin.error}
              <span class="status problem"><Icon name="alert" size={12} /> Not loaded: {plugin.error}</span>
            {:else if plugin.restart}
              <span class="status">Restart Azimut to load this version.</span>
            {:else if failed}
              <span class="status problem"><Icon name="alert" size={12} /> Did not start: {failed}</span>
            {/if}
          </div>
          <span class="actions">
            <label class="switch" title={HELP.enable}>
              <input
                type="checkbox"
                checked={plugin.enabled}
                disabled={busy === plugin.id}
                title={HELP.enable}
                aria-label={`Switch ${plugin.name} on`}
                onchange={(event) => toggle(plugin, event.currentTarget)}
              />
              On
            </label>
            {#if plugin.source === 'folder'}
              <button
                class="btn btn-ghost btn-sm"
                disabled={busy === plugin.id}
                title={HELP.remove}
                aria-label={`Remove ${plugin.name}`}
                onclick={() => (removing = plugin)}
              >
                <Icon name="trash" size={12} />
              </button>
            {/if}
          </span>
        </li>
      {/each}
    </ul>
  {/if}
  {#if pluginsState.read && scoutStands(pluginsState)}
    <label class="row bubble-row">
      <span class="row-label">
        <span>Show Scout's bubble</span>
        <span class="row-hint">Scout is the project's assistant. Its bubble says what it does and installs it.</span>
      </span>
      <input
        type="checkbox"
        checked={prefs.scoutBubble}
        title={HELP.bubble}
        aria-label="Show Scout's bubble"
        onchange={(event) => showBubble(event.currentTarget)}
      />
    </label>
  {/if}
</section>

{#if picked}
  <ConfirmDialog
    title="Install this plugin?"
    message={INSTALL_WARNING}
    detail={picked.name}
    icon="plug"
    confirmLabel="Install"
    onconfirm={() => install(picked)}
    oncancel={() => (picked = null)}
  />
{/if}

{#if replacing}
  <ConfirmDialog
    title="Replace the installed plugin?"
    message={`${sentence(replacing.said)}. Replace it with ${replacing.file.name}?`}
    icon="plug"
    confirmLabel="Replace"
    onconfirm={() => install(replacing.file, true)}
    oncancel={() => (replacing = null)}
  />
{/if}

{#if removing}
  <ConfirmDialog
    title={`Remove ${removing.name}?`}
    message="Its files are deleted from this computer. What it saved stays, keys included, for a reinstall."
    confirmLabel="Remove"
    tone="danger"
    onconfirm={() => remove(removing)}
    oncancel={() => (removing = null)}
  />
{/if}

<style>
  .plugins { display: grid; gap: 6px; margin: 0; padding: 0; list-style: none; }
  .plugins .row { margin: 0; padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--bg-1); }
  .bubble-row { margin-top: 12px; }
  .named { display: flex; align-items: baseline; gap: 8px; min-width: 0; }
  .named b { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text-1); }
  .version { color: var(--text-3); font-size: var(--fs-xs); font-variant-numeric: tabular-nums; }
  .source { padding: 0 5px; border: 1px solid var(--border); border-radius: var(--r-sm); color: var(--text-3); font-size: var(--fs-xs); }
  .status { display: inline-flex; align-items: center; gap: 5px; color: var(--text-2); font-size: var(--fs-xs); }
  .status.problem { color: var(--danger); }
  .status.next { flex-wrap: wrap; color: var(--text-1); }
  .actions { display: flex; flex-shrink: 0; align-items: center; gap: 8px; }
  .switch { display: inline-flex; align-items: center; gap: 5px; color: var(--text-2); font-size: var(--fs-sm); cursor: pointer; }
</style>
