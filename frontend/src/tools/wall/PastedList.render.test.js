// @vitest-environment happy-dom
import { flushSync, mount, tick, unmount } from 'svelte';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

/** What each door of a wall says of a pasted text that is no list. */
vi.mock('../../lib/api.js', () => ({ api: { get: vi.fn(async () => ({ items: [] })), post: vi.fn(async () => ({})) }, ApiError: Error }));
const { default: BringWall } = await import('./share/BringWall.svelte');
const { default: FindBox } = await import('./people/FindBox.svelte');

let app;
const settle = async () => { await tick(); await new Promise((done) => setTimeout(done)); flushSync(); };
const button = (name) => [...document.querySelectorAll('button')].find((one) => one.textContent.trim() === name);
const paste = (on, text) => on.dispatchEvent(Object.assign(new Event('paste', { bubbles: true, cancelable: true }), { clipboardData: { files: [], getData: (kind) => (kind === 'text/plain' ? text : '') } }));
/** 212 names, longer than any field was cut at. */
const MANY = Array.from({ length: 212 }, (_, i) => `${i + 1}th Company of the ${'long '.repeat(40)}road`).join('\n');
const SHORT = Array.from({ length: 212 }, (_, i) => `${i + 1}th Company`).join('\n');

beforeEach(() => { document.body.innerHTML = ''; });
afterEach(() => unmount(app));

it('says how many names a list may have, and cuts none of the text', async () => {
  app = mount(BringWall, { target: document.body, props: { wall: { state: { name: 'North', caseId: 'c1', spec: { view: 'orbat' } } } } });
  button('Or paste a list').click();
  await settle();
  const box = document.querySelector('textarea');
  paste(box, MANY);
  await settle();
  expect(box.value).toBe(MANY);
  expect(document.body.textContent).toContain('A list has 200 names at most, this one has 212.');
  expect(button('Compare with the case').disabled).toBe(true);
});

it('takes a text pasted over the box whole', async () => {
  app = mount(BringWall, { target: document.body, props: { wall: { state: { name: 'North', caseId: 'c1', spec: { view: 'orbat' } } } } });
  app.paste({ clipboardData: { files: [], getData: (kind) => (kind === 'text/plain' ? MANY : '') }, preventDefault() {} });
  await settle();
  expect(document.querySelector('textarea').value).toBe(MANY);
});

it('makes no card of a text of several lines, and says why it is no list', async () => {
  const onpick = vi.fn(async () => {});
  app = mount(FindBox, { target: document.body, props: { caseId: 'c1', takes: ['person', 'organization'], onpick } });
  const field = document.querySelector('input');
  field.focus();
  paste(field, SHORT);
  await settle();
  expect(document.querySelector('.offers').textContent).toContain('A list has 200 names at most, this one has 212.');
  expect(document.querySelectorAll('[role="option"]')).toHaveLength(0);
  field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
  await settle();
  expect(onpick).not.toHaveBeenCalled();
});
