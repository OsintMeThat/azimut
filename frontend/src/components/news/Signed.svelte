<script>
  /** A proof's watermark: the words are typed, repeat over the whole page, and outlive a crop. */
  import { sceneClock } from '../../lib/newsScene.svelte.js';
  import { newsPicture } from '../../lib/newsReel.js';
  import Typed from './Typed.svelte';

  let { calm = false } = $props();

  const WORDS = '@your_handle';
  const LINES = Array.from({ length: 13 }, (_, i) => i);
  const clock = sceneClock(
    [
      [600, 'typing'],
      [WORDS.length * 70 + 450, 'laid'],
      [1900, 'read'],
      [80, 'crop'],
      [1700, 'cropped'],
      [1000, 'still'],
      [4400, 'end'],
    ],
    () => calm
  );
  const { on, during } = clock;
</script>

{#key clock.turn}
  <div class="take" class:leaving={clock.leaving}>
    <div class="proof" class:near={on('cropped')}>
      <div style:background="url({newsPicture('boneyard-photo')}) 50% 50% / cover"></div>
      <!-- the same ground, cut from the map -->
      <div style:background="url({newsPicture('boneyard-map')}) -811px -239px / 1744px"></div>
      <div class="marks" class:on={on('laid')}>
        {#each LINES as i (i)}
          <span style:margin-left="{i % 2 ? -120 : 0}px" style:transition-delay="{i * 55}ms">{`${WORDS} `.repeat(12)}</span>
        {/each}
      </div>
    </div>
    <div class="crop" class:on={during('read', 'cropped')} class:cut={on('crop')}><i></i><i></i><i></i><i></i></div>
    <div class="words" class:gone={on('read')}>
      <small>Your words, or your logo</small>
      {#if on('typing')}<Typed text={WORDS} every={70} {calm} />{:else}&nbsp;{/if}
    </div>
    <div class="caption" class:on={on('still')} style="left: 30px; top: 26px">Cropped, and still signed</div>
  </div>
{/key}

<style>
  .proof {
    position: absolute;
    inset: 0;
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 6px;
    transform-origin: 9% 60%;
    transition: transform 1.3s cubic-bezier(0.6, 0, 0.2, 1);
  }
  .near {
    transform: scale(2.3);
  }
  .marks {
    position: absolute;
    inset: -160px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    transform: rotate(-27deg);
    color: #fff;
    font-size: 23px;
    font-weight: 800;
    word-spacing: 62px;
    white-space: nowrap;
    text-shadow: 0 1px 3px rgba(0, 0, 0, 0.35);
  }
  .marks span {
    opacity: 0;
    transform: translateX(-60px);
    transition:
      opacity 0.5s,
      transform 0.8s var(--ease);
  }
  .marks.on span {
    opacity: 0.44;
    transform: none;
  }
  .crop {
    position: absolute;
    z-index: 9;
    left: 0;
    top: 0;
    width: 100%;
    height: 100%;
    opacity: 0;
    box-shadow: 0 0 0 2000px rgba(5, 7, 10, 0);
    transition:
      left 1.1s cubic-bezier(0.6, 0, 0.2, 1),
      top 1.1s cubic-bezier(0.6, 0, 0.2, 1),
      width 1.1s cubic-bezier(0.6, 0, 0.2, 1),
      height 1.1s cubic-bezier(0.6, 0, 0.2, 1),
      box-shadow 0.8s,
      opacity 0.4s;
  }
  .crop.on {
    opacity: 1;
    box-shadow: 0 0 0 2000px rgba(5, 7, 10, 0.72);
  }
  .crop.cut {
    left: 105px;
    top: 173px;
    width: 330px;
    height: 164px;
  }
  .crop i {
    position: absolute;
    width: 26px;
    height: 26px;
    border: solid #fff;
    border-width: 4px 0 0 4px;
  }
  .crop i:nth-child(1) {
    left: -4px;
    top: -4px;
  }
  .crop i:nth-child(2) {
    right: -4px;
    top: -4px;
    transform: rotate(90deg);
  }
  .crop i:nth-child(3) {
    right: -4px;
    bottom: -4px;
    transform: rotate(180deg);
  }
  .crop i:nth-child(4) {
    left: -4px;
    bottom: -4px;
    transform: rotate(-90deg);
  }
  .words {
    position: absolute;
    z-index: 12;
    left: 50%;
    top: 28px;
    min-width: 250px;
    padding: 12px 18px;
    translate: -50% 0;
    border-radius: 12px;
    border: 1px solid color-mix(in srgb, var(--accent) 80%, transparent);
    background: rgba(18, 18, 18, 0.92);
    font-size: 19px;
    font-weight: 700;
    box-shadow: 0 16px 46px rgba(0, 0, 0, 0.6);
    transition: opacity 0.4s;
  }
  .words.gone {
    opacity: 0;
  }
  small {
    display: block;
    font-size: 11.5px;
    font-weight: 500;
    color: #8f8f8b;
  }
</style>
