// @vitest-environment happy-dom
/**
 * The proof-template editor, actually mounted, on templates as 0.3.3 wrote them.
 *
 * `tests/fixtures/proof-templates-0.3.3.json` is a templates.json of that release:
 * a house style using every key this editor holds without showing (a dragged logo's
 * offsets and ratios, a handle's opacity, a stack direction kept under free layout),
 * and one written before most keys existed. Opened and saved untouched, each must
 * hand Settings back what it held, the server's side of which
 * `tests/test_templates_api.py` checks byte for byte.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

vi.mock('konva', async () => ({ default: (await import('../lib/konva.fixture.js')).FakeKonva }));
// The font menu reads the analyst's own fonts from Settings → Fonts.
const { api } = vi.hoisted(() => ({ api: { get: vi.fn(async () => ({ families: [] })) } }));
vi.mock('../lib/api.js', () => ({ api }));

const { default: ProofTemplateEditor } = await import('./ProofTemplateEditor.svelte');
const { textSignatureStyle } = await import('../lib/composer.js');
const { fontLibrary } = await import('../lib/fontLibrary.svelte.js');
const { MISSING_FONT_LINE } = await import('../lib/proofFonts.js');

const here = dirname(fileURLToPath(import.meta.url));
const FIXTURE = JSON.parse(readFileSync(join(here, '../../../tests/fixtures/proof-templates-0.3.3.json'), 'utf8'));
const [DESK, PLAIN] = FIXTURE.proof;

let target;
let app;

function open(record) {
  target = document.createElement('div');
  document.body.append(target);
  // as Settings opens one: a plain copy, never the stored record
  const data = $state(JSON.parse(JSON.stringify(record.data)));
  app = mount(ProofTemplateEditor, { target, props: { get data() { return data; } } });
  flushSync();
  return data;
}

/** What Settings sends when Save is pressed (`Settings.saveEditingTemplate`). */
const payload = (data) => JSON.parse(JSON.stringify({ ...data, signatureText: textSignatureStyle(data.signatureText) }));
/** Without the keys a server writes nothing for when they are null. */
const stated = (data) => Object.fromEntries(Object.entries(data).filter(([key, value]) => !(
  ['sceneBadge', 'footerCredits', 'azimutMark', 'watermarks'].includes(key) && value === null)));

afterEach(() => {
  if (app) unmount(app);
  target?.remove();
  app = null;
});

const check = (label) => [...target.querySelectorAll('label.pte-check')]
  .find((node) => node.textContent.trim() === label).querySelector('input');
const toggle = (label) => {
  const box = check(label);
  box.checked = !box.checked;
  box.dispatchEvent(new Event('change', { bubbles: true }));
  flushSync();
};

describe('a template from 0.3.3, opened and saved untouched', () => {
  it.each([DESK, PLAIN])('hands back what "$name" held', (record) => {
    const data = open(record);
    expect(stated(payload(data))).toEqual(record.data);
  });

  it('says nothing yet about the scene time and the credits', () => {
    const data = open(DESK);
    expect(data.sceneBadge).toBeNull();
    expect(data.footerCredits).toBeNull();
    expect(data.azimutMark).toBeNull();
    expect(check('Scene time on the picture').checked).toBe(false);
    expect([...target.querySelectorAll('.pte-hint')].map((n) => n.textContent))
      .toContain('Not set, so each proof keeps its own.');
  });
});

