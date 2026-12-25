// @vitest-environment happy-dom
import { describe, expect, it } from 'vitest';
import { LINES, linesIn, textOf, whyNoList } from './lines.js';

/** A list as its own indents: `label` under what it is under, two spaces a step. */
const tree = (text, takes) => {
  const lines = linesIn(text, takes);
  if (!lines) return null;
  const depth = (line) => (line.under === null ? 0 : depth(lines[line.under]) + 1);
  return lines.map((line) => '  '.repeat(depth(line)) + line.label);
};
const BRIGADE = ['41st Mechanized Brigade', '  1st Battalion', '    A Company', '    B Company', '  2nd Battalion', '    A Company', '12th Brigade'];

describe('a list read with its indents', () => {
  it('takes spaces, tabs, bullets, numbers and drawn trees alike', () => {
    expect(tree(BRIGADE.join('\n'))).toEqual(BRIGADE);
    expect(tree(BRIGADE.map((line) => line.replaceAll('  ', '\t')).join('\r\n'))).toEqual(BRIGADE);
    expect(tree(BRIGADE.map((line) => line.replace(/\S/, '- $&')).join('\n'))).toEqual(BRIGADE);
    expect(tree(['41st Mechanized Brigade', '├── 1st Battalion', '│   ├── A Company', '│   └── B Company', '└── 2nd Battalion', '    └── A Company', '12th Brigade'].join('\n'))).toEqual(BRIGADE);
    expect(tree(['41st Mechanized Brigade', '|-- 1st Battalion', '|   |-- A Company', '|   `-- B Company', '`-- 2nd Battalion', '    `-- A Company', '12th Brigade'].join('\n'))).toEqual(BRIGADE);
    expect(tree(['1. 41st Mechanized Brigade', '1.1 1st Battalion', '1.1.1 A Company', '1.1.2 B Company', '1.2 2nd Battalion', '1.2.1 A Company', '2. 12th Brigade'].join('\n'))).toEqual(BRIGADE);
    expect(tree(['* 41st Mechanized Brigade', '** 1st Battalion', '*** A Company', '*** B Company', '** 2nd Battalion', '*** A Company', '* 12th Brigade'].join('\n'))).toEqual(BRIGADE);
  });

  it('reads the steps off the marks when the indents were lost on the way', () => {
    expect(tree(['•\t41st Mechanized Brigade', 'o\t1st Battalion', '▪\tA Company', '▪\tB Company', 'o\t2nd Battalion', '▪\tA Company', '•\t12th Brigade'].join('\n'))).toEqual(BRIGADE);
    expect(tree('41st Brigade:\n- 1st Battalion\n- 2nd Battalion\n12th Brigade')).toEqual(['41st Brigade', '  1st Battalion', '  2nd Battalion', '12th Brigade']);
    expect(tree('1. 41st Brigade\n- 1st Battalion\n2. 12th Brigade\n- 3rd Battalion')).toEqual(['41st Brigade', '  1st Battalion', '12th Brigade', '  3rd Battalion']);
  });

  it('puts a line under the nearest one that stands less far in', () => {
    expect(tree('   A Company\n 1st Battalion\n      B Company\n    C Company\n')).toEqual(['A Company', '1st Battalion', '  B Company', '  C Company']);
  });

  it('keeps a number that is part of a name', () => {
    expect(tree('1. Panzerdivision\n2. Panzerdivision')).toEqual(['1. Panzerdivision', '2. Panzerdivision']);
    expect(tree('1. brigada\n7. brigada')).toEqual(['1. brigada', '7. brigada']);
    expect(tree('3. Recon company\n9. Mortar battery')).toEqual(['3. Recon company', '9. Mortar battery']);
    expect(tree('1. Recon company\n2. Mortar battery')).toEqual(['Recon company', 'Mortar battery']);
    expect(tree('1) Radko Vescar\n2) R. Osk')).toEqual(['Radko Vescar', 'R. Osk']);
    expect(tree('-12.51, 44.12\n+44 20 7946 0000')).toEqual(['-12.51, 44.12', '+44 20 7946 0000']);
  });

  it('reads the same name twice under one line as one, and under two as two', () => {
    expect(tree('1st Battalion\n  A Company\n  A company\n  A Company:\n    1st Platoon')).toEqual(['1st Battalion', '  A Company', '    1st Platoon']);
  });

  it('says why a text is no list, its length first', () => {
    const names = (count) => Array.from({ length: count }, (_, i) => `Unit ${i + 1}`).join('\n');
    expect(linesIn(names(LINES))).toHaveLength(LINES);
    expect(whyNoList(names(LINES))).toBe('');
    expect(linesIn(names(LINES + 12))).toBe(null);
    expect(whyNoList(names(LINES + 12))).toBe('A list has 200 names at most, this one has 212. Paste it in parts.');
    expect(whyNoList('Ilona Marsh')).toBe('One name on each line, two at least.');
    expect(whyNoList('Ilona Marsh\nShe was seen at the gate twice by the man who keeps it.')).toBe('“She was seen at the gate twice by the…” reads as a sentence, not as a name.');
  });

  it('is no list with one line, and leaves sentences whole', () => {
    for (const text of ['', '  \n ', 'One line', ' - One line\n']) expect(linesIn(text)).toBe(null);
    expect(linesIn('A first long sentence that says quite a lot about it.\nAnd a second one that goes on for a while too.')).toBe(null);
    expect(linesIn('He left the base at dawn.\nNobody saw him.')).toBe(null);
    expect(linesIn(Array.from({ length: 201 }, (_, i) => `Unit ${i}`).join('\n'))).toBe(null);
  });
});

