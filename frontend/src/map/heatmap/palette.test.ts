import { describe, expect, test } from 'vitest';
import { tokens } from '../../design/tokens';
import { mapTokens } from '../mapTokens';
import { paletteFromTokens, parseHexColor } from './palette';

// Colour literals live only in tokens.ts (rule.md §9), so the parser's inputs are built here.
const hex = (digits: string): string => `#${digits}`;

describe('parseHexColor', () => {
  test.each([
    ['000', [0, 0, 0, 255]],
    ['fA0', [255, 170, 0, 255]],
    ['123456', [0x12, 0x34, 0x56, 255]],
    ['12345678', [0x12, 0x34, 0x56, 0x78]],
  ])('#%s', (digits, bytes) => expect(parseHexColor(hex(digits))).toEqual(bytes));

  test.each(['', '12', '12345', 'ggg'].map(hex).concat(['123456', 'red']))('rejects %j', (text) => {
    expect(() => parseHexColor(text)).toThrow(/not a hex colour token/);
  });
});

describe('paletteFromTokens', () => {
  test('lays the risk tokens out in level-code order, UNKNOWN last, with their opacity', () => {
    const order = ['low', 'moderate', 'high', 'severe', 'noTravel', 'unknown'] as const;
    const expected = order.flatMap((level) => {
      const digits = tokens.risk[level].slice(1);
      return [0, 2, 4]
        .map((k) => parseInt(digits.slice(k, k + 2), 16))
        .concat(Math.round(255 * mapTokens.heatOpacity[level]));
    });
    expect(Array.from(paletteFromTokens())).toEqual(expected);
  });

  test('follows a token change', () => {
    const risk = { ...tokens.risk, unknown: hex('010203') };
    expect(Array.from(paletteFromTokens(risk).subarray(20))).toEqual([1, 2, 3, 158]);
  });

  test('worse levels are more opaque', () => {
    const alpha = Array.from(paletteFromTokens()).filter((_, k) => k % 4 === 3);
    expect(alpha).toEqual([179, 189, 199, 209, 230, 158]);
  });
});
