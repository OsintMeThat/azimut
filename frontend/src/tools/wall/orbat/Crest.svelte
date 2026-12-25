<script>
  /**
   * The crest of a force or a unit: from the computer or from the case, asked where it was pressed.
   * One dropped on a card or pasted with one picked comes in by `wear`.
   */
  import ContextMenu from '../../../components/ContextMenu.svelte';
  import { toast } from '../../../lib/state.svelte.js';
  import { setCrest } from '../../../lib/wall/orbatActs.js';
  import PickOne from '../card/PickOne.svelte';

  let { wall } = $props();

  let input = $state();
  let menu = $state.raw(null);
  /** `{ id, anchor }`: the one it is for. */
  let asked = $state.raw(null);
  let picking = $state(false);

  export function ask(id, at, anchor) {
    asked = { id, anchor };
    menu = { at, title: `The crest of ${wall.nameOf(id)}`, items: [
      { label: 'From the computer', icon: 'upload', run: () => input.click() },
      { label: 'From the case', icon: 'image', run: () => (picking = true) },
    ] };
  }
  const put = (id, what) => setCrest(wall, id, what).catch((error) => toast(error.message, 'danger'));
  export function wear(id, files) {
    const file = [...files].find((one) => one.type.startsWith('image/'));
    return file ? put(id, { file }) : void toast('Only a picture can be a crest.', 'warn');
  }
</script>

<ContextMenu {menu} onclose={() => (menu = null)} />
<input bind:this={input} type="file" accept="image/*" hidden aria-label="A crest from the computer" onchange={(event) => { const { files } = event.currentTarget; if (files.length) void wear(asked.id, files); event.currentTarget.value = ''; }} />
{#if picking}
  <PickOne caseId={wall.state.caseId} anchor={asked.anchor} types={['media', 'capture']} make={[]} order="-created" label="A crest from the case" placeholder="Search the pictures…"
    onpick={(picture) => put(asked.id, { media: picture.id })} onclose={() => (picking = false)} />
{/if}
