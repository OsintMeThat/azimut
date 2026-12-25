/**
 * The line under a card's name: what somebody is that day, in the fewest words the case has.
 *
 * "Colonel, 41st Brigade" is a role and what they belong to; "Leads 41st Brigade" when no role is
 * written. A card whose line says nothing new says nothing.
 */
import { entityLabel } from '../entityTypes.svelte.js';
import { endAt, heldAll, heldAt, nameAt } from './day.js';
import { unitKind } from './symbols.js';

const two = (...parts) => parts.map((part) => String(part ?? '').trim()).filter(Boolean).join(', ');
const four = (value) => Number(value).toFixed(4);
const ENDS = { destroyed: 'Destroyed', disbanded: 'Disbanded' };

/** Who leads what that day: `Map(person → [unit])`. */
export function leadersAt(facts, day) {
  const out = new Map();
  for (const entity of Object.values(facts.scene?.entities ?? {})) {
    if (entity.type !== 'organization') continue;
    const leader = heldAt(facts, 'led-by', entity.id, day)?.target;
    if (!leader) continue;
    const list = out.get(leader);
    if (list) list.push(entity.id);
    else out.set(leader, [entity.id]);
  }
  return out;
}

export function underName(entity, { facts, day, leaders = new Map() }) {
  const attrs = entity.attrs ?? {};
  const name = (id) => nameAt(facts, id, day);
  if (entity.type === 'person') {
    const [leads] = leaders.get(entity.id) ?? [];
    const member = heldAll(facts, 'member-of', entity.id, day).find((one) => name(one.target));
    if (attrs.role) return two(attrs.role, leads ? name(leads) : member && name(member.target));
    if (leads) return `Leads ${name(leads)}`;
    return member ? name(member.target) : '';
  }
  if (entity.type === 'organization') {
    const end = endAt(facts, entity.id, day);
    if (end) return end.into ? `Merged into ${name(end.into) || 'another'}` : ENDS[end.how];
    const above = heldAt(facts, 'part-of', entity.id, day)?.target;
    return (above && name(above)) || two(unitKind(attrs.arm, attrs.echelon), attrs.country);
  }
  if (entity.type === 'vehicle' || entity.type === 'aircraft' || entity.type === 'vessel') {
    return two([attrs.make, attrs.model].filter(Boolean).join(' '), attrs.kind, attrs.colour) || entityLabel(entity.type);
  }
  if (entity.type === 'account') return attrs.platform || 'Account';
  if (entity.type === 'place') return entity.point ? `${four(entity.point.lat)}, ${four(entity.point.lon)}` : attrs.address || 'Not located yet';
  return entityLabel(entity.type);
}
