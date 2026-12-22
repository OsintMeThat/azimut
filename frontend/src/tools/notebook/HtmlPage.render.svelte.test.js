// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import HtmlPage, { keptScroll, pressFrame } from './HtmlPage.svelte';

// The pages are read from blob: addresses (Chrome draws nothing of a srcdoc past about 2 MB):
// each Blob keeps its words here, and each address names its Blob, so a test reads a frame's page.
const pageAt = new Map();
let pageCount = 0;
class WordsBlob extends Blob {
  constructor(parts = [], options) {
    super(parts, options);
    this.words = parts.join('');
  }
}
vi.stubGlobal('Blob', WordsBlob);
URL.createObjectURL = (blob) => {
  const url = `blob:test/${pageCount++}`;
  pageAt.set(url, blob?.words ?? '');
  return url;
};
URL.revokeObjectURL = () => {};
const docOf = (frame) => pageAt.get(frame.getAttribute('src')) ?? '';
// happy-dom loads no page into a frame: each frame gets a window of its own to be told and heard from
const frameWindows = new WeakMap();
Object.defineProperty(HTMLIFrameElement.prototype, 'contentWindow', {
  configurable: true,
  get() {
    if (!frameWindows.has(this)) frameWindows.set(this, { postMessage: () => {} });
    return frameWindows.get(this);
  },
});


let app;
let target;
const heard = [];
const listen = (event) => heard.push(event.type);

afterEach(() => {
  if (app) unmount(app);
  app = null;
  target?.remove();
  for (const type of ['pointerdown', 'mousedown']) window.removeEventListener(type, listen, true);
  heard.length = 0;
  vi.useRealTimers();
});

describe('a press inside the HTML page', () => {
  it('is said on the frame, where the press-outside rules of menus hear it', () => {
    const frame = document.createElement('iframe');
    document.body.append(frame);
    for (const type of ['pointerdown', 'mousedown']) window.addEventListener(type, listen, true);
    pressFrame(frame);
    expect(heard).toEqual(['pointerdown', 'mousedown']);
    frame.remove();
  });

  it('is told once the focus has moved into one of its frames, and never for another one', () => {
    vi.useFakeTimers();
    target = document.createElement('div');
    document.body.append(target);
    app = mount(HtmlPage, { target, props: { html: '<!doctype html><html><body><p>Hi</p></body></html>' } });
    flushSync();
    for (const type of ['pointerdown', 'mousedown']) window.addEventListener(type, listen, true);
    const frames = [...target.querySelectorAll('iframe')];
    expect(frames).toHaveLength(2);

    // the app keeps the focus (another window took it): nothing is pressed
    window.dispatchEvent(new Event('blur'));
    vi.runAllTimers();
    expect(heard).toEqual([]);

    // a frame elsewhere in the app is not this page's
    const other = document.createElement('iframe');
    document.body.append(other);
    other.focus();
    vi.spyOn(document, 'activeElement', 'get').mockReturnValue(other);
    window.dispatchEvent(new Event('blur'));
    vi.runAllTimers();
    expect(heard).toEqual([]);

    // the page's frame took the focus: the press is said on it
    vi.spyOn(document, 'activeElement', 'get').mockReturnValue(frames[0]);
    window.dispatchEvent(new Event('blur'));
    vi.runAllTimers();
    expect(heard).toEqual(['pointerdown', 'mousedown']);
    other.remove();
  });
});

describe('the page drawn again', () => {
  it('shows a page the hidden frame already holds, which loads nothing new there, as after an Undo', () => {
    target = document.createElement('div');
    document.body.append(target);
    const props = $state({ html: '<!doctype html><html><body><p>One</p></body></html>' });
    app = mount(HtmlPage, { target, props });
    flushSync();
    const frames = [...target.querySelectorAll('iframe')];
    const shown = () => frames.findIndex((frame) => frame.classList.contains('shown'));
    frames[1].dispatchEvent(new Event('load'));
    flushSync();
    expect(shown()).toBe(1);
    props.html = '<!doctype html><html><body><p>Two</p></body></html>';
    flushSync();
    frames[0].dispatchEvent(new Event('load'));
    flushSync();
    expect(shown()).toBe(0);
    // back to the first page, which frame 1 holds already: shown with no load to wait for
    props.html = '<!doctype html><html><body><p>One</p></body></html>';
    flushSync();
    expect(shown()).toBe(1);
    expect(docOf(frames[1])).toContain('<p>One</p>');
  });
});

