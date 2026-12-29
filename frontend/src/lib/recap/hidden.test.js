import { describe, expect, it, vi } from 'vitest';
import { blurWork } from '../proofBlur.js';
import { blurRadiusFor } from '../proofSurface.js';
import { HARDER, shownPicture } from './hidden.js';
import { recorder } from './plan.fixture.js';

/** A scene's footage with what its proof hides of it hidden: all of it, or no picture at all. */

const PICTURE = { width: 1280, height: 720 };
const hides = (more = {}) => ({ size: [1280, 720], crop: null, cut: null, rotation: 0, boxes: [], ...more });
const PLATE = { kind: 'blur', x: 600, y: 400, w: 120, h: 60, rotation: 0 };

/** Draws it, and answers its canvas, the calls made on it and the patches blurred. */
function draw(what, { picture = PICTURE, width = 800, ...more } = {}) {
  const { made, makeCanvas } = recorder();
  const blur = vi.fn();
  const canvas = shownPicture(picture, what, { width, blur, makeCanvas, ...more });
  return { canvas, calls: canvas.calls, blur, made, ops: canvas.calls.map((one) => one.op) };
}

describe('footage as its proof shows it', () => {
  it('has a blur box over the picture, worked out by Geo Proof\'s blur and held to the box', () => {
    const { canvas, calls, blur } = draw(hides({ boxes: [PLATE] }));
    expect([canvas.width, canvas.height]).toEqual([800, 450]);
    expect(blur).toHaveBeenCalledTimes(1);
    const pictures = calls.filter((one) => one.op === 'drawImage');
    expect(pictures[0].args[0]).toBe(PICTURE);
    // the patch, over the picture, in a clip that never falls short of the box
    expect(pictures).toHaveLength(2);
    const clip = calls.find((one) => one.op === 'rect').args;
    expect(clip[0]).toBeLessThanOrEqual(0);
    expect(clip[2] + clip[0]).toBeGreaterThanOrEqual(120);
    expect(calls.findIndex((one) => one.op === 'clip')).toBeLessThan(calls.lastIndexOf(pictures[1]));
    expect(calls.some((one) => one.op === 'translate' && one.args.join() === '600,400')).toBe(true);
  });

  it('blurs at least twice as hard as Geo Proof, which leaves a plate boxed tight to be guessed', () => {
    const { made, blur } = draw(hides({ boxes: [PLATE] }));
    const radius = Math.round(blurRadiusFor(PLATE) * HARDER);
    expect(radius).toBeGreaterThanOrEqual(2 * blurRadiusFor(PLATE));
    // the patch reads the box and the blur's own reach round it, on a copy shrunk to its strength
    const work = blurWork(PLATE.w + 2 * radius, PLATE.h + 2 * radius, radius);
    expect(made.map((one) => [one.width, one.height])).toContainEqual([work.w, work.h]);
    expect(blur.mock.calls[0][1]).toBe(work.radius);
  });

  it('has its covers solid, in their colour, over every blur', () => {
    const { calls, ops } = draw(hides({ boxes: [
      { kind: 'cover', shape: 'ellipse', x: 100, y: 90, w: 40, h: 30, rotation: 12, color: '#2979ff' },
      { kind: 'cover', shape: 'rect', x: 10, y: 20, w: 50, h: 60, rotation: 0, color: '#000000' },
      PLATE,
    ] }));
    const covers = calls.filter((one) => one.op === 'fill');
    expect(covers.map((one) => [one.fill, one.alpha])).toEqual([['#2979ff', 1], ['#000000', 1]]);
    expect(ops.lastIndexOf('drawImage')).toBeLessThan(ops.indexOf('fill'));
    const [, , rx, ry] = calls.find((one) => one.op === 'ellipse').args;
    expect([rx >= 20, ry >= 15]).toEqual([true, true]);
  });

  it('is the part its crop or its cut keeps, a blur off that part left out', () => {
    const crop = { x: 640, y: 0, w: 640, h: 360 };
    const cropped = draw(hides({ crop, boxes: [{ ...PLATE, x: 10, y: 600 }, { ...PLATE, x: 700, y: 40 }] }), { width: 320 });
    expect([cropped.canvas.width, cropped.canvas.height]).toEqual([320, 180]);
    expect(cropped.blur).toHaveBeenCalledTimes(1);
    expect(cropped.calls.find((one) => one.op === 'translate').args.map((one) => one + 0)).toEqual([-640, 0]);
    // turned about its middle, as the page shows it
    const cut = draw(hides({ cut: { x: -100, y: -50, w: 200, h: 100 }, rotation: 90, boxes: [] }));
    expect([cut.canvas.width, cut.canvas.height]).toEqual([200, 100]);
    expect(cut.calls.filter((one) => ['translate', 'rotate'].includes(one.op)).map((one) => one.args)).toEqual([[100, 50], [Math.PI / 2], [-640, -360]]);
  });

  it('is no picture at all when what it hides cannot be hidden', () => {
    const refused = () => { throw new Error('unreadable'); };
    expect(() => draw(hides({ boxes: [PLATE] }), { blur: refused })).toThrow('cannot be blurred');
    // another picture under the same name: the boxes say nothing of it
    expect(() => draw(hides({ boxes: [PLATE] }), { picture: { width: 1920, height: 1080 } })).toThrow('not the one');
    expect(() => draw({ ...hides({ boxes: [PLATE] }), size: null })).toThrow('not the one');
    expect(() => draw(hides({ cut: { x: 0, y: 0, w: 'wide', h: 4 } }))).toThrow('cannot be read');
  });
});
