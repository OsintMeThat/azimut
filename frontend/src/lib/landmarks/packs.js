/**
 * OpenStreetMap country packs (engine/landmarks/pack.py): every tag OpenStreetMap holds round an area,
 * for those the map tiles leave out (a mast, a chimney, any key=value). Geofabrik (download.geofabrik.de)
 * cuts them by country.
 *
 * Which packs cover an area is said from the disk alone (`GET /api/landmarks/pack?area=…`); Geofabrik's
 * list and the sizes are read only on the analyst's press (`check`), and a pack downloads only on its own
 * press, its size said first, followed until it is on this computer or stopped.
 */
import { api as http } from '../api.js';
import { areaJson } from './api.js';

/** How often a download is asked how it goes. */
export const PACK_POLL_MS = 1000;
/** Where the packs come from, as every surface offering one names it. */
export const PACK_HOST = 'download.geofabrik.de';

/** An area as the route takes it: `lat,lon,lat,lon,…`. */
export const packArea = (area) => areaJson(area).flat().join(',');

/** A pack as a route answered it, made safe. */
export function cleanPack(pack) {
  const progress = pack?.progress && Number(pack.progress.total) > 0 ? { bytes: Number(pack.progress.bytes) || 0, total: Number(pack.progress.total) } : null;
  return {
    id: String(pack?.id ?? ''),
    name: typeof pack?.name === 'string' && pack.name ? pack.name : String(pack?.id ?? ''),
    state: ['kept', 'downloading', 'failed'].includes(pack?.state) ? pack.state : 'none',
    share: Number.isFinite(Number(pack?.share)) ? Number(pack.share) : null,
    megabytes: Number(pack?.megabytes) > 0 ? Number(pack.megabytes) : null,
    tooBig: Boolean(pack?.too_big),
    ageDays: Number.isFinite(Number(pack?.age_days)) && pack.age_days !== null ? Number(pack.age_days) : null,
    dataDate: typeof pack?.data_date === 'string' ? pack.data_date : '',
    progress,
    reason: typeof pack?.reason === 'string' ? pack.reason : '',
  };
}

/** A lookup as the route answered it: `{ listed, packs, says }`, `listed` whether Geofabrik's list is on this computer. */
export function cleanLookup(answer) {
  return {
    listed: Boolean(answer?.list?.kept),
    packs: (Array.isArray(answer?.packs) ? answer.packs : []).map(cleanPack).filter((pack) => pack.id),
    says: typeof answer?.says === 'string' ? answer.says : '',
  };
}

/** A size as a pack's button says it: "41 MB", "1.2 GB", or ''. */
export function sizeText(megabytes) {
  if (!(megabytes > 0)) return '';
  if (megabytes < 1) return 'under 1 MB';
  return megabytes >= 1000 ? `${(megabytes / 1000).toFixed(1)} GB` : `${Math.round(megabytes)} MB`;
}

/** How a pack stands, in a line: "on this computer · data of 2026-11-30", "41 MB", "too big to offer here". */
export function packLine(pack) {
  if (pack.state === 'kept') return pack.dataDate ? `on this computer · data of ${pack.dataDate}` : 'on this computer';
  if (pack.state === 'downloading') {
    const done = pack.progress ? Math.round((100 * pack.progress.bytes) / pack.progress.total) : 0;
    return `downloading · ${done}%`;
  }
  if (pack.state === 'failed') return pack.reason || 'the download failed';
  if (pack.tooBig) return `${sizeText(pack.megabytes)}, too big to offer here`;
  return sizeText(pack.megabytes);
}

/** The routes, over the app's fetch wrapper (or a stand-in in tests). */
export function createPacksApi(api = http) {
  return {
    /** Which packs cover an area, from the disk; `check` reads Geofabrik's list and the sizes (the press). */
    lookup: (area, { check = false, tag = null } = {}) => {
      const query = new URLSearchParams({ area: packArea(area) });
      if (check) query.set('check', 'true');
      if (tag) query.set('tag', tag);
      return api.get(`/api/landmarks/pack?${query}`).then(cleanLookup);
    },
    start: (id) => api.post('/api/landmarks/pack', { id }).then(cleanPack),
    state: (id) => api.get(`/api/landmarks/pack/state?id=${encodeURIComponent(id)}`).then(cleanPack),
    cancel: (id) => api.post('/api/landmarks/pack/cancel', { id }).then(cleanPack),
    /** Deletes a pack kept on this computer, and what was read of it: its state, `freedMb` the megabytes freed. */
    remove: (id) =>
      api.del(`/api/landmarks/pack?id=${encodeURIComponent(id)}`).then((answer) => ({ ...cleanPack(answer), freedMb: Number(answer?.freed_mb) > 0 ? Number(answer.freed_mb) : 0 })),
  };
}

export const packsApi = createPacksApi();
