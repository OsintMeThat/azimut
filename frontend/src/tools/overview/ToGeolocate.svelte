<script module>
  import { ensureSceneQueue, readSceneQueue } from '../../lib/geolocating.svelte.js';

  // The sidebar and the Overview can both show the group, and every trigger below
  // fires in each of them: one read answers all. Mounting and a reload ask only for a
  // queue that is up to date, which the sidebar's count may already hold: one read
  // before the case last reloaded is not (`ensureSceneQueue`).
  let timer = null;
  let target = null;
  let again = false;
  let holders = 0;

  function reread(caseId, fresh = true) {
    if (timer !== null && target === caseId) {
      again ||= fresh;
      return;
    }
    clearTimeout(timer);
    target = caseId;
    again = fresh;
    timer = setTimeout(() => {
      timer = null;
      (again ? readSceneQueue : ensureSceneQueue)(caseId);
    });
  }

  function hold() {
    holders += 1;
    return () => {
      holders -= 1;
      if (holders || timer === null) return;
      clearTimeout(timer);
      timer = null;
    };
  }
</script>

<script>
  /**
   * The scenes still to geolocate, at the top of the To-do: every scene kept in
   * Inspect that no proof takes up yet, by file, the file worked on last first
   * (`GET /scenes/queue`, `engine/geolocate.py`). Files with no scene stay in Sheet.
   * A picture marked to geolocate is a row like any other, Whole picture, with no bar
   * to mark it on.
   *
   * A proof made for a scene and saved with no place yet stays here too, beside its
   * file's scenes (`proofs` on the file, `engine/scenes.unplaced_proofs`): In progress,
   * its press opens it in Geo Proof, and it is abandoned and restored like a scene.
   *
   * Each scene's row says its time and its two counts (`components/SceneCounts`): the
   * captures the map gave it and the frames and collages its video gives it, the pip
   * at its start saying where it stands.
   *
   * Absent while the case has nothing to geolocate, and a few rows when it has, so
   * the analyst's own lists stay in reach. Geolocate is the row's act; the scene's
   * name opens it in Inspect, or the collage a picture was exported from (`collage`
   * on its file) in Collage; Abandon asks for a word, which may stay empty.
   */
  import { onDestroy, tick, untrack } from 'svelte';
  import {
    abandonProof, abandonScene, geolocateScene, geolocating, holdSceneQueue, restoreProof, restoreScene, sceneQueue,
    stopGeolocating,
  } from '../../lib/geolocating.svelte.js';
  import {
    abandonedScenes, firstScenes, isPicture, openScenes, queueColor, queueMark, queueName, queueTime, sceneCount, withProofs,
  } from '../../lib/sceneQueue.js';
  import { toast, uiState } from '../../lib/state.svelte.js';
  import Icon from '../../components/Icon.svelte';
  import SceneCounts from '../../components/SceneCounts.svelte';
  import { fromLine } from '../../lib/osaImport.js';
  import { followCase } from '../../lib/caseFollow.svelte.js';

  const follow = followCase(); // held still while the tool it stands in is hidden

  let { caseId } = $props();

  /** Rows shown before the rest are counted. */
  const SHOWN = 3;

  const files = $derived(sceneQueue.caseId === caseId ? (sceneQueue.files ?? []) : []);
  const failed = $derived(sceneQueue.caseId === caseId && !sceneQueue.files ? sceneQueue.error : '');
  const live = $derived(geolocating.caseId === caseId ? geolocating.scene : null);

  const keyOf = (scene) => `${scene.video}#${scene.id}`;
  const isLive = (scene) => Boolean(live && live.video === scene.video && live.id === scene.id);

  const isProof = (scene) => scene?.kind === 'proof';
  // each file's scenes and its proofs with no place yet, in the order its bar draws them
  const merged = $derived(withProofs(files));
  const open = $derived(openScenes(merged));
  const left = $derived(abandonedScenes(merged));
  const total = $derived(sceneCount(open));
  const leftCount = $derived(sceneCount(left));

  let all = $state(false);
  let leftOpen = $state(false);
  // The one row asking why it is abandoned, and the word typed so far.
  let leaving = $state(null);
  let reason = $state('');
  let reasonInput = $state(null);
  let busy = $state(false);

  // The first rows across the files, and the one being geolocated wherever it falls.
  const shown = $derived(all ? open : firstScenes(open, SHOWN, isLive));
  const rest = $derived(total - sceneCount(shown));

  // Read on mount, for another case, and after any write the case was reloaded for
  // (a file renamed, a proof made or deleted). The view switch remounts it. A scene
  // kept in Inspect, a proof's time stated, a deletion or a restore anywhere arrive
  // as nudges, which the shared module answers (`scenes`, `saved`, `geolocating`).
  onDestroy(hold());
  // kept in step by the module's nudges while it is shown, and only then
  onDestroy(holdSceneQueue());
  $effect(() => {
    const id = caseId;
    void follow.rev;
    if (!id) return;
    untrack(() => reread(id, false));
  });
  // What was unfolded or half-typed belonged to the case before.
  $effect(() => {
    void caseId;
    untrack(() => {
      all = false;
      leftOpen = false;
      stayed();
    });
  });

  const SEP = ' · ';
  const nameOf = queueName;
  /** The time a named row says under its name; an unnamed one says it as its name. */
  const timeOf = (scene) => (scene.label ? queueTime(scene) : '');
  /** The word a scene was abandoned with, if one was given. */
  const whyOf = (scene) => scene.abandoned?.reason ?? '';

  /** One press at a time; a refusal is said, and the queue read again. */
  async function act(run) {
    if (busy) return;
    busy = true;
    try {
      await run();
    } catch (e) {
      toast(e.message, 'warn');
      reread(caseId);
    } finally {
      busy = false;
    }
  }

  // Geolocate is a switch: pressed again on the scene in hand, it stops, the captures kept.
  const go = (scene) => act(() => (isLive(scene) ? stopGeolocating(caseId) : geolocateScene(caseId, scene)));

  /** A proof with no place yet opens in Geo Proof, where its point is added. */
  function openProof(scene) {
    uiState.openProof = scene.proof;
    uiState.tool = 'proof';
  }

  /** The scene's file where it is worked: a collage's picture in Collage, any other in Inspect. */
  function openScene(file, scene) {
    if (isProof(scene)) return openProof(scene);
    if (file.collage) {
      uiState.openCollage = file.collage;
      uiState.tool = 'collage';
      return;
    }
    uiState.inspectScene = { video: scene.video, draft: scene.id };
    uiState.tool = 'inspect';
  }
  const openTitle = (file, scene) => (isProof(scene) ? 'Open the proof in Geo Proof' : file.collage ? 'Open the collage' : 'Open in Inspect');

  async function askWhy(scene) {
    leaving = keyOf(scene);
    reason = '';
    await tick();
    reasonInput?.focus();
  }

  function stayed() {
    leaving = null;
    reason = '';
  }

  function leave(event, scene) {
    event.preventDefault();
    const word = reason.trim();
    return act(async () => {
      if (isProof(scene)) await abandonProof(caseId, scene.proof, word);
      else await abandonScene(caseId, scene.video, scene.id, word);
      stayed();
    });
  }

  const restore = (scene) => act(() => (isProof(scene) ? restoreProof(caseId, scene.proof) : restoreScene(caseId, scene.video, scene.id)));
