/**
 * A statement of the wall as a sentence: what the Timeline, the Board and Details show for it.
 *
 * The words are kept as the statement's own text when it is filed, so they read whole without
 * the wall. `target` is a name, or empty when the case says there is none from that day.
 */
const SAYS = {
  'part-of': (who, target) => (target ? `${who} is part of ${target}` : `${who} is no longer under any unit`),
  'led-by': (who, target) => (target ? `${target} leads ${who}` : `${who} has no known leader`),
  'based-at': (who, target) => (target ? `${who} is based at ${target}` : `${who} has left its base`),
  named: (who, target) => `${who} is now called ${target}`,
  'member-of': (who, target) => `${who} belongs to ${target}`,
  'partner-of': (who, target) => `${who} is the partner of ${target}`,
  'associated-with': (who, target) => `${who} is tied to ${target}`,
  owns: (who, target) => `${who} owns ${target}`,
  uses: (who, target) => `${who} uses ${target}`,
};

const LOST = { destroyed: 'lost', damaged: 'had damaged', abandoned: 'left behind' };

export function sentence(states, who, target, { count = null, condition = null } = {}) {
  if (states === 'equipped-with') {
    const many = count ? `${count} × ${target}` : target;
    return LOST[condition] ? `${who} ${LOST[condition]} ${many}` : `${who} has ${many}`;
  }
  return SAYS[states]?.(who, target) ?? `${who}: ${target}`;
}
