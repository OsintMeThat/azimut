<script>
  /** One editor for creating or revising a Temporal Claim from Time or Timeline. */
  import { untrack } from 'svelte';
  import { api } from '../lib/api.js';
  import {
    loadRelationTypes, relationQualifier, statementChoices, statementKind, statementReading, statementType,
  } from '../lib/relations.svelte.js';
  import { toast } from '../lib/state.svelte.js';
  import TemporalInput from './TemporalInput.svelte';
  import TemporalTargetPicker from './TemporalTargetPicker.svelte';

  let {
    caseId,
    item = null,
    subject = null,
    initialWhen = '',
    /** The zone `initialWhen` was stated in, from the entry line. */
    initialWhenZone = null,
    initialStatement = '',
    initialRole = '',
    /** Evidence a new claim cites from the start, such as the picture it was read on. */
    initialCites = [],
    initialConfidence = '',
    initialAbout = [],
    initialAt = [],
    /** A count and a state carried over from the entry line, which asks them there. */
    initialFacts = null,
    /** Subjects the entry line named for the first time, created with the claim. */
    initialCreate = [],
    /** Whether the editor says it saved. The entry line says it itself, with an Undo. */
    announce = true,
    onsaved,
    oncancel,
  } = $props();

  let statement = $state('');
  let when = $state('');
  // The clock the date was stated on (`when_zone`): which day a date is, and whose
  // local time a time is.
  let whenZone = $state(null);
  let timeRole = $state('');
  let confidence = $state('');
  let method = $state('');
  let verbatim = $state('');
  let about = $state([]);
  let places = $state([]);
  let cites = $state([]);
  /**
   * What the claim states between two things, when it dates a tie (`engine/statements.py`):
   * a unit's brigade, its leader, a new name. Empty is every other claim, and the form asks
   * nothing until *Date a tie* is pressed.
   */
  let states = $state('');
  let joins = $state([]);
  /** What the tie is in its own words: the new name, a kind of place, *accountant*. */
  let value = $state('');
  let ends = $state(false);
  // What the entry line read shows in the fields a tie of that kind has.
  let count = $state(untrack(() => initialFacts?.count ?? ''));
  let condition = $state(untrack(() => initialFacts?.condition ?? ''));
  let tying = $state(false);
  let loading = $state(false);
  let saving = $state(false);
  let whenValid = $state(true);
  let seeded = false;

  const lockedAbout = $derived(subject ? [subject] : []);
  loadRelationTypes();
  const subjects = $derived([...lockedAbout, ...about]);
  const statable = $derived(subjects.length === 1 ? statementChoices(subjects[0].type) : []);
  const tie = $derived(states ? statementType(states) : null);
  const kind = $derived(statementKind(states, value));
  /** Whether it has one at a time, so that none from that day is an answer. */
  const one = $derived(kind ? kind.one : Boolean(tie?.one));
  const wordsAsk = $derived(tie?.words ? relationQualifier(tie.link) : '');
  const reads = $derived.by(() => {
    if (!tie || !subjects.length) return '';
    const end = { joins: joins[0]?.label, at: places[0]?.label, value: value.trim() }[tie.target];
    return end || one
      ? statementReading(states, subjects[0].label, end, { condition, value: value.trim(), count: counted(), ends })
      : '';
  });
  const placeHint = $derived.by(() => {
    if (tie?.target !== 'at') return 'Where this happened or was observed';
    if (tie.moment) return 'Where it was seen';
    return one ? 'Leave it empty when there is none from that day' : tie.hint;
  });

  /** The field holds something that is no number, which it answers as nothing at all. */
  let noNumber = $state(false);
  const wrongCount = $derived(states === 'equipped-with' && (noNumber || ((count ?? '') !== '' && !(Number.isInteger(Number(count)) && Number(count) >= 1))));
  const counted = () => (states === 'equipped-with' && count ? Number(count) : null);
  /** What the entry line read and no field of the form shows. */
  const carried = $derived(item ? [] : [
    initialFacts?.count != null && states !== 'equipped-with' ? `${initialFacts.count} counted` : '',
    initialFacts?.condition && states !== 'equipped-with' && states !== 'ended' ? initialFacts.condition : '',
    ...initialCreate.map((entry) => `${entry.label} (new)`),
  ].filter(Boolean));

  function choose(key) {
    const choice = statable.find((entry) => entry.key === key);
    // A sentence that wrote itself is the claim's words once it states nothing any more.
    if (!choice && !statement.trim()) statement = reads;
    states = choice?.states ?? '';
    value = choice?.value ?? '';
    condition = (!item && initialFacts?.condition) || '';
    ends = false;
    joins = [];
  }

  /** What the date is of, in a line. */
  const ROLE_HELP = {
    '': 'what the date is of, which can wait',
    occurred: 'when it happened',
    observed: 'when it was seen, filmed or reported',
    valid: 'the span during which it held',
  };
  /** How strongly the claim is supported, in the words the confidence scale is
   *  served with (`engine/links.py` CONFIDENCE_LEVELS). */
  const CONFIDENCE_HELP = {
    '': 'how strongly the claim is supported, once it is weighed',
    certain: 'established and corroborated',
    probable: 'more likely than not, and short of established',
    possible: 'roughly even odds, and it cannot be excluded',
    refuted: 'checked and eliminated, which is a finding rather than a deletion',
  };

  $effect(() => {
    if (seeded) return;
    seeded = true;
    statement = item?.label ?? initialStatement;
    when = item?.raw ?? initialWhen;
    whenZone = item ? (item.tz ?? null) : initialWhenZone;
    timeRole = item?.time_role ?? initialRole;
    confidence = item?.confidence ?? initialConfidence;
    states = item?.states ?? '';
    if (!item) {
      const keep = (entry) => ({ id: entry.id, label: entry.label, type: entry.type, attrs: entry.attrs });
      cites = initialCites.map(keep);
      about = initialAbout.map(keep);
      places = initialAt.map(keep);
    }
  });

  $effect(() => {
    if (!item?.owner_id || !caseId) return;
    let live = true;
    loading = true;
    Promise.all([api.get(`/api/cases/${caseId}/entities/${item.owner_id}/chain`), loadRelationTypes()])
      .then(([chain]) => {
        if (!live) return;
        when = chain.entity.attrs?.when ?? item.raw ?? '';
        whenZone = chain.entity.attrs?.when_zone ?? item.tz ?? null;
        timeRole = chain.entity.attrs?.time_role ?? item.time_role ?? '';
        confidence = chain.entity.attrs?.confidence ?? item.confidence ?? '';
        method = chain.entity.attrs?.method ?? '';
        verbatim = chain.entity.attrs?.verbatim ?? '';
        states = chain.entity.attrs?.states ?? '';
        value = chain.entity.attrs?.value ?? '';
        ends = Boolean(chain.entity.attrs?.ends);
        count = chain.entity.attrs?.count ?? '';
        condition = chain.entity.attrs?.condition ?? '';
        const choices = (type) =>
          (chain.relations ?? [])
            .filter((row) => row.direction === 'out' && row.link.type === type)
            .map((row) => ({ id: row.entity.id, label: row.entity.label, type: row.entity.type, attrs: row.entity.attrs }));
        about = choices('about').filter((choice) => choice.id !== subject?.id);
        joins = choices('joins');
        places = choices('at');
        cites = choices('cites');
        // Left empty when the claim wrote it itself, so it goes on following what it states.
        const said = chain.entity.label ?? item.label;
        statement = said === reads ? '' : said;
      })
      .catch((error) => toast(error.message, 'danger'))
      .finally(() => { if (live) loading = false; });
    return () => { live = false; };
  });

  async function save() {
    const text = statement.trim();
    if (!(text || reads) || !whenValid || wrongCount || saving) return;
    saving = true;
    const body = {
      // None for a tie: the server writes it from what the claim states.
      statement: text,
      when: when || null,
      when_zone: (when && whenZone) || null,
      time_role: timeRole || null,
      confidence: confidence || null,
      method: method.trim() || null,
      verbatim: verbatim.trim() || null,
      about: [...new Set([...lockedAbout.map((entry) => entry.id), ...about.map((entry) => entry.id)])],
      at: places.map((entry) => entry.id),
      cites: cites.map((entry) => entry.id),
    };
    if (!item) {
      if (initialFacts?.count != null) body.count = initialFacts.count;
      if (initialFacts?.condition) body.condition = initialFacts.condition;
      if (initialCreate.length) body.create = initialCreate;
    }
    // Only a claim that states a tie, or stops stating one, says so: any other is filed as
    // it always was.
    if (tie || item?.states) {
      body.states = states || null;
      body.joins = tie?.target === 'joins' ? joins.map((entry) => entry.id) : [];
      body.value = value.trim() || null;
      body.ends = (tie?.stopped && ends) || null;
      // a count and a state are of what it said before: they leave with it
      if (states === 'equipped-with' || item) body.count = counted();
      if (states === 'equipped-with') body.condition = condition || null;
      else if (states === 'ended') body.condition = condition === 'destroyed' ? condition : null;
      else if (item) body.condition = null;
    }
    try {
      const saved = item
        ? await api.patch(`/api/cases/${caseId}/timeline/claims/${item.owner_id}`, body)
        : await api.post(`/api/cases/${caseId}/timeline/claims`, body);
      if (announce) toast(item ? 'Claim updated' : 'Claim added', 'ok', 1800);
      onsaved?.(saved);
    } catch (error) {
      toast(error.message, 'danger');
    } finally {
      saving = false;
    }
  }
