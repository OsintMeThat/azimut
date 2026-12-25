// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { tick } from 'svelte';
import { enterFiles, holdsKeys } from './keys.js';

afterEach(() => document.body.replaceChildren());

const page = (html) => {
  document.body.innerHTML = html;
  return (selector) => document.querySelector(selector);
};
const settled = async () => { await tick(); await tick(); };

describe('a box that opens', () => {
  it('has its first field ready to type in, over what is in it already', () => {
    const at = page('<button id="opener">Add</button><div id="box"><button>No</button><input value="1"><input id="next"></div>');
    at('#opener').focus();
    holdsKeys(at('#box'));
    expect(document.activeElement).toBe(at('#box input'));
    expect(at('#box input').selectionEnd).toBe(1);
  });

  it('has its first button ready when it has no field, or the part that asks for the keyboard', () => {
    const at = page('<div id="box"><button disabled>Not yet</button><button id="yes">Yes</button></div><div id="named"><input><button data-keys>Here</button></div>');
    holdsKeys(at('#box'));
    expect(document.activeElement).toBe(at('#yes'));
    at('#yes').blur();
    holdsKeys(at('#named'));
    expect(document.activeElement).toBe(at('[data-keys]'));
  });

  it('takes it again once a menu has moved it to the end of the page', async () => {
    const at = page('<div id="box"><input></div>');
    holdsKeys(at('#box'));
    at('input').blur();
    await settled();
    expect(document.activeElement).toBe(at('input'));
  });
});

describe('a box that closes', () => {
  const closed = async (html, close = () => {}, take = true) => {
    const at = page(html);
    at('#opener')?.focus();
    const box = at('#box');
    const held = holdsKeys(box, take);
    await settled();
    box.remove();
    close(at);
    held.destroy();
    await settled();
    return at;
  };

  it('gives the keyboard back to where it was', async () => {
    const at = await closed('<button id="opener">Add</button><div id="box"><input></div>');
    expect(document.activeElement).toBe(at('#opener'));
  });

  it('leaves it to what took it meanwhile', async () => {
    const at = await closed('<button id="opener">Add</button><div id="box"><input></div><input id="other">', (find) => find('#other').focus());
    expect(document.activeElement).toBe(at('#other'));
  });

  it('gives it to nothing when what opened it is gone', async () => {
    await closed('<button id="opener">Add</button><div id="box"><input></div>', (find) => find('#opener').remove());
    expect(document.activeElement).toBe(document.body);
  });

  it('gives it back without having taken it, for a box that opens another over itself', async () => {
    const at = await closed('<button id="opener">Add</button><div id="box"><button>Pick</button></div>', (find) => find('#opener').blur(), false);
    expect(document.activeElement).toBe(at('#opener'));
  });
});

describe('Enter in a form', () => {
  it('files it from a field or from the answer already chosen, and is an ordinary press anywhere else', () => {
    const at = page('<div id="form"><input id="name"><button id="yes" aria-checked="true">Yes</button><button id="no" aria-checked="false">No</button><textarea id="words"></textarea></div>');
    const file = vi.fn();
    at('#form').addEventListener('keydown', enterFiles(file));
    const press = (id, more) => at(id).dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true, ...more }));
    // answered false: the press went no further, so it chooses nothing by itself
    expect([press('#name'), press('#yes'), press('#no'), press('#words'), press('#name', { key: 'a' })]).toEqual([false, false, true, true, true]);
    expect(file).toHaveBeenCalledTimes(2);
  });

  it('leaves alone an Enter somebody took first, or one that ends a word being composed', () => {
    const at = page('<div id="form"><input></div>');
    const file = vi.fn();
    at('#form').addEventListener('keydown', enterFiles(file));
    at('input').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, isComposing: true }));
    at('input').addEventListener('keydown', (event) => event.preventDefault());
    at('input').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    expect(file).not.toHaveBeenCalled();
  });
});
