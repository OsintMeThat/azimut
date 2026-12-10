import { describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { OSA_COPY, SIGNATURE_FIELD, attachmentName, exportOsa, leftOutSaid, osaFileName, osaUrl } from './osaExport.js';

const TAB = readFileSync(new URL('../tools/settings/PublishingTab.svelte', import.meta.url), 'utf8');

/** A page holding links: what each was, and which were followed. */
function page() {
  const clicked = [];
  const held = new Set();
  const doc = {
    body: { append: (link) => held.add(link) },
    createElement: () => {
      const link = { href: '', download: '', click: () => clicked.push({ href: link.href, download: link.download }) };
      link.remove = () => held.delete(link);
      return link;
    },
  };
  return { doc, clicked, held };
}

/** A fetch answering in turn, remembering what it was asked. */
function answering(...answers) {
  const asked = [];
  const signals = [];
  const fetchImpl = vi.fn(async (url, init) => {
    asked.push({ url, method: init?.method ?? 'GET' });
    signals.push(init?.signal ?? null);
    const { status = 200, body = {}, headers = {} } = answers[Math.min(asked.length, answers.length) - 1];
    const named = new Map(Object.entries(headers).map(([key, value]) => [key.toLowerCase(), value]));
    return {
      ok: status < 400,
      status,
      headers: { get: (key) => named.get(key.toLowerCase()) ?? null },
      json: async () => body,
      blob: async () => new Blob([JSON.stringify(body)], { type: 'application/vnd.osa+json' }),
    };
  });
  return { fetchImpl, asked, signals };
}

/** Blob addresses, made and given back. */
function blobs() {
  const made = [];
  const revoked = [];
  return {
    made,
    revoked,
    urls: {
      createObjectURL: (blob) => { made.push(blob); return `blob:osa/${made.length}`; },
      revokeObjectURL: (address) => revoked.push(address),
    },
  };
}

const NAMED = { 'Content-Disposition': "attachment; filename*=UTF-8''Quay%20at%20dusk.osa.json" };

describe('where an export is signed from', () => {
  it('names the Settings field the way Publishing labels it', () => {
    const [, tab, group, field] = SIGNATURE_FIELD;
    expect(tab).toBe('Publishing');
    expect(TAB).toContain(`<h3>${group}</h3>`);
    expect(TAB).toContain(`<span>${field}</span>`);
  });

  it('keeps the terse register of the app', () => {
    for (const [key, text] of Object.entries(OSA_COPY)) {
      expect(text, key).not.toContain('—');
      expect(text.length, key).toBeLessThanOrEqual(100);
    }
    // one clause about who filmed, said once
    expect(OSA_COPY.filesNote.split('. ').length).toBe(1);
    expect(OSA_COPY.filesNote).toMatch(/who filmed/);
  });
});

describe('the address and the file', () => {
  it('asks for one proof, or the case, as a document or a package', () => {
    expect(osaUrl('harbour')).toBe('/api/cases/harbour/osa');
    expect(osaUrl('harbour', { files: true })).toBe('/api/cases/harbour/osa/package');
    expect(osaUrl('my case', { proof: 'Quay & crane' })).toBe('/api/cases/my%20case/osa?proof=Quay+%26+crane');
  });

  it('saves the proof or the case under its own name', () => {
    expect(osaFileName('Quay')).toBe('Quay.osa.json');
    expect(osaFileName('Quay', true)).toBe('Quay.osa.zip');
    expect(osaFileName('')).toBe('export.osa.json');
  });
});

describe('the answer', () => {
  it('names the file the way the server named it', () => {
    expect(attachmentName("attachment; filename*=UTF-8''Quay%20at%20dusk.osa.zip")).toBe('Quay at dusk.osa.zip');
    expect(attachmentName('attachment; filename="plain.osa.json"')).toBe('plain.osa.json');
    expect(attachmentName(null)).toBe('');
  });

  it('says what a case export left out in one line', () => {
    expect(leftOutSaid(1)).toBe('1 proof left out: no checked point or no file');
    expect(leftOutSaid(3)).toBe('3 proofs left out: no checked point or no file');
  });
});

describe('saving an export', () => {
  it('saves the document from the one answer it asked for, under the name the server gave', async () => {
    vi.useFakeTimers();
    const { fetchImpl, asked } = answering({ body: { events: [] }, headers: { ...NAMED, 'X-Azimut-Left-Out': '3' } });
    const { doc, clicked, held } = page();
    const { urls, made, revoked } = blobs();
    const saved = await exportOsa('harbour', { proof: '', name: 'Harbour' }, { fetchImpl, doc, urls });

    expect(saved).toEqual({ file: 'Quay at dusk.osa.json', leftOut: 3 });
    expect(asked).toEqual([{ url: '/api/cases/harbour/osa', method: 'GET' }]);
    expect(await made[0].text()).toBe('{"events":[]}');
    expect(clicked).toEqual([{ href: 'blob:osa/1', download: 'Quay at dusk.osa.json' }]);
    expect(held.size).toBe(0);
    vi.runAllTimers();
    expect(revoked).toEqual(['blob:osa/1']);
    vi.useRealTimers();
  });

  it('asks a package with HEAD, then downloads it from a link', async () => {
    const zipped = { 'Content-Disposition': "attachment; filename*=UTF-8''Quay.osa.zip" };
    const { fetchImpl, asked } = answering({ headers: zipped });
    const { doc, clicked } = page();
    const saved = await exportOsa('harbour', { proof: 'Quay', files: true, name: 'Quay' }, { fetchImpl, doc, urls: blobs().urls });

    expect(saved).toEqual({ file: 'Quay.osa.zip', leftOut: 0 });
    expect(asked).toEqual([{ url: '/api/cases/harbour/osa/package?proof=Quay', method: 'HEAD' }]);
    expect(clicked).toEqual([{ href: '/api/cases/harbour/osa/package?proof=Quay', download: 'Quay.osa.zip' }]);
  });

  it('hands a refusal back in the server\'s words, asking GET for what HEAD could not say', async () => {
    const words = 'These files weigh 5.0 GB, past the 4.0 GB a package holds.';
    const { fetchImpl, asked } = answering({ status: 413 }, { status: 413, body: { detail: words } });
    const { doc, clicked } = page();
    await expect(exportOsa('harbour', { files: true, name: 'Harbour' }, { fetchImpl, doc })).rejects.toThrow(words);
    expect(asked.map((one) => one.method)).toEqual(['HEAD', 'GET']);
    expect(clicked).toEqual([]);
  });

  it('drops a fallback GET that answers the package after all, and downloads it once', async () => {
    const zipped = { 'Content-Disposition': "attachment; filename*=UTF-8''Quay.osa.zip" };
    const { fetchImpl, asked, signals } = answering({ status: 405 }, { headers: zipped });
    const { doc, clicked } = page();
    const saved = await exportOsa('harbour', { proof: 'Quay', files: true, name: 'Quay' }, { fetchImpl, doc, urls: blobs().urls });

    expect(saved).toEqual({ file: 'Quay.osa.zip', leftOut: 0 });
    expect(asked.map((one) => one.method)).toEqual(['HEAD', 'GET']);
    expect(signals[1].aborted).toBe(true);
    expect(clicked).toEqual([{ href: '/api/cases/harbour/osa/package?proof=Quay', download: 'Quay.osa.zip' }]);
  });

  it('says the app is not running when nothing answers', async () => {
    const fetchImpl = vi.fn(async () => { throw new TypeError('Failed to fetch'); });
    await expect(exportOsa('harbour', {}, { fetchImpl, doc: page().doc })).rejects.toThrow('Azimut is not running');
  });
});
