/**
 * The recap map drawn from its plan (`layout.js`, `scenes.js`), in the page's pixels: a
 * canvas scaled to its own size draws the same picture smaller. Nothing here loads or
 * decides anything: the grounds, the pictures and the logo are handed over ready, so a
 * plan at any moment of an animation (`stage`) draws the same way.
 */
import { FRAME, GROUND_INK, INK, PAGE, PAPER, SPOT, TYPE, within } from './page.js';
import { POINTER, TIME_GAP } from './layout.js';
import { drawLocatorGround } from './locator.js';

/** Calls `draw` with what it draws showing as much as `shown` says, 0 to 1. */
function faded(ctx, shown, draw) {
  if (shown <= 0) return;
  if (shown >= 1) {
    draw();
    return;
  }
  ctx.save();
  ctx.globalAlpha *= shown;
  draw();
  ctx.restore();
}

/**
 * How a place lands, one part after the other: its pin, the line to its picture or to its
 * loupe, its words, then the picture, as shares of the landing.
 */
const LANDING = Object.freeze({ dot: [0, 0.6], tie: [0.25, 0.85], words: [0.3, 0.95], picture: [0.4, 1] });
const part = (landed, name) => (landed >= 1 ? 1 : within(landed, ...LANDING[name]));

/** A dot landing: it fades in from a little larger. */
function landDot(ctx, dot, landed, size = 1) {
  const shown = part(landed, 'dot');
  faded(ctx, shown, () => drawDot(ctx, dot, size * (1 + (1 - shown) * 0.8)));
}

/** The segment from `from` towards `to`, as far as it is drawn. */
const drawnTo = (from, to, shown) => [from, [from[0] + (to[0] - from[0]) * shown, from[1] + (to[1] - from[1]) * shown]];

/** The line in video order as far as the places have landed, or null before the second one. */
function lineSoFar(line, numbers, landed) {
  const out = [line[0]];
  for (let i = 1; i < line.length; i += 1) {
    const shown = part(landed(numbers[i]), 'tie');
    if (shown <= 0) break;
    out.push(shown >= 1 ? line[i] : drawnTo(line[i - 1], line[i], shown)[1]);
    if (shown < 1) break;
  }
  return out.length > 1 ? out : null;
}

/** The locator's colours on each ground: a quiet inset, the country alone standing out. */
export const LOCATOR_INK = Object.freeze({
  satellite: Object.freeze({ sea: '#1b2229', land: '#4b5660', home: '#d9d4c8', border: '#1b2229', name: '#ffffff', halo: 'rgba(27, 34, 41, 0.9)' }),
  map: Object.freeze({ sea: '#dfe5e8', land: '#f7f5f0', home: '#8b949c', border: '#c3cacf', name: '#23282e', halo: 'rgba(247, 245, 240, 0.95)' }),
});

/** Words with a halo under them, for what is written straight on the ground. */
export function haloText(ctx, text, x, y, { font, ink, halo, width = 5 }) {
  ctx.font = font;
  ctx.lineJoin = 'round';
  ctx.lineWidth = width;
  ctx.strokeStyle = halo;
  ctx.strokeText(text, x, y);
  ctx.fillStyle = ink;
  ctx.fillText(text, x, y);
}

/** A place's exact spot: a red dot in a white ring, a dark hair round it. */
export function drawDot(ctx, { x, y }, size = 1) {
  const disc = (r, fill) => {
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.fillStyle = fill;
    ctx.fill();
  };
  disc(12.2 * size, 'rgba(8, 11, 15, 0.45)');
  disc(11 * size, PAPER);
  disc(7.6 * size, SPOT);
}

/** A line on the ground: white over a dark edge, so it reads on sand and on rock. */
function groundLine(ctx, points, { width = 2, ink = PAPER, edge = 'rgba(8, 11, 15, 0.5)', dash = [] } = {}) {
  const trace = () => {
    ctx.beginPath();
    points.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
  };
  ctx.save();
  ctx.lineJoin = 'round';
  ctx.lineCap = dash.length ? 'butt' : 'round';
  ctx.setLineDash(dash);
  trace();
  ctx.strokeStyle = edge;
  ctx.lineWidth = width + 2.5;
  ctx.stroke();
  trace();
  ctx.strokeStyle = ink;
  ctx.lineWidth = width;
  ctx.stroke();
  ctx.restore();
}

