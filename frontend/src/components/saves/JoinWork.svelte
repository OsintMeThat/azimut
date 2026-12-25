<script>
  /**
   * Somebody saved this case while the analyst was working on it: what comes in by itself, what
   * was renamed, and one question for each thing both changed. It takes the tools' whole place
   * rather than a dialog; *Later*, Escape or another tool leaves it, changes nothing and keeps the
   * answers for the next time. Mounted by App while `saves.joinOpen` is true.
   */
  import { onMount, untrack } from 'svelte';
  import { portal } from '../../lib/fullscreen.js';
  import { answerRest, answersKept, answerWord, comingWords, forgetAnswers, joinSummary, joinedWords, keepAnswers, nextAsked, question, renamedWords,
    sides, unanswered } from '../../lib/joinWords.js';
  import { loadEntityTypes } from '../../lib/entityTypes.svelte.js';
  import { isTopOverlay, joinOverlays } from '../../lib/overlayStack.js';
  import { runShare, sentence, stageWords } from '../../lib/saveWords.js';
  import { applyJoin, cancelRun, followRun, prepareJoin } from '../../lib/savesApi.js';
  import { saves } from '../../lib/saves.svelte.js';
  import { caseState, toast, uiState } from '../../lib/state.svelte.js';
  import JoinQuestion from './JoinQuestion.svelte';

  let { caseId = caseState.current?.id, onclose, onjoined } = $props();

  /** Up to this many questions stand side by side; more are asked one at a time. */
  const BESIDE = 2;
  /** How long an answer stays under the eye before the next question comes. */
  const LINGER = 320;
  /** How many renamed things are listed before the rest are counted. */
  const NAMED = 2;

  let plan = $state.raw(null);
  let run = $state(null);
  let trouble = $state('');
  let applying = $state(false);
  let answers = $state({});
  let current = $state('');
  let allNames = $state(false);
  let panel = $state(null);

  // who saved it, as the button knew when this opened: the join's own answer says it again
  const theirs = untrack(() => saves.state?.theirs ?? null);
  const me = untrack(() => saves.state?.me ?? '');
  const who = $derived(sides({ by: plan?.by ?? theirs?.by, mine: theirs?.mine }, me));

  const choices = $derived(plan?.choices ?? []);
  const beside = $derived(choices.length <= BESIDE);
  const left = $derived(unanswered(choices, answers));
  const asked = $derived(choices.find((one) => one.id === current) ?? choices[0] ?? null);
  const place = $derived(choices.indexOf(asked));
  const pictures = $derived(plan?.coming?.pictures ?? []);
  const coming = $derived(comingWords(plan?.coming, pictures.length));
  const renamed = $derived(plan?.renamed ?? []);
  const share = $derived(runShare(run));
  /** The case or its place moved on since it was read: it is read again, the answers kept. */
  const outdated = $derived(/look at what comes in again/i.test(trouble));

  const watching = new AbortController();
  let lingering = 0;

  onMount(() => {
    void loadEntityTypes();
    void prepare();
    panel?.focus({ preventScroll: true });
    return () => {
      watching.abort();
      clearTimeout(lingering);
      // a preparation nobody waits for any more; it has changed nothing
      if (!plan && run?.state === 'running') cancelRun(run.id).catch(() => {});
    };
  });

  async function prepare() {
    [plan, trouble, run] = [null, '', null];
    try {
      const ended = await followRun(await prepareJoin(caseId), { step: (now) => { run = now; }, signal: watching.signal });
      if (watching.signal.aborted) return;
      if (ended.state === 'done') {
        plan = ended.result;
        answers = answersKept(caseId, plan.choices);
        current = unanswered(plan.choices, answers)[0]?.id ?? plan.choices[0]?.id ?? '';
      } else trouble = ended.state === 'cancelled' ? 'Stopped. Nothing was changed.' : sentence(ended.error);
    } catch (error) {
      if (!watching.signal.aborted) trouble = sentence(error.message);
    }
  }

  async function together() {
    if (!plan || left.length || applying) return;
    [applying, trouble] = [true, ''];
    try {
      const ended = await followRun(await applyJoin(caseId, plan.plan, $state.snapshot(answers)), {
        step: (now) => { run = now; }, signal: watching.signal,
      });
      if (watching.signal.aborted) return;
      if (ended.state !== 'done') {
        trouble = ended.state === 'cancelled' ? 'Stopped. Your case is as it was.' : sentence(ended.error);
        return;
      }
      forgetAnswers(caseId);
      toast(joinedWords(who), 'ok');
      await onjoined?.(ended.result);
      onclose?.();
    } catch (error) {
      if (!watching.signal.aborted) trouble = sentence(error.message);
    } finally {
      applying = false;
    }
  }

  function later() {
    if (applying) return;
    onclose?.();
  }

  function answer(id, side) {
    if (applying) return;
    answers = { ...answers, [id]: side };
    keepAnswers(caseId, choices, answers);
    if (beside) return;
    clearTimeout(lingering);
    lingering = setTimeout(() => {
      if (current === id) current = nextAsked(choices, answers, id);
    }, LINGER);
  }

  function all(side) {
    answers = answerRest(choices, answers, side);
    keepAnswers(caseId, choices, answers);
  }

  function go(id) {
    clearTimeout(lingering);
    current = id;
  }
  const step = (by) => go(choices[(place + by + choices.length) % choices.length].id);

  // -- the keyboard, and leaving by another tool ------------------------------------------------

  const self = {};
  $effect(() => joinOverlays(self, later));

  const tool = untrack(() => uiState.tool);
  $effect(() => {
    if (uiState.tool !== tool) untrack(later);
  });

  const ANSWERS = { 1: 'mine', 2: 'theirs', 3: 'both' };
  function onkeydown(event) {
    if (!isTopOverlay(self) || event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.key === 'Escape') later();
    else if (!plan || applying || !choices.length) return;
    else if (ANSWERS[event.key]) {
      // side by side, the keys answer the first one still open
      const one = beside ? (left[0] ?? asked) : asked;
      if (one.options.includes(ANSWERS[event.key])) answer(one.id, ANSWERS[event.key]);
    } else if (!beside && (event.key === 'ArrowDown' || event.key === 'ArrowUp')) step(event.key === 'ArrowDown' ? 1 : -1);
    else return;
    event.preventDefault();
    event.stopPropagation();
  }

  /** The list keeps the question asked in sight. */
  const seen = (on) => (node) => {
    if (on) node.scrollIntoView?.({ block: 'nearest' });
  };
