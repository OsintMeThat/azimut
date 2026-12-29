/** What the recap map's tests lay out and draw on, and how they read a plan: nothing on it may cover anything else. */
import { PAGE, overlaps } from './page.js';

/** Words about as wide as the type draws them, with no canvas. */
export const measure = (text, font) => String(text).length * (Number(/(\d+)px/.exec(font)?.[1] ?? 20) * 0.56);

/** Where the credit, the signature and the mark usually stand. */
export const FURNITURE = [
  { x: 820, y: 871, w: 760, h: 21 }, { x: 1410, y: 748, w: 170, h: 112 }, { x: 1498, y: 20, w: 82, h: 28 },
];

export const place = (number, lat, lon, time = '0:10–0:20', more = {}) => ({ number, lat, lon, time, ...more });

/** `count` places in a spiral `step` degrees wide round a point, numbered from `from`. */
export const cluster = (count, lat, lon, step, from = 1) => Array.from({ length: count }, (_, i) =>
  place(from + i, lat + Math.sin(i * 2.4) * step * Math.sqrt(i), lon + Math.cos(i * 2.4) * step * Math.sqrt(i)));

/** The boxes of a plan that cover one another or leave the page, by name: `[]` when it is clean. */
export function covered(plan, furniture = FURNITURE) {
  const fixed = [
    ...furniture.map((box, i) => [`furniture ${i}`, box]), ['scale', plan.scaleBox],
    ...plan.loupes.map((one, i) => [`loupe ${i}`, one.box]),
    ...plan.pictures.flatMap((one) => [[`picture ${one.number}`, one.box], [`tab ${one.number}`, one.label.box]]),
    ...(plan.locator ? [['locator', plan.locator.box]] : []),
  ];
  const words = [
    ...plan.labels.map((one) => [`label ${one.number}`, one.box]),
    ...plan.towns.map((one) => [`town ${one.name}`, one.box]), ...plan.pointers.map((one) => [`pointer ${one.label}`, one.box]),
  ];
  const dots = plan.dots.map((one) => [`dot ${one.number}`, one.box]);
  const out = [];
  const against = (list, others) => {
    for (const [name, box] of list) for (const [other, that] of others) if (name !== other && overlaps(box, that)) out.push(`${name} / ${other}`);
  };
  against(words, [...fixed, ...words, ...dots]);
  against(dots, fixed);
  fixed.forEach(([name, box], i) => fixed.slice(i + 1).forEach(([other, that]) => {
    const own = name.startsWith('picture') && other === name.replace('picture', 'tab');
    if (!own && overlaps(box, that)) out.push(`${name} / ${other}`);
  }));
  for (const [name, box] of [...fixed, ...words]) if (box.x < 0 || box.y < 0 || box.x + box.w > PAGE.width || box.y + box.h > PAGE.height) out.push(`${name} / edge`);
  for (const loupe of plan.loupes) {
    const inside = [...loupe.labels.map((one) => [`in ${one.number}`, one.box]), ...loupe.dots.map((one) => [`in dot ${one.number}`, one.box])];
    inside.forEach(([name, box], i) => inside.slice(i + 1).forEach(([other, that]) => { if (overlaps(box, that)) out.push(`${name} / ${other}`); }));
  }
  return [...new Set(out)];
}

/**
 * Canvases whose context takes every call and keeps it, with the colour and the alpha it was
 * made with; `sizes(quality)` is how heavy a picture of one comes out.
 */
export function recorder({ sizes = () => 400_000 } = {}) {
  const made = [];
  const makeCanvas = (width, height) => {
    const calls = [];
    const saved = [];
    const ctx = new Proxy({ globalAlpha: 1 }, {
      get(target, key) {
        if (key in target) return target[key];
        if (key === 'canvas') return canvas;
        if (key === 'measureText') return (text) => ({ width: String(text).length * (Number(/(\d+)px/.exec(target.font)?.[1] ?? 20) * 0.56) });
        if (key === 'getImageData') return () => ({ data: new Uint8ClampedArray(32 * 18 * 4).fill(120) });
        return (...args) => {
          calls.push({ op: key, args, fill: target.fillStyle, alpha: target.globalAlpha });
          if (key === 'save') saved.push({ ...target });
          if (key === 'restore') Object.assign(target, saved.pop());
          return key === 'createLinearGradient' ? { addColorStop() {} } : undefined;
        };
      },
      set(target, key, value) { target[key] = value; return true; },
    });
    const canvas = {
      width, height, calls,
      getContext: () => ctx,
      convertToBlob: async ({ type, quality }) => new Blob([new Uint8Array(sizes(quality))], { type }),
    };
    made.push(canvas);
    return canvas;
  };
  return { made, makeCanvas };
}