</script>

<!-- the scene as its video's bar draws it, in the colour Inspect gives it -->
{#snippet mark(scene)}
  {#if queueMark(scene)}<span class="mark {queueMark(scene)}" style:background={queueColor(scene)} aria-hidden="true"></span>{/if}
{/snippet}

<!-- a row's small print: its time, then its counts, or a proof's word; a time of
     several moments takes its own line, so the counts never hang on a dot -->
{#snippet meta(scene)}
  {@const time = timeOf(scene)}
  {@const own = time.includes(SEP)}
  <span class="meta">{#if time}<span class="part" class:time={!isPicture(scene)}>{#if !isPicture(scene)}{@render mark(scene)}{/if}{time}</span>{#if own}<br />{/if}{/if}{#if isProof(scene)}{time && !own ? SEP : ''}In progress · no place{:else}<span class="counts" class:after={time && !own}><SceneCounts {scene} live={isLive(scene)} mark={false} size={10} /></span>{/if}</span>
{/snippet}

{#snippet fileHead(file)}
  <span class="file-title" title={file.title}><Icon name={file.collage ? 'grid' : isPicture(file) ? 'image' : 'video'} size={11} /><span dir="auto">{file.title}</span></span>
{/snippet}

{#if open.length || left.length}
  <section class="geo" aria-label="To geolocate">
    {#if open.length}
      <h4>To geolocate <span class="count">{total}</span></h4>
      {#each shown as file (file.video)}
        <div class="file">
          {@render fileHead(file)}
          <ul aria-label={file.title}>
            {#each file.scenes as scene (scene.id)}
              <li class="scene" class:live={isLive(scene)} class:progress={scene.state === 'progress'}>
                <span class="pip" aria-hidden="true"></span>
                <button type="button" class="open" title={openTitle(file, scene)} onclick={() => openScene(file, scene)}>
                  <span class="name" dir="auto">{#if !scene.label}{@render mark(scene)}{/if}{nameOf(scene)}</span>
                  {@render meta(scene)}
                  {#if scene.imported?.length}<span class="from" dir="auto" data-testid="scene-from">{fromLine(scene.imported)}</span>{/if}
                </button>
                <button type="button" class="btn btn-ghost btn-sm why-btn" title={isProof(scene) ? 'Abandon this proof' : 'Abandon this scene'} aria-label={`Abandon ${nameOf(scene)}`}
                  aria-expanded={leaving === keyOf(scene)} disabled={busy} onclick={() => (leaving === keyOf(scene) ? stayed() : askWhy(scene))}>
                  <Icon name="x" size={13} />
                </button>
                {#if isProof(scene)}
                  <button type="button" class="btn btn-xs go" aria-label={`Open ${nameOf(scene)}`}
                    title="Its proof states no place yet: add the point in Geo Proof" onclick={() => openProof(scene)}>Open</button>
                {:else}
                  <button type="button" class="btn btn-xs go" class:on={isLive(scene)} disabled={busy} aria-pressed={isLive(scene)} data-guide="todo.go"
                    aria-label={isLive(scene) ? `Stop geolocating ${nameOf(scene)}` : `Geolocate ${nameOf(scene)}`}
                    title={isLive(scene) ? 'Stop geolocating it; its captures stay' : `Find it on the map, its ${isPicture(scene) ? 'picture' : 'video'} beside it`} onclick={() => go(scene)}>
                    {isLive(scene) ? 'Stop' : 'Geolocate'}
                  </button>
                {/if}
              </li>
              {#if leaving === keyOf(scene)}
                <li class="why">
                  <form onsubmit={(event) => leave(event, scene)}>
                    <input class="input" aria-label="Why it is abandoned" placeholder="Why? (optional)" maxlength="200" dir="auto"
                      bind:value={reason} bind:this={reasonInput}
                      onkeydown={(event) => { if (event.key === 'Escape') { event.stopPropagation(); stayed(); } }} />
                    <button class="btn btn-xs" disabled={busy}>Abandon</button>
                    <button type="button" class="btn btn-ghost btn-xs" onclick={stayed}>Cancel</button>
                  </form>
                </li>
              {/if}
            {/each}
          </ul>
        </div>
      {/each}
      {#if rest > 0}
        <button type="button" class="more" onclick={() => (all = true)}>{rest} more</button>
      {:else if all && total > SHOWN}
        <button type="button" class="more" onclick={() => (all = false)}>Show fewer</button>
      {/if}
    {/if}
    {#if left.length}
      <button type="button" class="fold" aria-expanded={leftOpen} onclick={() => (leftOpen = !leftOpen)}>
        <Icon name={leftOpen ? 'chevronDown' : 'chevronRight'} size={12} />Abandoned ({leftCount})
      </button>
      {#if leftOpen}
        {#each left as file (file.video)}
          <div class="file">
            {@render fileHead(file)}
            <ul aria-label={`Abandoned in ${file.title}`}>
              {#each file.scenes as scene (scene.id)}
                <li class="scene gone">
                  <span class="pip" aria-hidden="true"></span>
                  <button type="button" class="open" title={openTitle(file, scene)} onclick={() => openScene(file, scene)}>
                    <span class="name" dir="auto">{#if !scene.label}{@render mark(scene)}{/if}{nameOf(scene)}</span>
                    <span class="meta">{#if scene.label}<span class="part" class:time={!isPicture(scene)}>{@render mark(scene)}{queueTime(scene)}</span>{/if}{#if scene.label && whyOf(scene)}{SEP}{/if}{#if whyOf(scene)}<q dir="auto">{whyOf(scene)}</q>{:else if !scene.label}Abandoned{/if}</span>
                  </button>
                  <button type="button" class="btn btn-ghost btn-xs" disabled={busy} aria-label={`Restore ${nameOf(scene)}`}
                    title="Back among the scenes to geolocate" onclick={() => restore(scene)}>Restore</button>
                </li>
              {/each}
            </ul>
          </div>
        {/each}
      {/if}
    {/if}
  </section>
{:else if failed}
  <p class="geo-error" role="alert">
    The scenes to geolocate could not be read. <button type="button" class="btn btn-ghost btn-xs" onclick={() => reread(caseId)}>Retry</button>
  </p>
{/if}

<style>
  /* The "In the notes" vocabulary (NoteTasks.svelte): a small-caps heading, the
     file in small print, then flat rows with a hairline between them. */
  .geo { display: flex; flex-direction: column; gap: 6px; margin-bottom: 14px; }
  h4 { margin: 0; display: flex; align-items: baseline; gap: 6px; color: var(--text-3); font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: .06em; }
  .count { font-weight: 600; font-variant-numeric: tabular-nums; color: var(--text-2); }
  .file { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
  .file-title { display: flex; align-items: center; gap: 5px; min-width: 0; color: var(--text-3); font-size: var(--fs-xs); }
  .file-title :global(svg) { flex: none; }
  .file-title span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  ul { list-style: none; margin: 0; padding: 0; }

  .scene {
    display: flex; align-items: center; gap: 6px; padding: 3px 2px 3px 6px;
    border-bottom: 1px solid var(--border); border-left: 2px solid transparent;
    transition: background 0.14s var(--ease), border-color 0.14s var(--ease);
  }
  .scene:last-child { border-bottom: 0; }
  .scene:hover, .scene:focus-within { background: var(--bg-2); border-left-color: var(--border-strong); }
  .scene.live { border-left-color: var(--accent); background: var(--accent-soft); }

  /* To geolocate is an empty ring, In progress a ring with something in it, the
     scene being geolocated the solid amber; an abandoned one a dashed ring. */
  .pip { flex: none; width: 8px; height: 8px; border-radius: 50%; border: 1.5px solid var(--text-3); box-sizing: border-box; }
  .progress .pip { border-color: var(--accent); background: radial-gradient(circle, var(--accent) 0 1.5px, transparent 2px); }
  .live .pip { border-color: var(--accent); background: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
  .gone .pip { border-style: dashed; }

  .open {
    flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; padding: 2px 0;
    border: 0; background: none; color: inherit; font: inherit; text-align: start; cursor: pointer;
  }
  .name {
    display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden;
    overflow-wrap: anywhere; color: var(--text-1); font-size: var(--fs-sm); line-height: 1.35;
  }
  .open:hover .name { color: var(--accent); }
  .meta { color: var(--text-3); font-size: var(--fs-xs); line-height: 1.3; overflow-wrap: anywhere; }
  .part { white-space: nowrap; }
  .from { color: var(--text-3); font-size: var(--fs-xs); line-height: 1.3; overflow-wrap: anywhere; }
  .counts { display: inline-flex; vertical-align: middle; }
  .counts.after { margin-left: 8px; }
  /* a word given on abandoning runs up to two hundred characters */
  .gone .meta { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; overflow: hidden; }
  .time { font-variant-numeric: tabular-nums; color: var(--text-2); }
  .live .meta { color: var(--accent); }
  .gone .name { color: var(--text-3); }
  /* a band for a passage, a pin for an instant, as the bar draws them */
  .mark { display: inline-block; vertical-align: middle; margin: -2px 5px 0 0; border-radius: 2px; }
  .mark.passage { width: 11px; height: 5px; }
  .mark.instant { width: 3px; height: 10px; }
  .gone .mark { opacity: 0.45; }
  q { quotes: '“' '”'; font-style: italic; }

  .go { flex: none; }
  .scene:hover .go, .scene:focus-within .go, .live .go { border-color: var(--accent); }
  .go.on { background: var(--accent-soft); color: var(--accent); }
  .why-btn { flex: none; padding: 3px 4px; color: var(--text-3); opacity: 0; }
  .scene:hover .why-btn, .scene:focus-within .why-btn, .why-btn[aria-expanded='true'] { opacity: 1; }
  .why-btn:hover { color: var(--text-1); }
  @media (hover: none) { .why-btn { opacity: 1; } }

  .why { padding: 4px 2px 6px 16px; border-bottom: 1px solid var(--border); }
  .why form { display: flex; align-items: center; gap: 6px; }
  .why .input { flex: 1; min-width: 0; padding: 4px 8px; font-size: var(--fs-xs); }

  .more, .fold {
    align-self: flex-start; display: inline-flex; align-items: center; gap: 4px; padding: 2px 0;
    border: 0; background: none; color: var(--text-3); font: inherit; font-size: var(--fs-xs); cursor: pointer;
  }
  .more { padding-left: 16px; }
  .more:hover, .fold:hover { color: var(--text-1); }
  .fold { margin-top: 2px; }
  .geo-error { margin: 0 0 10px; color: var(--danger); font-size: var(--fs-xs); }
</style>