</script>

<div class="claim-editor">
  {#if loading}
    <div class="loading">Loading claim…</div>
  {/if}

  <label class="modal-label" for="temporal-statement">Claim</label>
  <textarea
    id="temporal-statement"
    class="textarea"
    dir="auto"
    rows="2"
    bind:value={statement}
    maxlength="300"
    placeholder={reads || 'What happened or was observed?'}
  ></textarea>
  <p class="help">One sentence, in your words. Who, where and the sources go below; the source's own wording goes under Reasoning.</p>

  <label class="modal-label" for="temporal-when">When</label>
  <TemporalInput
    id="temporal-when"
    value={when}
    places={[...places, ...cites]}
    zone={whenZone}
    onzonechange={(zone) => (whenZone = zone)}
    onchange={(value) => (when = value)}
    onvaliditychange={(reading) => (whenValid = reading.valid)}
  />

  <div class="two-cols">
    <label>
      <span class="modal-label">Time role</span>
      <select class="select" bind:value={timeRole}>
        <option value="">Not specified</option>
        <option value="occurred">Occurred</option>
        <option value="observed">Observed</option>
        <option value="valid">Valid during</option>
      </select>
    </label>
    <label>
      <span class="modal-label">Confidence</span>
      <select class="select" bind:value={confidence}>
        <option value="">Not assessed</option>
        <option value="certain">Certain</option>
        <option value="probable">Probable</option>
        <option value="possible">Possible</option>
        <option value="refuted">Refuted</option>
      </select>
    </label>
    <!-- Beside the labels rather than in them: a label is the field's name, and
         a line inside it would be read as part of that name. -->
    <small class="help">{ROLE_HELP[timeRole]}</small>
    <small class="help">{CONFIDENCE_HELP[confidence]}</small>
  </div>

  {#if carried.length}<p class="carried">Filed with it: {carried.join(' · ')}</p>{/if}

  <section class="connections">
    <TemporalTargetPicker
      {caseId}
      relationType="about"
      label="About"
      hint="Who or what this claim concerns"
      bind:selected={about}
      locked={lockedAbout}
    />
    {#if tie || tying}
      <div class="tie">
        <label>
          <span class="modal-label">What it states</span>
          <select class="select" value={kind ? `${states}:${value}` : states} title={tie?.hint ?? 'the tie this claim dates'}
            onchange={(event) => choose(event.currentTarget.value)}>
            <option value="">Nothing between two things</option>
            {#each statable.length ? statable : tie ? [{ key: states, name: tie.name }] : [] as entry (entry.key)}
              <option value={entry.key}>{entry.name}</option>
            {/each}
          </select>
        </label>
        {#if tie}
          <p class="help">{reads || tie.hint}</p>
        {/if}
        {#if tie?.target === 'joins'}
          <TemporalTargetPicker {caseId} relationType="joins" types={tie.to} single
            label={states === 'ended' ? 'Merged into' : 'Other end'}
            hint={one ? 'Leave it empty when there is none from that day' : tie.hint}
            bind:selected={joins} />
        {:else if tie?.target === 'value'}
          <label>
            <span class="modal-label">New name</span>
            <input class="input" dir="auto" maxlength="300" bind:value />
          </label>
        {/if}
        {#if wordsAsk}
          <label>
            <span class="modal-label">{wordsAsk}</span>
            <input class="input words" dir="auto" maxlength="200" bind:value />
          </label>
        {/if}
        {#if tie?.stopped}
          <label class="check" title="when it began is not known, or another claim says it">
            <input type="checkbox" bind:checked={ends} />
            It stopped that day
          </label>
        {/if}
        {#if states === 'ended'}
          <label class="check">
            <input type="checkbox" checked={condition === 'destroyed'}
              onchange={(event) => (condition = event.currentTarget.checked ? 'destroyed' : '')} />
            It was destroyed
          </label>
        {:else if states === 'equipped-with'}
          <div class="two-cols">
            <label>
              <span class="modal-label">How many</span>
              <input class="input" type="number" min="1" step="1" placeholder="Seen, not counted" bind:value={count}
                oninput={(event) => (noNumber = Boolean(event.currentTarget.validity?.badInput))} aria-invalid={wrongCount || undefined} />
              {#if wrongCount}<small class="help" role="alert">How many is a whole number, or nothing.</small>{/if}
            </label>
            <label>
              <span class="modal-label">Condition</span>
              <select class="select" value={condition} onchange={(event) => (condition = event.currentTarget.value)}>
                <option value="">Not stated</option>
                <option value="intact">Intact</option>
                <option value="damaged">Damaged</option>
                <option value="destroyed">Destroyed</option>
                <option value="abandoned">Abandoned</option>
              </select>
            </label>
          </div>
        {/if}
      </div>
    {:else if statable.length}
      <button class="btn btn-ghost btn-sm date-tie" onclick={() => (tying = true)}
        title="Its brigade, its leader, its base, a new name: what a wall reads at a day">Date a tie or a name</button>
    {/if}
    <TemporalTargetPicker
      {caseId}
      relationType="at"
      label="Place"
      hint={placeHint}
      single={tie?.target === 'at'}
      bind:selected={places}
    />
    <TemporalTargetPicker
      {caseId}
      relationType="cites"
      label="Evidence"
      hint="Files, notes or claims supporting this date"
      bind:selected={cites}
    />
  </section>

  <details class="reasoning">
    <summary>Reasoning and source wording</summary>
    <label class="modal-label" for="temporal-method">How this was worked out</label>
    <textarea id="temporal-method" class="textarea" rows="3" dir="auto" bind:value={method}></textarea>
    <label class="modal-label" for="temporal-verbatim">As the source put it</label>
    <textarea id="temporal-verbatim" class="textarea" rows="3" dir="auto" bind:value={verbatim}></textarea>
  </details>

  <div class="actions">
    <button class="btn btn-ghost" onclick={oncancel}>Cancel</button>
    <button class="btn btn-primary" disabled={!(statement.trim() || reads) || !whenValid || wrongCount || saving || loading} onclick={save}>
      {saving ? 'Saving…' : item ? 'Update claim' : 'Add event'}
    </button>
  </div>
</div>

<style>
  .claim-editor { display: grid; gap: 8px; min-width: 0; }
  .carried { margin: 0; color: var(--text-3); font-size: var(--fs-xs); }
  .help { margin: -3px 0 2px; color: var(--text-3); font-size: var(--fs-xs); line-height: 1.4; }
  .two-cols .help { margin: -6px 0 0; }
  .loading { padding: 7px 9px; border-radius: var(--r-sm); background: var(--bg-2); color: var(--text-3); }
  .tie { display: grid; gap: 8px; padding: 9px 10px; border: 1px solid var(--border); border-radius: var(--r-sm); }
  .tie label:not(.check) { display: grid; gap: 4px; }
  .tie .help { margin: 0; }
  .check { display: flex; align-items: center; gap: 7px; color: var(--text-2); font-size: var(--fs-sm); }
  .date-tie { justify-self: start; }
  .two-cols { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
  .two-cols label { display: grid; gap: 4px; }
  .connections { display: grid; gap: 12px; margin-top: 5px; padding-top: 12px; border-top: 1px solid var(--border); }
  .reasoning { margin-top: 4px; border: 1px solid var(--border); border-radius: var(--r-sm); }
  .reasoning summary { padding: 8px 10px; cursor: pointer; color: var(--text-2); font-weight: 600; }
  .reasoning[open] { padding: 0 10px 10px; }
  .reasoning[open] summary { margin: 0 -10px 8px; }
  .actions { display: flex; justify-content: flex-end; gap: 7px; margin-top: 7px; }
  @media (max-width: 560px) { .two-cols { grid-template-columns: 1fr; } }
</style>
