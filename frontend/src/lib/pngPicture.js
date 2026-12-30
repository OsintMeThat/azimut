/**
 * A canvas as a PNG, encoded in a worker so the page stays under the hand. `toDataURL` holds
 * the page for as long as the encoding takes, a third of a second on a large proof, and
 * `toBlob` does as well in Chrome. A browser with no such worker, or one that fails or never
 * answers, has the page encode it instead: a save never waits on it.
 */
const ANSWER_MS = 15000;

let worker = null;
let serial = 0;
const pending = new Map();

function stopWorker(reason) {
  worker?.terminate();
  worker = null;
  for (const waiting of pending.values()) waiting.reject(new Error(reason));
  pending.clear();
}

function startWorker() {
  if (worker || typeof Worker === 'undefined') return worker;
  try {
    worker = new Worker(new URL('./pngWorker.js', import.meta.url), { type: 'module' });
  } catch {
    return null;
  }
  worker.onmessage = ({ data: { id, blob, error } }) => {
    const waiting = pending.get(id);
    if (!waiting) return;
    pending.delete(id);
    if (error) waiting.reject(new Error(error));
    else waiting.resolve(blob);
  };
  worker.onerror = (event) => stopWorker(event.message || 'the picture worker stopped');
  return worker;
}

async function encodeAway(canvas) {
  const bitmap = await createImageBitmap(canvas);
  const running = startWorker();
  if (!running) throw new Error('no worker');
  const id = ++serial;
  let timer;
  try {
    return await new Promise((resolve, reject) => {
      pending.set(id, { resolve, reject });
      timer = setTimeout(() => stopWorker('the picture worker did not answer'), ANSWER_MS);
      running.postMessage({ id, bitmap }, [bitmap]);
    });
  } finally {
    clearTimeout(timer);
    pending.delete(id);
  }
}

const encodeHere = (canvas) => new Promise((resolve, reject) => {
  canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error('the picture could not be drawn'))), 'image/png');
});

/** The canvas as a PNG file. The canvas must stay as it is until this answers. */
export async function pngBlob(canvas) {
  if (typeof Worker !== 'undefined' && typeof createImageBitmap === 'function') {
    try {
      return await encodeAway(canvas);
    } catch {
      // encoded by the page below
    }
  }
  return encodeHere(canvas);
}

/** The same picture as the base64 text a save carries. */
export async function pngBase64(canvas) {
  const blob = await pngBlob(canvas);
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',')[1] ?? '');
    reader.onerror = () => reject(reader.error ?? new Error('the picture could not be read'));
    reader.readAsDataURL(blob);
  });
}