describe('a double-click inside the HTML page', () => {
  it('hands up the note\'s line and the word, said by the frame shown only', () => {
    target = document.createElement('div');
    document.body.append(target);
    const online = vi.fn();
    app = mount(HtmlPage, { target, props: { html: '<!doctype html><html><body><p data-line="4">Hi</p></body></html>', online } });
    flushSync();
    const frames = [...target.querySelectorAll('iframe')];
    frames[1].dispatchEvent(new Event('load'));
    flushSync();
    // the page's own script says it from the frame on screen
    expect(docOf(frames[1])).toContain("addEventListener('dblclick'");
    const say = (frame, data) => window.dispatchEvent(new MessageEvent('message', { data, source: frame.contentWindow }));
    say(frames[1], { azimutLine: 4, azimutWord: 'held' });
    expect(online).toHaveBeenCalledWith(4, 'held');
    // the hidden frame, or a line that is none, says nothing
    say(frames[0], { azimutLine: 9, azimutWord: '' });
    say(frames[1], { azimutLine: -2 });
    expect(online).toHaveBeenCalledTimes(1);
  });
});

describe('a right-click inside the HTML page', () => {
  it('opens the app\'s menu where the pointer is, with the line, the words and a link it is on', () => {
    target = document.createElement('div');
    document.body.append(target);
    const onmenu = vi.fn();
    app = mount(HtmlPage, { target, props: { html: '<!doctype html><html><body><p data-line="4">Hi</p></body></html>', onmenu } });
    flushSync();
    const frames = [...target.querySelectorAll('iframe')];
    frames[1].dispatchEvent(new Event('load'));
    flushSync();
    expect(docOf(frames[1])).toContain("addEventListener('contextmenu'");
    frames[1].getBoundingClientRect = () => ({ left: 300, top: 100, width: 600, height: 800 });
    Object.defineProperty(frames[1], 'offsetWidth', { value: 600 });
    const say = (data) => window.dispatchEvent(new MessageEvent('message', { data, source: frames[1].contentWindow }));
    say({ azimutMenu: { line: 4, word: 'held', words: 'The line held.', href: 'https://example.org/a', x: 20, y: 30 } });
    expect(onmenu).toHaveBeenCalledWith({ line: 4, word: 'held', words: 'The line held.', href: 'https://example.org/a', at: { x: 320, y: 130 } });
    // what the page says is held to what a menu can carry: no line, no script address
    say({ azimutMenu: { line: -1, href: 'javascript:alert(1)', x: 0, y: 0 } });
    expect(onmenu.mock.calls[1][0]).toMatchObject({ line: -1, href: '', words: '' });
  });
});

describe('the page read in a library', () => {
  function page(props) {
    target = document.createElement('div');
    document.body.append(target);
    app = mount(HtmlPage, { target, props: { html: '<!doctype html><html><body><p data-line="3">Hi</p></body></html>', ...props } });
    flushSync();
    // the page goes to the frame behind, shown once it has loaded
    const drawn = [...target.querySelectorAll('iframe')].find((frame) => frame.getAttribute('src'));
    drawn.dispatchEvent(new Event('load'));
    flushSync();
    return target.querySelector('iframe.shown');
  }

  it('carries a script that says the line read at the top, goes to a line asked, and hands up a note link', () => {
    const doc = keptScroll('<!doctype html><html><body><p>Hi</p></body></html>', 0);
    expect(doc).toContain('azimutAt');
    expect(doc).toContain('azimutGoLine');
    expect(doc).toContain('a[href^="#azimut-note="]');
    // Ctrl+F stays the browser's in a page whose holder has no search of its own (the Page pane)
    expect(doc).not.toContain('azimutFindOpen');
    expect(keptScroll('<!doctype html><html><body></body></html>', 0, { find: true })).toContain('azimutFindOpen');
  });

  it('hears from its own frame only: the line at the top, and a note link with a sane id', () => {
    const onat = vi.fn();
    const onnote = vi.fn();
    const frame = page({ onat, onnote });
    const say = (data, source = frame.contentWindow) => window.dispatchEvent(new MessageEvent('message', { data, source }));
    say({ azimutPage: 120, azimutAt: 14 });
    expect(onat).toHaveBeenCalledWith(14);
    say({ azimutNote: 'e_0123456789' });
    expect(onnote).toHaveBeenCalledWith('e_0123456789');
    say({ azimutNote: '../x' });
    say({ azimutNote: 'e_other' }, window);
    expect(onnote).toHaveBeenCalledTimes(1);
  });

  it('sends the line asked to the frame shown, once it is loaded', () => {
    const frame = page({});
    const sent = vi.spyOn(frame.contentWindow, 'postMessage');
    app.goLine(7);
    expect(sent).toHaveBeenCalledWith({ azimutGoLine: 7 }, '*');
  });
});

