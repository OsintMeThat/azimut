import { describe, expect, it } from 'vitest';
import { STATES } from './day.js';
import { cutShort, lineWords, sentence } from './words.js';

it('says what an act stopped halfway had filed, the first three by name', () => {
  expect(cutShort('Added 6 cards', ['Added A', 'Added B', 'Added C', 'Added D', 'Added E'])).toBe('“Added 6 cards” was stopped as you left the wall. Done in the case before that: Added A; Added B; Added C and 2 more. The rest was not.');
  expect(cutShort('Added 6 cards', [])).toBe('“Added 6 cards” was stopped as you left the wall. Nothing was filed in the case.');
});

describe('a statement of the wall as a sentence', () => {
  it('names the parent, then the child', () => {
    expect(sentence('parent-of', 'Hedda Corvane', 'Ilse Corvane')).toBe('Hedda Corvane is a parent of Ilse Corvane');
  });

  it('says there is none when the other end is missing', () => {
    expect(sentence('led-by', '41st Brigade', '')).toBe('41st Brigade has no known leader');
    expect(sentence('part-of', '3rd Battalion', '')).toBe('3rd Battalion is no longer under any unit');
  });

  it('counts a loss, and one nobody counted', () => {
    expect(sentence('equipped-with', '41st Brigade', 'Flatbed', { count: 2, condition: 'destroyed' })).toBe('41st Brigade lost 2 × Flatbed');
    expect(sentence('equipped-with', '41st Brigade', 'Flatbed', { condition: 'damaged' })).toBe('41st Brigade had damaged Flatbed');
  });

  it('tells a unit destroyed from one disbanded or merged', () => {
    expect(sentence('ended', '3rd Battalion', '', { condition: 'destroyed' })).toBe('3rd Battalion was destroyed');
    expect(sentence('ended', '3rd Battalion', '')).toBe('3rd Battalion was disbanded');
    expect(sentence('ended', '3rd Battalion', '5th Battalion')).toBe('3rd Battalion was merged into 5th Battalion');
  });

  it('says a loose tie in its own words when they lead to the other name', () => {
    const said = (value) => sentence('associated-with', 'Ilen Corin', 'Oren Falk', { value });
    expect([said('brother of'), said('works with'), said('cousins'), said(null)]).toEqual(['Ilen Corin, brother of Oren Falk', 'Ilen Corin works with Oren Falk', 'Ilen Corin is tied to Oren Falk, cousins', 'Ilen Corin is tied to Oren Falk']);
  });

  it('reads by the verb somebody typed, whichever tie of the case it was kept on', () => {
    expect(sentence('associated-with', 'Ilona Marsh', 'Peter Vance', { value: 'knows' })).toBe('Ilona Marsh knows Peter Vance');
    expect(sentence('member-of', 'Ilona Marsh', 'Quill Holdings', { value: 'works for' })).toBe('Ilona Marsh works for Quill Holdings');
    expect(sentence('member-of', 'Ilona Marsh', 'Quill Holdings', { value: 'accountant' })).toBe('Ilona Marsh belongs to Quill Holdings, accountant');
    // who leads comes first, though the case keeps it on what is led
    expect(sentence('led-by', 'Quill Holdings', 'Peter Vance', { value: 'director of' })).toBe('Peter Vance, director of Quill Holdings');
    expect(sentence('led-by', 'Quill Holdings', 'Peter Vance', { value: 'acting' })).toBe('Peter Vance leads Quill Holdings, acting');
  });

  it('has words of its own for everything a statement may say', () => {
    for (const states of Object.keys(STATES)) {
      expect(sentence(states, 'One', 'Two'), states).not.toBe('One: Two');
    }
  });
});

describe('the words written on a line', () => {
  it('are few, and never a slug', () => {
    expect(lineWords('member-of')).toBe('member of');
    expect(lineWords('some-new-verb')).toBe('some new verb');
  });

  it('are the analyst’s own once there are some', () => {
    const said = [['associated-with', 'brother of'], ['partner-of', 'married'], ['member-of', 'accountant'], ['member-of', 'driver for'], ['leads', 'acting'], ['leads', 'director of'], ['leads', 'runs'], ['member-of', 'works for'], ['owns', '60 %'], ['uses', 'drives'], ['uses', 'on Sundays'],
      ['based-at', 'home'], ['based-at', 'work'], ['based-at', 'site'], ['based-at', null]].map(([type, own]) => lineWords(type, own));
    expect(said).toEqual(['brother of', 'married to', 'accountant at', 'driver for', 'leads, acting', 'director of', 'runs', 'works for', 'owns 60 %', 'drives', 'uses, on Sundays', 'lives at', 'works at', 'has a site at', 'based at']);
  });
});
