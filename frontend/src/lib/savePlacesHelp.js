/**
 * How to keep a case's saves on GitHub, said the same way in the save panel, in *Bring a case
 * back* and in Settings › Storage. A drive needs none of this: its own app does the sending.
 *
 * Read on docs.github.com on 2026-12-25: a free account and a free organisation both hold as many
 * private repositories as wanted; a fine-grained token does not reach a repository its owner was
 * invited to in somebody else's account, which is why two people go through an organisation; an
 * organisation accepts its members' tokens one by one unless it was told otherwise, and never has
 * to accept its owners' own; an invitation waits seven days.
 */

/** Where a free account is opened. */
export const SAVES_SIGNUP = 'https://github.com/signup';

/** Where a free organisation is made: New organization, on this page. */
export const SAVES_ORGANISATIONS = 'https://github.com/settings/organizations';

/** What the repository is called unless the analyst names it otherwise. */
export const SAVES_REPO = 'azimut-cases';

/** What it costs and who can read it. */
export const SAVES_FREE = 'Free, with nothing to install. GitHub only ever holds locked files, never your password.';

/** The two fields, each with what to type. */
export const SAVES_FIELDS = Object.freeze({
  repo: `Your account and the repository, such as kestrel/${SAVES_REPO}, or its address on github.com.`,
  token: 'A key GitHub makes for that one repository. It stays on this computer, never in a backup.',
});

/** For one person. The three pages they open are linked beside the list. */
export const SAVES_STEPS = Object.freeze([
  'Sign up for a free account at github.com, unless you have one.',
  `Make a new repository named ${SAVES_REPO}, and choose Private. One holds all your cases.`,
  'Make a new fine-grained token, and pick when it expires.',
  'Under Repository access, choose Only select repositories and pick that one.',
  'Under Permissions, set Contents to Read and write.',
  'Press Generate token, copy it, and paste it here. GitHub shows it once.',
]);

/** For two or three on GitHub, why it takes an organisation. */
export const SAVES_SHARED = 'For two or three, put the repository in a free organisation: this kind of token does not reach a repository in somebody else’s account.';

/** For two or three on GitHub: the first four are one person's, the rest everybody's. */
export const SAVES_SHARED_STEPS = Object.freeze([
  'On github.com, open Settings › Organizations, press New organization and take the free plan.',
  `Make the repository there: choose the organisation under Owner, name it ${SAVES_REPO}, and choose Private.`,
  'In the organisation, open People and press Invite member. The invitation lasts seven days.',
  'In the repository, open Settings › Collaborators & teams, press Add people, and give the Write role.',
  'Each of you makes a token, with the organisation chosen under Resource owner.',
  'The organisation’s owner accepts the others’ tokens, in its Settings › Personal access tokens › Pending requests.',
  'Each of you pastes your own token here, with the same repository.',
  'Give the case’s password to the others yourself, not on GitHub.',
]);

/** For two or three on a drive. */
export const SAVES_DRIVE_SHARED = 'For two or three, share the folder Azimut cases from the drive itself, with the right to edit. Each of you then chooses that folder here.';

/** The account or organisation a repository names, '' when it reads as none. */
function ownerOf(repo) {
  const text = String(repo ?? '').trim().replace(/^(?:https?:\/\/)?(?:www\.)?github\.com\//i, '');
  const owner = text.split('/')[0].replace(/^@/, '');
  return /^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}$/.test(owner) ? owner : '';
}

/** The new-repository page with the name and Private picked, and its owner when `repo` names one. */
export function newSavesRepositoryLink(repo = '') {
  const query = new URLSearchParams({ name: SAVES_REPO, visibility: 'private' });
  const owner = String(repo ?? '').includes('/') ? ownerOf(repo) : '';
  if (owner) query.set('owner', owner);
  return `https://github.com/new?${query}`;
}

/** The token page with Contents and the longest life picked, for the account or organisation the
 *  repository names (GitHub's token templates, docs.github.com). */
export function savesTokenLink(repo = '') {
  const query = new URLSearchParams({
    name: 'Azimut cases', description: 'Save cases from Azimut', contents: 'write', expires_in: '366',
  });
  const owner = ownerOf(repo);
  if (owner) query.set('target_name', owner);
  return `https://github.com/settings/personal-access-tokens/new?${query}`;
}
