<script>
  /**
   * Look closer: the analyst's eye on the imagery where the engine says each clue should stand.
   *
   * Opened from Results on a press, on the best places or on one. The sheet asks the app once where
   * each clue the map could not settle should stand from each place (`lib/landmarks/closer.js`), on
   * what it was opened with: the result behind it is scored again as answers land, and the cards stay
   * where they are meanwhile.
   *
   * The card on show fills the map on the left, the app's own map and imagery, its outline in the
   * clue's colour where the clue should be, so the analyst can zoom into it or switch the imagery. Every
   * card is on the right, a small picture each, by place. Y answers yes, N no, → skips, ← goes back;
   * an answer goes to the store (`setCheck`), which scores again, and the next card comes. Closing goes
   * back to the map.
   *
   * From above (`mode` 'above', a drone frame found as a map) a card is a place, and the frame itself is
   * laid on the imagery at its pose, the big one on the map and a small one on each card, its opacity on
   * a slider and B blinking it. What was traced on it is laid over the big one, each line in its state
   * there, so it reads against the imagery alone; D takes it off and brings it back. One answer judges the
   * whole frame there (`FRAME_CHECK`). A press matches the frame against the imagery
   * (`/api/landmarks/above/verify`) and the card says how many points agree.
   *
   * The pictures load only once the sheet is open, the small ones from the free imagery, credited.
   */
  import { onMount, untrack } from 'svelte';
  import Modal from '../../components/Modal.svelte';
  import Icon from '../../components/Icon.svelte';
  import KindGlyph from './KindGlyph.svelte';
  import CloserCard from './CloserCard.svelte';
  import MapSurface from '../satellite/MapSurface.svelte';
  import { createImageryState, FALLBACK_PROVIDER } from '../satellite/state/imagery.svelte.js';
  import { createSurface } from '../../lib/map/surface.js';
  import { togetherCards } from '../../lib/landmarks/together.js';
  import { api } from '../../lib/api.js';
  import { caseState, prefs } from '../../lib/state.svelte.js';
  import { along, kindColour } from '../../lib/landmarks/laid.js';
  import { facingLabel } from '../../lib/map/turnRing.js';
  import { nameOf } from '../../lib/landmarks/explain.js';
  import { layoutShapes } from '../../lib/landmarks/aboveResults.js';
  import { keyTarget } from '../../lib/keyTarget.js';
  import {
    ABOVE_QUESTION,
    aboveCards,
    aboveWhere,
    answerOf,
    CARD_IMAGERY,
    cardBounds,
    canvasSize,
    closerApi,
    doneLine,
    drawFrame,
    firstOpen,
    FRAME_OPACITY,
    frameBounds,
    frameLayer,
    keyAction,
    lookBodies,
    matchLine,
    progressLine,
    question,
    rankOf,
    readCards,
    step,
    tally,
    typing,
    verifyBody,
    whereLine,
  } from '../../lib/landmarks/closer.js';

  let {
    /** The places to look from, best first: the result's spots, whose clue states say what to look for. */
    spots = [],
    /** The result they come from, so each place is numbered as Results numbers it. */
    result = null,
    /** The clues as the score took them (the score body's `clues`). */
    clues = [],
    /** The answers so far, `{ lat, lon, clue, verdict }` each: the store's `checks`. */
    checks = [],
    /** An answer for a clue at a place: the store's `setCheck(spot, clue, verdict)`, null taking it back. */
    setCheck = () => {},
    /** Back to the map. */
    onclose = () => {},
    /** 'ground' for clues seen from the ground, 'above' for a frame found from above (the store's `mode`). */
    mode = 'ground',
    /** From above: the picture on screen as an image address (the store's `frameUrl`), laid at each place. */
    frameUrl = null,
    /** From above: the picture as the store keeps it, `{ path, kind, at }`, which a match reads. */
    picture = null,
    /** The case the picture is in; the open case unless said. */
    caseId = null,
    /** The route, `(body) => { cards, left_out, more }`. */
    load = closerApi.cards,
    /** The match against the imagery, `(body) => { fits, inliers, moved_m, ground, frame }`. */
    verify = closerApi.verify,
  } = $props();

  /** What the sheet was opened on, kept while the result behind it moves. */
  const opened = untrack(() => ({
    spots: $state.snapshot(spots) ?? [],
    clues: $state.snapshot(clues) ?? [],
    all: $state.snapshot(result?.spots) ?? null,
  }));
  /** Whether the sheet looks from above, or at a pattern's places, as it was opened. */
  const above = untrack(() => mode === 'above');
  const pattern = untrack(() => mode === 'pattern');
  const asks = above || pattern ? [] : lookBodies(opened.spots, opened.clues);

  let cards = $state.raw(untrack(() => (above ? aboveCards(opened.spots) : pattern ? togetherCards(opened.spots, opened.clues) : [])));
  let leftOut = $state.raw([]);
  let more = $state(0);
  let loading = $state(asks.length > 0);
  let failed = $state('');
  let cursor = $state(untrack(() => firstOpen(cards.map((card) => answerOf(checks, opened.spots[card.at], card.clue)))));
  /** From above: the frame's picture once loaded, how much of it shows, whether it shows (B), each match. */
  let frameImage = $state.raw(null);
  let frameOpacity = $state(FRAME_OPACITY);
  let frameOn = $state(true);
  /** From above: whether what was traced on the frame shows over the imagery (D). */
  let drawingOn = $state(true);
  let matches = $state.raw({});

  const imagery = createImageryState({ api });
  let providerId = $state(FALLBACK_PROVIDER);
  let engine = $state(null);
  let ready = $state(false);
  let stageEl = $state(null);

  const answers = $derived(cards.map((card) => answerOf(checks, opened.spots[card.at], card.clue)));
  const done = $derived(cards.length > 0 && cursor >= cards.length);
  /** The card the map shows: the one on show, the last once all are looked at. */
  const shown = $derived(cards.length ? cards[Math.min(cursor, cards.length - 1)] : null);
  const shownSpot = $derived(shown ? opened.spots[shown.at] : null);
  const shownClue = $derived(shown ? opened.clues.find((clue) => clue.id === shown.clue) ?? null : null);
  const counts = $derived(tally(answers));
  const credit = $derived(imagery.find(CARD_IMAGERY)?.attribution ?? 'Esri World Imagery');
  /** The cards by place, in the order they are asked. */
  const groups = $derived.by(() => {
    const out = [];
    for (const [index, card] of cards.entries()) {
      const last = out.at(-1);
      if (last?.at === card.at) last.items.push({ card, index });
      else out.push({ at: card.at, items: [{ card, index }] });
    }
    return out;
  });

  onMount(() => {
    imagery.loadProviders().catch(() => {
      /* the free imagery still draws; the credit falls back to its name */
    });
    imagery.refreshUsage?.();
    let gone = false;
    if (above && frameUrl && typeof Image === 'function') {
      const picture = new Image();
      picture.onload = () => {
        if (!gone) frameImage = picture;
      };
      picture.src = frameUrl;
    }
    if (!asks.length) {
      return () => {
        gone = true;
      };
    }
    Promise.all(asks.map((ask) => load(ask.body)))
      .then((answers) => {
        if (gone) return;
        cards = answers.flatMap((answer, index) => readCards(answer, asks[index].asked));
        leftOut = answers.flatMap((answer, index) => (answer?.left_out ?? []).map((one) => ({ ...one, at: asks[index].asked[one.spot] })));
        more = answers.reduce((total, answer) => total + (Number(answer?.more) || 0), 0);
        cursor = firstOpen(cards.map((card) => answerOf(checks, opened.spots[card.at], card.clue)));
      })
      .catch((err) => {
        if (!gone) failed = err?.message || 'The app could not say where to look.';
      })
      .finally(() => {
        if (!gone) loading = false;
      });
    return () => {
      gone = true;
    };
  });

  const rank = (at) => rankOf(opened.spots[at], at, opened.all);
  const clueOf = (id) => opened.clues.find((clue) => clue.id === id) ?? null;

  /** Answer the card on show, or move: the press and the key do the same. */
  function act(action) {
    if (!cards.length) return;
    if (action === 'blink') {
      if (above) frameOn = !frameOn;
      return;
    }
    if (action === 'drawing') {
      if (above) drawingOn = !drawingOn;
      return;
    }
    const card = cards[cursor];
    if ((action === 'yes' || action === 'no') && card) setCheck(opened.spots[card.at], card.clue, action);
    cursor = step(cursor, action, cards.length);
  }

  /** From above: match the frame on show against the imagery, on the analyst's press. */
  async function match() {
    const card = cards[Math.min(cursor, cards.length - 1)];
    const body = card?.above ? verifyBody(caseId ?? caseState.current?.id ?? null, picture, opened.spots[card.at]) : null;
    if (!body || matches[card.key]?.asking) return;
    matches = { ...matches, [card.key]: { asking: true } };
    try {
      const answer = await verify(body);
      matches = { ...matches, [card.key]: { answer } };
    } catch (err) {
      matches = { ...matches, [card.key]: { error: err?.message || 'The frame could not be matched.' } };
    }
  }
  const matchable = $derived(above && Boolean(picture?.path) && Boolean(caseId ?? caseState.current?.id));
  const shownMatch = $derived(shown ? matches[shown.key] ?? null : null);

  /** A card's match in two words, for its picture. */
  function matchNote(key) {
    const answer = matches[key]?.answer;
    if (!answer) return null;
    return answer.fits ? { text: `Fits · ${answer.inliers}`, ok: true } : { text: 'No fit', ok: false };
  }

  /** Take the card on show's answer back. */
  function clear() {
    const card = cards[cursor];
    if (card) setCheck(opened.spots[card.at], card.clue, null);
  }

  function onkey(event) {
    // the field itself, inside a plugin's shadow root too (lib/keyTarget.js)
    if (typing(keyTarget(event))) return;
    const action = keyAction(event);
    if (!action || !cards.length) return;
    event.preventDefault();
    // the map would pan on an arrow too
    event.stopPropagation();
    act(action);
  }

  // -- the map --------------------------------------------------------------------------

  const home = untrack(() => {
    const first = opened.spots.find((spot) => Number.isFinite(spot?.lat));
    return first ? { lat: first.lat, lon: first.lon, zoom: 15 } : { ...(prefs.homeView ?? { lat: 20, lon: 0, zoom: 2 }) };
  });
  let surface = $state.raw(null);

  $effect(() => {
    if (!engine || !ready) return;
    const map = engine;
    const laid = above ? untrack(() => frameLayer(map)) : null;
    const made = untrack(() => createSurface(map));
    made.set([]);
    surface = made;
    frameOnMap = laid;
    return () => {
      made.destroy();
      laid?.destroy();
      surface = null;
      frameOnMap = null;
    };
  });

  /** From above: what the map draws for a place: the laid frame's edge, the edge a match fits, what was traced, the place. */
  function aboveShapes(spot, number, matched, drawing) {
    const out = [];
    const edge = (spot.frame ?? []).map(([lat, lon]) => ({ lat, lon }));
    if (edge.length >= 3) {
      out.push({ id: 'casing', kind: 'polygon', points: edge, style: { stroke: '#0b0d10', strokeWidth: 4, strokeOpacity: 0.5 }, interactive: false });
      out.push({ id: 'outline', kind: 'polygon', points: edge, style: { stroke: '#e8eef7', strokeWidth: 2, strokeOpacity: 0.95 }, interactive: false });
    }
    const fitted = matched?.answer?.fits && Array.isArray(matched.answer.frame) ? matched.answer.frame.map(([lat, lon]) => ({ lat, lon })) : [];
    if (fitted.length >= 3) {
      out.push({ id: 'fitted', kind: 'polygon', points: fitted, style: { stroke: '#46c37b', strokeWidth: 2, strokeOpacity: 0.95, dash: [5, 4] }, tip: 'Where the frame fits the imagery best' });
    }
    const [lat, lon] = Array.isArray(spot.frame_centre) ? spot.frame_centre : [spot.lat, spot.lon];
    // what was traced, and where its lines meet, found or missing at this place
    if (drawing) out.push(...layoutShapes(spot, opened.clues, result?.junctions).shapes);
    out.push({ id: 'spot', kind: 'marker', at: { lat, lon }, className: 'closer-spot', html: `<span>${number}</span>`, size: [22, 22], tip: `Spot ${number}`, zIndex: 560 });
    return out;
  }

  // from above: the frame on show laid on the map, drawn once per place and picture
  let frameOnMap = $state.raw(null);
  let laidKey = null;
  $effect(() => {
    const layer = frameOnMap;
    const card = shown;
    const spot = shownSpot;
    const picture = frameImage;
    if (!layer || !card?.above || !spot || !picture) return;
    const key = `${card.key}:${picture.src ?? ''}`;
    if (key === laidKey) return;
    untrack(() => {
      const bounds = frameBounds(spot);
      if (!bounds || typeof document === 'undefined') return;
      const canvas = document.createElement('canvas');
      Object.assign(canvas, canvasSize(bounds));
      if (!drawFrame(canvas, picture, spot, { bounds })) return;
      laidKey = key;
      layer.show(canvas.toDataURL('image/png'), bounds);
    });
  });
  $effect(() => {
    const share = frameOpacity;
    const shownNow = frameOn;
    frameOnMap?.opacity(share);
    frameOnMap?.visible(shownNow);
  });

  /** What the map draws for a card: the ray from the place, the outline, the drawing, and the place. */
  function shapesOf(card, spot, clue, number) {
    const colour = kindColour(clue?.kind);
    const outline = card.polygon.map(([lat, lon]) => ({ lat, lon }));
    const out = [];
    if (spot && Number.isFinite(card.azimuth) && card.reach_m?.length === 2) {
      out.push({
        id: 'ray',
        kind: 'line',
        points: [{ lat: spot.lat, lon: spot.lon }, along(spot, card.azimuth, card.reach_m[1])],
        style: { stroke: '#e8eef7', strokeWidth: 1, strokeOpacity: 0.6, dash: [4, 4] },
        interactive: false,
      });
    }
    out.push({ id: 'casing', kind: 'polygon', points: outline, style: { stroke: '#0b0d10', strokeWidth: 4, strokeOpacity: 0.5 }, interactive: false });
    out.push({
      id: 'outline',
      kind: 'polygon',
      points: outline,
      style: { stroke: colour, strokeWidth: 2, strokeOpacity: 0.95, fill: colour, fillOpacity: 0.08 },
      interactive: false,
    });
    if (card.shape?.points?.length >= 2) {
      out.push({
        id: 'drawn',
        kind: card.shape.kind === 'polygon' && card.shape.points.length >= 3 ? 'polygon' : 'line',
        points: card.shape.points.map(([lat, lon]) => ({ lat, lon })),
        style: { stroke: '#f4f1ea', strokeWidth: 1.5, strokeOpacity: 0.9, dash: [5, 4] },
        interactive: false,
      });
    }
    if (spot) {
      const facing = Number.isFinite(spot.heading) ? `, facing ${facingLabel(spot.heading)}` : '';
      out.push({
        id: 'spot',
        kind: 'marker',
        at: { lat: spot.lat, lon: spot.lon },
        className: 'closer-spot',
        html: `<span>${number}</span>`,
        size: [22, 22],
        tip: `Spot ${number}${facing}`,
        zIndex: 560,
      });
    }
    return out;
  }

  // the card on show drawn and framed, once per card
  let framed = null;
  $effect(() => {
    const card = shown;
    const spot = shownSpot;
    const clue = shownClue;
    const matched = shownMatch;
    const drawing = drawingOn;
    if (!surface || !engine || !card) return;
    untrack(() => {
      surface.set(card.above ? aboveShapes(spot, rank(card.at), matched, drawing) : shapesOf(card, spot, clue, rank(card.at)));
      if (framed !== card.key) {
        framed = card.key;
        engine.fitBounds?.(cardBounds(card), { padding: 36 });
      }
    });
  });

  // the engine sizes its canvas once: measured again when the frame changes size
  $effect(() => {
    if (!stageEl || !engine || typeof ResizeObserver === 'undefined') return;
    const watch = new ResizeObserver(() => engine?.resize?.());
    watch.observe(stageEl);
    return () => watch.disconnect();
  });
