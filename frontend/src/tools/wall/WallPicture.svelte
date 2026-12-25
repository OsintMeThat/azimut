<script>
  /**
   * The wall as a picture or a page to print: what goes in and what is hidden on the left, the
   * picture itself on the right. What is hidden is hidden in the file, not on this preview alone.
   */
  import ExportFolderPicker from '../../components/ExportFolderPicker.svelte';
  import Icon from '../../components/Icon.svelte';
  import Modal from '../../components/Modal.svelte';
  import PutInNote from '../../components/PutInNote.svelte';
  import { destinationLabel, readDestinations } from '../../lib/exportDest.js';
  import { copyPlateImage, plateScale, revealPlates, writePlate } from '../../lib/plateExport.js';
  import { toast, uiState } from '../../lib/state.svelte.js';
  import { workDone } from '../../lib/supportAsk.svelte.js';
  import { wallFigure } from '../../lib/wall/figure.js';
  import { onScreen, wallPicture } from '../../lib/wall/picture.js';
  import { NOT_FOUND } from '../../lib/wall/share.js';

  let { wall, canvas, onclose } = $props();

  // the wall behind a dialog does not move: it is read once
  // svelte-ignore state_referenced_locally
  const drawing = canvas?.drawing?.() ?? null;
  // svelte-ignore state_referenced_locally
  const part = drawing ? onScreen(drawing, canvas?.visible?.()) : null;
  const bare = !drawing?.cards?.length;
  const FORMATS = [
    { id: 'png', label: 'PNG' }, { id: 'svg', label: 'SVG' }, { id: 'pdf', label: 'PDF' },
  ];

  // svelte-ignore state_referenced_locally
  let title = $state(wall.state.title);
  /** The title the page is drawn with, a moment behind the one being typed: with something hidden,
   * each drawing has the server read the case. */
  // svelte-ignore state_referenced_locally
  let titled = $state(title);
  $effect(() => {
    const next = title;
    const wait = setTimeout(() => { titled = next; }, 200);
    return () => clearTimeout(wait);
  });
  let whole = $state(true);
  let theme = $state(uiState.theme === 'light' ? 'light' : 'dark');
  let hideNames = $state(false);
  let hideHomes = $state(false);
  let hideFaces = $state(false);
  let format = $state('png');
  let page = $state.raw(null);
  let shown = $state('');
  let error = $state('');
  let near = $state(false);
  let busy = $state('');
  let destination = $state(null);
  let picking = $state(false);

  $effect(() => {
    readDestinations().then((dirs) => (destination ??= dirs.views), () => {});
  });

  /** The pictures already read, kept from one look to the next. */
  const known = new Map();
  /** What the page is asked to be, and what the one on screen was: until the two are one, nothing leaves. */
  const askedWith = (words) => JSON.stringify([whole, theme, hideNames, hideHomes, hideFaces, words]);
  const asked = $derived(askedWith(title));
  let drawn = $state('');
  const ready = $derived(Boolean(page) && drawn === asked);
  let turn = 0;
  $effect(() => {
    if (bare) return;
    const [mine, how] = [++turn, askedWith(titled)];
    wallPicture({ wall, drawing, region: whole ? null : part, theme, names: !hideNames, homes: !hideHomes, faces: !hideFaces, title: titled, known }).then(
      (made) => { if (mine === turn) [page, drawn, error] = [made, how, '']; },
      (e) => { if (mine === turn) [drawn, error] = ['', `The picture could not be drawn: ${e.message}`]; },
    );
  });
  $effect(() => {
    if (!page) return;
    const address = URL.createObjectURL(new Blob([page.svg], { type: 'image/svg+xml' }));
    shown = address;
    return () => URL.revokeObjectURL(address);
  });

  const scale = $derived(page ? plateScale(page) : 2);
  const hint = $derived({
    svg: 'Stays sharp at any size, and its words can still be searched.',
    png: scale > 1.95 ? 'An image at twice the size of the wall.' : scale >= 1 ? `An image at ${scale.toFixed(1)}× the size of the wall.` : 'An image, smaller than this wall. SVG keeps every detail.',
    pdf: 'One page in the shape of the wall, to print or attach.',
  }[format]);

  /** One of the ways out at a time; the picture on screen is the one that leaves. */
  async function leaveBy(way, go) {
    if (!ready || busy) return;
    busy = way;
    try {
      await go(page);
      onclose?.();
    } catch (e) {
      toast(e.message, 'danger');
    } finally {
      busy = '';
    }
  }
  const save = () => leaveBy('save', async (made) => {
    const { caseId } = wall.state;
    const done = await writePlate(caseId, made, { format });
    toast(`${done.file} saved in ${destinationLabel(done.path)}`, 'ok', 5200, {
      label: 'Show', onClick: () => revealPlates(caseId).catch((e) => toast(e.message, 'warn')),
    });
    workDone();
  });
  const copy = () => leaveBy('copy', async (made) => {
    await copyPlateImage(made);
    toast('Copied as an image', 'ok');
  });
  /** The page as it was when the note asked for it: the dialog has closed by then. */
  const figure = $derived.by(() => {
    const made = page;
    return made ? wallFigure({ wall, draw: () => made }) : null;
  });