/**
 * A place's label: its number on a white slip, dark on the drawn map, and its time beside
 * it on the ground, before it when the label is turned round (`flip`).
 */
export function drawLabel(ctx, { box, number, time, slip, flip = false }, background = 'satellite') {
  const { ink, halo } = GROUND_INK[background];
  const dark = background === 'map';
  const line = box.y + box.h / 2 + 10.5;
  const left = flip ? box.x + box.w - slip : box.x;
  ctx.fillStyle = dark ? INK : PAPER;
  ctx.fillRect(left, box.y, slip, box.h);
  ctx.textBaseline = 'alphabetic';
  ctx.textAlign = 'center';
  ctx.font = TYPE.number;
  ctx.fillStyle = dark ? PAPER : INK;
  ctx.fillText(number, left + slip / 2, line);
  if (!time) return;
  ctx.textAlign = flip ? 'right' : 'left';
  haloText(ctx, time, flip ? left - TIME_GAP : left + slip + TIME_GAP, line - 0.5, { font: TYPE.time, ink, halo, width: 6 });
}

/** The scale bar: a thin line ticked at its ends, its length over it, haloed so it reads on any ground. */
export function drawScale(ctx, { x, y, length, label }, background, { small = false } = {}) {
  if (!(length > 0)) return;
  const { ink, halo } = GROUND_INK[background];
  const tick = small ? 6 : 8;
  const trace = () => {
    ctx.beginPath();
    ctx.moveTo(x, y - tick);
    ctx.lineTo(x, y);
    ctx.lineTo(x + length, y);
    ctx.lineTo(x + length, y - tick);
  };
  ctx.save();
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  trace();
  ctx.strokeStyle = halo;
  ctx.lineWidth = 5;
  ctx.stroke();
  trace();
  ctx.strokeStyle = ink;
  ctx.lineWidth = 2;
  ctx.stroke();
  ctx.textAlign = 'center';
  ctx.textBaseline = 'alphabetic';
  haloText(ctx, label, x + length / 2, y - 9, { font: small ? TYPE.scale.replace('21px', '18px') : TYPE.scale, ink, halo });
  ctx.restore();
}

/** An arrow round its middle `at`, pointing where `angle` says. */
function drawArrow(ctx, [x, y], angle, ink, halo) {
  ctx.save();
  ctx.translate(x, y);
  ctx.rotate(angle);
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.beginPath();
  ctx.moveTo(-11, 0);
  ctx.lineTo(11, 0);
  ctx.moveTo(4, -7);
  ctx.lineTo(11, 0);
  ctx.lineTo(4, 7);
  for (const [colour, width] of [[halo, 7], [ink, 2.8]]) {
    ctx.strokeStyle = colour;
    ctx.lineWidth = width;
    ctx.stroke();
  }
  ctx.restore();
}

function drawTowns(ctx, plan, background) {
  const { ink, halo } = GROUND_INK[background];
  ctx.save();
  ctx.textAlign = 'left';
  ctx.textBaseline = 'alphabetic';
  for (const town of plan.towns) {
    ctx.beginPath();
    ctx.arc(town.x, town.y, 6, 0, Math.PI * 2);
    ctx.fillStyle = halo;
    ctx.fill();
    ctx.beginPath();
    ctx.arc(town.x, town.y, 4, 0, Math.PI * 2);
    ctx.fillStyle = ink;
    ctx.fill();
    haloText(ctx, town.name, town.box.x, town.box.y + 22, { font: TYPE.town, ink, halo });
  }
  for (const { box, label, angle } of plan.pointers) {
    // the arrow stands on the side it points to
    const after = Math.cos(angle) > 0.5;
    drawArrow(ctx, [after ? box.x + box.w - 13 : box.x + 13, box.y + box.h / 2], angle, ink, halo);
    haloText(ctx, label, after ? box.x : box.x + POINTER, box.y + 23, { font: TYPE.town, ink, halo });
  }
  ctx.restore();
}

