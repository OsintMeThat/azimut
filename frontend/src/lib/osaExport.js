/**
 * OSA export, said and fetched one way from Geo Proof and from the case menu.
 *
 * `api/osa.py` answers a proof or the whole case as an OSA document, the format other
 * geolocation tools read, or as a `.osa.zip` holding the files it names. An export is
 * signed with the account handle of Settings › Publishing. Where that field is lives
 * here once: the dialog names it field by field, and `osaExport.test.js` holds
 * `PublishingTab.svelte` to the same words. A refusal is shown as the server words it.
 */
import { detailLine, NOT_RUNNING } from './api.js';

/** Where the name an export is signed with is set, field by field. */
export const SIGNATURE_FIELD = Object.freeze(['Settings', 'Publishing', 'On proofs', 'Your account handle']);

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

/** How many proofs a case export left out, said in one line. */
export function leftOutSaid(count) {
  return `${count} proof${count === 1 ? '' : 's'} left out: no checked point or no file`;
}

/** The name the server gave the file, out of its `Content-Disposition`, or '' for none. */
export function attachmentName(header) {
  const coded = /filename\*=UTF-8''([^;]+)/i.exec(header ?? '');
  if (coded) {
    try {
      return decodeURIComponent(coded[1].trim());
    } catch {
      /* a name that does not decode: the plain one, if any */
    }
  }
  const plain = /filename="([^"]+)"/i.exec(header ?? '');
  return plain ? plain[1] : '';
}

/** A blob's address, given back once the browser had time to start saving it. */
const BLOB_KEPT_MS = 30_000;

/**
 * Save an export, or throw the server's reason; answer the file's name and how many
 * proofs a case export left out.
 *
 * The document is fetched once and saved from that answer. A package is asked with
 * HEAD first, which says everything GET would (no name to sign with, past its bound)
 * without reading or sending a source file; the browser then downloads it from a link,
 * so a package of videos streams to disk rather than into the tab. A HEAD carries no
 * body, so a refusal's reason is asked of GET, which refuses before any file is read.
 */
export async function exportOsa(caseId, { proof = '', files = false, name = '' } = {}, { fetchImpl = fetch, doc = document, urls = URL } = {}) {
  const url = osaUrl(caseId, { proof, files });
  // The GET a refused HEAD falls back to is asked only for its reason. Should it answer
  // the package after all, it is dropped once its status says so, and the link below
  // downloads it: the zip is never read twice.
  const fallback = new AbortController();
  let res;
  try {
    res = await fetchImpl(url, files ? { method: 'HEAD' } : undefined);
    if (!res.ok && files) {
      res = await fetchImpl(url, { signal: fallback.signal });
      if (res.ok) fallback.abort();
    }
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
  const file = attachmentName(res.headers.get('content-disposition')) || osaFileName(name, files);
  const leftOut = Number(res.headers.get('x-azimut-left-out')) || 0;
  const saved = files ? null : urls.createObjectURL(await res.blob());
  const link = doc.createElement('a');
  link.href = saved ?? url;
  link.download = file;
  doc.body.append(link);
  link.click();
  link.remove();
  if (saved) setTimeout(() => urls.revokeObjectURL(saved), BLOB_KEPT_MS);
  return { file, leftOut };
}
