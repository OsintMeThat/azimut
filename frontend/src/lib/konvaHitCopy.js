/**
 * Konva finds what lies under the pointer by reading pixels of each layer's hit
 * canvas: one per layer on every pointer move and wheel turn, up to five near an
 * edge. Firefox copies the whole canvas for each of those one-pixel reads. A Geo
 * Proof tab was measured spending 95% of a core in that copy for seconds on end,
 * the page frozen under the pointer.
 *
 * Here a layer reads its hit canvas whole once after each time it is drawn into,
 * and answers every pointer from that copy until the next draw. The answer is the
 * pixel the live read would have given. Imported for its effect by every module
 * that draws with Konva; it changes Konva itself, so once is enough.
 */
import Konva from 'konva';

export function readHitsFromACopy(K) {
  const Layer = K?.Layer;
  // a stand-in Konva in tests has no hit canvas to read
  if (typeof Layer?.prototype?._getIntersection !== 'function' || Layer.prototype.readsHitsFromACopy) return;

  const forget = (node) => {
    const layer = node.getLayer?.();
    if (layer) layer.hitCopy = null;
  };
  // Every draw into a hit canvas goes through one of these two, a whole layer's included.
  for (const proto of [K.Container.prototype, K.Shape.prototype]) {
    const drawHit = proto.drawHit;
    proto.drawHit = function drawHitThenForget(...args) {
      forget(this);
      return drawHit.apply(this, args);
    };
  }
  for (const name of ['clear', 'setSize']) {
    const own = Layer.prototype[name];
    Layer.prototype[name] = function forgetThen(...args) {
      this.hitCopy = null;
      return own.apply(this, args);
    };
  }

  Layer.prototype._getIntersection = function intersectionFromCopy(pos) {
    const canvas = this.hitCanvas;
    const ratio = canvas.pixelRatio;
    const x = Math.round(pos.x * ratio);
    const y = Math.round(pos.y * ratio);
    const { width, height } = canvas;
    if (!(x >= 0 && y >= 0 && x < width && y < height)) return {};
    let copy = this.hitCopy;
    if (!copy || copy.width !== width || copy.height !== height) {
      copy = this.hitCopy = canvas.context.getImageData(0, 0, width, height);
    }
    const at = (y * width + x) * 4;
    const pixels = copy.data;
    const alpha = pixels[at + 3];
    if (alpha === 255) {
      const shape = K.shapes[`#${K.Util._rgbToHex(pixels[at], pixels[at + 1], pixels[at + 2])}`];
      return shape ? { shape } : { antialiased: true };
    }
    return alpha > 0 ? { antialiased: true } : {};
  };
  Layer.prototype.readsHitsFromACopy = true;
}

readHitsFromACopy(Konva);
