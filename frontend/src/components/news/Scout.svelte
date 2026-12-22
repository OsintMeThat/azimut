<script>
  /**
   * Scout at work: a photo lands on the map, its panel opens, a question is typed, and each
   * step it takes shows on the photo and on the ground at once, down to a proof to check.
   */
  import { centred, sceneClock } from '../../lib/newsScene.svelte.js';
  import { newsPicture } from '../../lib/newsReel.js';
  import ScoutMark from './ScoutMark.svelte';
  import Typed from './Typed.svelte';

  let { calm = false } = $props();

  const QUESTION = 'Is this the aircraft boneyard in Tucson? Check it on the map.';
  const clock = sceneClock(
    [
      [500, 'photo'],
      [1100, 'panel'],
      [700, 'typing'],
      [QUESTION.length * 26 + 450, 'asked'],
      [450, 'open'],
      [700, 'row'],
      [700, 'above'],
      [1700, 'ground'],
      [500, 'measure'],
      [700, 'size'],
      [400, 'shelter'],
      [700, 'said'],
      [1500, 'kept'],
      [5200, 'end'],
    ],
    () => calm
  );
  const { on, during } = clock;
</script>

{#key clock.turn}
  <div class="take" class:leaving={clock.leaving}>
    <div class="ground" style:transform={on('above') ? centred(1048, 532, 0.8, -400) : centred(1000, 450, 0.62)}>
      <img src={newsPicture('boneyard-map')} alt="" />
      <svg viewBox="0 0 2000 900">
        <path class="stroke" class:on={on('ground')} pathLength="1" d="M1148 496H1298V822H1148Z" stroke="#e8a33d" stroke-width="5" fill="rgba(232,163,61,.12)" stroke-linejoin="round" />
        <g class="pop" class:on={on('size')}>
          <rect x="1158" y="641" width="130" height="38" rx="19" fill="#111" stroke="#fff" stroke-opacity=".5" />
          <text x="1223" y="667" fill="#fff" font-size="21" font-weight="700" text-anchor="middle">≈ 620 m</text>
        </g>
        <rect class="stroke" class:on={on('shelter')} pathLength="1" x="976" y="266" width="50" height="88" rx="8" fill="rgba(86,199,232,.18)" stroke="#56c7e8" stroke-width="5" />
      </svg>
    </div>

    <div class="photo" class:on={on('photo')}>
      <img src={newsPicture('boneyard-photo')} alt="" />
      <svg viewBox="0 0 1500 1000" preserveAspectRatio="none">
        <path class="stroke" class:on={on('row')} pathLength="1" d="M440 402H835L838 556H352Z" stroke="#e8a33d" stroke-width="14" fill="rgba(232,163,61,.12)" stroke-linejoin="round" />
        <rect class="stroke" class:on={on('shelter')} pathLength="1" x="982" y="256" width="126" height="86" rx="12" fill="none" stroke="#56c7e8" stroke-width="13" />
      </svg>
    </div>

    <div class="bubble" class:on={on('photo')}><ScoutMark size={32} /></div>
    <div class="chat" class:on={on('panel')}>
      <div class="head">
        <ScoutMark />
        <span><b>Scout</b><small>on this case</small></span>
        <em>following</em>
      </div>
      <div class="talk">
        <p class="asked" class:on={on('asked')}>{QUESTION}</p>
        <p class="step" class:on={on('open')} class:done={on('above')}><i></i>Opened aerial_photo.jpg</p>
        <p class="step" class:on={on('above')} class:done={on('ground')}><i></i>Looked at the place from above</p>
        <p class="step" class:on={on('measure')} class:done={on('size')}><i></i>Measured the rows of transports</p>
        <p class="said" class:on={on('said')}>
          <b>It fits.</b> The two arched shelters, the long road and three rows of big transports stand where the photo has them.
          <b>The date is still open.</b>
        </p>
        <p class="kept" class:on={on('kept')}>Proof drafted, for you to check<span>Undo</span></p>
      </div>
      <div class="ask">
        <span>
          {#if during('typing', 'asked')}<Typed text={QUESTION} />{:else}<em>Ask about this case…</em>{/if}
        </span>
        <b><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5M6 11l6-6 6 6" /></svg></b>
      </div>
    </div>
  </div>
{/key}

<style>
  .photo {
    position: absolute;
    z-index: 4;
    left: 30px;
    bottom: 44px;
    width: 290px;
    border: 5px solid #f1efe9;
    border-radius: 10px;
    box-shadow: 0 18px 50px rgba(0, 0, 0, 0.55);
    opacity: 0;
    transform: translateY(40px) rotate(-7deg);
    transition:
      opacity 0.8s var(--ease),
      transform 0.8s var(--ease);
  }
  .photo.on {
    opacity: 1;
    transform: rotate(-2.6deg);
  }
  .photo img {
    display: block;
    width: 100%;
    border-radius: 5px;
  }
  .photo svg {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
  }
  .bubble {
    position: absolute;
    z-index: 6;
    right: 26px;
    bottom: 34px;
    width: 58px;
    height: 58px;
    display: grid;
    place-items: center;
    border-radius: 50%;
    border: 1px solid rgba(255, 255, 255, 0.2);
    background: #1d1d1d;
    box-shadow: 0 10px 34px rgba(0, 0, 0, 0.6);
    transform: scale(0);
    transition: transform 0.55s cubic-bezier(0.3, 1.6, 0.5, 1);
  }
  .bubble.on {
    transform: none;
  }
  .bubble.on::before {
    content: '';
    position: absolute;
    inset: -1px;
    border-radius: 50%;
    border: 2px solid var(--accent);
    animation: ring 1.6s ease-out infinite;
  }
  .chat {
    position: absolute;
    z-index: 7;
    right: 26px;
    top: 24px;
    width: 392px;
    height: 404px;
    display: flex;
    flex-direction: column;
    overflow: hidden;
    border-radius: 13px;
    border: 1px solid rgba(255, 255, 255, 0.16);
    background: #1a1a1a;
    box-shadow: 0 24px 70px rgba(0, 0, 0, 0.65);
    transform-origin: 92% 96%;
    transform: scale(0.06);
    opacity: 0;
    transition:
      transform 0.6s var(--ease),
      opacity 0.25s;
  }
  .chat.on {
    transform: none;
    opacity: 1;
  }
  .head {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 10px 14px;
    border-bottom: 1px solid rgba(255, 255, 255, 0.12);
  }
  .head b,
  .head small {
    display: block;
    line-height: 1.2;
  }
  .head small {
    font-size: 11.5px;
    color: #8f8f8b;
  }
  .head em {
    margin-left: auto;
    padding: 3px 9px;
    border-radius: 7px;
    border: 1px solid color-mix(in srgb, var(--accent) 70%, transparent);
    background: color-mix(in srgb, var(--accent) 13%, transparent);
    color: var(--accent);
    font-style: normal;
    font-size: 11px;
  }
  .talk {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 13px 14px;
    overflow: hidden;
    font-size: 13.5px;
  }
  .talk p {
    margin: 0;
    opacity: 0;
    transform: translateY(8px);
    transition:
      opacity 0.4s var(--ease),
      transform 0.4s var(--ease);
  }
  .talk p.on {
    opacity: 1;
    transform: none;
  }
  .talk .asked {
    align-self: flex-end;
    max-width: 86%;
    padding: 8px 12px;
    border-radius: 14px 14px 4px 14px;
    border: 1px solid color-mix(in srgb, var(--accent) 38%, transparent);
    background: color-mix(in srgb, var(--accent) 15%, #1a1a1a);
  }
  .step {
    position: relative;
    display: flex;
    align-items: center;
    gap: 9px;
    font-size: 12.5px;
    color: #b4b4b0;
  }
  /* the steps hang on a thread, as in its panel */
  .step + .step::before {
    content: '';
    position: absolute;
    left: 7.25px;
    bottom: calc(100% - 1px);
    width: 1.5px;
    height: 10px;
    background: rgba(255, 255, 255, 0.18);
  }
  .step i {
    position: relative;
    flex: none;
    width: 16px;
    height: 16px;
    border-radius: 50%;
    border: 2px solid var(--accent);
    border-right-color: transparent;
    animation: spin 0.8s linear infinite;
  }
  .step.done i {
    border: 0;
    background: rgba(92, 184, 122, 0.2);
    animation: none;
  }
  .step.done i::after {
    content: '';
    position: absolute;
    left: 5px;
    top: 2.5px;
    width: 4px;
    height: 8px;
    border: solid #6fcf8f;
    border-width: 0 2px 2px 0;
    transform: rotate(42deg);
  }
  .said b {
    color: #fff;
  }
  .kept {
    display: flex;
    align-items: center;
    padding: 7px 11px;
    border-radius: 9px;
    border: 1px solid color-mix(in srgb, var(--accent) 42%, transparent);
    background: color-mix(in srgb, var(--accent) 9%, transparent);
    font-size: 12.5px;
  }
  .kept span {
    margin-left: auto;
    padding: 1px 9px;
    border-radius: 6px;
    border: 1px solid rgba(255, 255, 255, 0.16);
    color: #b4b4b0;
  }
  .ask {
    display: flex;
    align-items: center;
    gap: 8px;
    min-height: 44px;
    margin: 0 12px 12px;
    padding: 7px 7px 7px 13px;
    border-radius: 15px;
    border: 1px solid rgba(255, 255, 255, 0.2);
    background: #242424;
    font-size: 13.5px;
  }
  .ask em {
    font-style: normal;
    color: #8f8f8b;
  }
  .ask b {
    flex: none;
    width: 28px;
    height: 28px;
    display: grid;
    place-items: center;
    margin-left: auto;
    border-radius: 50%;
    background: var(--accent);
    color: var(--accent-text);
    font-weight: 800;
  }
  @keyframes ring {
    from {
      opacity: 0.9;
    }
    to {
      opacity: 0;
      transform: scale(1.9);
    }
  }
  @keyframes spin {
    to {
      transform: rotate(1turn);
    }
  }
</style>
