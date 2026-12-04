/**
 * OSA export, said and fetched one way from Geo Proof and from the case menu.
 *
 * `api/osa.py` answers a proof or the whole case as an OSA document, the format other
 * geolocation tools read, or as a `.osa.zip` holding the files it names. An export is
 * signed with the account handle of Settings › Publishing. Where that field is lives
 * here once: the dialog names it field by field, `PublishingTab.svelte` is held to the
 * same words by `osaExport.test.js`, and the server's own refusal
 * (`engine/osa.NO_AUTHOR`) by `tests/test_osa_export.py`.
 */
import { detailLine, NOT_RUNNING } from './api.js';

/** Where the name an export is signed with is set, field by field. */
export const SIGNATURE_FIELD = Object.freeze(['Settings', 'Publishing', 'On proofs', 'Your account handle']);

/** What the server answers an export nobody signs. */
export const NO_AUTHOR = "An OSA export needs an author: set Your account handle in Settings › Publishing › On proofs.";

/** The dialog's words, in the register of the app's labels. */
export const OSA_COPY = Object.freeze({
  title: 'Export OSA',
  proofLead: 'This proof as an OSA event, the format other geolocation tools read.',
  caseLead: 'Each proof with a checked point as an OSA event, the format other geolocation tools read.',
  unsigned: 'An OSA export is signed. Set your name once:',
  openSettings: 'Open Settings › Publishing',
  openSettingsHelp: 'Open Settings on Publishing, where the handle is set',
  withFiles: 'With files',
  withFilesHelp: 'Save a .osa.zip holding the footage and the proof pictures',
  filesNote: 'Files can carry metadata about who filmed them.',
  stale: 'Exports the proof as last saved.',
});

/** The address of an export: the document, or the package with its files. */
export function osaUrl(caseId, { proof = '', files = false } = {}) {
  const asked = proof ? `?${new URLSearchParams({ proof })}` : '';
  return `/api/cases/${encodeURIComponent(caseId)}/osa${files ? '/package' : ''}${asked}`;
}

/** What the saved file is called: the proof's name or the case's. */
export function osaFileName(stem, files = false) {
  return `${stem || 'export'}.osa.${files ? 'zip' : 'json'}`;
}

/**
 * Save an export, or throw the server's reason.
 *
 * The browser downloads it from a link, so a package of videos streams to disk rather
 * than into the tab. The link is followed only once the server has said yes: the
 * export is asked for first and dropped as soon as its headers arrive, so a refusal
 * (no name to sign with, a package past its bound) reaches the dialog instead of a
 * download holding an error.
 */
export async function exportOsa(caseId, { proof = '', files = false, name = '' } = {}, { fetchImpl = fetch, doc = document } = {}) {
  const url = osaUrl(caseId, { proof, files });
  const asked = new AbortController();
  let res;
  try {
    res = await fetchImpl(url, { signal: asked.signal });
  } catch {
    throw new Error(NOT_RUNNING);
  }
  if (!res.ok) {
    let detail = '';
    try {
      detail = (await res.json()).detail;
    } catch {
      /* a body that is not JSON */
    }
    throw new Error(detailLine(detail) || `HTTP ${res.status}`);
  }
  asked.abort();
  const link = doc.createElement('a');
  link.href = url;
  link.download = osaFileName(name, files);
  doc.body.append(link);
  link.click();
  link.remove();
  return link.download;
}
