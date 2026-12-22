<script>
  /** The Notebook's library: loose notes fly to their shelves, then the whole opens as a website. */
  import { sceneClock } from '../../lib/newsScene.svelte.js';
  import { newsPicture } from '../../lib/newsReel.js';

  let { calm = false } = $props();

  /** Each note, its shelf and its place on it, in the order they are shelved. */
  const NOTES = [
    ['What the photo shows', 0, 0],
    ['The two shelters', 1, 0],
    ['Which way it looks', 0, 1],
    ['The shadows', 2, 0],
    ['The rows of transports', 1, 1],
    ['Aircraft gone since', 2, 1],
    ['Where the camera was', 0, 2],
    ['The long road', 1, 2],
  ];
  const SHELVES = [
    { name: 'The photo', colour: '#6ea8f0', picture: `url(${newsPicture('boneyard-photo')}) 50% 40% / cover` },
    // the rows of transports, cut from the map
    { name: 'The ground', colour: '#4fc58b', picture: `url(${newsPicture('boneyard-map')}) 67% 82% / 1300px` },
    { name: 'The date', colour: '#e8a33d', picture: `url(${newsPicture('boneyard-rows')}) 50% 40% / cover` },
  ];
  // the shelves' own sizes, so a note lands on its place without anything being measured
  const SHELF = 263.33;
  const placeOf = ([, shelf, row]) => `translate(${(37 + shelf * (SHELF + 18)).toFixed(1)}px, ${252 + row * 41}px)`;
  const looseOf = (i) => `translate(${i % 2 ? 620 : -20}px, ${440 + i * 8}px) rotate(${i % 2 ? 12 : -14}deg)`;

  const clock = sceneClock(
    [
      ...NOTES.map((_, i) => /** @type {[number, string]} */ ([i ? 330 : 600, `note${i}`])),
      [1800, 'site'],
      [5000, 'end'],
    ],
    () => calm
  );
  const { on } = clock;
</script>

{#key clock.turn}
  <div class="take table" class:leaving={clock.leaving}>
    <div class="library" class:site={on('site')}>
      <div class="bar"><i></i><i></i><i></i><span>The boneyard, from the air · opens offline</span></div>
      <div class="cover">
        <div class="wide" style:background="url({newsPicture('boneyard-transports')}) 50% 42% / cover"></div>
        <small>LIBRARY</small>
        <h4>The boneyard, from the air</h4>
        <p>How the photo was placed, for someone who reads it cold.</p>
      </div>
      <div class="shelves">
        {#each SHELVES as shelf (shelf.name)}
          <div class="shelf" style:--c={shelf.colour}>
            <div class="top" style:background={shelf.picture}><b>{shelf.name}</b></div>
            <i></i><i></i><i></i>
          </div>
        {/each}
      </div>
      <div class="notes">
        {#each NOTES as note, i (note[0])}
          <div class="paper" class:on={on(`note${i}`)} style:transform={on(`note${i}`) ? placeOf(note) : looseOf(i)}>{note[0]}</div>
        {/each}
      </div>
    </div>
  </div>
{/key}

<style>
  .table {
    background: linear-gradient(160deg, #241e16, #101113 55%);
  }
  .library {
    position: absolute;
    inset: 24px 60px 0;
    overflow: hidden;
    border-radius: 14px 14px 0 0;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-bottom: 0;
    background: #171717;
  }
  .bar {
    height: 0;
    display: flex;
    align-items: center;
    gap: 5px;
    padding: 0 14px;
    overflow: hidden;
    background: #dcd9d2;
    color: #55534d;
    font-size: 12px;
    transition: height 0.7s var(--ease);
  }
  .site .bar {
    height: 36px;
  }
  .bar i {
    width: 9px;
    height: 9px;
    border-radius: 50%;
    background: #a9a69e;
  }
  .bar span {
    margin-left: 8px;
  }
  .cover {
    position: relative;
    height: 150px;
    padding: 24px 30px;
    overflow: hidden;
  }
  .wide {
    position: absolute;
    inset: 0;
    filter: brightness(0.5);
    transition: filter 0.8s;
  }
  .site .wide {
    filter: brightness(0.62);
  }
  .cover > :not(.wide) {
    position: relative;
    margin: 0;
  }
  .cover small {
    color: var(--accent);
    font-size: 11.5px;
    font-weight: 700;
    letter-spacing: 0.1em;
  }
  .cover h4 {
    margin: 3px 0 2px;
    font: 700 33px/1.12 Georgia, serif;
    letter-spacing: -0.01em;
  }
  .cover p {
    font: 400 15px/1.4 Georgia, serif;
    color: #d6d3cb;
  }
  .shelves {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 18px;
    padding: 18px 26px;
  }
  .shelf {
    height: 232px;
    overflow: hidden;
    border-radius: 11px;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-top: 3px solid var(--c);
    background: #202020;
  }
  .top {
    height: 72px;
  }
  .top b {
    height: 100%;
    display: flex;
    align-items: flex-end;
    padding: 8px 13px;
    font: 700 19px/1.2 Georgia, serif;
    background: linear-gradient(transparent, rgba(0, 0, 0, 0.8));
  }
  .shelf i {
    display: block;
    height: 33px;
    margin: 8px 10px 0;
    border-radius: 7px;
    border: 1px dashed rgba(255, 255, 255, 0.12);
  }
  .notes {
    position: absolute;
    left: 0;
    top: 0;
    transition: transform 0.7s cubic-bezier(0.22, 0.8, 0.24, 1);
  }
  .site .notes {
    transform: translateY(36px);
  }
  .paper {
    position: absolute;
    left: 0;
    top: 0;
    width: 241px;
    height: 33px;
    display: flex;
    align-items: center;
    gap: 9px;
    padding: 0 12px;
    border-radius: 7px;
    background: #f3f0e8;
    color: #26241f;
    font-size: 13px;
    font-weight: 600;
    white-space: nowrap;
    box-shadow: 0 10px 28px rgba(0, 0, 0, 0.5);
    transition:
      transform 0.8s cubic-bezier(0.3, 0.7, 0.2, 1),
      background 0.4s ease 0.6s,
      color 0.4s ease 0.6s,
      box-shadow 0.4s ease 0.6s;
  }
  .paper::before {
    content: '';
    width: 11px;
    height: 13px;
    border-radius: 2px;
    border: 1.5px solid currentColor;
    opacity: 0.6;
  }
  .paper.on {
    background: #2b2b2b;
    color: #f3f3f1;
    box-shadow: none;
  }
</style>
