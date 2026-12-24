<script>
  /**
   * Scout's bubble while Scout is not on: where Scout's own one stands, at its size
   * (lib/scoutOffer.js). A press says what Scout does and what it runs on, then
   * downloads the plugin, checks it and switches it on (`/api/plugins/scout/download`),
   * and Scout's own bubble takes over at the same place. Nothing is fetched before that
   * press. Hide takes it off for good, and Settings › Plugins shows it again.
   */
  import Icon from './Icon.svelte';
  import ScoutMark from './news/ScoutMark.svelte';
  import { api } from '../lib/api.js';
  import { openPluginSettings } from '../lib/navigate.js';
  import { overlayHoldsKeys } from '../lib/overlayStack.js';
  import { pluginsState, syncPlugins } from '../lib/plugins/host.svelte.js';
  import { PLUGIN_HELP, SCOUT_HELP as HELP } from '../lib/pluginHelp.js';
  import { cardPlace, kept, landed, readPlace, SCOUT, SCOUT_PAGE, scoutStands, writePlace } from '../lib/scoutOffer.js';
  import { applyPrefs, prefs, toast, uiState } from '../lib/state.svelte.js';

  /** Under this, a press that moved is a press. */
  const DRAG = 4;

  let view = $state({ width: window.innerWidth, height: window.innerHeight });
  let at = $state(readPlace({ width: window.innerWidth, height: window.innerHeight }));
  let open = $state(false);
  let busy = $state(false);
  let refused = $state('');
  let dragging = $state(false);
  let button = $state(null);
  let card = $state(null);
  /** The press under way: where it started, and whether it moved the bubble. */
  let press = null;

  const stands = $derived(pluginsState.read ? scoutStands(pluginsState) : null);
  const shown = $derived(Boolean(stands) && prefs.scoutBubble && !uiState.focusMode);
  const beside = $derived(cardPlace(at, view));

  $effect(() => {
    if (!shown) open = false;
  });

  function resized() {
    view = { width: window.innerWidth, height: window.innerHeight };
    at = readPlace(view);
  }

  function down(event) {
    if (event.button !== 0) return;
    press = { x: event.clientX, y: event.clientY, from: at, moved: false };
    button.setPointerCapture?.(event.pointerId);
  }
  function move(event) {
    if (!press || !event.buttons) return;
    const by = { x: event.clientX - press.x, y: event.clientY - press.y };
    if (!press.moved && Math.hypot(by.x, by.y) < DRAG) return;
    press.moved = true;
    dragging = true;
    open = false;
    at = kept({ left: press.from.left + by.x, top: press.from.top + by.y }, view);
  }
  function up() {
    if (press?.moved) {
      at = landed(at, view);
      writePlace(at, view);
    }
    dragging = false;
  }
  /** The browser took the press over, for a scroll or a gesture: no click follows it. */
  function cancelled() {
    up();
    press = null;
  }
  function pressed() {
    // the click that ends a drag opens nothing
    const moved = press?.moved;
    press = null;
    if (moved) return;
    refused = '';
    open = !open;
  }

  function outside(event) {
    if (open && !card?.contains(event.target) && !button?.contains(event.target)) open = false;
  }
  function escape(event) {
    if (event.key !== 'Escape' || !open || overlayHoldsKeys()) return;
    event.stopImmediatePropagation();
    open = false;
    button?.focus();
  }

  async function run(path) {
    busy = true;
    refused = '';
    try {
      const answer = await api.post(path);
      await syncPlugins({ listing: answer });
      const scout = answer.plugins.find((plugin) => plugin.id === SCOUT);
      if (scout?.loaded && !pluginsState.failed[SCOUT]) toast('Scout is on: press it to choose Claude or ChatGPT', 'ok', 7000);
    } catch (error) {
      refused = error.message;
    } finally {
      busy = false;
    }
  }

  async function hide() {
    try {
      applyPrefs(await api.put('/api/settings/prefs', { scout_bubble: false }));
      toast("Scout's bubble is hidden. Settings › Plugins shows it again.", 'info', 7000);
    } catch (error) {
      refused = error.message;
    }
  }

  function settings() {
    open = false;
    openPluginSettings();
  }
</script>

<svelte:window onresize={resized} onpointerdown={outside} onkeydowncapture={escape} />

