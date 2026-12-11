<script>
  /**
   * How the photo was taken, in one row under the plan, since it is what lays the photo's strokes on it.
   * The camera, as the analyst knows it: a phone, Street View or a dashcam (higher, a wide lens), a roof, a
   * drone with its height typed, or a height unknown. Then the lens: Find's zoom words, the file's own, or
   * the lens the search read once the analyst took it; with none, the search tries lenses (its reading shows
   * on the spots, to take or leave), unless told not to, every bearing then loose.
   *
   * What the search read at the best place (`fitted`) is offered in a line with Use it. A picture that
   * looks like Street View (named so, or as wide as a browser's view) is offered Street View with the rule
   * said, never switched to it unasked.
   */
  import Seg from './Seg.svelte';
  import Icon from '../../components/Icon.svelte';
  import { EYES, eyeFor, fittedEyeText, fittedLensText } from '../../lib/landmarks/draw.js';
  import { EYE_LIMITS } from '../../lib/landmarks/sketch/ground.js';
  import { HEIGHT_TRIES, LENS_TRIES, zoomWord } from '../../lib/landmarks/clues.js';
  import { toggleZoom, ZOOMS } from '../../lib/horizon/hints.js';

  let {
    /** The search (state.svelte.js). */
    search,
  } = $props();

  /** The lens the file says, or the one the search read and the analyst took, as its chip reads. */
  const fileChip = $derived.by(() => {
    const said = search.fileLens;
    if (!said) return null;
    const degrees = Math.round(said.fov);
    return said.projection === 'panorama'
      ? { id: 'file', label: `Panorama · ${degrees}°`, title: `A panorama Azimut stitched, ${degrees}° across` }
      : { id: 'file', label: `File · ${degrees}°`, title: `The lens the file says, ${degrees}° across` };
  });
  const readChip = $derived(search.lens.read ? { id: 'read', label: `Read · ${search.lens.read}°`, title: `The lens the search read, about ${search.lens.read}° across` } : null);
  const lenses = $derived([
    ...(fileChip ? [fileChip] : []),
    ...(readChip ? [readChip] : []),
    ...ZOOMS.map((word) => ({ id: word.id, label: word.label, title: word.title })),
  ]);
  const lensOn = (id) => (id === 'file' ? search.lens.file : id === 'read' ? !search.lens.file && Boolean(search.lens.read) : !search.lens.file && !search.lens.read && search.lens.zoom.includes(id));
  function pickLens(id) {
    if (id === 'file') search.setLens({ file: !search.lens.file });
    // the read lens let go: back to trying lenses, where it came from
    else if (id === 'read') search.setLens({ search: true });
    else search.setLens({ zoom: toggleZoom(search.lens.file || search.lens.read ? [] : search.lens.zoom, id) });
  }

  const eyeUnknown = $derived(search.camera.eye === 'unknown');
  /** What the search read, offered while it differs from what is said. */
  const fitted = $derived(search.fitted);
  // offered here only when the best place stands alone and its lens fits clearly better than another: tied,
  // its reading is one of many (each spot card says its own, and where it comes from)
  const standsAlone = $derived(!search.bestTied && !fitted?.tied);
  const lensOffer = $derived(standsAlone && fitted?.fov_deg && (search.lens.file || search.lens.read !== fitted.fov_deg) ? fittedLensText(fitted) : '');
  const eyeOffer = $derived.by(() => {
    if (!standsAlone || !fitted?.eye_height_m) return '';
    const as = eyeFor(fitted.eye_height_m);
    const same = as.eye === search.camera.eye && (as.metres === null || Math.abs(as.metres - search.camera.eye_height_m) < 0.05);
    return same ? '' : fittedEyeText(fitted);
  });
  /** What the search tries while the lens or the height is unknown, in plain words; nothing once both are said. */
  const lensLine = `Lens unknown: the search tries ${LENS_TRIES[0]}°–${LENS_TRIES.at(-1)}°, a phone's ${zoomWord(LENS_TRIES[0])} to ${zoomWord(LENS_TRIES.at(-1))}.`;
  const heightLine = `Height unknown: the search tries ${HEIGHT_TRIES.slice(0, -1).join(', ')} and ${HEIGHT_TRIES.at(-1)} m.`;
  const tries = $derived(
    [!search.lensKnown ? (search.lens.search ? lensLine : 'Lens unknown: every bearing is loose.') : '', eyeUnknown ? heightLine : ''].filter(Boolean).join(' ')
  );

  const EYE_HEIGHT = { standing: '1.6 m', vehicle: '2.5 m, wide', roof: '8 m' };
  /** The range the search tries, in degrees and in a phone's words, from the engine's own tries. */
  const triesTitle = `Tries ${LENS_TRIES[0]}°–${LENS_TRIES.at(-1)}°, a phone's ${zoomWord(LENS_TRIES[0])} to ${zoomWord(LENS_TRIES.at(-1))}: each spot says the one that fits there`;
