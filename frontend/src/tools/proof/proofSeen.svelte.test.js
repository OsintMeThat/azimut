import { beforeEach, describe, expect, it, vi } from 'vitest';

const calls = [];
const answers = {};
vi.mock('../../lib/api.js', () => {
  const ask = (verb) => async (path, body) => {
    calls.push([verb, path, body]);
    const answer = answers[`${verb} ${path}`];
    if (answer === undefined) throw new Error(`nothing answers ${verb} ${path}`);
    return typeof answer === 'function' ? answer(body) : answer;
  };
  return { api: { get: ask('get'), post: ask('post') } };
});
const { ProofSeenList } = await import('./proofSeen.svelte.js');

const row = (key, entity, more = {}) => ({ key, entity, of: null, model: null, count: null, condition: '', ...more });
const make = (more = {}) => {
  const proof = $state({ seen: [], when: '2026-03-14' });
  const changed = vi.fn();
  return { proof, changed, seen: new ProofSeenList({ proof, caseId: () => 'c1', changed, ...more }) };
};
const asks = () => calls.filter(([, path]) => path.includes('losses-near')).map(([, path]) => path);
const settled = () => new Promise((resolve) => setTimeout(resolve));
beforeEach(() => {
  calls.length = 0;
  for (const key of Object.keys(answers)) delete answers[key];
});

describe('the list of what the proof open shows', () => {
  it('opens on what the case says, and holds nothing to save', () => {
    const { proof, seen, changed } = make();
    seen.load([{ ...row('a', 'tank', { count: 3 }), mine: true, dated: '2026-03-14' }, { ...row('held-1', 'radko'), mine: false }]);
    expect(proof.seen).toEqual([row('a', 'tank', { count: 3 })]);
    expect(seen.others).toEqual([row('held-1', 'radko')]);
    expect(changed).not.toHaveBeenCalled();
    expect(seen.moving).toBe(0);
    proof.when = '2026-03-16';
    expect(seen.moving).toBe(1);
  });

  it('files a typed name in the case and lists it', async () => {
    const { proof, seen, changed } = make();
    answers['post /api/cases/c1/entities'] = { id: 'e9', type: 'person', label: 'Oren Falk' };
    await seen.add({ type: 'person', label: 'Oren Falk' });
    expect(proof.seen).toEqual([row(proof.seen[0].key, 'e9')]);
    expect(seen.cards.e9.label).toBe('Oren Falk');
    expect(changed).toHaveBeenCalled();
    // once is enough for a person; a model may be there twice, for two units
    expect(await seen.add({ id: 'e9', type: 'person', label: 'Oren Falk' })).toBe(null);
    await seen.add({ id: 'tank', type: 'equipment-type', label: 'T-90M' });
    await seen.add({ id: 'tank', type: 'equipment-type', label: 'T-90M' });
    expect(proof.seen.map((one) => one.entity)).toEqual(['e9', 'tank', 'tank']);
  });

  it('writes nothing in a proof opened while the case was filing a name', async () => {
    const { proof, seen, changed } = make();
    let answer;
    const filing = () => { answers['post /api/cases/c1/entities'] = () => new Promise((done) => { answer = () => done({ id: 'e9', type: 'organization', label: '9th Regiment' }); }); };
    seen.load([row('a', 'tank')]);
    filing();
    const added = seen.add({ type: 'organization', label: '9th Regiment' });
    await settled();
    // the rows of the next proof may have the same keys
    seen.load([row('a', 'jeep')]);
    answer();
    expect(await added).toBe(false);
    filing();
    const named = seen.name('a', 'of', { type: 'organization', label: '9th Regiment' });
    await settled();
    seen.load([row('a', 'jeep')]);
    answer();
    expect(await named).toBe(false);
    expect(proof.seen).toEqual([row('a', 'jeep')]);
    expect(changed).not.toHaveBeenCalled();
    expect(await seen.name('a', 'of', { id: 'bde', type: 'organization', label: '41st Brigade' })).toBe(true);
    expect(proof.seen[0].of).toBe('bde');
  });

  it('sends nothing while a count typed is no count', () => {
    const { seen } = make();
    seen.load([row('a', 'tank', { count: 3 })]);
    seen.cards = { tank: { id: 'tank', label: 'T-90M' } };
    seen.miscount('a', true);
    expect(() => seen.asked()).toThrow('How many T-90M is a whole number, or nothing.');
    seen.miscount('a', false);
    expect(seen.asked()).toHaveLength(1);
    // gone with its row, or with its proof
    seen.miscount('a', true);
    seen.load([row('b', 'tank')]);
    expect(seen.asked()).toHaveLength(1);
  });

  it('brings the model a vehicle is known to be', async () => {
    const { proof, seen } = make();
    answers['get /api/cases/c1/walls/around/truck'] = { items: [{ id: 'bde', type: 'organization' }, { id: 'hilux', type: 'equipment-type', label: 'Hilux' }] };
    await seen.add({ id: 'truck', type: 'vehicle', label: 'White pickup' });
    expect(proof.seen[0].model).toBe('hilux');
    expect(seen.cards.hilux.label).toBe('Hilux');
  });

  it('says whose it is, and unsays it', async () => {
    const { proof, seen } = make();
    seen.load([{ ...row('a', 'tank'), mine: true }]);
    await seen.name('a', 'of', { id: 'bde', type: 'organization', label: '41st Brigade' });
    expect(proof.seen[0].of).toBe('bde');
    await seen.name('a', 'of', null);
    expect(proof.seen[0].of).toBe(null);
  });

  it('lets go of a row taken off somewhere else, and names it', () => {
    const { proof, seen } = make();
    seen.load([{ ...row('a', 'tank'), mine: true }, { ...row('b', 'radko'), mine: true }]);
    seen.cards = { radko: { id: 'radko', type: 'person', label: 'Radko Vescar' } };
    const sent = seen.asked();
    expect(seen.answer([{ ...row('a', 'tank'), mine: true }], sent)).toEqual(['Radko Vescar']);
    expect(proof.seen).toEqual([row('a', 'tank')]);
  });

  it('follows the case when it is only read again, and keeps what is in hand', () => {
    const { proof, seen } = make();
    seen.load([{ ...row('a', 'tank', { count: 3 }), mine: true }, { ...row('b', 'tank', { count: 1 }), mine: true }]);
    seen.set('b', { count: 2 });
    seen.answer([{ ...row('a', 'tank', { count: 5 }), mine: true }, { ...row('b', 'tank', { count: 1 }), mine: true }]);
    expect(proof.seen.map((one) => one.count)).toEqual([5, 2]);
  });
});