</script>

<svelte:window onkeydowncapture={onkey} />

<Modal title="Look closer" {onclose} width="min(1180px, 96vw)">
  <div class="lc">
    {#if loading}
      <p class="lc-say">Finding where to look…</p>
    {:else if failed}
      <p class="lc-say lc-failed" role="alert">{failed}</p>
    {:else if !cards.length}
      <p class="lc-say">
        {above ? 'Nothing to look at closer: no place here lays the frame on the ground.' : 'Nothing to look at closer: no place here faces a way.'}
      </p>
      {#if leftOut.length}
        <ul class="lc-left">
          {#each leftOut as one, index (index)}
            <li>Spot {rank(one.at)}, {nameOf(one.clue, opened.clues)}: {one.why}</li>
          {/each}
        </ul>
      {/if}
    {:else}
      <div class="lc-ask" aria-live="polite">
        {#if done}
          <span class="lc-glyph lc-done"><Icon name="check" size={16} /></span>
          <div class="lc-words">
            <strong>All looked at.</strong>
            <small>{doneLine(counts)}</small>
          </div>
        {:else if shown?.above}
          <span class="lc-glyph lc-frame"><Icon name="image" size={16} /></span>
          <div class="lc-words">
            <strong>{ABOVE_QUESTION}</strong>
            <small>{aboveWhere(shownSpot, rank(shown.at), prefs.units)}</small>
            {#if shownMatch}
              <small class="lc-match" class:fits={shownMatch.answer?.fits} class:nofit={shownMatch.answer && !shownMatch.answer.fits}>{matchLine(shownMatch)}</small>
            {/if}
          </div>
        {:else if shown}
          <span class="lc-glyph" style:--kind={kindColour(shownClue?.kind)}><KindGlyph kind={shownClue?.kind} size={18} stroke={2} /></span>
          <div class="lc-words">
            <strong>{question(shown, opened.clues)}</strong>
            <small>{whereLine(shown, shownSpot, rank(shown.at), prefs.units)}</small>
          </div>
        {/if}
        <span class="lc-progress">{progressLine(cursor, cards.length)}</span>
      </div>

      <div class="lc-body">
        <div class="lc-stage" bind:this={stageEl}>
          <MapSurface bind:engine bind:ready bind:providerId {imagery} {home} imperial={prefs.units === 'imperial'} controlsTop={8} />
        </div>

        <div class="lc-sheet" aria-label="Cards">
          {#each groups as group (group.at)}
            {@const spot = opened.spots[group.at]}
            <h4 class="lc-spot">
              <span class="lc-rank">{rank(group.at)}</span>
              <span>
                Spot {rank(group.at)}{above
                  ? Number.isFinite(spot?.turn) ? `, top faces ${facingLabel(spot.turn)}` : ''
                  : Number.isFinite(spot?.heading) ? `, facing ${facingLabel(spot.heading)}` : ''}
              </span>
            </h4>
            <div class="lc-grid">
              {#each group.items as { card, index } (card.key)}
                <CloserCard
                  {card}
                  {spot}
                  rank={rank(card.at)}
                  clue={clueOf(card.clue)}
                  answer={answers[index]}
                  on={index === cursor}
                  title={`${card.above ? ABOVE_QUESTION : question(card, opened.clues)} ${answers[index] ? `Answered ${answers[index]}.` : ''}`.trim()}
                  frame={card.above && frameImage ? { image: frameImage, spot } : null}
                  {frameOpacity}
                  frameShown={frameOn}
                  icon={card.above ? 'image' : null}
                  note={matchNote(card.key)}
                  onpick={() => (cursor = index)}
                />
              {/each}
            </div>
          {/each}
          {#if more}
            <p class="lc-note">{more} more past these {cards.length}: answer these, then look again.</p>
          {/if}
          {#if leftOut.length}
            <p class="lc-note" title={leftOut.map((one) => one.why).filter((why, i, all) => all.indexOf(why) === i).join(' ')}>
              {leftOut.length} {leftOut.length === 1 ? 'clue' : 'clues'} with no ground to look at.
            </p>
          {/if}
        </div>
      </div>

      <div class="lc-foot">
        <div class="lc-acts">
          <button type="button" class="btn btn-sm lc-yes" class:picked={answers[cursor] === 'yes'} disabled={done} onclick={() => act('yes')} title="It is there (Y)">
            <Icon name="check" size={13} /><span>Yes</span><kbd aria-hidden="true">Y</kbd>
          </button>
          <button type="button" class="btn btn-sm lc-no" class:picked={answers[cursor] === 'no'} disabled={done} onclick={() => act('no')} title="It is not there (N)">
            <Icon name="x" size={13} /><span>No</span><kbd aria-hidden="true">N</kbd>
          </button>
          <button type="button" class="btn btn-ghost btn-sm" disabled={done} onclick={() => act('skip')} title="Leave it open and see the next (→)">
            <span>Skip</span><kbd aria-hidden="true">→</kbd>
          </button>
          <button type="button" class="btn btn-ghost btn-sm" disabled={cursor === 0} onclick={() => act('back')} title="The card before (←)">
            <span>Back</span><kbd aria-hidden="true">←</kbd>
          </button>
          {#if answers[cursor]}
            <button type="button" class="btn btn-ghost btn-sm" onclick={clear} title="Take this answer back">Clear</button>
          {/if}
        </div>
        {#if above}
          <div class="lc-frame-ctl">
            <label class="lc-opacity" title="How much of the frame shows over the imagery">
              <span>Frame</span>
              <input type="range" min="0" max="100" step="5" value={Math.round(frameOpacity * 100)} oninput={(event) => (frameOpacity = Number(event.currentTarget.value) / 100)} aria-label="Frame opacity" />
            </label>
            <button type="button" class="btn btn-ghost btn-sm" class:picked={!frameOn} aria-pressed={!frameOn} onclick={() => act('blink')} title="Hide the frame, then show it again (B)">
              <span>Blink</span><kbd aria-hidden="true">B</kbd>
            </button>
            <button type="button" class="btn btn-ghost btn-sm" class:picked={drawingOn} aria-pressed={drawingOn} onclick={() => act('drawing')} title="Show what you traced over the imagery (D)">
              <span>Drawing</span><kbd aria-hidden="true">D</kbd>
            </button>
            <button
              type="button"
              class="btn btn-ghost btn-sm"
              disabled={!matchable || shownMatch?.asking}
              onclick={match}
              title={matchable ? 'Match the frame against the imagery here: free imagery, asked once' : 'Only a picture kept in the case can be matched'}
            >
              <Icon name="crosshair" size={13} /><span>{shownMatch?.asking ? 'Matching…' : 'Match the imagery'}</span>
            </button>
          </div>
        {/if}
        <span class="lc-tally">{counts.yes} yes · {counts.no} no</span>
        <span class="lc-credit" title="The small pictures' imagery">Pictures: {credit}</span>
        <button type="button" class="btn btn-ok btn-sm" onclick={onclose}>Back to the map</button>
      </div>
    {/if}
  </div>
</Modal>

<style>
  .lc {
    display: grid;
    gap: 10px;
  }
  .lc-say {
    margin: 8px 0;
    color: var(--text-2);
    font-size: var(--fs-sm);
  }
  .lc-failed {
    color: var(--danger);
  }
  .lc-left {
    display: grid;
    gap: 3px;
    margin: 0;
    padding-left: 18px;
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
  .lc-ask {
    display: flex;
    align-items: center;
    gap: 10px;
    min-height: 40px;
  }
  .lc-glyph {
    flex: none;
    display: grid;
    place-items: center;
    width: 32px;
    height: 32px;
    border-radius: 50%;
    background: color-mix(in srgb, var(--kind, var(--ok)) 16%, transparent);
    color: var(--kind, var(--ok));
  }
  .lc-done {
    --kind: var(--ok);
  }
  .lc-frame {
    --kind: #e8eef7;
  }
  .lc-match {
    color: var(--text-2) !important;
  }
  .lc-match.fits {
    color: var(--ok) !important;
  }
  .lc-match.nofit {
    color: var(--danger) !important;
  }
  .lc-frame-ctl {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .lc-frame-ctl .btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .lc-frame-ctl kbd {
    padding: 0 4px;
    border: 1px solid color-mix(in srgb, currentColor 35%, transparent);
    border-radius: 3px;
    font-family: inherit;
    font-size: 10.5px;
    line-height: 15px;
    opacity: 0.8;
  }
  .lc-frame-ctl .picked {
    background: color-mix(in srgb, var(--text-1) 10%, transparent);
  }
  .lc-opacity {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .lc-opacity input {
    width: 90px;
  }
  .lc-words {
    flex: 1;
    min-width: 0;
    display: grid;
  }
  .lc-words strong {
    color: var(--text-1);
    font-size: var(--fs-md, 14px);
    font-weight: 600;
  }
  .lc-words small {
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
  .lc-progress {
    flex: none;
    color: var(--text-2);
    font-size: var(--fs-sm);
    font-variant-numeric: tabular-nums;
  }
  .lc-body {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 316px;
    gap: 10px;
  }
  .lc-stage {
    position: relative;
    display: flex;
    min-width: 0;
    height: min(64vh, 580px);
    border: 1px solid var(--border);
    border-radius: var(--r-sm);
    overflow: hidden;
  }
  .lc-sheet {
    height: min(64vh, 580px);
    overflow-y: auto;
    padding-right: 4px;
  }
  .lc-spot {
    display: flex;
    align-items: center;
    gap: 7px;
    margin: 4px 0 6px;
    color: var(--text-2);
    font-size: var(--fs-xs);
    font-weight: 600;
  }
  .lc-spot:not(:first-child) {
    margin-top: 12px;
  }
  .lc-rank {
    display: grid;
    place-items: center;
    width: 18px;
    height: 18px;
    border-radius: 50%;
    background: #e8eef7;
    color: #0b0d10;
    font-size: 10.5px;
    font-weight: 700;
  }
  .lc-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 6px;
  }
  .lc-note {
    margin: 10px 0 0;
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
  .lc-foot {
    display: flex;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }
  .lc-acts {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .lc-acts .btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .lc-acts kbd {
    padding: 0 4px;
    border: 1px solid color-mix(in srgb, currentColor 35%, transparent);
    border-radius: 3px;
    font-family: inherit;
    font-size: 10.5px;
    line-height: 15px;
    opacity: 0.8;
  }
  .lc-yes {
    border: 1px solid color-mix(in srgb, var(--ok) 55%, transparent);
    color: var(--ok);
  }
  .lc-no {
    border: 1px solid color-mix(in srgb, var(--danger) 55%, transparent);
    color: var(--danger);
  }
  .lc-yes.picked {
    background: color-mix(in srgb, var(--ok) 18%, transparent);
  }
  .lc-no.picked {
    background: color-mix(in srgb, var(--danger) 18%, transparent);
  }
  .lc-tally {
    color: var(--text-2);
    font-size: var(--fs-xs);
    font-variant-numeric: tabular-nums;
  }
  .lc-credit {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    color: var(--text-3);
    font-size: 11px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .lc :global(.closer-spot span) {
    display: grid;
    place-items: center;
    width: 22px;
    height: 22px;
    border-radius: 50%;
    background: #e8eef7;
    color: #0b0d10;
    font-size: 12px;
    font-weight: 700;
    box-shadow: 0 0 0 2px #0b0d10;
  }
  @media (max-width: 760px) {
    .lc-body {
      grid-template-columns: minmax(0, 1fr);
    }
    .lc-sheet {
      height: 220px;
    }
  }
</style>
