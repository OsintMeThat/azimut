/**
 * The case's media, asked once for everyone who reads it at the same moment.
 *
 * A write moves the case's revision, and each tool open reads `/media` again for it: five
 * tools asked the same long list five times over, one behind the other. Those reading for the
 * same revision share the request while it is out. Nothing is kept once it answered, so a
 * tool reading after a write of its own always asks again (`api.get`).
 */
import { api } from './api.js';

const out = new Map(); // `case|revision` → the request still out

/** The media of the case at this revision, each caller's rows its own to change. */
export async function sharedMedia(caseId, rev) {
  const key = `${caseId}|${rev}`;
  if (!out.has(key)) {
    out.set(key, api.get(`/api/cases/${caseId}/media`).finally(() => out.delete(key)));
  }
  return (await out.get(key)).map((item) => ({ ...item }));
}
