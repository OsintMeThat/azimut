/**
 * What a saved proof shows, as one string to compare: two readings that give the same one
 * draw the same page. Left aside is what moves without the page moving: its name, the
 * scene, which the Scene tab reads again by itself, who is seen in it, which its own list
 * does, when it was written, its thumbnail, what its picture was drawn with and whether it is behind.
 */
const ASIDE = new Set([
  'azimut_proof', 'title', 'scene', 'created_at', 'updated_at', 'thumb', 'whenZoneStated', 'picture_behind', 'drawn_with', 'seen',
]);

export function shownProof(saved) {
  if (!saved || typeof saved !== 'object') return '';
  const keys = Object.keys(saved).filter((key) => !ASIDE.has(key)).sort();
  return JSON.stringify(keys.map((key) => [key, saved[key]]));
}
