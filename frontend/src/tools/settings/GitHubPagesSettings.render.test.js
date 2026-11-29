// @vitest-environment happy-dom
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

const get = vi.fn();
const post = vi.fn();
const put = vi.fn();
const del = vi.fn();
const toast = vi.fn();
vi.mock('../../lib/api.js', () => ({ api: { get, post, put, del } }));
vi.mock('../../lib/state.svelte.js', () => ({ toast }));
vi.mock('../../lib/notesExport.js', () => ({ drawDiagrams: vi.fn(), asSvg: (svg) => svg }));
const { default: GitHubPagesSettings } = await import('./GitHubPagesSettings.svelte');

const NOTHING = { account: '', repo: 'articles', branch: 'main', site: '', token: { set: false, hint: '' } };
const SET = { account: 'octo', repo: 'articles', branch: 'main', site: '', token: { set: true, hint: '…wxyz' } };
const TOKEN = `github_pat_${'x'.repeat(70)}wxyz`;

let live;
let target;
const settle = async () => { for (let i = 0; i < 20; i++) await Promise.resolve(); flushSync(); };
const button = (text) => [...target.querySelectorAll('button')].find((node) => node.textContent.trim().startsWith(text));
const field = (placeholder) => target.querySelector(`input[placeholder^="${placeholder}"]`);
const type = (input, value) => {
  input.value = value;
  input.dispatchEvent(new Event('input', { bubbles: true }));
  input.dispatchEvent(new Event('change', { bubbles: true }));
};

beforeEach(() => {
  vi.clearAllMocks();
  target = document.createElement('div');
  document.body.append(target);
});
afterEach(() => {
  if (live) unmount(live);
  live = null;
  target.remove();
});

it('reads the site from this machine only, and opens the steps while nothing is set', async () => {
  get.mockResolvedValue({ github: NOTHING });
  live = mount(GitHubPagesSettings, { target });
  await settle();
  expect(get).toHaveBeenCalledWith('/api/publishing');
  expect(post).not.toHaveBeenCalled();
  const steps = target.querySelector('details.how');
  expect(steps.open).toBe(true);
  for (const said of ['Free: a GitHub account', 'Only select repositories', 'Contents and Pages', 'public', 'New repository']) {
    expect(steps.textContent, said).toContain(said);
  }
  const link = [...steps.querySelectorAll('a')].find((node) => node.textContent.includes('Make the token'));
  expect(link.getAttribute('href')).toContain('contents=write');
  expect(link.getAttribute('target')).toBe('_blank');
  expect(button('Test connection').disabled).toBe(true);
});

it('saves each name when left, and the token once, never shown again', async () => {
  get.mockResolvedValue({ github: NOTHING });
  put.mockImplementation(async (_, patch) => ({ ...NOTHING, ...SET, ...('account' in patch ? { account: patch.account } : {}) }));
  live = mount(GitHubPagesSettings, { target });
  await settle();
  type(field('your-name'), 'octo');
  await settle();
  expect(put).toHaveBeenCalledWith('/api/publishing/github', { account: 'octo' });
  const secret = target.querySelector('input[type="password"]');
  type(secret, TOKEN);
  await settle();
  expect(put).toHaveBeenLastCalledWith('/api/publishing/github', { token: TOKEN });
  expect(secret.value).toBe('');
  expect(target.textContent).toContain('ending wxyz');
  expect(target.textContent).not.toContain(TOKEN);
  expect(target.textContent).toContain('Articles go to https://octo.github.io/articles/short-name/');
  expect(target.querySelector('details.how').open).toBe(false);
});

it('keeps the repository being typed while the account saves, and saves it when left', async () => {
  get.mockResolvedValue({ github: NOTHING });
  let answer;
  put.mockImplementationOnce(() => new Promise((resolve) => (answer = resolve)));
  put.mockImplementation(async (_, patch) => ({ ...NOTHING, account: 'octo', ...patch }));
  live = mount(GitHubPagesSettings, { target });
  await settle();
  type(field('your-name'), 'octo');
  await settle();
  // the next field typed in before the account's save answers
  const repo = target.querySelector('#github-repo');
  repo.value = 'desk';
  repo.dispatchEvent(new Event('input', { bubbles: true }));
  answer({ ...NOTHING, account: 'octo' });
  await settle();
  expect(field('your-name').value).toBe('octo');
  expect(repo.value).toBe('desk');
  repo.dispatchEvent(new Event('change', { bubbles: true }));
  await settle();
  expect(put).toHaveBeenLastCalledWith('/api/publishing/github', { repo: 'desk' });
  expect(repo.value).toBe('desk');
});

it('tests on its press, says who and where, and what to mind', async () => {
  get.mockResolvedValue({ github: SET });
  live = mount(GitHubPagesSettings, { target });
  await settle();
  expect(post).not.toHaveBeenCalled();
  post.mockResolvedValue({ ok: true, login: 'octo', base: 'https://octo.github.io/articles/',
    warnings: ['The repository is private, but its Pages site is public.'] });
  button('Test connection').click();
  await settle();
  expect(post).toHaveBeenCalledWith('/api/publishing/github/test');
  expect(target.textContent).toContain('Signed in as octo. octo/articles is served at https://octo.github.io/articles/');
  expect(target.querySelector('[aria-label="To mind"]').textContent).toContain('Pages site is public');
});

