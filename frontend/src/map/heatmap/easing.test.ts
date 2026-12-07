import { expect, test } from 'vitest';
import { tokens } from '../../design/tokens';
import { cubicBezier } from './easing';

test('linear is the identity and the ends are exact', () => {
  const linear = cubicBezier('cubic-bezier(0, 0, 1, 1)');
  for (const t of [0, 0.1, 0.5, 0.9, 1]) expect(linear(t)).toBeCloseTo(t, 6);
  expect(linear(-1)).toBe(0);
  expect(linear(2)).toBe(1);
});

test('matches the browser for CSS ease', () => {
  // CSS `ease` at t = 0.5, the value browsers compute for it.
  expect(cubicBezier('cubic-bezier(0.25, 0.1, 0.25, 1)')(0.5)).toBeCloseTo(0.8024, 3);
});

test('the standard motion token decelerates and never goes back', () => {
  const ease = cubicBezier(tokens.easing.standard);
  const samples = Array.from({ length: 101 }, (_, k) => ease(k / 100));
  expect(samples[50]).toBeGreaterThan(0.5);
  for (let k = 1; k < samples.length; k++)
    expect(samples[k]).toBeGreaterThanOrEqual(samples[k - 1] ?? 0);
});

test.each([
  'ease-in',
  'cubic-bezier(0.2, 0, 0)',
  'cubic-bezier(1.2, 0, 0, 1)',
  'cubic-bezier(a, 0, 0, 1)',
])('rejects %s', (css) => expect(() => cubicBezier(css)).toThrow(/cubic-bezier/));
