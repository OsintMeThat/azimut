/**
 * Unit symbols, drawn from the joint standard's own geometry (APP-6, MIL-STD-2525): the frame
 * says whose, the mark inside what kind, the sign above how big. A dashed frame is a unit
 * suspected rather than seen, a bar across it one that is gone.
 *
 * One drawing, two uses: `symbolMarkup` gives the shapes for `UnitSymbol.svelte`, coloured by
 * the theme's tokens, and `symbolSvg` a whole file with its colours written in, for a picture.
 */
import { echelonLabel, readEchelon } from './echelon.js';

/** What a unit does, in the order they are offered: `[{ key, label }]`. */
export const ARMS = Object.freeze([
  ['infantry', 'Infantry'], ['mechanized', 'Mechanized infantry'], ['motorized', 'Motorized infantry'], ['armour', 'Armour'],
  ['recon', 'Reconnaissance'], ['artillery', 'Artillery'], ['rocket', 'Rocket artillery'], ['airdefence', 'Air defence'],
  ['antitank', 'Anti-tank'], ['engineer', 'Engineers'], ['drone', 'Drones'], ['aviation', 'Aviation'], ['naval', 'Naval'],
  ['airborne', 'Airborne'], ['special', 'Special forces'], ['supply', 'Supply'], ['signal', 'Signals'], ['medical', 'Medical'],
  ['police', 'Police'], ['command', 'Command'],
].map(([key, label]) => Object.freeze({ key, label })));
const ARM_LABEL = Object.fromEntries(ARMS.map(({ key, label }) => [key, label]));
export const armLabel = (arm) => ARM_LABEL[arm] ?? '';

/** A frame: its outline, and where the marks that touch it meet it. */
const FRAMES = {
  friend: { d: 'M25 50H175V150H25Z', top: 50, left: 25, right: 175, near: [25, 50], far: [175, 150], crown: [100, 50], sole: [100, 150] },
  hostile: { d: 'M100 28 172 100 100 172 28 100Z', top: 28, left: 28, right: 172, near: [64, 64], far: [136, 136], crown: [100, 28], sole: [100, 172] },
  neutral: { d: 'M45 45H155V155H45Z', top: 45, left: 45, right: 155, near: [45, 45], far: [155, 155], crown: [100, 45], sole: [100, 155] },
  unknown: { d: 'M63 63C63 20 137 20 137 63 180 63 180 137 137 137 137 180 63 180 63 137 20 137 20 63 63 63Z', top: 31, left: 31, right: 169, near: [63, 63], far: [137, 137], crown: [100, 31], sole: [100, 169] },
};
export const frameOf = (side) => FRAMES[side] ?? FRAMES.unknown;

const line = (d) => ({ d });
const solid = (d) => ({ d, solid: true });
const disc = (x, y, r) => ({ d: `M${x - r} ${y}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0Z`, solid: true });

const cross = ({ near: [a, b], far: [c, d] }) => line(`M${a} ${b} ${c} ${d}M${a} ${d} ${c} ${b}`);
const TRACK = line('M75 80H125C150 80 150 120 125 120H75C50 120 50 80 75 80Z');
/** Where a line drawn across the frame at a height meets its sides. */
function across(frame, y) {
  if (frame === FRAMES.hostile) return [28 + Math.abs(100 - y), 172 - Math.abs(100 - y)];
  if (frame === FRAMES.unknown) return [35, 165];
  return [frame.left, frame.right];
}
const level = (frame, y) => {
  const [a, b] = across(frame, y);
  return line(`M${a} ${y}H${b}`);
};

const MARKS = {
  infantry: (f) => [cross(f)],
  mechanized: (f) => [cross(f), TRACK],
  motorized: (f) => [cross(f), line(`M${f.crown.join(' ')}V${f.sole[1]}`)],
  armour: () => [TRACK],
  recon: ({ near: [a, b], far: [c, d] }) => [line(`M${a} ${d} ${c} ${b}`)],
  artillery: () => [disc(100, 100, 16)],
  rocket: () => [line('M78 98 100 77 122 98M78 82 100 61 122 82'), disc(100, 121, 12)],
  airdefence: (f) => {
    const [a, b] = f === FRAMES.hostile ? [66, 134] : f === FRAMES.unknown ? [58, 142] : [f.left, f.right];
    const y = f === FRAMES.hostile ? 138 : f === FRAMES.unknown ? 141 : f.sole[1];
    return [line(`M${a} ${y}C${a} ${y - 46} ${b} ${y - 46} ${b} ${y}`)];
  },
  antitank: (f) => [line(`M${f.near[0]} ${f.far[1]} ${f.crown[0]} ${f.crown[1] + 3} ${f.far[0]} ${f.far[1]}`)],
  engineer: () => [line('M62 120V82H138V120M100 82V110')],
  drone: () => [solid('M54 84 100 106 146 84V97L100 126 54 97Z')],
  aviation: () => [solid('M58 80 100 95 142 80V120L100 105 58 120Z')],
  naval: () => [line('M100 76V134M84 88H116M72 112C75 126 88 133 100 134 112 133 125 126 128 112'), disc(100, 70, 8)],
  airborne: (f) => [cross(f), solid('M66 146C66 124 96 124 100 140 104 124 134 124 134 146 126 136 108 136 100 150 92 136 74 136 66 146Z')],
  special: () => [line('M92 86C86 75 62 76 62 89 62 101 92 98 92 111 92 125 66 125 60 113M108 122V79H138M108 100H132')],
  supply: (f) => [level(f, 124)],
  signal: ({ near: [a, b], far: [c, d] }) => [line(`M${a} ${b} 107 116V84L${c} ${d}`)],
  medical: (f) => [line(`M${f.crown.join(' ')}V${f.sole[1]}`), line(`M${f.left} 100H${f.right}`)],
  police: () => [line('M58 121V80L76 104 94 80V121M112 121V80H126C142 80 142 103 126 103H112')],
  command: (f) => [level(f, 72)],
};

