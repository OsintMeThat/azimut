<script>
  /**
   * The pictures of a card: pressed, one opens large; the first is the one the card shows. The
   * dashed tile adds one from the case, from the computer, or dropped on it.
   */
  import ConfirmDialog from '../../../components/ConfirmDialog.svelte';
  import ContextMenu from '../../../components/ContextMenu.svelte';
  import Icon from '../../../components/Icon.svelte';
  import MediaViewer from '../../../components/MediaViewer.svelte';
  import { carriesOutsideFiles } from '../../../lib/drag.js';
  import { fileUrl } from '../../../lib/fileUrl.js';
  import { caseState, reloadCaseSoon, toast } from '../../../lib/state.svelte.js';
  import { api } from '../../../lib/api.js';
  import { addPictures, dropPicture, facePicture, readPictures } from '../../../lib/wall/cardActs.js';
  import PickOne from './PickOne.svelte';

  let { wall, entity } = $props();

  let images = $state([]);
  let tile = $state();
  let input = $state();
  let menu = $state(null);
  let picking = $state(false);
  let over = $state(false);
  let busy = $state(false);
  let viewing = $state(null);
  let asking = $state(null);
  let asked = 0;

  const caseId = $derived(wall.state.caseId);
  const crest = $derived(entity.type === 'organization');
  const shown = $derived([...images].sort((a, b) => Number(b.primary) - Number(a.primary)));
  const items = $derived(shown.map((image) => ({ key: image.id, path: image.path, kind: 'image', name: image.title ?? image.filename ?? entity.label, poster: image.thumbnail })));

  // read again when the card changes, and when an act (or an Undo) changed the case
  $effect(() => {
    const id = entity.id;
    void caseState.rev;
    void entity.picture;
    const turn = ++asked;
    readPictures(wall, id).then((next) => { if (turn === asked) images = next; }).catch(() => { if (turn === asked) images = []; });
  });

  async function add(what) {
    if (busy) return;
    busy = true;
    try {
      images = await addPictures(wall, entity.id, what);
    } catch (e) {
      toast(e.message, 'danger');
    } finally {
      busy = false;
    }
  }
  const files = (list) => {
    const pictures = [...list].filter((file) => file.type.startsWith('image/'));
    if (pictures.length) void add({ files: pictures });
    else if (list.length) toast('Only a picture can go on a card.', 'warn');
  };
  const told = (promise) => promise.catch((e) => toast(e.message, 'danger'));

  function addMenu() {
    const box = tile.getBoundingClientRect();
    menu = { at: { x: box.left, y: box.bottom + 4 }, title: crest ? 'A crest or a picture' : 'A picture', items: [
      { label: 'From the case', icon: 'image', run: () => (picking = true) },
      { label: 'From the computer', icon: 'upload', run: () => input.click() },
    ] };
  }
  function pictureMenu(event, image) {
    event.preventDefault();
    const first = images.find((one) => one.primary);
    menu = { at: { x: event.clientX || event.currentTarget.getBoundingClientRect().left, y: event.clientY || event.currentTarget.getBoundingClientRect().bottom }, title: image.title ?? image.filename ?? 'Picture', items: [
      { label: 'Show it on the card', icon: 'star', disabled: image.primary, run: () => told(facePicture(wall, entity.id, image.id, first?.id)) },
      { label: 'Take it off', icon: 'x', danger: true, run: () => (image.direct ? (asking = image) : told(dropPicture(wall, entity.id, image))) },
    ] };
  }
  /** A picture that came from the computer is kept nowhere else: asked first, and no Undo pretends otherwise. */
  async function destroy() {
    const here = wall.mark();
    busy = true;
    try {
      await api.del(`/api/cases/${encodeURIComponent(caseId)}/entities/${entity.id}/images/${asking.id}`);
      asking = null;
      reloadCaseSoon();
      if (!here()) return;
      await wall.reload();
      images = await readPictures(wall, entity.id);
    } catch (e) {
      toast(e.message, 'danger');
    } finally {
      busy = false;
    }
  }
</script>

<div class="strip" role="group" aria-label="Pictures" class:over
  ondragover={(event) => { if (carriesOutsideFiles(event)) { event.preventDefault(); event.stopPropagation(); over = true; } }}
  ondragleave={() => (over = false)}
  ondrop={(event) => { if (!carriesOutsideFiles(event) || !event.dataTransfer.files.length) return; event.preventDefault(); event.stopPropagation(); over = false; files(event.dataTransfer.files); }}>
  {#each shown as image (image.id)}
    <button type="button" class="shot" class:crest aria-label={`Look at ${image.title ?? image.filename ?? 'the picture'}`} title="Open it, right-click for more"
      onclick={() => (viewing = image.id)} oncontextmenu={(event) => pictureMenu(event, image)}>
      <img src={fileUrl(caseId, image.thumbnail ?? image.path)} alt="" loading="lazy" draggable="false" />
    </button>
  {/each}
  <button type="button" class="shot add" class:wide={!shown.length} bind:this={tile} disabled={busy} aria-haspopup="menu" aria-label={crest ? 'Add a crest or a picture' : 'Add a picture'} onclick={addMenu}>
    <Icon name="plus" size={15} />{#if !shown.length}<span>{crest ? 'A crest or a picture' : 'A picture'}</span>{/if}
  </button>
  <input bind:this={input} type="file" accept="image/*" multiple hidden onchange={(event) => { files(event.currentTarget.files); event.currentTarget.value = ''; }} />
</div>

<ContextMenu {menu} onclose={() => (menu = null)} />
{#if picking}
  <PickOne {caseId} anchor={tile} types={['media', 'capture']} make={[]} order="-created" label="A picture of the case" placeholder="Search the pictures…"
    onpick={(picked) => add({ media: [picked.id] })} onclose={() => (picking = false)} />
{/if}
{#if viewing}<MediaViewer {caseId} {items} current={viewing} onmove={(key) => (viewing = key)} onclose={() => (viewing = null)} />{/if}
{#if asking}
  <ConfirmDialog title="Delete this picture?" message="It came from the computer, so the case holds no other copy." detail="It cannot be brought back." confirmLabel="Delete" tone="danger" {busy} onconfirm={destroy} oncancel={() => (asking = null)} />
{/if}

<style>
  .strip { display: flex; gap: 6px; overflow-x: auto; padding: 2px; margin: -2px; border-radius: var(--r-md); scrollbar-width: thin; }
  .strip.over { box-shadow: 0 0 0 2px var(--accent); }
  .shot { display: grid; flex: none; place-items: center; overflow: hidden; width: 58px; height: 58px; border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--bg-2); cursor: pointer; }
  .shot img { width: 100%; height: 100%; object-fit: cover; object-position: 50% 22%; }
  .shot.crest img { object-fit: contain; object-position: center; padding: 3px; }
  .shot:hover { border-color: var(--border-strong); }
  .shot:focus-visible { outline: 2px solid var(--accent); outline-offset: 0; }
  .shot:first-child:not(.add) { border-color: var(--border-strong); }
  .add { border-style: dashed; border-color: var(--border-strong); background: none; color: var(--text-2); }
  .add:hover { border-color: var(--accent); color: var(--text-1); }
  .add.wide { display: flex; justify-content: center; gap: 7px; width: 100%; height: 40px; font-size: var(--fs-xs); }
</style>
