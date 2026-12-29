<script>
  /**
   * The recap's picture, in the thread's column: the places on a map (`lib/recapMap.js`),
   * the same map with a picture of each scene round it, or the proofs sheet. The map takes
   * a few choices, each redrawn at once on a small preview of what goes out: its ground
   * (Satellite or Map), a dashed line joining the places in the video's order, and the
   * signature and the Azimut mark, as the analyst's default proof style has them. The
   * composer draws it whole and files it when the thread needs its picture
   * (`post/threadSheet.js` `makeRecapMap`), never on a choice.
   *
   * **Animated** posts the same map as a short video (`makeRecapAnimation`): made when the
   * thread needs it or on its own press, played here once made. While it is drawn it says
   * what it is at and takes a Stop; one that cannot be made says why, and the recap keeps
   * the picture.
   *
   * Local first: the preview is drawn on a plain ground until the analyst asks for the
   * map (`live`): Show the map, a pick of a map or of a ground. Its towns, its countries
   * and its footage are the app's and the case's own, so they need no press. Places too
   * close together for a map leave the sheet, and a line says so.
   */
  import Icon from '../../components/Icon.svelte';
  import { api } from '../../lib/api.js';
  import { myLogoUrl } from '../../lib/myLogo.js';
  import { defaultProofTemplate } from '../../lib/proofTemplates.js';
  import {
    BACKGROUNDS, BACKGROUND_NAMES, MOST_SCENES, hasAppTile, loadAppTile, mapKind, mapOptions, recapFit, recapMapPreview, recapPlaces,
    recapTowns, scenesFit,
  } from '../../lib/recapMap.js';
  import { footageLoader } from '../../lib/recap/footage.js';
  import { loadType } from '../../lib/recap/type.js';
  import { prefs, templatesState } from '../../lib/state.svelte.js';

  let {
    /** The case and the video of the thread, for its towns and its footage. */
    caseId = '',
    video = null,
    /** The places the thread posts (`videoThread.videoSlides`), null while read. */
    slides = null,
    /** What the recap carries: 'map' or 'sheet'. */
    recap = 'sheet',
    /** The map's choices (`recapMap.mapOptions`). */
    options = {},
    /** Whether the map's tiles may be asked for: the analyst pressed for the map. */
    live = false,
    /** `(kind)`: the recap carries `map`, the map with its `scenes`, or the `sheet`. */
    onrecap,
    /** `(patch)`: a choice changed. */
    onoptions,
    /** Ask for the map's tiles. */
    onlive,
    /** Whether the map goes as a video, the address of the one made for these choices, and why it could not be made. */
    animated = false,
    film = '',
    refused = '',
    /** What the video being made is at, `{ said, share }`, or null. */
    filming = null,
    /** `(on)`: the map goes animated, or still. */
    onanimated,
    /** Make the video now, and stop the one being made. */
    onmake,
    onstop,
    /** The preview's drawing, `lib/recapMap.js`'s by default. */
    preview = recapMapPreview,
    /** `(url)`: the small preview as drawn, null while the recap shows none; the thread's preview shows it too. */
    onpreview,
  } = $props();

  const places = $derived(recapPlaces(slides ?? []));
  const fit = $derived(recapFit(places));
  const pictured = $derived(scenesFit(places));
  const wanted = $derived(mapOptions(options));
  /** What the recap shows: `map`, `scenes` or `sheet`. */
  const shows = $derived((recap === 'map' && mapKind(places, wanted)) || 'sheet');
  const onMap = $derived(shows !== 'sheet');
  const noMap = $derived(slides !== null && !onMap && !fit.ok);
  /** The places the animation shows still, their proofs hiding something of their footage. */
  const still = $derived(shows === 'scenes' && animated ? places.filter((one) => one.held && one.moment).map((one) => one.number) : []);

  const kinds = $derived([
    {
      id: 'map', name: 'Map', off: !fit.ok,
      title: fit.ok ? 'The places on a map, numbered as the recap lists them' : 'No map for these places',
    },
    {
      id: 'scenes', name: 'With scenes', off: !pictured.ok,
      title: pictured.ok ? 'The map with a picture of each scene round it, tied to its place'
        : pictured.why === 'many' ? `Up to ${MOST_SCENES} places, and this video has ${places.length}` : 'No map for these places',
    },
    { id: 'sheet', name: 'Proofs sheet', off: false, title: "The proofs' pictures side by side, numbered" },
  ]);
  const GROUND_TITLES = { satellite: 'Satellite imagery, a little darkened so the numbers stand out', map: 'The street map, paled so the numbers stand out' };

  // What signs it: the analyst's default proof style, their logo and their handle.
  let providers = $state([]);
  let logo = $state(null);
  const handle = $derived(prefs.signatureHandle ?? '');
  const style = $derived(defaultProofTemplate(templatesState.proof, prefs.proofTemplate)?.data ?? null);
  const canSign = $derived(!!logo || !!handle.trim());

  // the catalogue (for the ground's credit) and the logo, read from the app once the map shows
  let sourcesRead = false;
  $effect(() => {
    if (!onMap || sourcesRead) return;
    sourcesRead = true;
    api.get('/api/satellite/providers').then((list) => { providers = Array.isArray(list) ? list : []; }, () => {});
    const picture = new Image();
    picture.onload = () => { logo = picture; };
    picture.onerror = () => { logo = null; };
    picture.src = myLogoUrl();
  });

  // read once for these places and this video, whatever is chosen after
  const footage = $derived(footageLoader(caseId, video));
  const towns = $derived(recapTowns(places, api.get).catch(() => null));

  // The preview, drawn again on each change: the last asked wins, and the one before is let go.
  let shown = $state(null); // { url, revoke, missing }
  let drawing = $state(false);
  let turn = 0;
  $effect(() => {
    if (!onMap) return;
    const ask = { places, wanted, live, providers, logo, handle, style, footage, towns };
    const mine = ++turn;
    drawing = true;
    (async () => {
      try {
        const [named] = await Promise.all([ask.towns, loadType()]);
        if (mine !== turn) return;
        const next = await preview(ask.places, ask.wanted, {
          providers: ask.providers, style: ask.style, logo: ask.logo, handle: ask.handle,
          towns: named, loadPicture: ask.footage,
          loadTile: ask.live ? loadAppTile : null, hasTile: ask.live ? hasAppTile : null,
        });
        if (mine !== turn) return next.revoke();
        shown?.revoke();
        shown = next;
      } catch {
        if (mine === turn) shown = null;
      } finally {
        if (mine === turn) drawing = false;
      }
    })();
  });
  $effect(() => () => shown?.revoke());
  $effect(() => {
    onpreview?.(onMap ? shown?.url ?? null : null);
  });
  $effect(() => () => {
    onpreview?.(null);
  });

  const choose = (patch) => onoptions?.(patch);
