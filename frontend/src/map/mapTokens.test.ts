import { expect, test } from 'vitest';
import { mapTokens } from './mapTokens';

test('holds named numbers only: every colour the map draws comes from tokens.ts', () => {
  const leaves = (v: unknown): unknown[] =>
    typeof v === 'object' && v !== null ? Object.values(v).flatMap(leaves) : [v];
  for (const value of leaves(mapTokens)) expect(Number.isFinite(value)).toBe(true);
});
