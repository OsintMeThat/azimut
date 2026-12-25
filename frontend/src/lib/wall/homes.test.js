import { describe, expect, it } from 'vitest';
import { homeHider, homesOf } from './homes.js';

const place = (label, more = {}) => ({ type: 'place', label, attrs: {}, ...more });
const SCENE = {
  entities: {
    dana: { type: 'person', label: 'Dana Orlo', attrs: {} }, bde: { type: 'organization', label: '41st Brigade', attrs: {} }, roof: { type: 'media', label: 'Roof', attrs: {} },
    lane: place('8 Tannery Lane', { point: { lat: -41.6032, lon: 62.9817 }, attrs: { address: 'Flat 3, 8 Tannery Lane, Merrow' } }),
    again: place('The yard behind', { point: { lat: -41.6033, lon: 62.9818 } }), same: place('Tannery house'),
    flat: place('Rook flat', { attrs: { kind: 'Apartment' } }), office: place('Harbour office'), osk: place('Osk barracks', { point: { lat: 48.33, lon: 37 } }),
  },
  links: [
    { id: 'l1', type: 'based-at', from: 'dana', to: 'office', nature: 'work' }, { id: 'l2', type: 'based-at', from: 'dana', to: 'osk', nature: null }, { id: 'l3', type: 'based-at', from: 'bde', to: 'osk', nature: null },
    { id: 'l4', type: 'same-site-as', from: 'same', to: 'lane' }, { id: 'l5', type: 'located-at', from: 'roof', to: 'lane' },
  ],
  statements: [{ id: 's1', states: 'based-at', about: 'dana', at: 'lane', value: 'home' }],
};

describe('where somebody lives', () => {
  it('is a place said to be a home or of such a kind, with every card of the same spot, and no base or office', () => {
    const { places, ties, shared, photos } = homesOf({ scene: SCENE });
    expect([...places].sort()).toEqual(['again', 'flat', 'lane', 'same']);
    // a barracks is a base: only that somebody lives there is kept back
    expect([...ties].sort()).toEqual(['l2', 's1']);
    expect([...shared]).toEqual(['osk']);
    expect([...photos]).toEqual(['roof']);
  });

  it('is taken out of any words: its name, the numbered part of its address, a position beside it', () => {
    const hide = homeHider([SCENE.entities.lane]);
    expect(hide('Seen leaving 8 tannery  lane at dusk')).toBe('Seen leaving ••• at dusk');
    expect(hide('A van at -41.6040, 62.9820')).toBe('A van at •••');
    expect(hide('A van at 48.3300, 37.0000 in Merrow')).toBe('A van at 48.3300, 37.0000 in Merrow');
    expect(homeHider([])('8 Tannery Lane')).toBe('8 Tannery Lane');
  });
});
