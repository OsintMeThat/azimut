import { describe, expect, it } from 'vitest';
import { asksOf, holding, likely, namedLike, readName, typeOf } from './making.js';

const rows = ['54th Mechanized Brigade', '54th Brigade', '3rd Tank Battalion', 'Kolm Guard', 'Tarsk Corps'].map((label, i) => ({ id: `u${i}`, label }));
const names = (found) => found.map((row) => row.label);

describe('what a name says by itself', () => {
  it('is the size and the kind of a unit', () => {
    expect(readName('54th Mechanized Brigade', 'unit')).toEqual({ arm: 'mechanized', echelon: 'brigade' });
    expect(readName('Kolm Guard', 'force')).toEqual({});
  });
  it('is the coordinates of a place', () => {
    expect(readName('48.5, 37.9', 'place')).toMatchObject({ lat: 48.5, lon: 37.9 });
  });
});

describe('the ones of the case a name may be', () => {
  it('are those it begins, or whose own words it has', () => {
    // the kind is not told apart: a "54th mech" may be the 54th Brigade
    expect(names(likely(rows, '54th mech'))).toEqual(['54th Mechanized Brigade', '54th Brigade']);
    expect(names(likely(rows, 'the kolm guard'))).toEqual([]);
    expect(names(likely(rows, 'guard kolm'))).toEqual(['Kolm Guard']);
    expect(names(likely(rows, 'KOLM GUARD'))).toEqual(['Kolm Guard']);
  });
  it('are none for the words of a size, nor for two letters', () => {
    expect(likely(rows, 'brigade')).toEqual([]);
    expect(likely(rows, 'ko')).toEqual([]);
  });
  it('put the same name first, and are three at most', () => {
    const many = ['Kolm Guard North', 'Kolm Guard', 'Kolm Guard South', 'Kolm Guard East'].map((label, i) => ({ id: `k${i}`, label }));
    const found = names(likely(many, 'kolm guard'));
    expect([found[0], found.length]).toEqual(['Kolm Guard', 3]);
  });
});

it('finds the ones of the case by any part of their name, all of them for nothing typed', () => {
  expect(names(holding(rows, 'brig 54'))).toEqual(['54th Mechanized Brigade', '54th Brigade']);
  expect(holding(rows, '')).toHaveLength(5);
});

it('files a force and a unit as organizations, and asks each kind its own', () => {
  expect(['force', 'unit', 'person'].map(typeOf)).toEqual(['organization', 'organization', 'person']);
  expect(asksOf('vehicle').map((one) => one.key)).toEqual(['plate']);
  expect(asksOf('unit')).toEqual([]);
  expect(namedLike('unit')).toBe('54th Mechanized Brigade');
});
