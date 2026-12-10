// @vitest-environment happy-dom
/**
 * Export OSA, mounted: signed with the account handle, or saying where it is set; with
 * files or without; the server's refusal shown where the press was.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, tick, unmount } from 'svelte';
import OsaExport from './OsaExport.svelte';
import { prefs, uiState } from '../lib/state.svelte.js';
import { OSA_COPY, SIGNATURE_FIELD } from '../lib/osaExport.js';

let target;
let app;
let clicked;

function show(props = {}) {
  target = document.createElement('div');
  document.body.append(target);
  app = mount(OsaExport, { target, props: { caseId: 'harbour', ...props } });
  flushSync();
  return document.querySelector('[role="dialog"]');
}

const button = (dialog, words) => [...dialog.querySelectorAll('button')].find((b) => b.textContent.trim() === words);

/** What the server answers: its status, its body, and the headers it names the file in. */
function answer(status, body = {}, headers = {}) {
  const named = new Map(Object.entries(headers).map(([key, value]) => [key.toLowerCase(), value]));
  return {
    ok: status < 400, status,
    headers: { get: (key) => named.get(key.toLowerCase()) ?? null },
    json: async () => body,
    blob: async () => new Blob([JSON.stringify(body)]),
  };
}

beforeEach(() => {
  clicked = [];
  URL.createObjectURL = vi.fn(() => 'blob:osa/1');
  URL.revokeObjectURL = vi.fn();
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function record() {
    clicked.push({ href: this.getAttribute('href'), download: this.download });
  });
});

afterEach(() => {
  if (app) unmount(app);
  target?.remove();
  app = null;
  document.body.innerHTML = '';
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  prefs.signatureHandle = '';
});

describe('with no name to sign with', () => {
  it('names the field, field by field, and offers the way there', () => {
    prefs.signatureHandle = '';
    const onclose = vi.fn();
    const dialog = show({ proof: 'Quay', name: 'Quay', onclose });
    const steps = [...dialog.querySelectorAll('.osa-path li')].map((li) => li.textContent.trim());
    expect(steps).toEqual([...SIGNATURE_FIELD]);
    expect(button(dialog, 'Export').disabled).toBe(true);

    button(dialog, OSA_COPY.openSettings).click();
    expect(onclose).toHaveBeenCalled();
    expect(uiState.tool).toBe('settings');
    expect(uiState.settingsTab).toBe('publishing');
  });
});

describe('signed', () => {
  it('saves the proof as a document, under its own name', async () => {
    prefs.signatureHandle = '@analyst';
    const fetchImpl = vi.fn(async () => answer(200, { events: [] }, {
      'Content-Disposition': "attachment; filename*=UTF-8''Quay.osa.json",
    }));
    vi.stubGlobal('fetch', fetchImpl);
    const onclose = vi.fn();
    const dialog = show({ proof: 'Quay', name: 'Quay', onclose });
    expect(dialog.textContent).toContain('Signed @analyst');
    expect(dialog.textContent).toContain(OSA_COPY.proofLead);
    // who filmed is said only when the files go too
    expect(dialog.textContent).not.toContain(OSA_COPY.filesNote);
    expect(dialog.querySelector('.osa-setup')).toBeNull();

    button(dialog, 'Export').click();
    await vi.waitFor(() => expect(onclose).toHaveBeenCalled());
    expect(fetchImpl.mock.calls[0][0]).toBe('/api/cases/harbour/osa?proof=Quay');
    expect(fetchImpl).toHaveBeenCalledTimes(1);
    expect(clicked).toEqual([{ href: 'blob:osa/1', download: 'Quay.osa.json' }]);
  });

  it('saves the case with its files as a package, and says a refusal in place', async () => {
    prefs.signatureHandle = '@analyst';
    vi.stubGlobal('fetch', vi.fn(async () => answer(413, { detail: 'These files weigh 5.0 GB, past the 4.0 GB a package holds.' })));
    const onclose = vi.fn();
    const dialog = show({ name: 'Harbour', onclose });
    expect(dialog.textContent).toContain(OSA_COPY.caseLead);
    const files = dialog.querySelector('input[type="checkbox"]');
    files.click();
    await tick();
    expect(dialog.textContent).toContain(OSA_COPY.filesNote);

    button(dialog, 'Export').click();
    await vi.waitFor(() => expect(dialog.querySelector('[role="alert"]')).not.toBeNull());
    expect(fetch.mock.calls[0]).toEqual(['/api/cases/harbour/osa/package', { method: 'HEAD' }]);
    expect(dialog.querySelector('[role="alert"]').textContent).toContain('past the 4.0 GB');
    expect(onclose).not.toHaveBeenCalled();
    expect(clicked).toEqual([]);
  });

  it('says a proof with unsaved changes goes out as last saved', () => {
    prefs.signatureHandle = '@analyst';
    const dialog = show({ proof: 'Quay', name: 'Quay', stale: true });
    expect(dialog.textContent).toContain(OSA_COPY.stale);
  });

  it('titles every control', () => {
    prefs.signatureHandle = '';
    const dialog = show({ proof: 'Quay', name: 'Quay' });
    const controls = dialog.querySelectorAll('button, input');
    expect(controls.length).toBeGreaterThan(3);
    for (const control of controls) {
      expect(control.getAttribute('title'), control.outerHTML).toBeTruthy();
    }
  });
});