describe('a loss the unit may count already', () => {
  const near = (when, proof = '') => `/api/cases/c1/losses-near?unit=bde&model=tank&when=${when}${proof}`;
  const known = { id: 'claim', count: 3, condition: 'destroyed', when: '2026-03-13', from: 'A post' };
  async function listed(more) {
    const held = make(more);
    held.seen.load([{ ...row('a', 'tank', { of: 'bde', condition: 'destroyed' }), mine: true }]);
    held.seen.cards = { tank: { id: 'tank', type: 'equipment-type', label: 'T-90M' }, bde: { id: 'bde', type: 'organization', label: '41st Brigade' } };
    return { ...held, look: async () => { held.seen.look(); await settled(); } };
  }

  it('is asked about once a row is changed, and never for a proof only opened', async () => {
    answers[`get ${near('2026-03-14', '&proof=p1')}`] = [known];
    const { proof, seen, look } = await listed({ proofId: async () => 'p1' });
    await look();
    expect(asks()).toEqual([]);
    seen.set('a', { count: 3 });
    await look();
    await look();
    expect(asks()).toHaveLength(1);
    expect(seen.maybe(proof.seen[0])).toEqual(known);
  });

  it('is the same one, sent as such, until the row says something else', async () => {
    answers[`get ${near('2026-03-14')}`] = [known];
    const { proof, seen, look } = await listed();
    seen.set('a', { count: 3 });
    await look();
    seen.sameAs('a', 'claim');
    expect(seen.asked()[0]).toMatchObject({ key: 'a', same: 'claim' });
    expect(seen.maybe(proof.seen[0])).toBe(null);
    seen.set('a', { condition: 'damaged' });
    expect(proof.seen[0].same).toBe(undefined);
  });

  it('is another, and is not asked again until its day or its unit moves', async () => {
    answers[`get ${near('2026-03-14')}`] = [known];
    answers[`get ${near('2026-03-15')}`] = [known];
    const { proof, seen, look } = await listed();
    seen.set('a', { count: 3 });
    await look();
    seen.sameAs('a', 'claim');
    seen.another('a');
    await look();
    expect([proof.seen[0].same, seen.maybe(proof.seen[0])]).toEqual([undefined, null]);
    proof.when = '2026-03-15';
    await look();
    expect(seen.maybe(proof.seen[0])).toEqual(known);
  });

  it('asks nothing of what was only seen, or of nobody’s', async () => {
    const { seen, look } = await listed();
    seen.set('a', { condition: '' });
    await look();
    seen.set('a', { condition: 'destroyed', of: null });
    await look();
    expect(asks()).toEqual([]);
  });
});
