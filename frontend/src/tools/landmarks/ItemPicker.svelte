<script>
  /**
   * What a clue, a traced element or a pattern's thing is, asked again: the kind picker opened on it, the same
   * in every mode and wherever it was asked from (a double click on the photo, the plan, the layout from
   * above or the list, the card's kind button). The kinds its form takes, then More precise…: an
   * OpenStreetMap tag, an Overpass filter, a pasted query's things or a script, each naming it more closely
   * while its kind still says how it is drawn. From above a tag read as a kind its form does not take names
   * it all the same, its kind kept. A pick is an edit an undo takes back.
   */
  import KindPicker from './KindPicker.svelte';
  import { kindForTag } from '../../lib/landmarks/tags.js';
  import { aboveKind, kindsFor } from '../../lib/landmarks/draw.js';
  import { UNSOUGHT } from '../../lib/landmarks/above/pattern.js';
  import { namedOf } from '../../lib/landmarks/named.js';

  let {
    /** The search (state.svelte.js). */
    search,
    /** The clue, element or thing asked about, by id. */
    id,
    /** Where it opens, pixels in its pane, and the pane's size. */
    x = 0,
    y = 0,
    width = 0,
    height = 0,
    /** Whether it stays inside its pane; else it may stand over what is round it, kept on screen. */
    bounded = false,
    onclose = () => {},
    /** What reads the tags and checks the filters, handed in by tests. */
    read = undefined,
    filters = undefined,
  } = $props();

  const item = $derived(search.items.find((one) => one.id === id) ?? null);
  const above = $derived(search.mode === 'above');
  const pattern = $derived(search.mode === 'pattern');
  /** The tags a clue or an element can name are those of its geometry; a pattern's thing may be of any. */
  const form = $derived(pattern ? null : (item?.form ?? item?.shape?.kind ?? 'point'));
  const only = $derived(above ? kindsFor(form) : null);
  /** A vehicle gives the scale alone and an empty outline rules out: named by nothing more than its kind (the route refuses it). */
  const unsought = $derived(above && UNSOUGHT.includes(item?.kind));
  /** A pasted query's things, offered first: from above only those its form takes. */
  const fromQuery = $derived(pattern || unsought ? [] : above ? search.queryThings.filter((thing) => only.includes(thing.kind) && !UNSOUGHT.includes(thing.kind)) : search.queryThings);

  /** The kind a pick gives it: from above, one its form takes. */
  const kindFor = (kind) => (above ? aboveKind(kind, form, item?.kind) : kind);

  // what is asked about is read before the picker closes: closing lets its host's question go
  function take(patch) {
    const asked = item;
    onclose();
    if (!asked) return;
    search.updateClue(asked.id, patch);
    search.setFocus(asked.id);
  }

  /** The script editor opened on it: Use as a thing names it by the query. */
  function script() {
    const asked = item;
    // the script comes back after the picker is gone: what fits its form is read now
    const [wasAbove, wasForm] = [above, form];
    const named = (kind) => (wasAbove ? aboveKind(kind, wasForm, asked?.kind) : kind);
    onclose();
    if (!asked) return;
    // one named by a script opens on it, in Free
    search.openScript({ query: asked.query ?? '', kind: asked.kind, onuse: ({ kind, query }) => search.updateClue(asked.id, { kind: named(kind), query }) });
  }
</script>

{#if item}
  <KindPicker
    {bounded}
    {x}
    {y}
    {width}
    {height}
    heading="What is it?"
    current={item.kind}
    currentTag={item.tag ?? null}
    {only}
    tags={!unsought}
    {form}
    prepared={search.loadedId}
    {read}
    {filters}
    onpick={(kind) => take({ kind, tag: null })}
    onpicktag={(entry) => take({ kind: kindFor(kindForTag(entry, item?.kind ?? null, form ?? 'point')), ...namedOf(entry) })}
    {onclose}
    search={pattern || unsought ? null : search}
    {fromQuery}
    onscript={unsought ? null : script}
  />
{/if}
