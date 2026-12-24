import { describe, expect, it } from 'vitest';
import { hueOf, initials } from './peopleFace.js';

describe('what stands for a card with no picture', () => {
  it('takes the letters of the name, whatever it is written in', () => {
    expect(['Radko Vesh', 'Tarn Freight Group', '@quiet_lantern', '41st Brigade', 'the Harbour', 'Oleg', '', null, 'Марко Лин'].map(initials))
      .toEqual(['RV', 'TG', 'QL', '41', 'H', 'O', '', '', 'МЛ']);
  });
  it('gives a name one colour, always the same', () => {
    expect(hueOf('Radko Vesh')).toBe(hueOf('Radko Vesh'));
    expect(hueOf('Radko Vesh')).not.toBe(hueOf('Ilse Corin'));
  });
});