</script>

<div class="lm-camera" role="group" aria-label="How the photo was taken">
  <div class="lm-camera-line">
    <label class="lm-camera-eye">
      <span class="lm-camera-name">Camera</span>
      <select class="select" value={search.camera.eye} onchange={(event) => search.setEye(event.currentTarget.value)} aria-label="The camera, and how high it stood" title={EYES.find((eye) => eye.id === search.camera.eye)?.title}>
        {#each EYES as eye (eye.id)}
          <option value={eye.id}>{eye.label}{EYE_HEIGHT[eye.id] ? ` · ${EYE_HEIGHT[eye.id]}` : ''}</option>
        {/each}
      </select>
    </label>
    {#if search.camera.eye === 'drone'}
      <label class="lm-camera-height" title="The drone’s height above the ground">
        <input
          class="input mono"
          type="number"
          min="1"
          max={EYE_LIMITS[1]}
          step="5"
          value={search.camera.eye_height_m}
          onchange={(event) => search.setEye('drone', Number(event.currentTarget.value))}
          aria-label="Drone height in metres"
        />m
      </label>
    {/if}
    <span class="lm-camera-gap"></span>
    <span class="lm-camera-name">Lens</span>
    <Seg label="The lens" size="sm" options={lenses} on={lensOn} onpick={pickLens} />
  </div>
  {#if tries || !search.lensKnown}
    <!-- what no lens costs, or what the search tries, with the press that lets it try, on one line -->
    <p class="lm-camera-tries">
      <span>{tries}</span>
      {#if !search.lensKnown}
        <button
          type="button"
          class="lm-camera-try"
          class:on={search.lens.search}
          aria-pressed={search.lens.search}
          onclick={() => search.setLens({ search: !search.lens.search })}
          title={search.lens.search ? 'Stop trying lenses, every bearing then loose' : triesTitle}
        >Try lenses</button>
      {/if}
    </p>
  {/if}
  {#if search.streetLike}
    <p class="lm-camera-offer" role="note">
      <span>Looks like Street View: <span class="lm-camera-why">{search.streetLike}.</span></span>
      <button type="button" class="lm-camera-use" onclick={() => search.setEye('vehicle')} title="2.5 m up, a wide lens">Use Street View</button>
      <button type="button" class="lm-camera-x" onclick={() => search.notStreet()} title="It is not" aria-label="Not Street View"><Icon name="x" size={11} /></button>
    </p>
  {/if}
  {#if lensOffer || eyeOffer}
    <p class="lm-camera-offer read" role="note">
      <span>{[lensOffer, eyeOffer].filter(Boolean).join(' · ')}</span>
      <button type="button" class="lm-camera-use" onclick={() => search.useFitted(fitted)} title="Take what the search read as said">Use it</button>
    </p>
  {/if}
</div>

<style>
  .lm-camera {
    container-type: inline-size;
    display: grid;
    flex: none;
    gap: 4px;
    padding: 6px 10px;
    border-top: 1px solid var(--border);
    background: var(--bg-1);
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .lm-camera-line {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 8px;
  }
  .lm-camera-name {
    color: var(--text-3);
  }
  .lm-camera-gap {
    flex: 1;
  }
  .lm-camera-eye,
  .lm-camera-height {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .lm-camera-eye select {
    height: 26px;
    padding: 0 24px 0 8px;
    font-size: var(--fs-xs);
  }
  .lm-camera-height input {
    width: 58px;
    height: 26px;
    padding: 0 6px;
    font-size: var(--fs-xs);
  }
  .lm-camera-try {
    height: 24px;
    padding: 0 8px;
    border: 1px solid var(--border);
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-2);
    font: inherit;
    cursor: pointer;
  }
  .lm-camera-try:hover {
    border-color: var(--border-strong);
    color: var(--text-1);
  }
  .lm-camera-try.on {
    border-color: color-mix(in srgb, var(--accent) 55%, var(--border));
    color: var(--text-1);
  }
  .lm-camera-tries {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px 8px;
    margin: 0;
    color: var(--text-3);
  }
  .lm-camera-offer {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px 8px;
    margin: 0;
    color: var(--text-1);
  }
  .lm-camera-why {
    color: var(--text-2);
  }
  .lm-camera-use {
    height: 22px;
    padding: 0 8px;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-1);
    font: inherit;
    cursor: pointer;
  }
  .lm-camera-use:hover {
    border-color: var(--text-2);
  }
  .lm-camera-x {
    display: grid;
    place-items: center;
    width: 20px;
    height: 20px;
    border: none;
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-3);
    cursor: pointer;
  }
  .lm-camera-x:hover {
    color: var(--text-1);
  }
</style>