it('says it is testing on the press, with a spinner, and is the same press again after a failure', async () => {
  get.mockResolvedValue({ github: SET });
  live = mount(GitHubPagesSettings, { target });
  await settle();
  let fail;
  post.mockImplementation(() => new Promise((_, reject) => { fail = reject; }));
  const press = button('Test connection');
  press.click();
  await settle();
  expect(press.textContent.trim()).toBe('Testing…');
  expect(press.querySelector('.busy-spin')).not.toBeNull();
  expect(press.disabled).toBe(true);
  expect(press.getAttribute('aria-busy')).toBe('true');
  fail(new Error('GitHub did not answer.'));
  await settle();
  expect(press.textContent.trim()).toBe('Test connection');
  expect(press.disabled).toBe(false);
  expect(target.querySelector('.said').dataset.state).toBe('error');
  expect(target.querySelector('.said').textContent).toContain('GitHub did not answer.');
});

it('says the setup press is working, with a spinner, and is the same press again when GitHub refuses', async () => {
  get.mockResolvedValue({ github: SET });
  live = mount(GitHubPagesSettings, { target });
  await settle();
  post.mockResolvedValueOnce({ ok: false, login: 'octo', needs: 'pages', detail: 'Pages is off for octo/articles.' });
  button('Test connection').click();
  await settle();
  let fail;
  post.mockImplementation(() => new Promise((_, reject) => { fail = reject; }));
  const press = button('Turn on Pages');
  press.click();
  await settle();
  expect(press.textContent.trim()).toBe('Turning on…');
  expect(press.querySelector('.busy-spin')).not.toBeNull();
  expect(press.getAttribute('aria-busy')).toBe('true');
  fail(new Error('GitHub refused.'));
  await settle();
  expect(press.textContent.trim()).toBe('Turn on Pages');
  expect(press.disabled).toBe(false);
});

it('offers to make the repository when the test found none, and tests again once made', async () => {
  get.mockResolvedValue({ github: SET });
  live = mount(GitHubPagesSettings, { target });
  await settle();
  post.mockResolvedValueOnce({ ok: false, login: 'octo', needs: 'repository',
    detail: 'There is no repository octo/articles that this token can reach.' });
  button('Test connection').click();
  await settle();
  expect(target.textContent).toContain('Makes a public repository under your account');
  post.mockResolvedValueOnce({ ok: false, detail: 'This token may not make repositories: make it on github.com, then let the token reach it.', manual: true });
  button('Create the repository').click();
  await settle();
  expect(post).toHaveBeenLastCalledWith('/api/publishing/github/repository');
  expect(target.querySelector('[role="alert"]').textContent).toContain('This token may not make repositories');
  const way = [...target.querySelectorAll('a')].find((node) => node.textContent.includes('New repository on github.com'));
  expect(way.getAttribute('href')).toBe('https://github.com/new?name=articles&visibility=public&owner=octo');
  post.mockResolvedValueOnce({ ok: true, repository: 'octo/articles' })
    .mockResolvedValueOnce({ ok: false, login: 'octo', needs: 'pages', detail: 'Pages is off for octo/articles.' });
  button('Create the repository').click();
  await settle();
  expect(post).toHaveBeenLastCalledWith('/api/publishing/github/test');
  expect(button('Turn on Pages')).toBeTruthy();
});

it('forgets the account and the token on this computer', async () => {
  get.mockResolvedValue({ github: SET });
  del.mockResolvedValue(NOTHING);
  live = mount(GitHubPagesSettings, { target });
  await settle();
  button('Forget').click();
  await settle();
  expect(del).toHaveBeenCalledWith('/api/publishing/github');
  expect(field('your-name').value).toBe('');
  expect(button('Forget').disabled).toBe(true);
});

it('says whether it is set up beside its title, and Connected once a test passed', async () => {
  get.mockResolvedValue({ github: NOTHING });
  live = mount(GitHubPagesSettings, { target });
  await settle();
  const pill = () => target.querySelector('h3 .hub-pill');
  expect(pill().textContent).toBe('Not set up');
  unmount(live);
  get.mockResolvedValue({ github: SET });
  live = mount(GitHubPagesSettings, { target });
  await settle();
  expect(pill().textContent).toBe('Set up');
  expect(pill().classList.contains('ok')).toBe(true);
  post.mockResolvedValue({ ok: true, login: 'octo', base: 'https://octo.github.io/articles/', warnings: [] });
  button('Test connection').click();
  await settle();
  expect(pill().textContent).toBe('Connected');
});

it('names each field beside its input, with what it takes under it', async () => {
  get.mockResolvedValue({ github: SET });
  live = mount(GitHubPagesSettings, { target });
  await settle();
  for (const [id, name] of [['github-account', 'Account'], ['github-repo', 'Repository'], ['github-branch', 'Branch'], ['github-token', 'Token']]) {
    expect(target.querySelector(`label[for="${id}"]`).textContent).toBe(name);
    expect(target.querySelector(`#${id}`).getAttribute('title')).toBeTruthy();
  }
  expect(target.querySelector('label[for="github-account"]').closest('.hub-field').textContent).toContain('Your GitHub username');
});