</script>

<div class="rm" data-testid="recap-picture">
  <div class="rm-row" role="radiogroup" aria-label="Recap picture">
    <span class="label">Recap picture</span>
    <div class="rm-seg">
      {#each kinds as one (one.id)}
        <button type="button" class="btn btn-sm" class:btn-primary={shows === one.id} class:btn-ghost={shows !== one.id} role="radio"
          aria-checked={shows === one.id} disabled={one.off} title={one.title} onclick={() => shows !== one.id && onrecap?.(one.id)}>{one.name}</button>
      {/each}
    </div>
  </div>
  {#if noMap}
    <p class="rm-note" data-testid="recap-fallback">{fit.why === 'none'
      ? 'These places have no point to put on a map, so the recap shows the proofs sheet.'
      : 'These places are too close together for a map, so the recap shows the proofs sheet.'}</p>
  {/if}

  {#if onMap}
    <div class="rm-preview dark-surface" aria-busy={drawing}>
      {#if film}
        <!-- svelte-ignore a11y_media_has_caption -->
        <video src={film} poster={shown?.url} controls loop muted playsinline preload="none" data-testid="recap-film"
          title="The animated map as it goes out, with no sound"></video>
      {:else}
        {#if shown}<img src={shown.url} alt="The recap map, small" />{/if}
        {#if !live}
          <button type="button" class="btn btn-sm rm-show" onclick={() => onlive?.()}
            title="Loads the map's tiles for this preview">
            <Icon name="satellite" size={13} /> Show the map
          </button>
        {:else if shown?.missing}
          <span class="rm-gap" title="Some tiles did not load: the plain ground shows there">Some tiles did not load</span>
        {/if}
      {/if}
    </div>

    <div class="rm-row" role="radiogroup" aria-label="Background">
      <span class="label">Background</span>
      <div class="rm-seg">
        {#each Object.keys(BACKGROUNDS) as one (one)}
          <button type="button" class="btn btn-sm" class:btn-primary={wanted.background === one} class:btn-ghost={wanted.background !== one}
            role="radio" aria-checked={wanted.background === one} title={GROUND_TITLES[one]} onclick={() => choose({ background: one })}>{BACKGROUND_NAMES[one]}</button>
        {/each}
      </div>
    </div>
    <div class="rm-row">
      <label class="rm-check" title="A short video in place of the picture: the country, the way down, then each place in turn">
        <input type="checkbox" checked={animated} onchange={(event) => onanimated?.(event.currentTarget.checked)} />
        Animated
      </label>
      {#if animated && filming}
        <span class="rm-film" role="status" data-testid="recap-filming">{filming.said}{filming.share > 0 && filming.share < 1 ? ` ${Math.round(filming.share * 100)}%` : ''}</span>
        <button type="button" class="btn btn-ghost btn-sm" title="Stop making the video, with nothing posted or kept" onclick={() => onstop?.()}>Stop</button>
      {:else if animated && !film}
        <button type="button" class="btn btn-ghost btn-sm" title="Make the video now, before the thread goes"
          onclick={() => onmake?.()}>{refused ? 'Try again' : 'Make it now'}</button>
      {/if}
    </div>
    {#if still.length}
      <p class="rm-note" data-testid="recap-still">{still.length === 1 ? `Place ${still[0]} stays` : `Places ${still.slice(0, -1).join(', ')} and ${still.at(-1)} stay`}
        still, as {still.length === 1 ? 'its proof hides or crops' : 'their proofs hide or crop'} part of the footage.</p>
    {/if}
    {#if refused}
      <p class="rm-note" data-testid="recap-refused">Not animated: {refused.replace(/\.$/, '')}. The recap carries the picture.</p>
    {/if}
    <label class="rm-check" title="A dashed line from place to place, in the order the video shows them">
      <input type="checkbox" checked={wanted.line} onchange={(event) => choose({ line: event.currentTarget.checked })} />
      Line in video order
    </label>
    <div class="rm-checks">
      <label class="rm-check" title={canSign ? 'Your logo and handle, where your proofs put them' : 'Add a logo or your handle in Settings → Publishing to sign the map'}>
        <input type="checkbox" checked={wanted.signature && canSign} disabled={!canSign}
          onchange={(event) => choose({ signature: event.currentTarget.checked })} />
        Signature
      </label>
      <label class="rm-check" title="The Azimut mark, where your proofs put it">
        <input type="checkbox" checked={wanted.mark} onchange={(event) => choose({ mark: event.currentTarget.checked })} />
        Azimut mark
      </label>
    </div>
  {/if}
</div>

<style>
  .rm { display: flex; flex-direction: column; gap: 8px; }
  .rm-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
  .rm-row .label { margin: 0; }
  .rm-seg { display: flex; gap: 4px; }
  .rm-note { margin: 0; color: var(--text-3); font-size: var(--fs-xs); line-height: 1.45; }
  .rm-preview {
    position: relative;
    display: grid;
    place-items: center;
    aspect-ratio: 16 / 9;
    overflow: hidden;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: #2b3138;
  }
  .rm-film { flex: 1; min-width: 0; text-align: right; color: var(--text-3); font-size: var(--fs-xs); }
  .rm-preview video { position: absolute; inset: 0; width: 100%; height: 100%; }
  .rm-preview img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
  .rm-show { position: relative; gap: 6px; box-shadow: var(--shadow-2); }
  .rm-gap {
    position: absolute;
    top: 6px;
    left: 6px;
    padding: 2px 7px;
    border-radius: 999px;
    background: rgba(0, 0, 0, 0.6);
    color: #fff;
    font-size: 10.5px;
  }
  .rm-checks { display: flex; flex-wrap: wrap; gap: 4px 16px; }
  .rm-check { display: inline-flex; align-items: center; gap: 7px; color: var(--text-2); font-size: var(--fs-sm); cursor: pointer; }
  .rm-check:has(input:disabled) { color: var(--text-3); cursor: default; }
</style>
