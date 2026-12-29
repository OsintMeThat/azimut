/**
 * How to keep a case's saves on GitHub, said the same way in the save panel, in *Bring a case
 * back* and in Settings › Storage. A drive needs none of this: its own app does the sending.
 *
 * Read on docs.github.com on 2026-12-25: a free account and a free organisation both hold as many
 * private repositories as wanted; a fine-grained token does not reach a repository its owner was
 * invited to in somebody else's account, which is why two people go through an organisation; an
 * organisation accepts its members' tokens one by one unless it was told otherwise, and never has
 * to accept its owners' own; an invitation waits seven days. Read there on 2026-12-29: such a token
 * reaches what one account or one organisation owns, so each has its own; what members may do in
 * every repository of an organisation is its Base permissions.
 */

/** Where a free account is opened. */
export const SAVES_SIGNUP = 'https://github.com/signup';

/** Where a free organisation is made: New organization, on this page. */
export const SAVES_ORGANISATIONS = 'https://github.com/settings/organizations';

/** What the repository is called unless the analyst names it otherwise. */
export const SAVES_REPO = 'azimut-cases';

/** What it costs and who can read it. */
export const SAVES_FREE = 'Free, with nothing to install. GitHub only ever holds locked files, never your password.';

/** The fields, each with what to type; `shared` is the repository of one case alone. */
export const SAVES_FIELDS = Object.freeze({
  repo: `Your account and the repository, such as kestrel/${SAVES_REPO}, or its address on github.com.`,
  shared: 'The organisation and the repository, such as harbour-desk/quay-7, or its address on github.com.',
  token: 'A key GitHub makes for one account or organisation. It stays on this computer, never in a backup.',
});

/** For one person. The three pages they open are linked beside the list. */
export const SAVES_STEPS = Object.freeze([
  'Sign up for a free account at github.com, unless you have one.',
  `Make a new repository named ${SAVES_REPO}, and choose Private. One holds all your cases, each locked apart.`,
  'Make a new fine-grained token, and pick when it expires.',
  'Under Repository access, choose Only select repositories and pick that one.',
  'Under Permissions, set Contents to Read and write.',
  'Press Generate token, copy it, and paste it here. GitHub shows it once.',
]);

/** For two or three on GitHub, why it takes an organisation. */
export const SAVES_SHARED = 'Share the case in a free organisation: this kind of token does not reach a repository in somebody else’s account.';

/** For two or three on GitHub: one organisation serves every case shared, one repository a single one. */
export const SAVES_SHARED_STEPS = Object.freeze([
  'On github.com, open Settings › Organizations, press New organization and take the free plan.',
  'In the organisation, open Settings › Member privileges and set Base permissions to No permission.',
  'Make a private repository in it for each case you share. Its name is not locked, so let it say nothing of the case.',
  'In the organisation, open People and press Invite member. The invitation lasts seven days.',
  'In the repository, open Settings › Collaborators & teams, press Add people, and give the Write role.',
  'Each of you makes a token: the organisation under Resource owner, All repositories, and Contents set to Read and write.',
  'The organisation’s owner accepts the others’ tokens, in its Settings › Personal access tokens › Pending requests.',
  'Send the case there with Share this case, in its Options. The others press Bring a case back, then Another place.',
  'Give the case’s password to the others yourself, not on GitHub.',
]);

/** For somebody a case was shared with on GitHub. */
export const SAVES_INVITED_STEPS = Object.freeze([
  'Accept the invitation GitHub sent you by email, within seven days.',
  'Make a token: the organisation under Resource owner, All repositories, and Contents set to Read and write.',
  'Press Generate token, copy it, and paste it here. GitHub shows it once.',
  'The organisation’s owner accepts it, in its Settings › Personal access tokens › Pending requests.',
]);

/** For two or three on a drive. */
export const SAVES_DRIVE_STEPS = Object.freeze([
  'In the drive, make a folder for the one case, and share it from the drive itself with the right to edit.',
  'Send the case there with Share this case, in its Options.',
  'The others press Bring a case back, then Another place, and choose that folder.',
  'Give the case’s password to the others yourself, not in the drive.',
]);

/** The account or organisation a repository names, '' when it reads as none. */
export function ownerOf(repo) {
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
