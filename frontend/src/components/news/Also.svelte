<script>
  /**
   * What's new's last page as a scene: three smaller changes, each with a figure that moves
   * (`page.cards`, `figure` naming one below), then the tip.
   */
  import Icon from '../Icon.svelte';
  import { newsPicture } from '../../lib/newsReel.js';
  import { KOFI_PITCH, KOFI_URL } from '../../lib/support.js';

  let { page } = $props();
</script>

<div class="also">
  {#each page.cards ?? [] as card (card.title)}
    <div class="tile">
      <div class="figure" aria-hidden="true">
        {#if card.figure === 'travel'}
          <div class="window" style:background="url({newsPicture('boneyard-map')}) 58% 50% / 1500px"></div>
          <div class="window" style:background="url({newsPicture('boneyard-map')}) 58% 50% / 1500px"></div>
          <span class="way"><i class="pin"></i></span>
        {:else if card.figure === 'find'}
          <p>
            Two arched <mark>shelters</mark>, as on the photo. South of the <mark>shelters</mark>, the long road. Beside the
            <mark>shelters</mark>, small aircraft.
          </p>
        {:else if card.figure === 'ends'}
          <svg viewBox="0 0 250 150" fill="none" stroke-width="5" stroke-linecap="round" stroke-linejoin="round">
            <g stroke="#e8a33d"><path d="M22 26H214" /><circle cx="22" cy="26" r="8" fill="#e8a33d" stroke="none" /><path d="M200 13l18 13-18 13" /></g>
            <g stroke="#56c7e8"><path d="M22 74H206" /><path d="M22 60V88" /><path d="M226 74 204 62v24Z" fill="#56c7e8" /></g>
            <g stroke="#ff9278"><path d="M26 126C80 84 150 168 212 116" /><path d="M226 104l-22 4 12 16Z" fill="#ff9278" /></g>
          </svg>
        {/if}
      </div>
      <b>{card.title}</b>
      <span>{card.text}</span>
    </div>
  {/each}
  {#if page.kofi && KOFI_URL}
    <div class="kofi">
      <span class="heart"><Icon name="heart" size={26} /></span>
      <span><b>{KOFI_PITCH.title}</b><span>{KOFI_PITCH.line}</span></span>
      <a href={KOFI_URL} target="_blank" rel="noreferrer">Tip on Ko-fi</a>
    </div>
  {/if}
</div>

<style>
  .also {
    position: absolute;
    inset: 0;
    display: grid;
    grid-template-columns: 1.25fr 1fr 1fr;
    grid-template-rows: 1fr auto;
    gap: 16px;
    padding: 30px 32px 24px;
    background: radial-gradient(900px 420px at 80% 0, #2b1a18, #121315 65%);
  }
  .tile {
    display: flex;
    flex-direction: column;
    padding: 18px;
    overflow: hidden;
    border-radius: 15px;
    border: 1px solid rgba(255, 255, 255, 0.1);
    background: #1c1d1f;
  }
  .figure {
    position: relative;
    flex: 1;
    min-height: 0;
  }
  b {
    font-size: 16.5px;
  }
  .tile > span,
  .kofi span span {
    display: block;
    font-size: 13px;
    color: #b4b4b0;
  }
  .window {
    position: absolute;
    top: 18px;
    width: 44%;
    height: 104px;
    border-radius: 9px;
    border: 1px solid rgba(255, 255, 255, 0.12);
    box-shadow: 0 10px 26px rgba(0, 0, 0, 0.4);
  }
  .window:nth-child(2) {
    right: 0;
  }
  /* as wide as the figure, so its steps are shares of it */
  .way {
    position: absolute;
    inset: 0;
    transform: translate(19%, 56px);
    animation: travel 3.4s var(--ease) infinite;
  }
  .pin {
    position: absolute;
    left: 0;
    top: 0;
    width: 17px;
    height: 17px;
    border-radius: 50% 50% 50% 0;
    border: 3px solid #191409;
    background: var(--accent);
    transform: rotate(-45deg);
  }
  .figure p {
    margin: 0;
    font: 15px/1.9 Georgia, serif;
    color: #cfccc4;
  }
  mark {
    padding: 1px 3px;
    border-radius: 3px;
    background: color-mix(in srgb, var(--accent) 28%, transparent);
    color: #fff;
    animation: found 3.3s infinite;
  }
  mark:nth-of-type(2) {
    animation-delay: 1.1s;
  }
  mark:nth-of-type(3) {
    animation-delay: 2.2s;
  }
  svg {
    display: block;
    height: 150px;
    max-width: 100%;
  }
  .kofi {
    grid-column: 1 / -1;
    display: flex;
    align-items: center;
    gap: 15px;
    padding: 14px 18px;
    border-radius: 15px;
    border: 1px solid rgba(255, 110, 97, 0.4);
    background: linear-gradient(100deg, #4a2320, #2b1b19);
  }
  .kofi span span {
    color: #dcbfb9;
  }
  .heart {
    display: grid;
    color: #ff6e61;
  }
  .heart :global(svg) {
    fill: currentColor;
  }
  a {
    margin-left: auto;
    padding: 9px 18px;
    border-radius: 99px;
    background: #ff6e61;
    color: #2a0f0c;
    font-weight: 700;
    white-space: nowrap;
    text-decoration: none;
  }
  a:hover {
    filter: brightness(1.08);
  }
  @keyframes travel {
    0%,
    15% {
      transform: translate(19%, 56px);
    }
    55% {
      transform: translate(47%, 2px);
    }
    85%,
    100% {
      transform: translate(78%, 56px);
    }
  }
  @keyframes found {
    0%,
    30% {
      background: var(--accent);
      color: var(--accent-text);
    }
    36%,
    100% {
      background: color-mix(in srgb, var(--accent) 28%, transparent);
      color: #fff;
    }
  }
</style>
