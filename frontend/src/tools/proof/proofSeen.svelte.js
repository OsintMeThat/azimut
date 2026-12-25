/**
 * Who or what the proof open in Geo Proof shows.
 *
 * The rows are the document's (`proof.seen`), so Undo covers them. What the case last said of
 * them is held here, outside the document: a save sends each row beside what the analyst was
 * shown, and the case answers with the list as it stands (`engine/proofseen.py`), where a link
 * or a statement taken off somewhere else is gone rather than filed again.
 */
import { api } from '../../lib/api.js';
import { asksOf, askedSeen, datesOf, heldElsewhere, lossOf, movingDates, newRow, normalizeSeen, settleSeen, shownAs, THINGS } from '../../lib/proofSeen.js';

export class ProofSeenList {
  /** What the case says is seen in this proof and the proof did not file. */
  others = $state.raw([]);
  /** The people, units and things named, as a wall's cards: `{ id: { type, label, picture, … } }`. */
  cards = $state.raw({});
  /** What a row's loss may be the same as, by its key: `{ [key]: { asked, losses } }`, asked
   *  until it is answered. */
  asks = $state.raw({});
  #was = $state.raw({});
  #dated = $state.raw({});
  #reading = 0;
  /** Counts the proofs opened: what was asked for one is not written in the next. */
  #opened = 0;
  /** The rows changed since the proof was opened: only those are asked about. */
  #touched = new Set();
  /** The rows whose count, as typed, is no count. */
  #miscounted = new Set();

  /** `proof` is the composer's document; `changed` marks it as holding work to save. */
  constructor({ proof, caseId, changed, proofId = () => null }) {
    this.proof = proof;
    this.caseId = caseId;
    /** Answers with the entity of the proof open, whose own statements are not another's. */
    this.proofId = proofId;
    this.changed = changed;
  }

  /** How many statements the next save moves to the date the proof has now. */
  get moving() {
    return movingDates(this.proof.seen, this.#dated, this.proof.when);
  }

  /** Forget the proof that was open. */
  reset() {
    this.proof.seen = [];
    this.#forget();
    this.#take([]);
  }

  #forget() {
    this.#opened += 1;
    this.#touched.clear();
    this.#miscounted.clear();
    this.asks = {};
  }

  /** The list of a proof just opened. */
  load(rows) {
    this.proof.seen = normalizeSeen(rows);
    this.#forget();
    this.#take(rows ?? []);
  }

  /** The loss a row may be another source of, while nobody said: `losses_near`'s first. */
  maybe(row) {
    const ask = this.asks[row.key];
    return !row.same && ask?.asked === this.#lossKey(row) && !ask.told ? ask.losses[0] ?? null : null;
  }

  /** It is that one: the proof becomes a source of it, and this row counts nothing of its own. */
  sameAs(key, id) {
    this.set(key, { same: id });
  }

  /** It is another: counted as well, and not asked again while the row says the same. */
  another(key) {
    if (this.proof.seen.find((row) => row.key === key)?.same) this.set(key, {});
    this.asks = { ...this.asks, [key]: { ...this.asks[key], told: true } };
  }

