/**
 * The type the recap map is written in, and its loading: a canvas does not wait for a
 * font, so it is loaded before anything is measured or drawn. The towns' names take the
 * extended letters, `Şanlıurfa` or `Đà Nẵng`.
 */
import '@fontsource/inter/latin-400.css';
import '@fontsource/inter/latin-600.css';
import '@fontsource/inter/latin-700.css';
import '@fontsource/inter/latin-ext-600.css';
import '@fontsource/inter/vietnamese-600.css';
import { TYPE } from './page.js';

/** Letters of each set above, so all of them are asked for. */
const LETTERS = 'Aa Şł Đẵ';

/** Load the type; one that does not come leaves the system's own. */
export const loadType = (fonts = globalThis.document?.fonts) =>
  Promise.allSettled([TYPE.credit, TYPE.time, TYPE.number].map((font) => fonts?.load?.(font, LETTERS)));