describe('a page past what a srcdoc holds', () => {
  it('is read from a blob: address, the old one let go once replaced', () => {
    const made = [];
    const freed = [];
    const create = vi.spyOn(URL, 'createObjectURL').mockImplementation(() => { made.push(`blob:x/${made.length}`); return made.at(-1); });
    const revoke = vi.spyOn(URL, 'revokeObjectURL').mockImplementation((url) => freed.push(url));
    target = document.createElement('div');
    document.body.append(target);
    const props = $state({ html: `<!doctype html><html><body><p>${'x'.repeat(3_000_000)}</p></body></html>` });
    app = mount(HtmlPage, { target, props });
    flushSync();
    const frames = [...target.querySelectorAll('iframe')];
    expect(frames[1].getAttribute('src')).toBe('blob:x/0');
    expect(frames[1].hasAttribute('srcdoc')).toBe(false);
    frames[1].dispatchEvent(new Event('load'));
    flushSync();
    props.html = '<!doctype html><html><body><p>Two</p></body></html>';
    flushSync();
    expect(frames[0].getAttribute('src')).toBe('blob:x/1');
    frames[0].dispatchEvent(new Event('load'));
    flushSync();
    props.html = '<!doctype html><html><body><p>Three</p></body></html>';
    flushSync();
    // the hidden frame's old page let go as the new one comes in its place
    expect(freed).toEqual(['blob:x/0']);
    unmount(app);
    app = null;
    expect(freed).toEqual(['blob:x/0', 'blob:x/1', 'blob:x/2']);
    create.mockRestore();
    revoke.mockRestore();
  });
});

describe('a link out of the page', () => {
  it('is opened by the app with no way back, the frame letting no window leave its sandbox', () => {
    const opened = vi.spyOn(window, 'open').mockReturnValue(null);
    target = document.createElement('div');
    document.body.append(target);
    app = mount(HtmlPage, { target, props: { html: '<!doctype html><html><body><a href="https://example.org/a">a</a></body></html>' } });
    flushSync();
    const frames = [...target.querySelectorAll('iframe')];
    expect(frames[0].getAttribute('sandbox')).toBe('allow-scripts allow-popups');
    frames[1].dispatchEvent(new Event('load'));
    flushSync();
    const say = (data) => window.dispatchEvent(new MessageEvent('message', { data, source: frames[1].contentWindow }));
    say({ azimutOpen: 'https://example.org/a' });
    expect(opened).toHaveBeenCalledWith('https://example.org/a', '_blank', 'noopener,noreferrer');
    say({ azimutOpen: 'javascript:alert(1)' });
    say({ azimutOpen: 'blob:http://127.0.0.1/x' });
    expect(opened).toHaveBeenCalledTimes(1);
    expect(keptScroll('<!doctype html><html><body></body></html>', 0)).toContain('azimutOpen');
    opened.mockRestore();
  });

  it('finds in the page with accents and case aside, the place asked and the count said back', () => {
    const onfound = vi.fn();
    target = document.createElement('div');
    document.body.append(target);
    app = mount(HtmlPage, { target, props: { html: '<!doctype html><html><body><p>État</p></body></html>', onfound } });
    flushSync();
    const frames = [...target.querySelectorAll('iframe')];
    frames[1].dispatchEvent(new Event('load'));
    flushSync();
    const sent = vi.spyOn(frames[1].contentWindow, 'postMessage');
    app.find('etat', { index: 3 });
    expect(sent).toHaveBeenCalledWith({ azimutFind: { q: 'etat', index: 3 } }, '*');
    window.dispatchEvent(new MessageEvent('message', { data: { azimutFound: { count: 4, at: 3 } }, source: frames[1].contentWindow }));
    expect(onfound).toHaveBeenCalledWith(4, 3);
    const doc = keptScroll('<!doctype html><html><body></body></html>', 0);
    expect(doc).toContain("normalize('NFD')");
  });
});
