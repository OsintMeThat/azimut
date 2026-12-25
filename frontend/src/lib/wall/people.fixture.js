/** The relations the People wall's tests draw with, in the shape `/api/relation-types` answers. */
const relation = (type, label, inverse_label, from_types, to_types) => ({ type, label, inverse_label, from_types, to_types, manual: true, action: 'relation', group: '', from_media_kinds: [], to_media_kinds: [] });

export const RELATIONS = [
  relation('owns', 'owns', 'is owned by', ['person', 'organization'], ['organization', 'vehicle', 'account']),
  relation('part-of', 'is part of', 'contains', ['organization'], ['organization']),
  relation('member-of', 'is a member of', 'has member', ['person', 'organization'], ['organization']),
  relation('leads', 'leads', 'is led by', ['person'], ['organization']),
  relation('associated-with', 'is associated with', 'is associated with', ['person', 'organization'], ['person', 'organization']),
  relation('parent-of', 'is a parent of', 'is a child of', ['person'], ['person']),
  relation('partner-of', 'is the partner of', 'is the partner of', ['person'], ['person']),
  relation('based-at', 'is based at', 'is the base of', ['person', 'organization'], ['place']),
  relation('uses', 'uses', 'is used by', ['person', 'organization'], ['vehicle', 'account']),
];

/** What a statement may say, as far as these tests ask, in the shape `/api/cases/statement-types` answers. */
export const STATEMENTS = [{ states: 'seen-at', label: 'was seen at', about: ['person', 'organization', 'vehicle'], moment: true }];