{#if shown}
  <button
    type="button"
    class="scout-bubble"
    class:dragging
    class:open
    title="Scout, the assistant"
    aria-label="Scout, the assistant"
    aria-expanded={open}
    data-guide="scout.bubble"
    style:transform={`translate(${at.left}px, ${at.top}px)`}
    bind:this={button}
    onpointerdown={down}
    onpointermove={move}
    onpointerup={up}
    onpointercancel={cancelled}
    onclick={pressed}
  >
    <ScoutMark size={34} />
  </button>
  {#if open}
    <div
      class="scout-card"
      role="dialog"
      aria-label="Scout"
      tabindex="-1"
      bind:this={card}
      style:left={beside.left}
      style:right={beside.right}
      style:top={beside.top}
      style:bottom={beside.bottom}
      style:max-height={`${beside.room}px`}
      style:transform-origin={beside.origin}
    >
      <header>
        <ScoutMark size={30} />
        <span><strong>Scout</strong><small>The assistant for Azimut. Free, and optional.</small></span>
      </header>
      {#if stands.state === 'absent'}
        <ul>
          <li><Icon name="search" size={14} /> Answers from the case you have open</li>
          <li><Icon name="check" size={14} /> Does what you ask in Azimut, marks it and can undo it</li>
          <li><Icon name="crosshair" size={14} /> Tests a place you already have in mind</li>
        </ul>
        <p>
          It runs on your own Claude plan (Pro or higher) or ChatGPT plan, with no key to copy. What it reads of the case
          goes to that provider.
        </p>
        <button class="btn btn-primary go" disabled={busy} title={HELP.install} onclick={() => run(`/api/plugins/${SCOUT}/download`)}>
          <Icon name="download" size={14} /> {busy ? 'Installing…' : 'Install Scout'}
        </button>
        <p class="small">
          Downloaded from osintmethat.com, and installed only if it is signed by the project. A plugin runs code on this
          computer.
        </p>
      {:else if stands.state === 'off'}
        <p>Scout {stands.version} is installed and switched off.</p>
        <button class="btn btn-primary go" disabled={busy} title={PLUGIN_HELP.enable} onclick={() => run(`/api/plugins/${SCOUT}/enable`)}>
          <Icon name="plug" size={14} /> {busy ? 'Switching on…' : 'Switch it on'}
        </button>
      {:else if stands.state === 'restart'}
        <p>Restart Azimut to load Scout {stands.version}.</p>
      {:else}
        <p>Scout did not start: {stands.why}</p>
        <button class="btn go" title={HELP.settings} onclick={settings}><Icon name="settings" size={14} /> Open Settings › Plugins</button>
      {/if}
      {#if refused}
        <p class="refused" role="alert"><Icon name="alert" size={13} /> <span>That did not work: {refused}</span></p>
      {/if}
      <footer>
        <a href={SCOUT_PAGE} title={PLUGIN_HELP.page} target="_blank" rel="noreferrer">Its page <Icon name="external" size={11} /></a>
        <button type="button" class="hide" title={HELP.hide} onclick={hide}>Hide this bubble</button>
      </footer>
    </div>
  {/if}
{/if}

<style>
  /* Where Scout's own layer lies (app.css, .azimut-plugin-layer): over every tool, under
     the dialogs and the top bar. */
  .scout-bubble {
    --scout-ink: #e9e5dc;
    position: fixed;
    top: 0;
    left: 0;
    z-index: 850;
    display: grid;
    place-items: center;
    width: 56px;
    height: 56px;
    padding: 0;
    border: 1px solid var(--border-strong);
    border-radius: 50%;
    background: radial-gradient(120% 120% at 30% 20%, var(--bg-3) 0, var(--bg-2) 55%, var(--bg-1) 100%);
    box-shadow: var(--shadow-2), inset 0 1px 0 rgba(255, 255, 255, 0.08);
    cursor: grab;
    touch-action: none;
    transition: transform 420ms var(--ease-spring);
  }
  :global([data-theme='light']) .scout-bubble,
  :global([data-theme='light']) .scout-card {
    --scout-ink: #2b2b2b;
  }
  .scout-bubble.dragging {
    cursor: grabbing;
    transition: none;
  }
  .scout-bubble::before {
    content: '';
    position: absolute;
    inset: -7px;
    border: 1.5px solid #e8a33d;
    border-radius: 50%;
    opacity: 0;
    transform: scale(0.86);
    transition: opacity 0.22s, transform 0.42s var(--ease-out);
    pointer-events: none;
  }
  .scout-bubble:hover::before,
  .scout-bubble.open::before {
    opacity: 0.45;
    transform: none;
  }
  .scout-bubble:focus-visible {
    outline: none;
  }
  .scout-bubble:focus-visible::before {
    opacity: 1;
    transform: none;
  }
  /* the needle swings and settles, as a compass touched */
  .scout-bubble :global(.needle) {
    transition: transform 0.7s var(--ease-spring);
  }
  .scout-bubble:hover :global(.needle) {
    transform: rotate(14deg);
  }
  @media (prefers-reduced-motion: reduce) {
    .scout-bubble,
    .scout-bubble :global(.needle) {
      transition: none;
    }
  }
  .scout-card {
    --scout-ink: #e9e5dc;
    position: fixed;
    z-index: 850;
    display: grid;
    gap: 12px;
    width: min(330px, calc(100vw - 16px));
    padding: 16px;
    overflow-y: auto;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-lg);
    background: var(--bg-1);
    box-shadow: var(--shadow-2);
    color: var(--text-1);
    font-size: var(--fs-sm);
    line-height: 1.45;
    outline: none;
    animation: motion-pop-in var(--motion-move) var(--ease-out) backwards;
  }
  header {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  header span {
    display: grid;
    gap: 1px;
  }
  header strong {
    font-size: var(--fs-md);
    font-weight: 600;
  }
  small,
  .small {
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
  p {
    margin: 0;
    color: var(--text-2);
    overflow-wrap: anywhere;
  }
  ul {
    display: grid;
    gap: 7px;
    margin: 0;
    padding: 0;
    list-style: none;
  }
  li {
    display: flex;
    align-items: center;
    gap: 9px;
  }
  li :global(svg) {
    flex: none;
    color: #e8a33d;
  }
  .go {
    justify-content: center;
    width: 100%;
  }
  .refused {
    display: flex;
    gap: 7px;
    color: var(--danger);
  }
  .refused :global(svg) {
    flex: none;
    margin-top: 2px;
  }
  footer {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding-top: 10px;
    border-top: 1px solid var(--border);
    font-size: var(--fs-xs);
  }
  footer a {
    display: inline-flex;
    align-items: center;
    gap: 4px;
  }
  .hide {
    padding: 2px 0;
    border: 0;
    background: none;
    color: var(--text-3);
    cursor: pointer;
  }
  .hide:hover {
    color: var(--text-1);
    text-decoration: underline;
  }
</style>