const XS = (n, size) => Array.from({ length: n }, (_, i) => {
  const x = 100 + (i - (n - 1) / 2) * (size * 2.7);
  return `M${x - size} ${-size}L${x + size} ${size}M${x - size} ${size}L${x + size} ${-size}`;
}).join('');
const BARS = (n, size) => Array.from({ length: n }, (_, i) => `M${100 + (i - (n - 1) / 2) * size * 1.5} ${-size}V${size}`).join('');
/** The sign of a size, centred on its own middle, `size` its half height. */
const SIGNS = {
  section: (size) => Array.from({ length: 2 }, (_, i) => disc(100 + (i - 0.5) * size * 2, 0, size * 0.62)),
  platoon: (size) => Array.from({ length: 3 }, (_, i) => disc(100 + (i - 1) * size * 2, 0, size * 0.62)),
  company: (size) => [line(BARS(1, size))],
  battalion: (size) => [line(BARS(2, size))],
  regiment: (size) => [line(BARS(3, size))],
  brigade: (size) => [line(XS(1, size))],
  division: (size) => [line(XS(2, size))],
  corps: (size) => [line(XS(3, size))],
  army: (size) => [line(XS(4, size))],
};

/** The symbol's own square, in the standard's units. */
export const SYMBOL_BOX = '4 -8 192 192';
const UNITS = 192;

/** How heavy the lines are at a size in pixels: never under a pixel and a bit on screen. */
export function weights(size) {
  const pixel = UNITS / Math.max(8, size);
  return { frame: Math.max(6, 1.35 * pixel), mark: Math.max(5.5, 1.15 * pixel), sign: Math.max(6.5, 1.3 * pixel), half: Math.min(15, Math.max(11, 2.2 * pixel)) };
}

const shape = ({ d, solid: filled }, colour, width) =>
  filled ? `<path d="${d}" fill="${colour}" stroke="none"/>` : `<path d="${d}" fill="none" stroke="${colour}" stroke-width="${round(width)}" stroke-linejoin="round" stroke-linecap="butt"/>`;
const round = (value) => Math.round(value * 100) / 100;

/**
 * The shapes of one symbol as SVG markup. `paint` is its colours: `{ line, ground, sign, cut }`.
 * Nothing typed by anyone reaches the markup, only the geometry above.
 */
export function symbolMarkup({ side = 'unknown', arm = null, echelon = null, sure = true, gone = false, size = 48 }, paint) {
  const frame = frameOf(side);
  const weight = weights(size);
  const sign = SIGNS[readEchelon(echelon)];
  const body = [
    `<path d="${frame.d}" fill="${paint.ground}"/>`,
    ...(MARKS[arm]?.(frame) ?? []).map((mark) => shape(mark, paint.line, weight.mark)),
    `<path d="${frame.d}" fill="none" stroke="${paint.line}" stroke-width="${round(weight.frame)}" stroke-linejoin="round"${sure ? '' : ' stroke-dasharray="17 13"'}/>`,
    ...(sign ? [`<g transform="translate(0 ${round(frame.top - weight.half - weight.frame / 2 - 3)})">${sign(weight.half).map((mark) => shape(mark, paint.sign, weight.sign)).join('')}</g>`] : []),
  ].join('');
  if (!gone) return body;
  return `<g opacity=".55">${body}</g><path d="M30 170 170 30" fill="none" stroke="${paint.cut}" stroke-width="${round(weight.sign + 1)}"/>`;
}

/** The sides' colours, as `app.css` has them, for a picture that leaves the page. */
export const SIDE_COLOURS = Object.freeze({
  dark: { friend: '#74cbea', hostile: '#f0837c', neutral: '#93d293', unknown: '#e2d06c', under: '#151617', ink: '#d6d6d6', share: 0.26 },
  light: { friend: '#1f7ea3', hostile: '#c0443b', neutral: '#3c8a45', unknown: '#8f7a12', under: '#ffffff', ink: '#2a2a2a', share: 0.18 },
});

/** One colour laid over another at a share, as `#rrggbb`. */
export function blend(over, under, share) {
  const parts = (hex) => [1, 3, 5].map((at) => Number.parseInt(hex.slice(at, at + 2), 16));
  const [a, b] = [parts(over), parts(under)];
  return `#${a.map((value, i) => Math.round(value * share + b[i] * (1 - share)).toString(16).padStart(2, '0')).join('')}`;
}

/** The same colours, for a drawing on a page of a theme. */
export function symbolPaint(side, theme = 'dark') {
  const colours = SIDE_COLOURS[theme] ?? SIDE_COLOURS.dark;
  const own = colours[side] ?? colours.unknown;
  return { line: own, ground: blend(own, colours.under, colours.share), sign: colours.ink, cut: colours.ink };
}

/** A symbol as an SVG file of its own, colours written in: `{ side, arm, echelon, sure, gone, size, theme }`. */
export function symbolSvg({ theme = 'dark', size = 48, ...what } = {}) {
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${Number(size)}" height="${Number(size)}" viewBox="${SYMBOL_BOX}">${symbolMarkup({ ...what, size }, symbolPaint(what.side, theme))}</svg>`;
}

/** What a unit is, in words: "Mechanized infantry battalion", or what was typed, or nothing. */
export function unitKind(arm, echelon) {
  const what = armLabel(arm);
  const size = echelonLabel(echelon);
  if (!what) return size;
  return size ? `${what} ${size.toLowerCase()}` : what;
}
