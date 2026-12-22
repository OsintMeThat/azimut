// @vitest-environment happy-dom
/**
 * A key typed into a field inside a shadow root, as a plugin's UI is, reaches the
 * window retargeted to the shadow host. The app's key listeners read the field itself
 * (`keyTarget`) when they ask whether a key was typed, so a letter or a Page Up typed
 * into a plugin's box is never taken for one of the app's shortcuts.
 *
 * happy-dom does not retarget across a shadow boundary, so `typedInShadow` hands the
 * listeners what a browser does: the host as the target, the field first on the path.
 */
import { afterEach, describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { fromPlugin, keyTarget, takesTyping } from './keyTarget.js';
import { tiltFromKey, turnFromKey, watchHand } from './map/gestures.js';

afterEach(() => {
  document.body.innerHTML = '';
});

describe('a key pressed in a plugin', () => {
  it('is told by the corner the host gave it, from inside its shadow root too', () => {
    const root = document.createElement('div');
    root.className = 'azimut-plugin-root';
    const inside = document.createElement('div');
    root.append(inside);
    const beside = document.createElement('button');
    document.body.append(root, beside);
    inside.attachShadow({ mode: 'open' }).innerHTML = '<button>Send</button>';
    const heard = [];
    const hear = (event) => heard.push(fromPlugin(event));
    window.addEventListener('keydown', hear);
    for (const node of [inside.shadowRoot.querySelector('button'), root, beside]) {
      node.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, composed: true }));
    }
    window.removeEventListener('keydown', hear);
    expect(heard).toEqual([true, true, false]);
    expect(fromPlugin(null)).toBe(false);
  });
});

/** An input inside a shadow root, as a plugin draws one. */
function shadowField(tag = 'input') {
  const host = document.createElement('div');
  document.body.append(host);
  const shadow = host.attachShadow({ mode: 'open' });
  const field = document.createElement(tag);
  shadow.append(field);
  return { host, field };
}

const press = (target, key, init = {}) => {
  const event = new KeyboardEvent('keydown', { key, bubbles: true, composed: true, cancelable: true, ...init });
  target.dispatchEvent(event);
  return event;
};

/** A key typed into `field`, as the window hears it in a browser: `event.target` is the
 *  shadow host, and the composed path starts at the field. */
function typedInShadow({ host, field }, key, init = {}) {
  const event = new KeyboardEvent('keydown', { key, bubbles: true, composed: true, cancelable: true, ...init });
  const path = [field, field.getRootNode(), host, document.body, document.documentElement, document, window];
  Object.defineProperty(event, 'composedPath', { value: () => path });
  host.dispatchEvent(event);
  return event;
}

describe('keyTarget', () => {
  it('names the field inside a shadow root, where the window reads its host', () => {
    const typed = shadowField();
    const seen = [];
    const listen = (event) => seen.push([event.target, keyTarget(event)]);
    window.addEventListener('keydown', listen, true);
    try {
      typedInShadow(typed, 'a');
    } finally {
      window.removeEventListener('keydown', listen, true);
    }
    expect(seen).toEqual([[typed.host, typed.field]]);
  });

  it('is the target itself outside any shadow root, and survives an event with no path', () => {
    const input = document.createElement('input');
    document.body.append(input);
    let read = null;
    input.addEventListener('keydown', (event) => (read = keyTarget(event)));
    press(input, 'a');
    expect(read).toBe(input);
    expect(keyTarget({ target: input })).toBe(input);
    expect(keyTarget(null)).toBeNull();
  });

  it('tells a field that takes typing from a box or a slider', () => {
    const make = (tag, type) => Object.assign(document.createElement(tag), type ? { type } : {});
    expect(takesTyping(make('input'))).toBe(true);
    expect(takesTyping(make('input', 'search'))).toBe(true);
    expect(takesTyping(make('textarea'))).toBe(true);
    expect(takesTyping(make('select'))).toBe(true);
    expect(takesTyping(make('input', 'checkbox'))).toBe(false);
    expect(takesTyping(make('input', 'range'))).toBe(false);
    expect(takesTyping(make('button'))).toBe(false);
    expect(takesTyping(null)).toBe(false);
  });
});

describe('the map keys, heard on the way down', () => {
  it('count no hand on the map for a Page Up typed into a plugin field', () => {
    const wrap = document.createElement('div');
    document.body.append(wrap);
    const hand = watchHand(wrap, () => false);
    const typed = shadowField();
    try {
      typedInShadow(typed, 'PageUp');
      expect(hand.count()).toBe(0);
      press(document.body, 'PageUp');
      expect(hand.count()).toBe(1);
    } finally {
      hand.stop();
    }
  });

  it('neither tilt nor turn the map for keys typed into a plugin field', () => {
    const calls = [];
    const engine = {
      camera: () => ({ pitch: 0, bearing: 0 }),
      setPitch: (pitch) => calls.push(['pitch', pitch]),
      setBearing: (bearing) => calls.push(['bearing', bearing]),
      rotateTo: (bearing) => calls.push(['bearing', bearing]),
    };
    const typed = shadowField();
    const heard = [];
    const listen = (event) => heard.push(tiltFromKey(engine, event) || turnFromKey(engine, event));
    window.addEventListener('keydown', listen, true);
    try {
      typedInShadow(typed, 'PageUp');
      typedInShadow(typed, 'ArrowLeft', { shiftKey: true });
      // the same keys outside a field still move the map
      press(document.body, 'PageUp');
    } finally {
      window.removeEventListener('keydown', listen, true);
    }
    expect(heard).toEqual([false, false, true]);
    expect(calls).toEqual([['pitch', expect.any(Number)]]);
  });
});

describe('every listener that asks whether a key was typed, on the way down', () => {
  // the capture-phase key listeners that decide whether a key went into a field
  const SOURCES = [
    '../tools/satellite/LayerGeometry.svelte',
    '../tools/horizon/FindMap.svelte',
    '../tools/landmarks/LookCloser.svelte',
    './notes/editor/mapSurface.js',
    './map/gestures.js',
  ];

  it('reads the field through keyTarget, never event.target alone', () => {
    for (const source of SOURCES) {
      const text = readFileSync(new URL(source, import.meta.url), 'utf8');
      expect(text, source).toContain('keyTarget(event)');
      expect(text, source).not.toMatch(/event\.target\?\.closest\?\.\('input/);
      expect(text, source).not.toMatch(/typing\(event\.target\)/);
    }
  });
});