describe('the switches a template now holds', () => {
  it('states the scene time and the credits once pressed, and off stays a choice', () => {
    const data = open(PLAIN);
    toggle('Scene time on the picture');
    expect(data.sceneBadge).toBe(true);
    toggle('Scene time on the picture');
    expect(data.sceneBadge).toBe(false);
    toggle('Imagery credits');
    expect(data.footerCredits).toBe(true);
    expect(payload(data)).toMatchObject({ sceneBadge: false, footerCredits: true });
  });

  it('puts the Azimut mark in the logo\'s corner, its logo and name, and takes it off again', () => {
    const data = open(DESK);
    toggle('Azimut mark');
    expect(data.azimutMark).toEqual({ anchor: 'tl', show: 'both', size: 28 });
    const choice = (label) => target.querySelector(`[aria-label="What the mark shows"] [aria-label="${label}"]`);
    expect(choice('Logo and name').getAttribute('aria-checked')).toBe('true');
    // each choice is drawn as what it puts on the page: the app's own logo and wordmark
    expect(choice('Logo and name').querySelectorAll('svg')).toHaveLength(2);
    expect(choice('Logo').querySelector('svg').getAttribute('aria-label')).toBe('Azimut logo');
    expect(choice('Name').querySelector('svg').getAttribute('aria-label')).toBe('Azimut');
    for (const [label, show] of [['Logo', 'logo'], ['Name', 'name'], ['Logo and name', 'both']]) {
      choice(label).click();
      flushSync();
      expect(data.azimutMark.show).toBe(show);
      expect(choice(label).getAttribute('aria-checked')).toBe('true');
    }
    toggle('Azimut mark');
    expect(data.azimutMark).toBeNull();
  });

  it('keeps a dragged logo where it was until another corner is picked', () => {
    const data = open(DESK);
    expect(data.signature).toMatchObject({ dx: 14.5, xRatio: 0.031 });
    const corner = [...target.querySelectorAll('[aria-label="Logo corner"] button')].find((b) => b.textContent === 'Bottom right');
    corner.click();
    flushSync();
    expect(data.signature).toMatchObject({ anchor: 'br', dx: 0, dy: 0 });
    expect(Number.isFinite(data.signature.xRatio)).toBe(false);
  });
});

describe('the sample the template is drawn on', () => {
  it('is drawn beside the settings, grouped as the composer\'s Style tab groups them', () => {
    open(PLAIN);
    expect(target.querySelector('.pte-canvas .psp')).not.toBeNull();
    expect([...target.querySelectorAll('.pte-group h4')].map((h) => h.textContent.trim()))
      .toEqual(['Page', 'Text', 'Footer', 'Signature', 'Watermarks', 'Drawing colours']);
  });
});

describe('the watermarks of a template', () => {
  const button = (words) => [...target.querySelectorAll('.wml button')].find((node) => node.textContent.trim() === words);
  const press = (words) => { button(words).click(); flushSync(); };

  it('says nothing about them until one is added, then states the list, an emptied one included', () => {
    const data = open(PLAIN);
    expect(data.watermarks).toBeNull();
    press('Add watermark');
    expect(data.watermarks).toHaveLength(1);
    expect(data.watermarks[0]).toMatchObject({ kind: 'text', tile: true });
    // the new one opens on its settings, and Once lays it where it is dragged
    press('Once');
    expect(data.watermarks[0].tile).toBe(false);
    expect(target.querySelector('.wml').textContent).toContain('Drag it on the proof to place it.');
    target.querySelector('.wml-remove').click();
    flushSync();
    expect(data.watermarks).toEqual([]);
  });

  it('adds as many as asked, each its own', () => {
    const data = open(PLAIN);
    for (let i = 0; i < 4; i++) press('Add watermark');
    expect(data.watermarks).toHaveLength(4);
    expect(new Set(data.watermarks.map((mark) => mark.id)).size).toBe(4);
  });
});

describe('the font menu', () => {
  const TEST_SANS = { id: 'own:test-sans', family: 'Test Sans', faces: [
    { key: '1111111111111111', subfamily: 'Regular', weight: [400, 400], style: 'normal', format: 'ttf' }] };
  const menu = () => target.querySelector('select[aria-label="Font"]');

  it('lists the analyst\'s own fonts under their heading after the shipped faces', async () => {
    api.get.mockResolvedValue({ families: [TEST_SANS] });
    await fontLibrary.load(true);
    const data = open(PLAIN);
    const group = menu().querySelector('optgroup');
    expect(group.getAttribute('label')).toBe('Your fonts');
    expect([...group.querySelectorAll('option')].map((option) => option.textContent)).toEqual(['Test Sans']);

    menu().value = 'own:test-sans';
    menu().dispatchEvent(new Event('change', { bubbles: true }));
    flushSync();
    expect(data.font).toBe('own:test-sans');
    expect(target.textContent).not.toContain(MISSING_FONT_LINE);
  });

  it('keeps a font this computer lacks and says so', async () => {
    api.get.mockResolvedValue({ families: [] });
    await fontLibrary.load(true);
    const data = open({ ...PLAIN, data: { ...PLAIN.data, font: 'own:gone-sans' } });
    expect(data.font).toBe('own:gone-sans');
    expect(menu().value).toBe('own:gone-sans');
    expect(target.textContent).toContain(MISSING_FONT_LINE);
  });
});
