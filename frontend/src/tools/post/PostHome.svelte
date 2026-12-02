<script>
  /**
   * Where Post opens with no post open, in place of the composer, in the manner of Geo
   * Proof's home: **New post** and a search that finds a draft by name and opens it, then
   * three parts. **In progress**, the drafts not gone out yet or changed since, each with
   * its platform and how many posts it holds; **Ready to post**, the proofs with no post
   * yet (a video's leave once a thread of it is in the case) and the videos whose slides
   * wait, one press starting the right post: a slide's geolocation, or, while two of a
   * video's proofs or more have no post at all, its **Video thread**; and
   * **Posted**, the latest to go out, with their link (`postHome.js`). Every post card
   * wears its state as a pill (Draft, Posted, Changed since posted), and its ⋯ or a
   * right-click opens it, marks it posted (**Mark as posted…**, with its link or without,
   * in a popover on the card) or not, copies its link once posted and deletes it. A proof
   * waiting has one too, for a post already out (**Mark as posted…**: its post started as
   * a press does, then the header's popover). A card about a proof the case still lists
   * opens it in Geo Proof (**Open the proof**).
   *
   * The composer decides when this shows: a case holding no draft and no proof keeps the
   * composer as it always was. Both lists arrive from the composer, null while read.
   */
  import Icon from '../../components/Icon.svelte';
  import FloatingMenu from '../../components/FloatingMenu.svelte';
  import { copyText } from '../../lib/clipboard.js';
  import { fileUrl } from '../../lib/fileUrl.js';
  import { timeAgo } from '../../lib/analysisViews.js';
  import { proofLabel, slideTag } from '../../lib/proofList.js';
  import { sceneColorAt } from '../../lib/scenes.js';
  import { postKind } from '../../lib/post.js';
  import MarkPosted from './MarkPosted.svelte';
  import {
    draftLine, draftPicture, draftPill, findDrafts, homeDrafts, isPosted, labelledDrafts, postedOn, readyToPost, recentDrafts,
    shortLink,
  } from './postHome.js';

  let {
    caseId = '',
    /** The case's drafts as `GET /drafts` lists them, newest first, or null before the first read. */
    drafts = null,
    /** The case's proofs as `GET /proofs` lists them, or null before the first read. */
    proofs = null,
    /** The case's media by path (`kind`, `thumbnail`), for the pictures of posts that carry no proof. */
    media = new Map(),
    onnew,
    /** `(draft)`: open this draft. */
    onopen,
    /** The Open list, every draft. */
    onall,
    /** `(row)`: start a Geolocation post of this proof. */
    onproof,
    /** `(series)`: start the video thread of this video's proofs. */
    onthread,
    /** `(row)`: start it the same way, for a post already out, the header's Mark as posted open. */
    onposted,
    /** `(draft, url)`: mark this post posted, with this link or none (null). */
    onmark,
    /** `(draft)`: Not posted, for a post marked posted by mistake. */
    onunmark,
    /** `(draft)`: ask to delete this post (the composer holds the dialog). */
    ondelete,
    /** `(name)`: open this proof in Geo Proof. */
    onproofopen,
  } = $props();

  let query = $state('');

  const loading = $derived(drafts === null || proofs === null);
  // each post with its label: its name, or where and when it is about (`postLabel`)
  const labelled = $derived(labelledDrafts(drafts ?? [], proofs ?? []));
  const parts = $derived(homeDrafts(labelled));
  const recent = $derived(recentDrafts(parts.progress));
  const posted = $derived(recentDrafts(parts.posted));
  const found = $derived(findDrafts(labelled, query).slice(0, 8));
  const ready = $derived(readyToPost(proofs ?? [], drafts ?? []));

  function find(event) {
    if (event.key !== 'Enter') return;
    event.preventDefault();
    if (found[0]) onopen?.(found[0]);
  }

  const picture = (draft) => draftPicture(draft, proofs, media);
  // The proof a post's card is about, while the case still lists it.
  const draftProof = (draft) => (draft?.proof ? (proofs ?? []).find((row) => row.png === draft.proof)?.name ?? null : null);

  // A card's ⋯, under it or at the pointer for a right-click: a post's, or a waiting proof's.
  // Raw, so `menuFor` meets the card's own row rather than a proxy of it.
  let menu = $state.raw(null); // { draft?, proof?, anchor?, at? }
  // Mark as posted… on a post's card: its popover, where its menu stood.
  let marking = $state.raw(null); // { draft, anchor?, at? }
  const menuFor = (one) => (menu && (menu.draft === one || menu.proof === one)) || marking?.draft === one;
  function openMenu(item, anchor) {
    menu = menuFor(item.draft ?? item.proof) ? null : { ...item, anchor };
  }
  function context(event, item) {
    event.preventDefault();
    menu = { ...item, at: { x: event.clientX, y: event.clientY } };
  }
  function act(what) {
    const { draft, proof, anchor, at } = menu;
    menu = null;
    if (what === 'open') onopen?.(draft);
    else if (what === 'copy') copyText(draft.posted.url, { said: 'Link copied' });
    else if (what === 'delete') ondelete?.(draft);
    else if (what === 'mark') marking = { draft, anchor, at };
    else if (what === 'unmark') onunmark?.(draft);
    else if (what === 'write') onproof?.(proof);
    else if (what === 'posted') onposted?.(proof);
    else if (what === 'proof') onproofopen?.(draft ? draftProof(draft) : proof.name);
  }

  function mark(url) {
    const { draft } = marking;
    marking = null;
    onmark?.(draft, url);
  }
