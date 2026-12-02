import { describe, expect, it, vi } from 'vitest';

vi.mock('konva', async () => ({ default: (await import('./konva.fixture.js')).FakeKonva }));

const { readHitsFromACopy } = await import('./konvaHitCopy.js');

/** Just enough of Konva's classes for a layer to be asked what lies under a point. */
function fakeKonva({ width = 4, height = 3, ratio = 1 } = {}) {
  class Container {
    drawHit() { return this; }
    getLayer() { return this.layer ?? this; }
  }
  class Shape {
    drawHit() { return this; }
    getLayer() { return this.layer; }
  }
  class Layer extends Container {
    clear() { return this; }
    setSize() { return this; }
    _getIntersection() { return 'read live'; }
  }
  const pixels = new Uint8ClampedArray(width * height * 4);
  const paint = (x, y, rgba) => pixels.set(rgba, (y * width + x) * 4);
  const getImageData = vi.fn((sx, sy, w, h) => ({ width: w, height: h, data: pixels.slice() }));
  const layer = new Layer();
  layer.hitCanvas = { pixelRatio: ratio, width, height, context: { getImageData } };
  const truck = { name: 'truck' };
  const K = {
    Layer, Container, Shape,
    shapes: { '#ff0000': truck },
    Util: { _rgbToHex: (r, g, b) => ((1 << 24) + (r << 16) + (g << 8) + b).toString(16).slice(1) },
  };
  readHitsFromACopy(K);
  return { K, layer, paint, getImageData, truck };
}

describe('a layer asked what lies under the pointer', () => {
  it('reads its hit canvas once, however many pointers ask', () => {
    const { layer, paint, getImageData, truck } = fakeKonva();
    paint(1, 1, [255, 0, 0, 255]); // a shape's colour key
    paint(2, 1, [255, 0, 0, 120]); // its antialiased edge
    paint(3, 1, [0, 0, 255, 255]); // a colour no shape holds
    expect(layer._getIntersection({ x: 1, y: 1 })).toEqual({ shape: truck });
    expect(layer._getIntersection({ x: 2.2, y: 0.8 })).toEqual({ antialiased: true });
    expect(layer._getIntersection({ x: 3, y: 1 })).toEqual({ antialiased: true });
    expect(layer._getIntersection({ x: 0, y: 0 })).toEqual({});
    expect(layer._getIntersection({ x: -1, y: 1 })).toEqual({});
    expect(layer._getIntersection({ x: 1, y: 3 })).toEqual({});
    expect(getImageData).toHaveBeenCalledTimes(1);
    expect(getImageData).toHaveBeenCalledWith(0, 0, 4, 3);
  });

  it('reads it again once anything is drawn into it, or it is cleared or resized', () => {
    const { K, layer, paint, getImageData, truck } = fakeKonva();
    layer._getIntersection({ x: 1, y: 1 });
    paint(1, 1, [255, 0, 0, 255]);
    expect(layer._getIntersection({ x: 1, y: 1 })).toEqual({}); // nothing drawn yet as far as the layer knows

    layer.drawHit();
    expect(layer._getIntersection({ x: 1, y: 1 })).toEqual({ shape: truck });
    expect(getImageData).toHaveBeenCalledTimes(2);

    const shape = new K.Shape();
    shape.layer = layer;
    shape.drawHit();
    layer._getIntersection({ x: 1, y: 1 });
    layer.clear();
    layer._getIntersection({ x: 1, y: 1 });
    layer.setSize({ width: 4, height: 3 });
    layer._getIntersection({ x: 1, y: 1 });
    expect(getImageData).toHaveBeenCalledTimes(5);

    layer.hitCanvas.width = 2; // a canvas resized behind the layer's back
    layer._getIntersection({ x: 1, y: 1 });
    expect(getImageData).toHaveBeenCalledTimes(6);
  });

  it('reads at the hit canvas pixel ratio', () => {
    const { layer, paint, truck } = fakeKonva({ width: 8, height: 6, ratio: 2 });
    paint(6, 4, [255, 0, 0, 255]);
    expect(layer._getIntersection({ x: 3, y: 2 })).toEqual({ shape: truck });
  });

  it('is put in once, and leaves a stand-in Konva with no hit canvas alone', () => {
    const { K, layer, getImageData } = fakeKonva();
    const once = K.Layer.prototype._getIntersection;
    readHitsFromACopy(K);
    expect(K.Layer.prototype._getIntersection).toBe(once);
    layer.drawHit();
    layer._getIntersection({ x: 0, y: 0 });
    expect(getImageData).toHaveBeenCalledTimes(1);
    expect(() => readHitsFromACopy({ Layer: class {} })).not.toThrow();
    expect(() => readHitsFromACopy(undefined)).not.toThrow();
  });
});
