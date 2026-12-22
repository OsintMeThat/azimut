import { describe, expect, it, vi } from 'vitest';
import {
  fetchOsaFootage,
  footageWords,
  fromLine,
  isOsaFile,
  leadTitle,
  leadWords,
  outcomeWords,
  splitOsa,
  theirPictures,
} from './osaImport.js';
import { leadSvg } from '../tools/satellite/state/drop.svelte.js';

describe('recognising an OSA file', () => {
  it('reads a document or a package by its name, whatever the case of its suffix', () => {
    expect(isOsaFile({ name: 'feed.osa.json' })).toBe(true);
    expect(isOsaFile({ name: 'FEED.OSA.ZIP' })).toBe(true);
    expect(isOsaFile({ name: 'feed.json' })).toBe(false);
    expect(isOsaFile({ name: 'archive.zip' })).toBe(false);
  });

  it('splits a pick: the first OSA file opens the import, the rest go to Media', () => {
    const files = [{ name: 'a.png' }, { name: 'x.osa.zip' }, { name: 'b.mp4' }, { name: 'y.osa.json' }];
    const { osa, extra, rest } = splitOsa(files);
    expect(osa.name).toBe('x.osa.zip');
    expect(extra).toBe(1);
    expect(rest.map((f) => f.name)).toEqual(['a.png', 'b.mp4']);
    expect(splitOsa([{ name: 'a.png' }])).toEqual({ osa: null, extra: 0, rest: [{ name: 'a.png' }] });
  });
});

describe('the words an imported geolocation is shown with', () => {
  it('says who it comes from, the first author and how many more', () => {
    expect(fromLine([{ tool: 'ubi', authors: ['analyst_a'] }])).toBe('From ubi · analyst_a');
    expect(fromLine([{ tool: 'ubi', authors: ['a', 'b', 'c'] }])).toBe('From ubi · a +2');
    expect(fromLine([{ tool: 'ubi', authors: [] }, { tool: 'x', authors: [] }])).toBe('From ubi · 2 geolocations');
    expect(fromLine([])).toBe('');
    // a tool signing with its own name says it once, in the author's casing
    expect(fromLine([{ tool: 'scout', authors: ['Scout'] }])).toBe('From Scout');
    expect(fromLine([{ tool: 'scout', authors: ['Scout', 'analyst_a'] }])).toBe('From Scout · analyst_a');
    expect(fromLine([{ tool: '', authors: ['Scout'] }])).toBe('From another tool · Scout');
  });

  it('names an imported lead by its role and its name, with how wide its place is', () => {
    expect(leadWords({ n: 1, role: 'location', radius_m: 50 })).toBe('location ± 50 m');
    expect(leadWords({ n: 3, role: 'landmark', label: 'Water tower' })).toBe('landmark · Water tower');
    expect(leadWords({ n: 2, role: 'candidate', radius_m: 2500 })).toBe('candidate ± 2.5 km');
    // a place its own authors ruled out says so
    expect(leadWords({ n: 1, role: 'location', refuted: true })).toBe('location · ruled out');
    // the analyst's own lead says nothing more than its number
    expect(leadWords({ n: 4 })).toBe('');
    expect(leadTitle({ n: 3, role: 'landmark', label: 'Water tower' }, 'drag to move')).toBe('Lead 3 · landmark · Water tower: drag to move');
    expect(leadTitle({ n: 4 }, 'drag to move')).toBe('Lead 4: drag to move');
  });

  it('says what an event would do, or why it cannot', () => {
    expect(outcomeWords({ outcome: 'new', reason: '' })).toBe('New scene');
    expect(outcomeWords({ outcome: 'added', reason: '', scene: { label: 'Bridge?' } })).toBe('On scene Bridge?');
    expect(outcomeWords({ outcome: 'update', reason: '' })).toBe('Updates its scene');
    expect(outcomeWords({ outcome: 'new', reason: 'No footage' })).toBe('No footage');
  });

  it('says where the footage stands', () => {
    expect(footageWords({ state: 'case', title: 'clip' })).toBe('In the case: clip');
    expect(footageWords({ state: 'package', title: '1234.mp4', size: 2 * 1024 * 1024 })).toBe('In the file: 1234.mp4 · 2.0 MB');
    expect(footageWords({ state: 'held', title: 'clip', other_bytes: true })).toBe('Ready: clip · not their bytes');
    expect(footageWords({ state: 'linked' })).toBe('Linked');
    expect(footageWords({ state: 'none' })).toBe('No footage');
  });
});

