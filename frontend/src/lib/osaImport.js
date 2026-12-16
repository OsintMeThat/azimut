/**
 * Importing geolocations in OSA (`api/osaimports.py`): each event lands as leads to
 * check on its file's scene, never as a proof.
 *
 * The Media Library's Import and drop recognise a `.osa.json` or a `.osa.zip` by its
 * name and open the import's preview instead of filing it. Nothing is fetched until the
 * analyst presses Download on an event whose footage is only linked, and a proof picture
 * only linked is fetched from the scene's pill on a press too.
 *
 * The words every surface shows an imported lead and its origin with live here, so the
 * pill, the map and Geo Proof's lead list cannot drift.
 */
import { api } from './api.js';

/** A file the import reads, by its name: what Import and drop hand it rather than Media. */
export function isOsaFile(file) {
  return /\.osa\.(json|zip)$/i.test(String(file?.name ?? file ?? ''));
}

/** A pick split in two: the first OSA file, which the import opens, and the rest for Media. */
export function splitOsa(files) {
  const list = [...(files ?? [])];
  const osa = list.filter(isOsaFile);
  return { osa: osa[0] ?? null, extra: Math.max(0, osa.length - 1), rest: list.filter((f) => !isOsaFile(f)) };
}

const base = (caseId) => `/api/cases/${encodeURIComponent(caseId)}/osa-imports`;

/** Stage a file and answer `{ token, preview }`. Nothing enters the case. */
export function stageOsa(caseId, file, { post = api.post } = {}) {
  const form = new FormData();
  form.append('file', file);
  return post(base(caseId), form);
}

export function readOsa(caseId, token, { get = api.get } = {}) {
  return get(`${base(caseId)}/${encodeURIComponent(token)}`);
}

/**
 * Download the footage one source links to, on the analyst's press, polling the job to
 * its end. Answers the job's result: `{ staged, preview }`, or what Media would ask
 * about (`multi`, `needs_auth`).
 */
export async function fetchOsaFootage(
  caseId,
  token,
  { source, url, index = null },
  { post = api.post, get = api.get, sleep = (ms) => new Promise((r) => setTimeout(r, ms)), onprogress = () => {} } = {},
) {
  const { job_id: job } = await post(`${base(caseId)}/${encodeURIComponent(token)}/fetch`, { source, url, index });
  for (;;) {
    const status = await get(`/api/jobs/${encodeURIComponent(job)}`);
    if (status.status === 'done') return status.result ?? {};
    if (status.status === 'error') throw new Error(status.error || 'the download failed');
    onprogress(Number.isFinite(status.progress?.percent) ? status.progress.percent : null);
    await sleep(700);
  }
}

/** Give a source its footage from the computer. Answers `{ staged, preview }`. */
export function attachOsaFootage(caseId, token, source, file, { post = api.post } = {}) {
  const form = new FormData();
  form.append('file', file);
  form.append('source', source);
  return post(`${base(caseId)}/${encodeURIComponent(token)}/attach`, form);
}

/** Land the ticked events. Answers `{ landed, left }`. */
export function commitOsa(caseId, token, events, { post = api.post } = {}) {
  return post(`${base(caseId)}/${encodeURIComponent(token)}/commit`, { events });
}

export function discardOsa(caseId, token, { del = api.del } = {}) {
  return del(`${base(caseId)}/${encodeURIComponent(token)}`);
}

/** Fetch one proof picture an imported geolocation only links. Answers `{ osa }`. */
export function fetchOsaPicture(caseId, scene, event, at, { post = api.post } = {}) {
  return post(`/api/cases/${encodeURIComponent(caseId)}/scenes/${encodeURIComponent(scene.id)}/osa-pictures`, {
    video: scene.video,
    event,
    at,
  });
}

/**
 * The tool and the authors a geolocation names, the tool's name said once: an author named
 * as its tool is (Scout signing for the tool `scout`) stands for it, in its own casing.
 * `nameOf` reads an author's name.
 */
export function sourceOf(tool, authors = [], nameOf = (author) => author) {
  const same = authors.find((author) => tool && String(nameOf(author) ?? '').trim().toLowerCase() === tool.toLowerCase());
  if (!same) return { tool: tool || 'another tool', authors };
  return { tool: String(nameOf(same)).trim(), authors: authors.filter((author) => author !== same) };
}

/** Who an imported geolocation comes from, as a scene row says it: "From ubi · analyst_a". */
export function fromLine(imported) {
  const first = (imported ?? [])[0];
  if (!first) return '';
  const { tool, authors } = sourceOf(first.tool, first.authors ?? []);
  const who = authors.length ? ` · ${authors[0]}${authors.length > 1 ? ` +${authors.length - 1}` : ''}` : '';
  const more = imported.length > 1 ? ` · ${imported.length} geolocations` : '';
  return `From ${tool}${who}${more}`;
}

const ROLE_WORDS = { location: 'location', camera: 'camera', landmark: 'landmark', candidate: 'candidate' };

/** What an imported lead is, in a few words: its role, its name, whether its own authors
 *  ruled the place out, and how wide the place is ("landmark · Water tower"). */
export function leadWords(lead) {
  if (!lead?.role) return '';
  const what = [ROLE_WORDS[lead.role] ?? '', lead.label ?? '', lead.refuted ? 'ruled out' : ''].filter(Boolean).join(' · ');
  const wide = Number.isFinite(lead.radius_m) ? ` ± ${formatMetres(lead.radius_m)}` : '';
  return `${what}${wide}`;
}

export function formatMetres(metres) {
  return metres >= 1000 ? `${Math.round(metres / 100) / 10} km` : `${Math.round(metres)} m`;
}

/**
 * Their proof pictures behind an imported lead, kept with the work: `{ path, credit,
 * graphic }` each, from the scene's imported geolocations (`osa` beside its leads, as
 * `GET /scenes/{draft}/leads` and `GET /geolocating/gathered` answer it). None for a lead
 * of the analyst's own, or a picture they only link.
 */
export function theirPictures(cards, lead) {
  const event = lead?.osa?.event;
  const card = event ? (cards ?? []).find((one) => one.event === event) : null;
  return (card?.pictures ?? [])
    .filter((picture) => picture.path)
    .map((picture) => ({ path: picture.path, credit: picture.credit ?? '', graphic: card.graphic, event }));
}

/** A lead's hover title on a map, its origin said when it is imported. */
export function leadTitle(lead, action) {
  const words = leadWords(lead);
  return `Lead ${lead.n}${words ? ` · ${words}` : ''}: ${action}`;
}

/** What the preview says an event would do, or why it cannot. */
export function outcomeWords(row) {
  if (row.reason) return row.reason;
  if (row.outcome === 'new') return 'New scene';
  if (row.outcome === 'added') return row.scene?.label ? `On scene ${row.scene.label}` : 'On its scene';
  if (row.outcome === 'update') return 'Updates its scene';
  return '';
}

/** Where the event's footage stands, as one line. */
export function footageWords(footage) {
  if (!footage) return '';
  const size = footage.size ? ` · ${(footage.size / (1024 * 1024)).toFixed(1)} MB` : '';
  if (footage.state === 'case') return `In the case: ${footage.title || footage.path}`;
  if (footage.state === 'package') return `In the file: ${footage.title}${size}`;
  if (footage.state === 'held') return `Ready: ${footage.title}${size}${footage.other_bytes ? ' · not their bytes' : ''}`;
  if (footage.state === 'linked') return 'Linked';
  return 'No footage';
}
