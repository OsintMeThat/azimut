import { describe, expect, it } from 'vitest';
import { itemName, namedOf, namedTitle, namingPatch, rangeText, readRange, shortText, storeysOf } from './named.js';

describe('what a thing is named by', () => {
  it('reads one way of naming it: a query, else a filter, else a tag', () => {
    expect(namedOf({ tag: 'man_made=water_tower' })).toEqual({ tag: 'man_made=water_tower' });
    expect(namedOf({ tag: 'bad tag', filter: ' [shop] ' })).toEqual({ filter: '[shop]' });
    expect(namedOf({ filter: '[shop]', query: 'nwr[shop]({{bbox}});out;' })).toEqual({ query: 'nwr[shop]({{bbox}});out;' });
    expect(namedOf({ filter: 'x'.repeat(501) })).toEqual({});
    expect(namedOf(null)).toEqual({});
  });

  it('lets the other ways go when one is named, and all three when a kind is picked alone', () => {
    expect(namingPatch({ filter: '[shop]' })).toEqual({ filter: '[shop]', tag: null, query: null });
    expect(namingPatch({ kind: 'tower', tag: null })).toEqual({ kind: 'tower', tag: null, filter: null, query: null });
    expect(namingPatch({ mapped: 'maybe' })).toEqual({ mapped: 'maybe' });
  });

  it('names a row by its tag, its filter or its script, shortened', () => {
    expect(itemName({ kind: 'tower' }, 'Tower')).toBe('Tower');
    // a patch traced empty by what it rules out
    expect([itemName({ kind: 'empty' }, 'Nothing here'), itemName({ kind: 'empty', none: 'roads' }), itemName({ kind: 'empty', none: 'both' })]).toEqual(['No building here', 'No road here', 'Nothing here']);
    expect(itemName({ filter: '[building][height>20]' }, 'Buildings')).toBe('[building][height>20]');
    expect(itemName({ query: '[out:json];\nnwr["amenity"="place_of_worship"]({{bbox}});\nout center;' })).toBe('Script: nwr["amenity"="place_of_w…');
    expect(shortText('a'.repeat(40), 10)).toBe('aaaaaaaaa…');
    expect(namedTitle({ filter: '[shop]' })).toBe('Overpass filter [shop]');
    expect(namedTitle({ query: 'x' })).toBe('An Overpass script, run over the loaded area');
  });
});

describe('a building’s storeys and height', () => {
  it('reads a number or a range as the analyst types it', () => {
    expect(readRange('3', { whole: true })).toEqual([3, 3]);
    expect(readRange('4-3', { whole: true })).toEqual([3, 4]);
    expect(readRange('3–4', { whole: true })).toEqual([3, 4]);
    expect(readRange('10 to 15')).toEqual([10, 15]);
    expect(readRange('3.5', { whole: true })).toBeNull();
    expect(readRange('0')).toBeNull();
    expect(readRange('abc')).toBeNull();
    expect(readRange('300', { whole: true, most: 200 })).toBeNull();
    expect(rangeText([3, 3])).toBe('3');
    expect(rangeText([3, 4])).toBe('3–4');
    expect(rangeText(null)).toBe('');
  });

  it('sends them with a building only', () => {
    expect(storeysOf({ kind: 'buildings', floors: [3, 4], height_m: [10, 14] })).toEqual({ floors: [3, 4], height_m: [10, 14] });
    expect(storeysOf({ kind: 'tower', floors: [3, 4] })).toEqual({});
    expect(storeysOf({ kind: 'buildings', floors: [2.5, 3] })).toEqual({});
  });
});