describe('their proof pictures behind a lead', () => {
  const CARDS = [
    { event: 'e1', graphic: 'unknown', pictures: [{ at: 0, path: '.inspect/a.osa/1.png', credit: '© Them' }, { at: 1, url: 'https://images.example/b.png' }] },
    { event: 'e2', graphic: 'yes', pictures: [{ at: 0, path: '.inspect/a.osa/2.png' }] },
  ];

  it('finds the kept pictures of the geolocation a lead came from, with whether its sources are graphic', () => {
    expect(theirPictures(CARDS, { n: 1, osa: { event: 'e1', key: 'location' }, theirs: true })).toEqual([
      { path: '.inspect/a.osa/1.png', credit: '© Them', graphic: 'unknown', event: 'e1' },
    ]);
    // moved by the analyst, the lead still came from their geolocation
    expect(theirPictures(CARDS, { n: 2, osa: { event: 'e2', key: 'camera#1' } })).toEqual([
      { path: '.inspect/a.osa/2.png', credit: '', graphic: 'yes', event: 'e2' },
    ]);
  });

  it('finds none for the analyst\'s own lead, or a geolocation the scene no longer holds', () => {
    expect(theirPictures(CARDS, { n: 3 })).toEqual([]);
    expect(theirPictures(CARDS, { n: 4, osa: { event: 'gone', key: 'location' } })).toEqual([]);
    expect(theirPictures(undefined, { n: 1, osa: { event: 'e1', key: 'location' } })).toEqual([]);
  });
});

describe('the lead mark', () => {
  it('draws an imported lead not yet moved outlined in the scene colour', () => {
    const filled = leadSvg(2, '#0072b2');
    const hollow = leadSvg(2, '#0072b2', { hollow: true });
    expect(filled).toContain('style="fill: #0072b2"');
    expect(hollow).toContain('fill: #fff; stroke: #0072b2');
    expect(hollow).toContain('>2</text>');
    // a colour that is no colour is never written into the mark
    expect(leadSvg(1, 'red;}</style>', { hollow: true })).not.toContain('</style>');
  });
});

describe('downloading linked footage', () => {
  it('polls the job to its end and answers its result', async () => {
    const post = vi.fn().mockResolvedValue({ job_id: 'j1' });
    const answers = [{ status: 'running', progress: { percent: 40 } }, { status: 'done', result: { preview: { events: [] } } }];
    const get = vi.fn().mockImplementation(async () => answers.shift());
    const seen = [];
    const result = await fetchOsaFootage('c1', 't1', { source: 's1', url: 'https://t.me/c/1' }, {
      post, get, sleep: async () => {}, onprogress: (p) => seen.push(p),
    });
    expect(post).toHaveBeenCalledWith('/api/cases/c1/osa-imports/t1/fetch', { source: 's1', url: 'https://t.me/c/1', index: null });
    expect(get).toHaveBeenCalledWith('/api/jobs/j1');
    expect(seen).toEqual([40]);
    expect(result).toEqual({ preview: { events: [] } });
  });

  it('says why a download failed', async () => {
    const post = vi.fn().mockResolvedValue({ job_id: 'j2' });
    const get = vi.fn().mockResolvedValue({ status: 'error', error: 'gone' });
    await expect(fetchOsaFootage('c', 't', { source: 's', url: 'u' }, { post, get, sleep: async () => {} })).rejects.toThrow('gone');
  });
});