function drawLocator(ctx, locator, world, background) {
  const { box, region, spot, outline, names } = locator;
  const colours = LOCATOR_INK[background];
  ctx.save();
  drawLocatorGround(ctx, box, { world, region, colours });
  ctx.beginPath();
  ctx.rect(box.x, box.y, box.w, box.h);
  ctx.clip();
  if (outline) {
    ctx.beginPath();
    outline.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
    ctx.closePath();
    ctx.strokeStyle = SPOT;
    ctx.lineWidth = 3;
    ctx.stroke();
  } else {
    drawDot(ctx, { x: spot[0], y: spot[1] }, 0.72);
  }
  ctx.textAlign = 'left';
  ctx.textBaseline = 'alphabetic';
  names.forEach((name, i) => haloText(ctx, name, box.x + 12, box.y + box.h - 13 - (names.length - 1 - i) * 24, {
    font: TYPE.country, ink: colours.name, halo: colours.halo, width: 6,
  }));
  ctx.restore();
  frame(ctx, box, background, 1.5);
}

/** The thin frame of an inset. */
function frame(ctx, box, background, width) {
  ctx.lineWidth = width;
  ctx.strokeStyle = background === 'map' ? '#5b636b' : PAPER;
  ctx.strokeRect(box.x - width / 2, box.y - width / 2, box.w + width, box.h + width);
}

const DASH = [13, 9];

function drawLoupe(ctx, loupe, ground, background, { landed, numbers }) {
  const { box } = loupe;
  ctx.save();
  ctx.beginPath();
  ctx.rect(box.x, box.y, box.w, box.h);
  ctx.clip();
  if (ground) ctx.drawImage(ground, box.x, box.y, box.w, box.h);
  const line = loupe.line && lineSoFar(loupe.line, numbers, landed);
  if (line) groundLine(ctx, line, { ...lineInk(background), dash: DASH });
  drawScale(ctx, loupe.scale, background, { small: true });
  drawMarks(ctx, loupe, background, landed);
  ctx.restore();
  frame(ctx, box, background, FRAME);
}

const lineInk = (background) => (background === 'map' ? { ink: INK, edge: 'rgba(255, 255, 255, 0.8)' } : {});

/** Leaders, then dots, then labels: nothing hides a dot, and a label ends its leader. */
function drawMarks(ctx, { labels, dots }, background, landed) {
  const wordsOf = (label) => part(landed(label.id), 'words');
  for (const label of labels) if (label.leader) faded(ctx, wordsOf(label), () => groundLine(ctx, label.leader, { ...lineInk(background) }));
  for (const dot of dots) if (!dot.small) landDot(ctx, dot, landed(dot.number));
  for (const label of labels) faded(ctx, wordsOf(label), () => drawLabel(ctx, label, background));
}

/** The words of the credit, at the foot of the page. */
function drawCredit(ctx, { lines, x, y, step }, background) {
  const { ink, halo } = GROUND_INK[background];
  ctx.save();
  ctx.textAlign = 'right';
  ctx.textBaseline = 'alphabetic';
  lines.forEach((line, i) => haloText(ctx, line, x, y + i * step, { font: TYPE.credit, ink, halo, width: 4 }));
  ctx.restore();
}

/** A picture laid over a box, its middle kept and its sides or its ends cut to fill it. */
export function coverIn(box, width, height) {
  const scale = Math.max(box.w / width, box.h / height);
  const [w, h] = [box.w / scale, box.h / scale];
  return { x: (width - w) / 2, y: (height - h) / 2, w, h };
}

