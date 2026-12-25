import { beforeAll, describe, expect, it, vi } from 'vitest';

vi.mock('../api.js', async () => {
  const { RELATIONS } = await import('./people.fixture.js');
  const types = ['person', 'organization', 'place', 'vehicle'].map((type) => ({ type, label: type }));
  return { api: { get: vi.fn(async (path) => (path.includes('relation-types') ? RELATIONS : path.includes('entity-types') ? types : [])) } };
});
const { loadRelationTypes } = await import('../relations.svelte.js');
const { loadEntityTypes } = await import('../entityTypes.svelte.js');
const { endsFor, noPlace, offersFor, placeWays, WORDS_FOR } = await import('./cardOffers.js');
const { STATES } = await import('./day.js');
beforeAll(() => Promise.all([loadRelationTypes(), loadEntityTypes()]));

describe('what a card may be tied to', () => {
  it('asks a unit for its command first, and a person for theirs', () => {
    expect(offersFor('organization').slice(0, 3).map((offer) => offer.id)).toEqual(['part-of out', 'led-by out', 'based-at out']);
    expect(offersFor('person')[0]).toMatchObject({ id: 'led-by in', asks: 'What do they lead?', types: ['organization'] });
    expect(offersFor('publication')).toEqual([]);
  });

  it('takes at the other end only what the case can say', () => {
    expect(endsFor('organization', 'led-by', 'out')).toEqual(['person']);
    expect(endsFor('person', 'based-at', 'out')).toEqual(['place']);
    expect(endsFor('person', 'seen-at', 'out')).toEqual([]);
  });

  it('always asks what a place is, and never makes a home of a sighting', () => {
    const said = (type) => placeWays(type).map((way) => [way.label, way.states, way.value]);
    expect(said('person')).toEqual([['Lives there', 'based-at', 'home'], ['Works there', 'based-at', 'work'], ['Seen there', 'seen-at', null]]);
    expect(said('organization').map(([label]) => label)).toEqual(['Based there', 'Has a site there', 'Seen there']);
    expect(said('vehicle').map(([label]) => label)).toEqual(['Kept there', 'Seen there']);
  });

  it('says there is none only of what a thing has one of', () => {
    expect(['person', 'organization', 'vehicle'].map(noPlace)).toEqual(['home', 'base', null]);
    for (const type of ['person', 'organization']) expect(placeWays(type).map((way) => way.id)).toContain(noPlace(type));
  });

  it('has words only for ties the case dates', () => {
    expect(Object.keys(WORDS_FOR).filter((states) => !STATES[states])).toEqual([]);
  });
});