</script>

<svelte:window onkeydowncapture={onkeydown} />

<div class="join" class:many={!beside} class:quiet={plan && !choices.length} role="dialog" aria-label={who.title} tabindex="-1" bind:this={panel} use:portal>
  <div class="page">
    <header>
      <h2 dir="auto">{who.title}</h2>
      {#if plan}<p>{joinSummary(plan, who)}</p>
      {:else if !trouble}<p role="status">{run?.stage === 'fetching' ? stageWords(run) : 'Reading both versions'}</p>{/if}
    </header>

    {#if !plan && !trouble}
      <div class="bar" role="progressbar" aria-label="How much has come" aria-valuemin="0" aria-valuemax="100"
           aria-valuenow={share === null ? undefined : Math.round(share * 100)}><i style:transform="scaleX({share ?? 0})"></i></div>
    {/if}

    {#if plan}
      {#if pictures.length || coming.length || renamed.length}
        <div class="come" data-guide="join.said">
          {#each pictures as picture, k (k)}<img src={picture} alt="" />{/each}
          <div class="also">
            {#each coming as line (line)}<p>{line}</p>{/each}
            {#each allNames ? renamed : renamed.slice(0, NAMED) as one (`${one.type}\n${one.from}\n${one.to}`)}
              <p title="You both used this name">{renamedWords(one, who)}</p>
            {/each}
            {#if renamed.length > NAMED && !allNames}
              <button title="List every one" onclick={() => (allNames = true)}>and {renamed.length - NAMED} more renamed</button>
            {/if}
          </div>
        </div>
      {/if}

      {#if choices.length && beside}
        <div class="ask" class:one={choices.length === 1} data-guide="join.question">
          {#each choices as choice (choice.id)}
            <JoinQuestion {choice} {who} {caseId} plan={plan.plan} answer={answers[choice.id] ?? ''} disabled={applying}
                          onanswer={(side) => answer(choice.id, side)} />
          {/each}
        </div>
      {:else if choices.length}
        <div class="ask list" data-guide="join.question">
          <nav aria-label="Every question">
            <ol>
              {#each choices as choice (choice.id)}
                <li>
                  <button class:now={choice === asked} aria-current={choice === asked ? 'step' : undefined} title={question(choice, who)}
                          onclick={() => go(choice.id)} {@attach seen(choice === asked)}>
                    <bdi>{choice.name}</bdi><span>{answerWord(answers[choice.id], who)}</span>
                  </button>
                </li>
              {/each}
            </ol>
          </nav>
          {#key asked.id}
            <JoinQuestion choice={asked} {who} {caseId} plan={plan.plan} at="{place + 1} of {choices.length}" answer={answers[asked.id] ?? ''}
                          disabled={applying} onanswer={(side) => answer(asked.id, side)} />
          {/key}
        </div>
      {/if}
    {/if}
  </div>

  <footer>
    {#if trouble}
      <p class="trouble" role="alert">{trouble}</p>
    {:else if applying}
      <p role="status">{stageWords(run)}</p>
    {:else}
      <p>{plan ? 'Your version is saved first, so this can be undone.' : 'Nothing changes until you say so.'}</p>
    {/if}
    {#if plan && !beside && left.length && !applying}
      {#each left.length === choices.length ? [['mine', who.allMine], ['theirs', who.allTheirs]] : [['mine', who.restMine], ['theirs', who.restTheirs]] as [side, label] (side)}
        <button class="btn btn-ghost" title="Answer the {left.length} left this way" onclick={() => all(side)}>{label}</button>
      {/each}
    {/if}
    <button class="btn" title="Change nothing for now, and keep these answers" disabled={applying} data-guide="join.later" onclick={later}>Later</button>
    {#if trouble && (!plan || outdated)}
      <button class="btn btn-primary" title="Read both versions again" onclick={prepare}>{outdated ? 'Look again' : 'Try again'}</button>
    {:else}
      <button class="btn btn-primary" title={left.length ? 'Answer every question first' : 'Bring both versions into this case'}
              disabled={!plan || Boolean(left.length) || applying} aria-busy={applying} data-guide="join.go" onclick={together}>
        {applying ? 'Putting together' : 'Put together'}
      </button>
    {/if}
  </footer>
</div>

<style>
  /* the tools' whole place: under the top bar, beside the rail; over Scout and the plugins (850), under the dialogs (900) */
  .join { position: fixed; inset: var(--topbar-h) 0 0 var(--rail-w); z-index: 860; display: flex; flex-direction: column; background: var(--bg-0);
    animation: motion-fade-in var(--motion-move) var(--ease) backwards; }
  .join:focus { outline: none; }
  /* the accent as words: deep enough to be read on paper */
  :global(:root[data-theme='light']) .join { --picked: color-mix(in srgb, var(--accent) 55%, #000); }
  .page { display: flex; flex: 1; flex-direction: column; min-height: 0; padding: 24px 34px 20px; overflow: auto; }
  h2 { margin: 0; font-size: var(--fs-xl); font-weight: 650; letter-spacing: -0.015em; }
  header p { margin: 3px 0 0; color: var(--text-2); font-size: var(--fs-md); }

  .bar { flex: none; height: 3px; margin-top: 18px; background: var(--bg-3); overflow: hidden; }
  .bar i { display: block; height: 100%; background: var(--accent); transform-origin: 0 0; transition: transform 240ms linear; }

  .come { display: flex; flex: none; align-items: center; gap: 4px; margin: 16px 0 22px; }
  .come img { flex: 1 1 0; min-width: 0; max-width: 260px; height: 104px; object-fit: cover; }
  .many .come img { max-width: 170px; height: 68px; }
  .quiet .come img { max-width: none; height: min(28vh, 260px); }
  .also { flex: 0 1 auto; min-width: 190px; max-width: 420px; color: var(--text-2); font-size: var(--fs-sm); line-height: 1.55; }
  img + .also { padding-left: 16px; }
  .also p { margin: 0; overflow-wrap: anywhere; }
  .also button { color: var(--text-2); text-decoration: underline; text-decoration-color: var(--border-strong); text-underline-offset: 3px; }
  .also button:hover { color: var(--text-1); }

  .ask { display: grid; flex: 1; grid-template-columns: minmax(0, 1.12fr) minmax(0, 1fr); gap: 40px; min-height: 260px; }
  .ask.one { grid-template-columns: minmax(0, 860px); }
  .ask.list { grid-template-columns: 236px minmax(0, 1fr); gap: 34px; }
  nav { min-height: 0; overflow: auto; }
  ol { margin: 0; padding: 0; list-style: none; }
  li button { display: flex; align-items: baseline; gap: 10px; width: 100%; padding: 7px 10px; border-radius: var(--r-sm); color: var(--text-2);
    font-size: var(--fs-sm); text-align: left; }
  li button:hover { color: var(--text-1); }
  li .now { background: var(--bg-3); color: var(--text-1); }
  li button:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
  li bdi { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  li span { max-width: 90px; overflow: hidden; color: var(--picked, var(--accent)); text-overflow: ellipsis; white-space: nowrap; }

  footer { display: flex; flex: none; align-items: center; gap: 10px; padding: 13px 34px; border-top: 1px solid var(--border); background: var(--bg-1); }
  footer p { flex: 1; margin: 0; color: var(--text-2); font-size: var(--fs-sm); }
  footer .trouble { color: var(--danger); }

  @media (max-width: 900px) {
    .ask, .ask.list { grid-template-columns: minmax(0, 1fr); }
    nav { max-height: 130px; }
  }
</style>