function drawPictures(ctx, plan, { pictures, playing, background, landed, settled }) {
  for (const { number, box, tie } of plan.pictures) {
    const shown = part(landed(number), 'tie');
    // the line runs from the pin out to its picture
    if (tie && shown > 0) groundLine(ctx, shown >= 1 ? tie : drawnTo(tie[1], tie[0], shown), { ...lineInk(background), width: 2.5 });
  }
  for (const dot of plan.dots) landDot(ctx, dot, landed(dot.number));
  const fill = (box, picture) => {
    const from = coverIn(box, picture.width, picture.height);
    ctx.drawImage(picture, from.x, from.y, from.w, from.h, box.x, box.y, box.w, box.h);
  };
  for (const one of plan.pictures) {
    faded(ctx, part(landed(one.number), 'picture'), () => {
      const { box, number } = one;
      const [picture, frameOf, own] = [pictures.get(number), playing.get(number), settled(number)];
      ctx.fillStyle = '#20262c';
      ctx.fillRect(box.x, box.y, box.w, box.h);
      if (frameOf && own < 1) fill(box, frameOf);
      if (picture) faded(ctx, frameOf ? own : 1, () => fill(box, picture));
      drawPictureFrame(ctx, one, background);
    });
  }
}

/** What stands round a picture and over it: its frame, its number and its time. */
export function drawPictureFrame(ctx, { box, label }, background) {
  frame(ctx, box, background, FRAME);
  drawLabel(ctx, label, background);
}

/**
 * Draw `plan` over the page. `ground`: the main map's canvas, or null when the page
 * already holds it; `loupes`: each loupe's, in the plan's order; `pictures`: each place's
 * by its number; `world`: the locator's; `credit`: `{ lines, x, y, step }`; `sign(ctx)`:
 * the signature and the mark.
 *
 * `stage` is a moment of its animation (`timeline.stageAt`): how much of each part shows,
 * all of it when it says nothing. `playing` is then the frame of the video a place's
 * passage starts or ends on, by its number. What signs and credits the map always shows.
 */
export function drawPlan(ctx, plan, {
  background = 'satellite', ground = null, loupes = [], pictures = new Map(), world = null, credit = null, sign = null, stage = {}, playing = new Map(),
}) {
  const { furniture = 1 } = stage;
  const numbers = plan.dots.map((one) => one.number).sort((a, b) => a - b);
  const settled = (number) => stage.settled?.[number] ?? 1;
  // a place by its number, a label by the place or the group of places it names
  const groups = new Map(plan.loupes.map((one) => [`group-${one.group[0].number}`, one.dots.map((dot) => dot.number)]));
  const landed = (key) => {
    if (!stage.landed) return 1;
    if (groups.has(key)) return Math.max(...groups.get(key).map(landed));
    return stage.landed[typeof key === 'string' ? Number(key.replace('place-', '')) : key] ?? 1;
  };
  const opened = (loupe) => landed(`group-${loupe.group[0].number}`);

  if (ground) ctx.drawImage(ground, 0, 0, PAGE.width, PAGE.height);
  faded(ctx, furniture, () => drawTowns(ctx, plan, background));
  const line = plan.line && lineSoFar(plan.line, numbers, landed);
  if (line) groundLine(ctx, line, { ...lineInk(background), width: 2.5, dash: DASH });
  for (const loupe of plan.loupes) {
    faded(ctx, part(opened(loupe), 'tie'), () => {
      for (const link of loupe.links) groundLine(ctx, link, { width: 1.5, ...(background === 'map' ? { ink: '#5b636b', edge: 'rgba(255, 255, 255, 0.6)' } : {}) });
    });
  }
  if (plan.pictures.length) drawPictures(ctx, plan, { pictures, playing, background, landed, settled });
  for (const loupe of plan.loupes) {
    faded(ctx, part(opened(loupe), 'dot'), () => frame(ctx, loupe.spot, background, 2));
    for (const dot of plan.dots) if (dot.small && loupe.group.some((one) => one.number === dot.number)) landDot(ctx, dot, landed(dot.number), 0.42);
  }
  drawMarks(ctx, { labels: plan.labels, dots: plan.pictures.length ? [] : plan.dots }, background, landed);
  plan.loupes.forEach((loupe, i) => faded(ctx, part(opened(loupe), 'picture'), () => drawLoupe(ctx, loupe, loupes[i], background, { landed, numbers })));
  faded(ctx, furniture, () => {
    if (plan.locator) drawLocator(ctx, plan.locator, world, background);
    drawScale(ctx, plan.scale, background);
  });
  if (credit) drawCredit(ctx, credit, background);
  sign?.(ctx);
}
