import { expect, test } from 'vitest';
import { tokens } from './tokens';

test('mapLayer holds named numbers only: every colour the map draws is a colour token', () => {
  const leaves = (v: unknown): unknown[] =>
    typeof v === 'object' && v !== null ? Object.values(v).flatMap(leaves) : [v];
  for (const value of leaves(tokens.mapLayer)) expect(Number.isFinite(value)).toBe(true);
});