</script>

{#snippet draftPic(draft)}
  {@const pic = picture(draft)}
  {#if pic}
    <img src={fileUrl(caseId, pic)} alt="" loading="lazy" decoding="async" />
  {:else}
    <Icon name={postKind(draft.kind).icon} size={24} />
  {/if}
{/snippet}

{#snippet postCard(draft)}
  {@const pill = draftPill(draft)}
  <div class="ph-card post-card" role="presentation" oncontextmenu={(event) => context(event, { draft })}>
    <button type="button" class="ph-open" onclick={() => onopen?.(draft)} title={`Open ${draft.label}`}>
      <span class="ph-pic dark-surface">
        {@render draftPic(draft)}
        <span class="ph-pill {pill.state}">{pill.label}</span>
      </span>
      <span class="ph-card-words">
        <span class="ph-title" dir="auto">{draft.label}</span>
        <span class="ph-said"><span class="ph-line">{draftLine(draft)}</span><span class="ph-when">{pill.state === 'posted' ? postedOn(draft) : timeAgo(draft.updated_at)}</span></span>
      </span>
    </button>
    {#if draft.posted?.url}
      <a class="ph-out" href={draft.posted.url} target="_blank" rel="noreferrer" title="Open the post">
        <Icon name="external" size={11} /><span>{shortLink(draft.posted.url)}</span>
      </a>
    {/if}
    <button type="button" class="ph-more" aria-label={`More for ${draft.label}`} title="Open, mark or delete this post" aria-haspopup="menu"
      aria-expanded={!!menuFor(draft)} onclick={(event) => openMenu({ draft }, event.currentTarget)}>
      <Icon name="more" size={13} stroke={2.6} />
    </button>
  </div>
{/snippet}

{#snippet proofPic(row)}
  {#if row.thumb || row.png}<img src={fileUrl(caseId, row.thumb ?? row.png)} alt="" loading="lazy" decoding="async" />{:else}<Icon name="proof" size={26} />{/if}
{/snippet}

<div class="ph" data-testid="post-home">
  <div class="ph-col">
    <div class="ph-start">
      <button type="button" class="btn btn-primary ph-new" onclick={() => onnew?.()}><Icon name="plus" size={14} /> New post</button>
      <label class="ph-find">
        <Icon name="search" size={15} />
        <input bind:value={query} onkeydown={find} placeholder="Find a post by name, place or link…" aria-label="Find a post by name, place or link" />
        {#if query}
          <button type="button" class="ph-clear" aria-label="Clear search" title="Clear search" onclick={() => (query = '')}><Icon name="x" size={12} /></button>
        {/if}
      </label>
    </div>

    {#if query.trim()}
      <div class="ph-found" role="group" aria-label="Drafts found">
        {#each found as draft, i (draft.name)}
          <button type="button" class="ph-hit" class:first={i === 0} onclick={() => onopen?.(draft)}
            title={i === 0 ? `Open ${draft.label} (Enter)` : `Open ${draft.label}`}>
            <span class="ph-hit-pic">{@render draftPic(draft)}</span>
            <span class="ph-hit-title" dir="auto">{draft.label}</span>
            <span class="ph-pill flat {draftPill(draft).state}">{draftPill(draft).label}</span>
            <span class="ph-said">{draftLine(draft)}</span>
            <span class="ph-when">{timeAgo(draft.updated_at)}</span>
          </button>
        {:else}
          <p class="ph-none">No post by that name or place.</p>
        {/each}
      </div>
    {:else}
      {#if recent.length}
        <div class="ph-head">
          <h4>In progress</h4>
          {#if parts.progress.length > recent.length}
            <button type="button" class="ph-link" onclick={() => onall?.()}>All {parts.progress.length} in progress</button>
          {/if}
        </div>
        <div class="ph-cards" data-part="progress">
          {#each recent as draft (draft.name)}{@render postCard(draft)}{/each}
        </div>
      {:else if loading}
        <div class="ph-head"><h4>In progress</h4></div>
        <div class="ph-cards" aria-busy="true">
          {#each [0, 1, 2] as n (n)}<span class="ph-card ghost"><span class="ph-pic"></span><span class="ph-card-words"><span class="ph-bar"></span></span></span>{/each}
        </div>
      {/if}

      {#if ready.photos.length || ready.videos.length}
        <div class="ph-head">
          <span class="ph-titles"><h4>Ready to post</h4><span class="ph-sub">Proofs with no post yet</span></span>
        </div>
        {#if ready.photos.length}
          <div class="ph-cards">
            {#each ready.photos as row (row.name)}
              <div class="ph-card post-card" role="presentation" oncontextmenu={(event) => context(event, { proof: row })}>
                <button type="button" class="ph-open" onclick={() => onproof?.(row)} title={`Write the geolocation post of ${proofLabel(row)}`}>
                  <span class="ph-pic dark-surface">{@render proofPic(row)}</span>
                  <span class="ph-card-words">
                    <span class="ph-title" dir="auto">{proofLabel(row)}</span>
                    <span class="ph-said"><span class="ph-line"><Icon name="crosshair" size={11} /> Geolocation</span><span class="ph-when">{timeAgo(row.updated_at)}</span></span>
                  </span>
                </button>
                <button type="button" class="ph-more" aria-label={`More for ${proofLabel(row)}`} title="Write its post, or mark it posted" aria-haspopup="menu"
                  aria-expanded={!!menuFor(row)} onclick={(event) => openMenu({ proof: row }, event.currentTarget)}>
                  <Icon name="more" size={13} stroke={2.6} />
                </button>
              </div>
            {/each}
          </div>
        {/if}
        {#if ready.videos.length}
          <div class="ph-videos">
            {#each ready.videos as series (series.video)}
              <div class="ph-video">
                <div class="ph-video-head">
                  <span class="ph-video-icon"><Icon name="video" size={15} /></span>
                  <h5 dir="auto">{series.title}</h5>
                  <span class="ph-count">{series.count} {series.count === 1 ? 'slide' : 'slides'}</span>
                  {#if series.thread}
                    <button type="button" class="btn btn-sm ph-series" onclick={() => onthread?.(series)}
                      title={`Post the ${series.postable} proofs of ${series.title} as one thread`}>
                      <Icon name="video" size={13} /> Video thread
                    </button>
                  {/if}
                </div>
                {#if series.slides.length}
                  <div class="ph-chips">
                    {#each series.slides as row (row.name)}
                      {@const tag = slideTag(row, { short: true })}
                      <button type="button" class="ph-chip" style:--scene={sceneColorAt(row.order)} onclick={() => onproof?.(row)}
                        oncontextmenu={(event) => context(event, { proof: row })} title={`Write the geolocation post of ${proofLabel(row)}`}>
                        <span class="ph-chip-pic">{#if row.thumb || row.png}<img src={fileUrl(caseId, row.thumb ?? row.png)} alt="" loading="lazy" decoding="async" />{/if}</span>
                        <span class="ph-dot" aria-hidden="true"></span>
                        <span class="ph-chip-name" dir="auto">{proofLabel(row)}</span>
                        {#if tag?.where}<span class="ph-chip-time">{tag.where}</span>{/if}
                      </button>
                    {/each}
                  </div>
                {/if}
              </div>
            {/each}
          </div>
        {/if}
      {/if}

      {#if posted.length}
        <div class="ph-head">
          <h4>Posted</h4>
          {#if parts.posted.length > posted.length}
            <button type="button" class="ph-link" onclick={() => onall?.()}>All {parts.posted.length} posted</button>
          {:else}
            <span class="ph-count">The latest first</span>
          {/if}
        </div>
        <div class="ph-cards" data-part="posted">
          {#each posted as draft (draft.name)}{@render postCard(draft)}{/each}
        </div>
      {/if}
    {/if}
  </div>
</div>

{#if menu?.draft}
  {@const draft = menu.draft}
  <FloatingMenu anchor={menu.anchor ?? null} at={menu.at ?? null} width={220} label={draft.label} onclose={() => (menu = null)}>
    <p class="fm-head" dir="auto">{draft.label}</p>
    <button type="button" class="fm-item" onclick={() => act('open')}><Icon name="folderOpen" size={14} /><span class="fm-grow">Open</span></button>
    {#if draftProof(draft)}
      <button type="button" class="fm-item" title="Open its proof in Geo Proof" onclick={() => act('proof')}>
        <Icon name="proof" size={14} /><span class="fm-grow">Open the proof</span></button>
    {/if}
    {#if !isPosted(draft)}
      <button type="button" class="fm-item" title="Say it went out, with its link if you have it" onclick={() => act('mark')}>
        <Icon name="flag" size={14} /><span class="fm-grow">Mark as posted…</span></button>
    {:else}
      {#if draft.posted?.url}
        <a class="fm-item" href={draft.posted.url} target="_blank" rel="noreferrer" onclick={() => (menu = null)}>
          <Icon name="external" size={14} /><span class="fm-grow">See the post</span></a>
        <button type="button" class="fm-item" onclick={() => act('copy')}><Icon name="copy" size={14} /><span class="fm-grow">Copy link</span></button>
      {/if}
      <button type="button" class="fm-item" title="Back to Draft, for a post marked posted by mistake" onclick={() => act('unmark')}>
        <Icon name="undo" size={14} /><span class="fm-grow">Not posted</span></button>
    {/if}
    <div class="fm-sep"></div>
    <button type="button" class="fm-item danger" title="Send it to the Trash, from where it can be restored" onclick={() => act('delete')}>
      <Icon name="trash" size={14} /><span class="fm-grow">Delete…</span></button>
  </FloatingMenu>
{:else if menu?.proof}
  {@const proof = menu.proof}
  <FloatingMenu anchor={menu.anchor ?? null} at={menu.at ?? null} width={220} label={proofLabel(proof)} onclose={() => (menu = null)}>
    <p class="fm-head" dir="auto">{proofLabel(proof)}</p>
    <button type="button" class="fm-item" onclick={() => act('write')}><Icon name="post" size={14} /><span class="fm-grow">Write its post</span></button>
    <button type="button" class="fm-item" title="Open it in Geo Proof" onclick={() => act('proof')}>
      <Icon name="proof" size={14} /><span class="fm-grow">Open the proof</span></button>
    <button type="button" class="fm-item" title="Start its post and say it went out" onclick={() => act('posted')}>
      <Icon name="flag" size={14} /><span class="fm-grow">Mark as posted…</span></button>
  </FloatingMenu>
{/if}

{#if marking}
  <MarkPosted anchor={marking.anchor ?? null} at={marking.at ?? null} align="end" onsubmit={mark} oncancel={() => (marking = null)} />
{/if}

<style>
  .ph {
    position: absolute;
    inset: 0;
    overflow-y: auto;
    background:
      radial-gradient(circle at 1px 1px, rgba(148, 163, 196, 0.07) 1px, transparent 0) 0 0 / 22px 22px,
      var(--bg-0);
  }
  .ph-col { max-width: 1060px; margin: 0 auto; padding: 26px 28px 44px; }

  .ph-start { display: flex; align-items: center; gap: 14px; }
  .ph-new { flex: none; height: 36px; padding: 0 16px; font-size: var(--fs-sm); }
  .ph-find {
    flex: 1;
    display: flex;
    align-items: center;
    gap: 9px;
    max-width: 520px;
    height: 36px;
    padding: 0 14px;
    border: 1px solid var(--border);
    border-radius: var(--r-lg);
    background: var(--bg-1);
    color: var(--text-3);
  }
  .ph-find:focus-within { border-color: var(--accent); }
  .ph-find input { flex: 1; min-width: 0; border: 0; outline: 0; background: transparent; color: var(--text-1); font: inherit; font-size: var(--fs-sm); }
  .ph-clear { display: flex; color: var(--text-3); }
  .ph-clear:hover { color: var(--text-1); }

  .ph-head { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; margin: 24px 0 10px; }
  h4 { margin: 0; color: var(--text-3); font-size: 10.5px; font-weight: 700; letter-spacing: 0.07em; text-transform: uppercase; }
  .ph-count { color: var(--text-3); font-size: var(--fs-xs); }
  .ph-titles { display: flex; flex-direction: column; gap: 3px; min-width: 0; }
  .ph-sub { color: var(--text-3); font-size: var(--fs-xs); }
  .ph-link { color: var(--text-2); font-size: var(--fs-xs); }
  .ph-link:hover { color: var(--accent); }

  .ph-cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(186px, 1fr)); gap: 12px; }
  .ph-cards + .ph-videos { margin-top: 12px; }
  .ph-card {
    display: flex;
    flex-direction: column;
    min-width: 0;
    padding: 0;
    overflow: hidden;
    border: 1px solid var(--border);
    border-radius: var(--r-lg);
    background: var(--bg-1);
    text-align: left;
    transition: border-color 0.14s var(--ease), transform 0.14s var(--ease), box-shadow 0.14s var(--ease);
  }
  .ph-card:not(.ghost):hover { border-color: var(--accent); transform: translateY(-2px); box-shadow: var(--shadow-2); }
  .ph-card:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  /* a card with a menu, a post's or a waiting proof's: its press, a post's link once posted, and its ⋯ */
  .post-card { position: relative; }
  .ph-open { display: flex; flex-direction: column; min-width: 0; padding: 0; text-align: left; }
  .ph-open:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; border-radius: var(--r-lg); }
  .ph-more {
    position: absolute;
    top: 6px;
    right: 6px;
    display: grid;
    place-items: center;
    width: 24px;
    height: 24px;
    border-radius: var(--r-sm);
    background: color-mix(in srgb, var(--bg-0) 72%, transparent);
    color: var(--text-1);
    opacity: 0;
    transition: opacity 0.12s var(--ease);
  }
  .post-card:hover .ph-more, .ph-more:focus-visible, .ph-more[aria-expanded='true'] { opacity: 1; }
  .ph-more:hover { background: var(--bg-3); }
  @media (hover: none) { .ph-more { opacity: 1; } }
  .ph-out {
    display: flex;
    align-items: center;
    gap: 5px;
    min-width: 0;
    margin: -3px 10px 9px;
    color: var(--text-2);
    font-family: var(--font-mono);
    font-size: 11px;
  }
  .ph-out span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .ph-out:hover { color: var(--accent); }
  .ph-out :global(svg) { flex: none; }
  .ph-pic { position: relative; }
  .ph-pill {
    position: absolute;
    top: 7px;
    left: 7px;
    max-width: calc(100% - 44px);
    overflow: hidden;
    padding: 2px 8px;
    border-radius: 999px;
    background: color-mix(in srgb, var(--bg-0) 82%, transparent);
    color: var(--text-2);
    font-size: 10.5px;
    font-weight: 650;
    text-overflow: ellipsis;
    white-space: nowrap;
    box-shadow: 0 0 0 1px var(--border);
  }
  .ph-pill.flat { position: static; flex: none; box-shadow: none; background: var(--bg-3); }
  .ph-pill.posted { background: color-mix(in srgb, var(--ok) 22%, var(--bg-0)); color: var(--ok); box-shadow: none; }
  .ph-pill.changed { background: color-mix(in srgb, var(--warn) 24%, var(--bg-0)); color: var(--warn); box-shadow: none; }
  .ph-pic {
    display: grid;
    place-items: center;
    aspect-ratio: 16 / 10;
    overflow: hidden;
    border-bottom: 1px solid var(--border);
    background: color-mix(in srgb, var(--bg-0) 70%, #000);
    color: var(--text-3);
  }
  .ph-pic img { width: 100%; height: 100%; object-fit: contain; }
  .ph-card-words { display: flex; flex-direction: column; gap: 4px; padding: 8px 10px 9px; min-width: 0; }
  .ph-title { overflow: hidden; color: var(--text-1); font-size: var(--fs-sm); font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
  .ph-said { display: flex; align-items: center; gap: 8px; min-width: 0; color: var(--text-3); font-size: var(--fs-xs); }
  /* a block, so a long line ends in an ellipsis instead of being cut mid-word */
  .ph-line { display: block; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .ph-line :global(svg) { vertical-align: -2px; margin-right: 4px; }
  .ph-when { flex: none; color: var(--text-3); font-size: var(--fs-xs); margin-left: auto; }
  .ghost .ph-pic { background: var(--bg-2); }
  .ph-bar { width: 60%; height: 10px; border-radius: 3px; background: var(--bg-3); }
  .ghost { animation: breathe 1.4s ease-in-out infinite; }
  @keyframes breathe { 50% { opacity: 0.55; } }
  @media (prefers-reduced-motion: reduce) { .ghost { animation: none; } }

  .ph-videos { display: flex; flex-direction: column; gap: 10px; }
  .ph-video {
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 12px;
    border: 1px solid var(--border);
    border-radius: var(--r-lg);
    background: var(--bg-1);
  }
  .ph-video-head { display: flex; align-items: center; gap: 9px; min-width: 0; }
  .ph-video-icon { display: grid; place-items: center; flex: none; width: 26px; height: 26px; border-radius: 50%; background: var(--accent-soft); color: var(--accent); }
  h5 { margin: 0; min-width: 0; overflow: hidden; color: var(--text-1); font-size: var(--fs-sm); font-weight: 650; text-overflow: ellipsis; white-space: nowrap; }
  .ph-series { margin-left: auto; flex: none; gap: 6px; }
  .ph-chips { display: flex; flex-wrap: wrap; gap: 6px; }
  .ph-chip {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    max-width: 100%;
    height: 30px;
    padding: 0 10px 0 3px;
    border: 1px solid color-mix(in srgb, var(--scene) 45%, var(--border));
    border-radius: 999px;
    background: color-mix(in srgb, var(--scene) 9%, var(--bg-1));
    color: var(--text-1);
    font-size: var(--fs-xs);
    transition: background-color 0.12s var(--ease), border-color 0.12s var(--ease);
  }
  .ph-chip:hover { border-color: var(--scene); background: color-mix(in srgb, var(--scene) 18%, var(--bg-1)); }
  .ph-chip:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  .ph-chip-pic { flex: none; width: 36px; height: 22px; overflow: hidden; border-radius: 999px; background: var(--bg-3); }
  .ph-chip-pic img { width: 100%; height: 100%; object-fit: cover; }
  .ph-dot { flex: none; width: 7px; height: 7px; border-radius: 50%; background: var(--scene, var(--accent)); }
  .ph-chip-name { min-width: 0; overflow: hidden; font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
  .ph-chip-time { flex: none; color: var(--text-2); font-variant-numeric: tabular-nums; }

  .ph-found { display: flex; flex-direction: column; gap: 4px; margin-top: 16px; max-width: 680px; }
  .ph-hit {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 6px 12px 6px 6px;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: var(--bg-1);
    text-align: left;
  }
  .ph-hit:hover, .ph-hit.first { border-color: var(--accent); }
  .ph-hit-pic { display: grid; place-items: center; flex: none; width: 64px; height: 40px; overflow: hidden; border-radius: var(--r-sm); background: var(--bg-3); color: var(--text-3); }
  .ph-hit-pic img { width: 100%; height: 100%; object-fit: cover; }
  .ph-hit-title { min-width: 0; overflow: hidden; color: var(--text-1); font-size: var(--fs-sm); font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
  .ph-none { margin: 10px 4px; color: var(--text-3); font-size: var(--fs-sm); }
</style>
