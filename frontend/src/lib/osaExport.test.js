import { describe, expect, it, vi } from 'vitest';
import { readFileSync } from 'node:fs';
import { NO_AUTHOR, OSA_COPY, SIGNATURE_FIELD, exportOsa, osaFileName, osaUrl } from './osaExport.js';

const TAB = readFileSync(new URL('../tools/settings/PublishingTab.svelte', import.meta.url), 'utf8');
const ENGINE = readFileSync(new URL('../../../src/azimut/engine/osa.py', import.meta.url), 'utf8');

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

/** A fetch answering once, remembering what it was asked and whether it was dropped. */
function answering(status, body = {}) {
  const asked = [];
  const fetchImpl = vi.fn(async (url, init) => {
    asked.push({ url, signal: init.signal });
    return { ok: status < 400, status, json: async () => body };
  });
  return { fetchImpl, asked };
}

describe('where an export is signed from', () => {
  it('names the Settings field the way Publishing labels it', () => {
    const [, tab, group, field] = SIGNATURE_FIELD;
    expect(tab).toBe('Publishing');
    expect(TAB).toContain(`<h3>${group}</h3>`);
    expect(TAB).toContain(`<span>${field}</span>`);
  });

  it('says it in the same words as the server', () => {
    expect(ENGINE).toContain(`NO_AUTHOR = ${JSON.stringify(NO_AUTHOR)}`);
    for (const step of SIGNATURE_FIELD) expect(NO_AUTHOR).toContain(step);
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

describe('saving an export', () => {
  it('downloads from a link once the server said yes, and drops the answer it asked first', async () => {
    const { fetchImpl, asked } = answering(200);
    const { doc, clicked, held } = page();
    const saved = await exportOsa('harbour', { proof: 'Quay', files: true, name: 'Quay' }, { fetchImpl, doc });

    expect(saved).toBe('Quay.osa.zip');
    expect(asked[0].url).toBe('/api/cases/harbour/osa/package?proof=Quay');
    expect(asked[0].signal.aborted).toBe(true);
    expect(clicked).toEqual([{ href: '/api/cases/harbour/osa/package?proof=Quay', download: 'Quay.osa.zip' }]);
    expect(held.size).toBe(0);
  });

  it('hands the refusal back and downloads nothing', async () => {
    const { fetchImpl } = answering(413, { detail: 'These files weigh 5.0 GB, past the 4.0 GB a package holds.' });
    const { doc, clicked } = page();
    await expect(exportOsa('harbour', { files: true, name: 'Harbour' }, { fetchImpl, doc })).rejects.toThrow('past the 4.0 GB');
    expect(clicked).toEqual([]);
  });

  it('says the app is not running when nothing answers', async () => {
    const fetchImpl = vi.fn(async () => { throw new TypeError('Failed to fetch'); });
    await expect(exportOsa('harbour', {}, { fetchImpl, doc: page().doc })).rejects.toThrow('Azimut is not running');
  });
});
