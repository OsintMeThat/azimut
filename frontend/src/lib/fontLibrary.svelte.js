/**
 * The analyst's own fonts (Settings → Fonts), read once and shared by the tab and
 * every proof font menu.
 *
 * Each face is registered in this page as a `FontFace` of its family, under the
 * weight and style it was drawn for, so a family reads once in a menu and its bold
 * is the real one; a family with a regular face alone has its bold synthesized. A
 * face is fetched only when a word is set in it. The family is known in the page by
 * a name of its own (`ownFontFamily`), so it never shadows a face the app ships or
 * one installed on the computer.
 */
import { api as defaultApi } from './api.js';

/** How many files one import request carries (`api/fonts.MAX_FILES_PER_REQUEST`). */
export const BATCH = 20;
/** What one file may weigh (`fontlibrary.MAX_FILE_BYTES`): a heavier one is not sent. */
export const MAX_FILE_BYTES = 20 * 1024 * 1024;

/** A proof's font id for one of the analyst's families (`fontlibrary.FAMILY_ID_PATTERN`). */
const OWN_ID = /^own:[a-z0-9]+(?:-[a-z0-9]+)*$/;
const OWN_ID_MAX = 'own:'.length + 48;

export function isOwnFontId(id) {
  return typeof id === 'string' && id.length <= OWN_ID_MAX && OWN_ID.test(id);
}

/** `own:test-sans` → `azimut-own-test-sans`, the family the page knows it by. */
export const ownFontFamily = (id) => `azimut-${id.replace(':', '-')}`;
export const ownFontUrl = (key) => `/api/fonts/${key}`;

/** A face's weight as a `FontFace` descriptor: one weight, or a variable font's range. */
const weightOf = ([low, high]) => (low === high ? String(low) : `${low} ${high}`);

export function createFontLibrary({
  // read when asked, never as the module loads: composer.js imports this through
  // proofFonts.js, and a test that mocks api.js for something else must still load it
  api = null,
  fonts = () => (typeof document === 'undefined' ? null : document.fonts ?? null),
  Face = typeof FontFace === 'undefined' ? null : FontFace,
} = {}) {
  let families = $state([]);
  let loaded = $state(false);
  let asking = null;
  /** face key → the `FontFace` registered for it. */
  const registered = new Map();
  const client = () => api ?? defaultApi;

  function register(list) {
    const set = fonts();
    if (!set || !Face) return;
    const held = new Set();
    for (const family of list) {
      for (const face of family.faces ?? []) {
        held.add(face.key);
        if (registered.has(face.key)) continue;
        const registering = new Face(ownFontFamily(family.id), `url(${ownFontUrl(face.key)})`,
          { weight: weightOf(face.weight ?? [400, 400]), style: face.style === 'italic' ? 'italic' : 'normal', display: 'swap' });
        set.add(registering);
        registered.set(face.key, registering);
      }
    }
    for (const [key, face] of registered) {
      if (held.has(key)) continue;
      set.delete(face);
      registered.delete(key);
    }
  }

  function replace(list) {
    families = Array.isArray(list) ? list.filter((family) => isOwnFontId(family?.id) && Array.isArray(family.faces)) : [];
    loaded = true;
    register(families);
  }

  return {
    get families() { return families; },
    get loaded() { return loaded; },
    load(again = false) {
      if (asking && !again) return asking;
      asking = client().get('/api/fonts').then((body) => { replace(body?.families); return families; })
        .catch(() => { asking = null; return families; });
      return asking;
    },
    find(id) { return families.find((family) => family.id === id) ?? null; },
    /**
     * Font files sent in batches, `onprogress(sent, total)` following them. A file
     * past the size cap stays here, said with the rest of what was skipped.
     */
    async importFiles(files, onprogress = null) {
      const list = [...(files ?? [])];
      const answer = { added: [], already: 0, skipped: [] };
      const sending = [];
      for (const file of list) {
        if (file.size > MAX_FILE_BYTES) answer.skipped.push({ name: file.name, reason: 'a font file weighs at most 20 MB' });
        else sending.push(file);
      }
      for (let at = 0; at < sending.length; at += BATCH) {
        const form = new FormData();
        for (const file of sending.slice(at, at + BATCH)) form.append('files', file, file.name);
        const body = await client().post('/api/fonts', form);
        answer.added.push(...(body?.added ?? []));
        answer.already += body?.already ?? 0;
        answer.skipped.push(...(body?.skipped ?? []));
        onprogress?.(Math.min(sending.length, at + BATCH), sending.length);
      }
      await this.load(true);
      return answer;
    },
    /** Families out of the library, every face of each; how many went. */
    async remove(ids) {
      const body = await client().post('/api/fonts/remove', { families: ids });
      replace(body?.families);
      return body?.removed ?? 0;
    },
  };
}

export const fontLibrary = createFontLibrary();
