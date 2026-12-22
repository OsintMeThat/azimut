<script>
  /** Adding Scout: the file pressed on its page, carried to Settings, then the subscription it runs on. */
  import { sceneClock } from '../../lib/newsScene.svelte.js';
  import ScoutMark from './ScoutMark.svelte';

  let { calm = false } = $props();

  const clock = sceneClock(
    [
      [400, 'download'],
      [1200, 'press'],
      [220, 'file'],
      [1100, 'install'],
      [850, 'drop'],
      [400, 'listed'],
      [650, 'enabled'],
      [1100, 'plan'],
      [650, 'claude'],
      [1200, 'chatgpt'],
      [1200, 'chosen'],
      [500, 'hello'],
      [5200, 'end'],
    ],
    () => calm
  );
  const { on, during } = clock;
</script>

{#key clock.turn}
  <div class="take table" class:leaving={clock.leaving}>
    <div class="steps">
      <section class:now={during('download', 'install')} class:was={on('install')}>
        <h4><b>1</b>Download it</h4>
        <p class="under">One small file</p>
        <div class="site">
          <div class="bar"><i></i><i></i><i></i>osintmethat.com/azimut</div>
          <h5>Scout</h5>
          <p>The assistant for Azimut.</p>
          <span class="get" class:hit={during('press', 'file')}>Download Scout</span>
        </div>
      </section>
      <section class:now={during('install', 'plan')} class:was={on('plan')}>
        <h4><b>2</b>Install it</h4>
        <p class="under">Settings › Plugins</p>
        <div class="settings">
          <strong>Plugins</strong>
          <small>A plugin adds to Azimut on this computer.</small>
          <span class="install" class:hit={during('drop', 'enabled')}>Install a plugin…</span>
          <div class="listed" class:on={on('listed')}>
            <ScoutMark />
            <span>Scout<small>Talk about the open case</small></span>
            <i class:on={on('enabled')}></i>
          </div>
        </div>
      </section>
      <section class:now={during('plan', 'hello')} class:was={on('hello')}>
        <h4><b>3</b>Use your subscription</h4>
        <p class="under">No key to copy</p>
        <div class="plan" class:on={during('claude', 'chatgpt') || on('chosen')}><span>Claude<small>through Claude Code</small></span><i></i></div>
        <p class="or">or</p>
        <div class="plan" class:on={during('chatgpt', 'chosen')}><span>ChatGPT<small>through Codex</small></span><i></i></div>
        <div class="hello" class:on={on('hello')}><ScoutMark size={32} /><span>Ready. What are we looking at?</span></div>
      </section>
    </div>
    <div class="file" class:on={during('file', 'drop')} class:carried={on('install')}><b>ZIP</b>scout.azimut-plugin.zip</div>
  </div>
{/key}

<style>
  .table {
    background: radial-gradient(1100px 480px at 50% -10%, #2c2618, #121315 62%);
  }
  .steps {
    position: absolute;
    inset: 34px 32px 50px;
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 20px;
  }
  section {
    padding: 18px;
    overflow: hidden;
    border-radius: 15px;
    border: 1px solid rgba(255, 255, 255, 0.1);
    background: #1c1d1f;
    opacity: 0.42;
    transform: scale(0.965);
    transition:
      opacity 0.6s var(--ease),
      transform 0.6s var(--ease),
      border-color 0.6s var(--ease),
      box-shadow 0.6s var(--ease);
  }
  .was {
    opacity: 0.9;
    transform: none;
  }
  .now {
    opacity: 1;
    transform: none;
    border-color: color-mix(in srgb, var(--accent) 75%, transparent);
    box-shadow:
      0 20px 60px rgba(0, 0, 0, 0.5),
      0 0 0 4px color-mix(in srgb, var(--accent) 10%, transparent);
  }
  h4 {
    display: flex;
    align-items: center;
    gap: 11px;
    margin: 0;
    font-size: 17px;
    font-weight: 700;
  }
  h4 b {
    display: grid;
    place-items: center;
    width: 29px;
    height: 29px;
    border-radius: 50%;
    background: var(--accent);
    color: var(--accent-text);
    font-size: 15px;
    font-weight: 800;
  }
  p {
    margin: 0;
  }
  .under {
    margin: 4px 0 16px 40px;
    font-size: 13px;
    color: #b4b4b0;
  }
  .site,
  .settings {
    height: 252px;
    overflow: hidden;
    border-radius: 10px;
  }
  .site {
    background: #f3f1ec;
    color: #1f1e1b;
  }
  .bar {
    display: flex;
    align-items: center;
    gap: 4px;
    padding: 7px 11px;
    background: #dcd9d2;
    color: #55534d;
    font-size: 11px;
  }
  .bar i {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #a9a69e;
  }
  .bar i:nth-child(3) {
    margin-right: 6px;
  }
  .site h5 {
    margin: 30px 20px 4px;
    font: 700 30px/1.15 Georgia, serif;
  }
  .site p {
    margin: 0 20px;
    font-size: 13.5px;
    color: #5c5a54;
  }
  .get {
    display: inline-block;
    margin: 20px;
    padding: 8px 15px;
    border-radius: 7px;
    background: #1f1e1b;
    color: #fff;
    font-size: 13px;
    font-weight: 600;
    transition: transform 0.15s;
  }
  .get.hit {
    transform: scale(0.94);
    background: #b1740f;
  }
  .settings {
    padding: 16px;
    border: 1px solid rgba(255, 255, 255, 0.12);
    background: #141414;
  }
  .settings strong {
    font-size: 13.5px;
  }
  small {
    display: block;
    font-size: 11.5px;
    line-height: 1.35;
    color: #8f8f8b;
  }
  .install {
    display: inline-block;
    margin: 12px 0;
    padding: 6px 12px;
    border-radius: 7px;
    border: 1px solid rgba(255, 255, 255, 0.22);
    background: #262626;
    font-size: 12.5px;
    font-weight: 600;
    transition: all 0.2s;
  }
  .install.hit {
    border-color: var(--accent);
    color: var(--accent);
    box-shadow: 0 0 0 4px color-mix(in srgb, var(--accent) 14%, transparent);
  }
  .listed,
  .hello {
    display: flex;
    align-items: center;
    gap: 10px;
    font-size: 13px;
    opacity: 0;
    transform: translateY(8px);
    transition:
      opacity 0.45s var(--ease),
      transform 0.45s var(--ease);
  }
  .listed.on,
  .hello.on {
    opacity: 1;
    transform: none;
  }
  .listed {
    padding: 9px 11px;
    border-radius: 9px;
    border: 1px solid rgba(255, 255, 255, 0.12);
    font-weight: 600;
  }
  .listed small {
    font-weight: 400;
  }
  .listed > i {
    position: relative;
    width: 36px;
    height: 21px;
    margin-left: auto;
    border-radius: 99px;
    background: #444;
    transition: background 0.3s;
  }
  .listed > i::after {
    content: '';
    position: absolute;
    left: 3px;
    top: 3px;
    width: 15px;
    height: 15px;
    border-radius: 50%;
    background: #fff;
    transition: transform 0.3s;
  }
  .listed > i.on {
    background: var(--accent);
  }
  .listed > i.on::after {
    transform: translateX(15px);
  }
  .plan {
    display: flex;
    align-items: center;
    padding: 13px 15px;
    border-radius: 10px;
    border: 1px solid rgba(255, 255, 255, 0.12);
    background: #141414;
    font-size: 15px;
    transition: all 0.4s;
  }
  .plan i {
    width: 19px;
    height: 19px;
    margin-left: auto;
    border-radius: 50%;
    border: 2px solid #555;
    transition: all 0.3s;
  }
  .plan.on {
    border-color: color-mix(in srgb, var(--accent) 80%, transparent);
    background: color-mix(in srgb, var(--accent) 8%, #141414);
  }
  .plan.on i {
    border: 6px solid var(--accent);
  }
  .or {
    padding: 5px 0;
    text-align: center;
    font-size: 12px;
    color: #8f8f8b;
  }
  .hello {
    margin-top: 14px;
  }
  .hello span {
    padding: 8px 12px;
    border-radius: 12px 12px 12px 3px;
    background: #303030;
  }
  .file {
    position: absolute;
    z-index: 20;
    left: 92px;
    top: 232px;
    display: flex;
    align-items: center;
    gap: 9px;
    padding: 9px 13px;
    border-radius: 9px;
    background: #fff;
    color: #222;
    font-size: 12.5px;
    font-weight: 600;
    box-shadow: 0 14px 36px rgba(0, 0, 0, 0.55);
    opacity: 0;
    transform: scale(0.6);
    transition:
      transform 0.9s cubic-bezier(0.5, 0, 0.2, 1),
      opacity 0.3s;
  }
  .file.on {
    opacity: 1;
    transform: translate(0, 30px);
  }
  .file.carried {
    transform: translate(299px, -42px);
  }
  .file b {
    padding: 3px 5px;
    border-radius: 4px;
    background: #e8a33d;
    font-size: 9.5px;
    line-height: 1.2;
    font-weight: 800;
  }
</style>
