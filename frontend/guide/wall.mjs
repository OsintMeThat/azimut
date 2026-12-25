/**
 * The case the Wall's picture is taken in: two invented forces, with who leads them, where they
 * stand and what they lost, filed through the app's own routes from the page. It is a case of its
 * own, so the demo case the other pictures share keeps to its ship and its bridge.
 */

const CASE = 'Toll Pass';

/** `[key, its command, name, size, kind]` */
const UNITS = [
  ['north', null, 'Orsenian Northern Army', 'army', null],
  ['b41', 'north', '41st Mechanized Brigade', 'brigade', 'mechanized'],
  ['b41a', 'b41', '1st Battalion', 'battalion', 'mechanized'],
  ['b41b', 'b41', '3rd Tank Battalion', 'battalion', 'armour'],
  ['b41c', 'b41', '41st Artillery Group', 'battalion', 'artillery'],
  ['b12', 'north', '12th Motorized Brigade', 'brigade', 'motorized'],
  ['b12a', 'b12', '4th Battalion', 'battalion', 'motorized'],
  ['b12b', 'b12', 'Recon Company', 'company', 'recon'],
  ['kolmar', null, 'Kolmar Defence Force', 'corps', null],
  ['guards', 'kolmar', 'Valley Guards Brigade', 'brigade', 'infantry'],
  ['heron', 'guards', 'Heron Battalion', 'battalion', 'infantry'],
  ['kite', 'guards', 'Kite Battalion', 'battalion', 'mechanized'],
  ['merrow', 'kolmar', 'Merrow Tank Regiment', 'regiment', 'armour'],
  ['squadron', 'merrow', '1st Squadron', 'company', 'armour'],
];

/** `[about, what it states, the other end, since when, more]`, a name of `OTHERS` or a unit's key. */
const SAID = [
  ['b41', 'led-by', 'radko', '2026-01-12', {}],
  ['b41', 'led-by', 'oren', '2026-03-20', { confidence: 'probable' }],
  ['guards', 'led-by', 'sela', '2026-02-01', { confidence: 'certain' }],
  ['b41', 'based-at', 'sarne', '2026-02-01', { confidence: 'certain' }],
  ['b12a', 'part-of', 'b41', '2026-03-14', { confidence: 'probable' }],
  ['b41a', 'equipped-with', 'bmp', '2026-02-01', { count: 31 }],
  ['b41a', 'equipped-with', 'bmp', '2026-05-22', { count: 4, condition: 'destroyed' }],
  ['b41b', 'equipped-with', 't72', '2026-02-01', { count: 22 }],
  ['b41b', 'equipped-with', 't72', '2026-05-24', { count: 6, condition: 'destroyed' }],
  ['kite', 'equipped-with', 'm113', '2026-02-10', { count: 24 }],
  ['kite', 'equipped-with', 'm113', '2026-05-22', { count: 3, condition: 'destroyed' }],
  ['squadron', 'equipped-with', 'leopard', '2026-02-10', { count: 10 }],
];
const OTHERS = {
  radko: ['person', 'Radko Hale', { role: 'Colonel' }],
  oren: ['person', 'Oren Falk', { role: 'Colonel' }],
  sela: ['person', 'Sela Dorn', { role: 'Major' }],
  sarne: ['place', 'Sarne barracks', { kind: 'Barracks', lat: -38.2, lon: 71.5 }],
  bmp: ['equipment-type', 'BMP-2', {}],
  t72: ['equipment-type', 'T-72B', {}],
  m113: ['equipment-type', 'M113', {}],
  leopard: ['equipment-type', 'Leopard 1A5', {}],
};

/** Files the case and its wall, and answers their names. */
export function buildWall(page) {
  return page.evaluate(async ({ CASE, UNITS, SAID, OTHERS }) => {
    const send = async (path, body) => {
      const answer = await fetch(path, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) });
      if (!answer.ok) throw new Error(`${path}: ${answer.status} ${await answer.text()}`);
      return answer.json();
    };
    const { id } = await send('/api/cases', { name: CASE });
    const at = (path) => `/api/cases/${encodeURIComponent(id)}${path}`;
    const ids = {};
    for (const [key, , label, echelon, arm] of UNITS) {
      ids[key] = (await send(at('/entities'), { type: 'organization', label, attrs: { echelon, ...(arm ? { arm } : {}) } })).id;
    }
    for (const [key, [type, label, attrs]] of Object.entries(OTHERS)) ids[key] = (await send(at('/entities'), { type, label, attrs })).id;
    for (const [key, above] of UNITS) if (above) await send(at('/links'), { from_id: ids[key], to_id: ids[above], type: 'part-of' });
    for (const [about, states, other, when, more] of SAID) {
      await send(at('/timeline/claims'), { states, about: [ids[about]], [states === 'based-at' ? 'at' : 'joins']: [ids[other]], when, ...more });
    }
    const spec = { view: 'orbat', orbat: { roots: [ids.north, ids.kolmar], sides: { [ids.north]: 'hostile', [ids.kolmar]: 'friend' } } };
    const { title } = await send(at('/walls'), { title: 'The front at Toll Pass', spec });
    return { name: CASE, wall: title };
  }, { CASE, UNITS, SAID, OTHERS });
}