</script>

{#snippet choice(label, options, value, pick)}
  <div class="choice" role="radiogroup" aria-label={label}>
    {#each options as one (one.id)}
      <button type="button" role="radio" aria-checked={value === one.id} class:on={value === one.id} onclick={() => pick(one.id)}>{one.label}</button>
    {/each}
  </div>
{/snippet}

<Modal title="Picture of this wall" width="min(1080px, calc(100vw - 48px))" {onclose}>
  {#if bare}
    <p class="bare">Nothing is on this wall yet. Add a card, then come back for its picture.</p>
  {:else}
    <div class="picture">
      <div class="how">
        <label class="named">Title<input class="input" bind:value={title} maxlength="200" autocomplete="off" /></label>
        {#if part}
          <h4>What it shows</h4>
          {@render choice('What it shows', [{ id: true, label: 'All of it' }, { id: false, label: 'What is on screen' }], whole, (id) => (whole = id))}
        {/if}
        <h4>Colours</h4>
        {@render choice('Colours', [{ id: 'light', label: 'Light' }, { id: 'dark', label: 'Dark' }], theme, (id) => (theme = id))}
        <h4>Hide in the file</h4>
        <label class="keep">
          <input type="checkbox" bind:checked={hideNames} onchange={() => { if (hideNames) hideHomes = true; }} />
          <span>Names of people<small>Their accounts, phones, emails and plates too</small></span>
        </label>
        <label class="keep">
          <input type="checkbox" bind:checked={hideHomes} />
          <span>Homes<small>Where they live: its name, its position, its picture</small></span>
        </label>
        <label class="keep">
          <input type="checkbox" bind:checked={hideFaces} />
          <span>Faces<small>Every photo is blurred, crests stay</small></span>
        </label>
        {#if hideNames || hideHomes}<p class="hint">{NOT_FOUND}</p>{/if}
        <h4>Kind of file</h4>
        {@render choice('Kind of file', FORMATS, format, (id) => (format = id))}
        <p class="hint">{hint}</p>
      </div>
      <div class="what">
        <div class="sheet" class:near>
          {#if error}
            <p class="none" role="alert">{error}</p>
          {:else if shown}
            <button type="button" title={near ? 'See all of it' : 'Look closer'} aria-label={near ? 'See all of it' : 'Look closer'} onclick={() => (near = !near)}>
              <img src={shown} alt="The picture of {page.title}" width={page.width} height={page.height} />
            </button>
          {:else}
            <p class="none" role="status">Drawing the wall…</p>
          {/if}
        </div>
        <footer>
          <span class="where">
            Saved in <span title={destination || undefined}>{destinationLabel(destination ?? '')}</span>
            <button type="button" class="btn btn-ghost btn-sm" onclick={() => (picking = true)}>Change</button>
          </span>
          <span class="room"></span>
          <button type="button" class="btn" disabled={!ready || Boolean(busy)} onclick={copy}><Icon name="copy" size={13} /> {busy === 'copy' ? 'Copying…' : 'Copy'}</button>
          {#if figure}<PutInNote offer={figure} class="btn" role="button" icon={false} disabled={!ready} onput={onclose} />{/if}
          <button type="button" class="btn btn-primary" disabled={!ready || Boolean(busy)} onclick={save}>{busy === 'save' ? 'Saving…' : 'Save the file'}</button>
        </footer>
      </div>
    </div>
  {/if}
</Modal>

{#if picking}
  <ExportFolderPicker kind="views" current={destination ?? ''} onclose={() => (picking = false)} onchosen={(path) => (destination = path)} />
{/if}

<style>
  .bare {
    margin: 12px 0 18px;
    color: var(--text-2);
    font-size: var(--fs-sm);
  }
  .picture {
    display: grid;
    grid-template-columns: 250px minmax(0, 1fr);
    gap: 18px;
    height: min(640px, calc(100vh - 150px));
    min-height: 0;
  }
  .how {
    min-height: 0;
    padding-right: 4px;
    overflow-y: auto;
  }
  .named {
    display: grid;
    gap: 5px;
    color: var(--text-2);
    font-size: var(--fs-xs);
    font-weight: 600;
  }
  h4 {
    margin: 16px 0 7px;
    color: var(--text-2);
    font-size: var(--fs-xs);
    font-weight: 600;
  }
  .choice {
    display: flex;
    padding: 2px;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: var(--bg-0);
  }
  .choice button {
    flex: 1;
    padding: 5px 8px;
    border: 0;
    border-radius: calc(var(--r-md) - 2px);
    background: none;
    color: var(--text-2);
    font-size: var(--fs-sm);
    white-space: nowrap;
    cursor: pointer;
  }
  .choice button:hover {
    color: var(--text-1);
  }
  .choice button.on {
    background: var(--bg-3);
    color: var(--text-1);
  }
  .keep {
    display: grid;
    grid-template-columns: 16px minmax(0, 1fr);
    gap: 9px;
    margin-bottom: 10px;
    color: var(--text-1);
    font-size: var(--fs-sm);
    cursor: pointer;
  }
  .keep input {
    margin: 2px 0 0;
    accent-color: var(--accent);
  }
  .keep small,
  .hint {
    display: block;
    color: var(--text-2);
    font-size: var(--fs-xs);
    line-height: 1.4;
  }
  .hint {
    margin: 7px 2px 0;
  }
  .what {
    display: flex;
    flex-direction: column;
    gap: 12px;
    min-width: 0;
    min-height: 0;
  }
  /* the whole page in the room there is, until it is pressed */
  .sheet {
    display: grid;
    grid-template-rows: minmax(0, 1fr);
    flex: 1;
    min-height: 0;
    padding: 14px;
    overflow: hidden;
    border: 1px solid var(--border);
    border-radius: var(--r-lg);
    background: var(--bg-0);
  }
  .sheet.near {
    display: block;
    overflow: auto;
  }
  .sheet button {
    display: grid;
    grid-template: minmax(0, 1fr) / minmax(0, 1fr);
    place-items: center;
    min-width: 0;
    min-height: 0;
    padding: 0;
    border: 0;
    background: none;
    cursor: zoom-in;
  }
  .sheet.near button {
    display: block;
    cursor: zoom-out;
  }
  .sheet img {
    width: auto;
    max-width: 100%;
    height: auto;
    max-height: 100%;
    object-fit: contain;
    border-radius: 3px;
    box-shadow: var(--shadow-2);
  }
  .sheet.near img {
    max-width: none;
    max-height: none;
  }
  .none {
    margin: auto;
    color: var(--text-2);
    font-size: var(--fs-sm);
  }
  footer {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }
  .where {
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .where span {
    color: var(--text-1);
  }
  .room {
    flex: 1;
  }
  @media (max-width: 860px) {
    .picture {
      grid-template-columns: minmax(0, 1fr);
      height: auto;
      max-height: calc(100vh - 130px);
      overflow-y: auto;
    }
    .sheet {
      height: 46vh;
      flex: none;
    }
  }
</style>