  #lossKey(row) {
    const loss = lossOf(row, this.cards[row.entity]?.type);
    return loss ? [loss.unit, loss.model, (this.proof.when ?? '').trim()].join(' ') : '';
  }

  /** Ask the case, once for each thing said, whether the unit counts such a loss already. */
  look() {
    for (const row of this.proof.seen) if (this.#touched.has(row.key)) void this.#lookFor(row);
  }

  async #lookFor(row) {
    const asked = this.#lossKey(row);
    if (!asked || this.asks[row.key]?.asked === asked) return;
    const { unit, model } = lossOf(row, this.cards[row.entity]?.type);
    this.asks = { ...this.asks, [row.key]: { asked, losses: [] } };
    const caseId = this.caseId();
    const query = new URLSearchParams({ unit, model, when: (this.proof.when ?? '').trim() });
    const mine = await this.proofId();
    if (mine) query.set('proof', mine);
    const losses = await api.get(`/api/cases/${caseId}/losses-near?${query}`).catch(() => []);
    if (this.asks[row.key]?.asked === asked) this.asks = { ...this.asks, [row.key]: { ...this.asks[row.key], losses } };
  }

  #take(rows) {
    this.others = heldElsewhere(rows);
    this.#was = shownAs(normalizeSeen(rows));
    this.#dated = datesOf(rows);
  }

  /** Whether how many was typed on a row and cannot be read. */
  miscount(key, wrong) {
    if (wrong) this.#miscounted.add(key);
    else this.#miscounted.delete(key);
  }

  /** What the save sends. Refused while a count on screen is not the one it would file. */
  asked() {
    const wrong = this.proof.seen.find((row) => this.#miscounted.has(row.key));
    if (wrong) throw new Error(`How many ${this.cards[wrong.entity]?.label ?? 'are seen'} is a whole number, or nothing.`);
    return askedSeen(this.proof.seen, this.#was);
  }

  /** Take the case's answer: to the list that was `sent`, or to nothing when it was only read
   *  again. Answers with the names of the rows that left, for the composer to say. */
  answer(rows, sent = null) {
    const before = this.proof.seen;
    const next = settleSeen(before, sent ? shownAs(sent) : this.#was, rows);
    const still = new Set([...next, ...heldElsewhere(rows)].map((row) => row.entity));
    const left = before.filter((row) => !still.has(row.entity)).map((row) => this.cards[row.entity]?.label).filter(Boolean);
    if (JSON.stringify(next) !== JSON.stringify(before)) this.proof.seen = next;
    this.#take(rows ?? []);
    return left;
  }

  /**
   * List one, picked in the case or typed and filed now: `{ id }` or `{ type, label }`. Answers its
   * key, null when it is listed already, and false when another proof was opened meanwhile.
   */
  async add(picked) {
    const [caseId, opened] = [this.caseId(), this.#opened];
    const entity = await this.#filed(picked);
    const row = newRow(entity.id);
    if (THINGS.includes(entity.type)) row.model = await this.#modelOf(caseId, entity.id);
    if (opened !== this.#opened) return false;
    const twice = this.proof.seen.some((held) => held.entity === entity.id) && !asksOf(entity.type)?.count;
    if (!twice) {
      this.proof.seen = [...this.proof.seen, row];
      this.changed();
    }
    return twice ? null : row.key;
  }

  /** Say whose it is, or what model: `field` is `of` or `model`, `picked` null to unsay it. False as `add`. */
  async name(key, field, picked) {
    const opened = this.#opened;
    const entity = picked && (await this.#filed(picked));
    if (opened !== this.#opened) return false;
    this.set(key, { [field]: entity?.id ?? null });
    return true;
  }

  /** Say something else of a row: the loss it was the same as is then asked again. */
  set(key, fields) {
    this.proof.seen = this.proof.seen.map((row) => {
      if (row.key !== key) return row;
      const { same: _same, ...said } = row;
      return { ...said, ...fields };
    });
    this.#touched.add(key);
    this.changed();
  }

  drop(key) {
    this.proof.seen = this.proof.seen.filter((row) => row.key !== key);
    this.changed();
  }

  async #filed(picked) {
    const entity = picked.id ? picked : await api.post(`/api/cases/${this.caseId()}/entities`, { type: picked.type, label: picked.label });
    this.cards = { ...this.cards, [entity.id]: { picture: null, ...entity } };
    return entity;
  }

  async #modelOf(caseId, id) {
    const { items } = await api.get(`/api/cases/${caseId}/walls/around/${id}`).catch(() => ({ items: [] }));
    const model = items.find((item) => item.type === 'equipment-type');
    if (model) this.cards = { ...this.cards, [model.id]: model };
    return model?.id ?? null;
  }

  /** Read the cards of whoever is named, their pictures with them. */
  async readCards() {
    const caseId = this.caseId();
    const ids = [...new Set([...this.proof.seen, ...this.others].flatMap((row) => [row.entity, row.of, row.model]).filter(Boolean))];
    if (!caseId || !ids.length) return;
    const mine = ++this.#reading;
    const scene = await api.post(`/api/cases/${caseId}/walls/scene`, { members: ids, roots: [], family: [] }).catch(() => null);
    if (!scene || mine !== this.#reading || this.caseId() !== caseId) return;
    this.cards = { ...this.cards, ...scene.entities };
  }
}