describe('a list copied from a page', () => {
  const copied = (html, plain) => textOf({ getData: (type) => (type === 'text/html' ? html : plain) });
  it('is read off its HTML, where its steps are', () => {
    const html = '<h3>Forces</h3><p>41st Mechanized Brigade<sup>[12]</sup></p><ul><li><a href="#">1st</a>\n Battalion<ul><li>A Company</li><li>B Company</li></ul></li><li><p>2nd Battalion</p><ol><li>A Company</li></ol></li></ul><p>12th <b>Brigade</b></p>';
    expect(tree(copied(html, 'flat'))).toEqual(['Forces', ...BRIGADE]);
  });
  it('is its plain text when the page holds no list', () => {
    expect(copied('<p>41st Brigade</p>', '41st Brigade\n  1st Battalion')).toBe('41st Brigade\n  1st Battalion');
    expect(copied('', 'One')).toBe('One');
    expect(textOf(null)).toBe('');
  });
});

describe('what each line is filed as', () => {
  const kinds = (text, takes) => linesIn(text, takes).map(({ type, attrs }) => [type, attrs]);

  it('reads the size and the kind of a unit off its name, by its place in the list too', () => {
    expect(kinds('41st Mechanized Brigade\n  3rd Bn\n    A Company\n  Recon\n  Alpha\n  Radko Vescar')).toEqual([
      ['organization', { arm: 'mechanized', echelon: 'brigade' }],
      ['organization', { echelon: 'battalion' }],
      ['organization', { echelon: 'company' }],
      ['organization', { arm: 'recon' }],
      ['organization', {}],
      ['person', {}],
    ]);
    // what has units under it is one, whatever its name
    expect(kinds('Northern Group\n  41st Brigade')[0][0]).toBe('organization');
  });

  it('reads people, their accounts and their companies as they look', () => {
    expect(kinds('Radko Vescar\n  @halst_41\n  Halven Freight Ltd\n  +44 20 7946 0000\n48.51, 37.92')).toEqual([
      ['person', {}], ['account', {}], ['organization', {}], ['phone', {}], ['place', { lat: 48.51, lon: 37.92 }],
    ]);
  });

  it('files as what the reading holds', () => {
    expect(kinds('Radko Vescar\n  Alpha', ['organization']).map(([type]) => type)).toEqual(['organization', 'organization']);
    expect(kinds('Company\n  1st Platoon', ['organization'])).toEqual([['organization', { echelon: 'company' }], ['organization', { echelon: 'platoon' }]]);
    expect(kinds('41st Brigade\nRadko Vescar', ['person']).map(([type]) => type)).toEqual(['person', 'person']);
    expect(kinds('Halven Freight Ltd\n@halst_41', ['person', 'account']).map(([type]) => type)).toEqual(['person', 'account']);
  });
});
