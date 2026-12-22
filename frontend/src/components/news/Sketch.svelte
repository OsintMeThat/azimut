<script>
  /**
   * Landmarks from a sketch: what a photo shows is traced, the same three things are drawn
   * as seen from above, and the drawing is tried over the map until all three fit.
   */
  import { centred, sceneClock } from '../../lib/newsScene.svelte.js';
  import { newsPicture } from '../../lib/newsReel.js';

  let { calm = false } = $props();

  const clock = sceneClock(
    [
      [500, 'road'],
      [650, 'rows'],
      [650, 'shelter'],
      [1100, 'drawn'],
      [2000, 'try1'],
      [1200, 'score1'],
      [650, 'try2'],
      [1200, 'score2'],
      [650, 'fits'],
      [1150, 'found'],
      [5000, 'end'],
    ],
    () => calm
  );
  const { on, during } = clock;

  /** Where the drawing lies on the map, from the first time it shows to where it fits. */
  const laid = $derived.by(() => {
    if (on('fits')) return 'none';
    if (on('try2')) return 'translate(-300px, 130px) rotate(-78deg) scale(0.76)';
    if (on('try1')) return 'translate(-420px, -150px) rotate(64deg) scale(0.72)';
    if (on('drawn')) return 'translate(-210px, -85px) rotate(-14deg) scale(1.05)';
    return 'translate(-760px, 0) rotate(-22deg) scale(0.6)';
  });
</script>

{#key clock.turn}
  <div class="take" class:leaving={clock.leaving}>
    <div class="ground" style:transform={on('found') ? centred(1235, 520, 0.66, 404) : centred(1010, 450, 0.62, 404)}>
      <img src={newsPicture('boneyard-map')} alt="" />
      <svg viewBox="0 0 2000 900">
        <g class="plan" class:on={on('drawn')} style:transform={laid}>
          <path d="M1560 487 968 226M1560 487 1104 862" stroke="#fff" stroke-opacity=".55" stroke-width="3" stroke-dasharray="9 9" />
          <path d="M840 484 1560 489" stroke="#fff" stroke-width="9" fill="none" stroke-linecap="round" />
          <rect x="1152" y="500" width="142" height="320" rx="7" fill="rgba(86,199,232,.26)" stroke="#56c7e8" stroke-width="6" />
          <rect x="980" y="272" width="42" height="76" rx="6" fill="rgba(255,146,120,.34)" stroke="#ff9278" stroke-width="6" />
          <circle cx="1560" cy="487" r="14" fill="#fff" stroke="#111" stroke-width="4" />
          <g font-size="23" font-weight="800" text-anchor="middle" stroke="#111" stroke-width="3">
            <circle cx="1430" cy="488" r="19" fill="#fff" />
            <circle cx="1223" cy="660" r="19" fill="#56c7e8" />
            <circle cx="948" cy="310" r="19" fill="#ff9278" />
            <g stroke="none" fill="#111">
              <text x="1430" y="496">1</text>
              <text x="1223" y="668">2</text>
              <text x="948" y="318">3</text>
            </g>
          </g>
        </g>
        <circle class="pop" class:on={on('found')} cx="1225" cy="535" r="352" fill="none" stroke="#e8a33d" stroke-width="6" />
      </svg>
    </div>

    <div class="score" class:on={during('score1', 'try2')} style="left: 470px; top: 300px">1 of 3</div>
    <div class="score" class:on={during('score2', 'fits')} style="left: 760px; top: 120px">2 of 3</div>
    <div class="score best" class:on={on('found')} style="left: 760px; top: 44px">Best fit · 3 of 3</div>

    <div class="half">
      <img src={newsPicture('boneyard-photo')} alt="" />
      <svg viewBox="0 0 404 456" fill="none">
        <path class="stroke" class:on={on('road')} pathLength="1" d="M224 44 231 137 238 228 243 319 238 404" stroke="#fff" stroke-width="6" stroke-linecap="round" />
        <path class="stroke" class:on={on('rows')} pathLength="1" d="M52 184H231L233 254H12Z" stroke="#56c7e8" stroke-width="4" fill="rgba(86,199,232,.22)" stroke-linejoin="round" />
        <rect class="stroke" class:on={on('shelter')} pathLength="1" x="298" y="118" width="56" height="38" rx="6" stroke="#ff9278" stroke-width="4" fill="rgba(255,146,120,.2)" />
      </svg>
    </div>

    <div class="caption" class:on={calm || during('road', 'drawn')} style="left: 22px; top: 22px"><b>1</b>What the photo shows</div>
    <div class="caption" class:on={!calm && during('drawn', 'try1')} style="left: 426px; top: 22px"><b>2</b>Drawn as seen from above</div>
    <div class="caption" class:on={!calm && during('try1', 'found')} style="left: 426px; top: 22px"><b>3</b>Tried all over the map</div>
  </div>
{/key}

<style>
  .plan {
    opacity: 0;
    transform-origin: 1220px 535px;
    transform-box: view-box;
    transition:
      transform 1.15s cubic-bezier(0.55, 0, 0.18, 1),
      opacity 0.4s;
  }
  .plan.on {
    opacity: 1;
  }
  .half {
    position: absolute;
    z-index: 5;
    left: 0;
    top: 0;
    bottom: 0;
    width: 404px;
    overflow: hidden;
    background: #0b0e12;
    box-shadow: 16px 0 50px rgba(0, 0, 0, 0.55);
  }
  .half img {
    position: absolute;
    left: -150px;
    height: 100%;
    max-width: none;
  }
  .half svg {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
  }
  .score {
    position: absolute;
    z-index: 12;
    padding: 5px 12px;
    border-radius: 9px;
    border: 1px solid rgba(255, 255, 255, 0.25);
    background: #2a2a2a;
    font-size: 14px;
    font-weight: 800;
    opacity: 0;
    transform: scale(0.7);
    transition:
      opacity 0.3s,
      transform 0.3s cubic-bezier(0.3, 1.6, 0.5, 1);
  }
  .score.on {
    opacity: 1;
    transform: none;
  }
  .best {
    padding: 8px 16px;
    border-color: transparent;
    background: var(--accent);
    color: var(--accent-text);
    font-size: 16px;
  }
</style>
