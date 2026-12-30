/**
 * What a proof's picture was drawn with that the proof itself does not hold: the program that
 * drew it, whether its font was there, the handle and the logo of Settings, the way coordinates
 * are written, the times its badges print. Kept with each save as a short mark (`drawn_with`),
 * so To Post can tell that the saved picture is still the page on screen and send it as it is.
 * The program counts because a build may draw the same page another way: a picture whose blur
 * was weaker is drawn again before it is posted.
 */
export function drawnWith({
  program, fontMissing, signature, signatureText, watermarks, footerCoords, handle, logo, coordFormat, badges,
}) {
  const words = !!watermarks?.length;
  const used = [
    `program ${program}`,
    fontMissing ? 'font missing' : '',
    (signatureText || words) && handle ? `handle ${handle}` : '',
    (signature || words) && logo ? `logo ${logo}` : '',
    footerCoords ? `coords ${coordFormat}` : '',
    badges?.size ? `badges ${JSON.stringify([...badges])}` : '',
  ].filter(Boolean);
  return mark(used.join('\n'));
}

/** A string as sixteen characters: enough to tell two settings apart, and not the settings. */
function mark(text) {
  let a = 0xdeadbeef;
  let b = 0x41c6ce57;
  for (let i = 0; i < text.length; i += 1) {
    const code = text.charCodeAt(i);
    a = Math.imul(a ^ code, 2654435761);
    b = Math.imul(b ^ code, 1597334677);
  }
  a = Math.imul(a ^ (a >>> 16), 2246822507) ^ Math.imul(b ^ (b >>> 13), 3266489909);
  b = Math.imul(b ^ (b >>> 16), 2246822507) ^ Math.imul(a ^ (a >>> 13), 3266489909);
  return [b, a].map((n) => (n >>> 0).toString(16).padStart(8, '0')).join('');
}
