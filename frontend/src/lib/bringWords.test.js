import { describe, expect, it, vi } from 'vitest';

vi.mock('./api.js', () => ({ api: { get: vi.fn(async () => []) } }));
const { bringingSaid, bringingShare, firstPick, landing, latestSaid, notReady, rowName, rowSaves, saveNote } = await import('./bringWords.js');

const now = new Date(2026, 11, 25, 15, 0);
const at = new Date(2026, 11, 23, 9, 10).toISOString();
const good = { id: 's3', readable: true, arrived: true };
const newer = { id: 's4', readable: false, arrived: true, azimut: '0.5.0' };
const late = { id: 's5', readable: true, arrived: false };

describe('a case in the list', () => {
  it('has its name only when this computer holds its key', () => {
    expect(rowName({ known: true, name: 'Strait crossing' })).toBe('Strait crossing');
    expect(rowName({ known: false, name: null })).toBe('A locked case');
  });

  it('says how many saves, when the last landed and by whom, or that it is here', () => {
    expect(rowSaves({ known: true, by: 'Heron', saves: 4, last_at: at, cases: [] }, now)).toBe('4 saves, the last one Wednesday 09:10 by Heron');
    expect(rowSaves({ known: false, by: '', saves: 1, last_at: at, cases: [] }, now)).toBe('1 save, Wednesday 09:10');
    expect(rowSaves({ known: true, by: 'Heron', saves: 2, last_at: at, cases: ['strait'] }, now)).toBe('On this computer. 2 saves, the last one Wednesday 09:10');
  });
});

describe('a save', () => {
  it('is picked first when it is the latest that can come back', () => {
    expect(firstPick([newer, late, good])).toBe('s3');
    expect(firstPick([newer, late])).toBe('s4');
    expect(firstPick([])).toBe('');
  });

  it('that cannot come back says why and what to do', () => {
    expect(notReady(good, 'Drive')).toBe('');
    expect(notReady(newer, 'Drive')).toBe('This save was made with Azimut 0.5.0. Update Azimut to open it.');
    expect(notReady({ ...newer, azimut: '' }, 'Drive')).toBe('This save was made with a newer Azimut. Update Azimut to open it.');
    expect(notReady(late, 'Drive')).toBe('This save has not finished arriving. Let Drive catch up, then look again.');
    expect([good, newer, late].map((one) => saveNote(one, 's3'))).toEqual(['the latest', 'made with Azimut 0.5.0', 'still arriving']);
  });

  it('older than a latest that cannot come says so', () => {
    expect(latestSaid([newer, good])).toBe('The latest was made with Azimut 0.5.0. Update Azimut to open it.');
    expect(latestSaid([late, good])).toBe('The latest is still arriving.');
    expect(latestSaid([late])).toBe('');
    expect(latestSaid([good, newer])).toBe('');
  });

  it('lands beside the others, as a copy when it is old or the case is here', () => {
    expect(landing(good, [good], false)).toBe('Lands beside your other cases.');
    expect(landing(good, [good], true)).toBe('Lands beside your other cases, as a separate copy.');
    expect(landing(good, [newer, good], false)).toBe('Lands beside your other cases, as a separate copy.');
  });
});

describe('a case on its way', () => {
  it('is said with what it has fetched', () => {
    const run = { stage: 'fetching', done: 214 * 1024 * 1024, total: 412 * 1024 * 1024 };
    expect(bringingSaid(run)).toMatch(/^Fetching its files, 214 MB of 412 MB$/);
    expect(bringingShare(run)).toBeCloseTo(0.519, 2);
    expect(bringingSaid({ stage: 'opening' })).toBe('Opening the case');
    expect(bringingShare({ stage: 'opening', done: 1, total: 1 })).toBeNull();
    expect(bringingSaid({ stage: 'fetching', done: 0, total: 0 })).toBe('Fetching its files');
  });
});
