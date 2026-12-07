<script>
  /**
   * How the photo was taken, in one row under the plan, since it is what lays the photo's strokes on it:
   * the lens in Find's zoom words (or the file's own, or a stitched panorama's span), none ticked for any
   * lens, and where the eye stood, a drone's height typed. With no lens ticked, the row says what that
   * costs each point.
   */
  import Seg from './Seg.svelte';
  import { EYES } from '../../lib/landmarks/draw.js';
  import { noLensText } from '../../lib/landmarks/coach.js';
  import { toggleZoom, ZOOMS } from '../../lib/horizon/hints.js';

  let {
    /** The search (state.svelte.js). */
    search,
  } = $props();

  /** The lens the file says, as its chip reads: a stitched panorama's span, or a focal's degrees. */
  const fileChip = $derived.by(() => {
    const said = search.fileLens;
    if (!said) return null;
    const degrees = Math.round(said.fov);
    return said.projection === 'panorama'
      ? { id: 'file', label: `Panorama · ${degrees}°`, title: `A panorama Azimut stitched, ${degrees}° across` }
      : { id: 'file', label: `File · ${degrees}°`, title: `The lens the file says, ${degrees}° across` };
  });
  const lenses = $derived([...(fileChip ? [fileChip] : []), ...ZOOMS.map((word) => ({ id: word.id, label: word.label, title: word.title }))]);
  const lensOn = (id) => (id === 'file' ? search.lens.file : !search.lens.file && search.lens.zoom.includes(id));
  function pickLens(id) {
    if (id === 'file') search.setLens({ zoom: [], file: !search.lens.file });
    else search.setLens({ zoom: toggleZoom(search.lens.file ? [] : search.lens.zoom, id), file: false });
  }

  /** With no lens ticked, what it costs each point on the photo: the store's figure, the coach's too. */
  const noLens = $derived(!search.lens.file && !search.lens.zoom.length);
  const cost = $derived(search.lensCost);

  const EYE_HEIGHT = { standing: '1.6 m', vehicle: '2.5 m', roof: '8 m' };
</script>

<div class="lm-camera" role="group" aria-label="How the photo was taken">
  <span class="lm-camera-name">Lens</span>
  <Seg label="The lens" size="sm" options={lenses} on={lensOn} onpick={pickLens} />
  {#if noLens}
    <span class="lm-camera-cost" role="note" title={noLensText(cost)}>±{cost}°<span class="lm-camera-long">{' on each point. Most phones: ×1.'}</span></span>
  {/if}
  <span class="lm-camera-gap"></span>
  <label class="lm-camera-eye">
    <span class="lm-camera-name lm-camera-eye-name">Eye</span>
    <select class="select" value={search.camera.eye} onchange={(event) => search.setEye(event.currentTarget.value)} aria-label="Where the eye stood" title={EYES.find((eye) => eye.id === search.camera.eye)?.title}>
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
        max="500"
        step="5"
        value={search.camera.eye_height_m}
        onchange={(event) => search.setEye('drone', Number(event.currentTarget.value))}
        aria-label="Drone height in metres"
      />m
    </label>
  {/if}
</div>

<style>
  .lm-camera {
    container-type: inline-size;
    display: flex;
    flex: none;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 8px;
    padding: 6px 10px;
    border-top: 1px solid var(--border);
    background: var(--bg-1);
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .lm-camera-name {
    color: var(--text-3);
  }
  .lm-camera-gap {
    flex: 1;
  }
  /* no lens ticked: what it costs, said quietly in the warning colour */
  .lm-camera-cost {
    color: var(--warn);
    white-space: nowrap;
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
  /* a narrow column: the words the controls say themselves go */
  @container (max-width: 470px) {
    .lm-camera-long,
    .lm-camera-eye-name {
      display: none;
    }
  }
  .lm-camera-height input {
    width: 58px;
    height: 26px;
    padding: 0 6px;
    font-size: var(--fs-xs);
  }
</style>
