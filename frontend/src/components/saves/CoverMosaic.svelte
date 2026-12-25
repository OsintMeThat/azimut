<script>
  /**
   * A saved case's pictures. Locked, a sheet of shuffled tiles that says nothing of the case: its
   * own pictures are sealed with it, so the tiles are cut from the example case's. Once open, each
   * tile turns into the case's own and goes to its place.
   */
  import { coverBoxes, filling, seedOf, shuffled, tileProgress } from '../../lib/coverMosaic.js';
  import lockedUrl from '../../assets/saves/locked.webp';

  let { pictures = [], seed = '', open = false, width = 480, height = 150, columns = 28, rows = 8,
    travel = 1400, moving = true } = $props();

  /** The shuffled sheet is this many tiles wide and high. */
  const SHEET = { columns: 28, rows: 8 };

  let canvas = $state(null);

  const load = (url) => new Promise((resolve) => {
    const picture = new Image();
    picture.onload = () => resolve(picture);
    picture.onerror = () => resolve(null);
    picture.src = url;
  });

  /** The pictures side by side on a canvas of their own, or null when none could be read. */
  async function sheetOf(urls, w, h, scale) {
    const read = (await Promise.all(urls.map(load))).filter(Boolean);
    if (!read.length) return null;
    const sheet = document.createElement('canvas');
    [sheet.width, sheet.height] = [w * scale, h * scale];
    const g = sheet.getContext('2d');
    coverBoxes(read.length, sheet.width, sheet.height, 2 * scale).forEach((box, k) => {
      const part = filling(read[k], box);
      g.drawImage(read[k], part.x, part.y, part.w, part.h, box.x, box.y, box.w, box.h);
    });
    return sheet;
  }

  /** One frame: the tiles still shuffled first, those on their way over them. */
  function draw(g, locked, sheet, order, t) {
    const [w, h] = [canvas.width / columns, canvas.height / rows];
    const [sw, sh] = [locked.width / SHEET.columns, locked.height / SHEET.rows];
    const sheetOrder = shuffled(SHEET.columns * SHEET.rows, seedOf(`${seed}sheet`));
    const lockedTile = (at, x, y) => {
      const from = sheetOrder[at % sheetOrder.length];
      // half a pixel in from each edge, so a neighbour never shows as a hairline
      g.drawImage(locked, (from % SHEET.columns) * sw + 0.5, Math.floor(from / SHEET.columns) * sh + 0.5,
        sw - 1, sh - 1, x, y, w + 0.6, h + 0.6);
    };
    g.clearRect(0, 0, canvas.width, canvas.height);
    // whole once every tile is home, with no seam between two of them
    if (sheet && t >= 1) return g.drawImage(sheet, 0, 0);
    const going = [];
    order.forEach((at, k) => {
      const gone = sheet ? tileProgress(k % columns, columns, t) : 0;
      const [fromX, fromY] = [(at % columns) * w, Math.floor(at / columns) * h];
      if (!gone) lockedTile(at, fromX, fromY);
      else going.push({ k, at, gone, fromX, fromY });
    });
    for (const { k, at, gone, fromX, fromY } of going) {
      const [homeX, homeY] = [(k % columns) * w, Math.floor(k / columns) * h];
      const [x, y] = [fromX + (homeX - fromX) * gone, fromY + (homeY - fromY) * gone];
      const own = Math.min(1, gone * 5);
      if (own < 1) lockedTile(at, x, y);
      g.globalAlpha = own;
      g.drawImage(sheet, homeX, homeY, w, h, x, y, w + 0.6, h + 0.6);
      g.globalAlpha = 1;
    }
  }

  $effect(() => {
    const [urls, opened, still] = [open ? pictures : [], open, !moving
      || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches];
    const g = canvas?.getContext?.('2d');
    if (!g) return;
    let gone = false;
    let frame = 0;
    const scale = Math.min(2, window.devicePixelRatio || 1);
    // sizing a canvas empties it, so only when it changes: the tiles stay up while the pictures load
    const [w, h] = [Math.round(width * scale), Math.round(height * scale)];
    if (canvas.width !== w || canvas.height !== h) [canvas.width, canvas.height] = [w, h];
    const order = shuffled(columns * rows, seedOf(seed));
    (async () => {
      const [locked, sheet] = await Promise.all([load(lockedUrl), opened ? sheetOf(urls, width, height, scale) : null]);
      if (gone || !locked) return;
      if (!sheet) return draw(g, locked, null, order, 0);
      if (still || document.hidden) return draw(g, locked, sheet, order, 1);
      const start = performance.now();
      const step = (now) => {
        if (gone) return;
        const t = Math.min(1, Math.max(0, now - start) / travel);
        draw(g, locked, sheet, order, t);
        if (t < 1) frame = requestAnimationFrame(step);
      };
      frame = requestAnimationFrame(step);
    })();
    return () => {
      gone = true;
      cancelAnimationFrame(frame);
    };
  });
</script>

<canvas bind:this={canvas} style:aspect-ratio={`${width} / ${height}`} aria-hidden="true"
        data-open={open && pictures.length ? 'yes' : 'no'}></canvas>

<style>
  canvas { display: block; width: 100%; background: var(--bg-0); }
</style>
