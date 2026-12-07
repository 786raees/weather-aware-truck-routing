import { expect, test } from 'vitest';
import { decodeHeatmap } from '../src/map/heatmap/pack.ts';
import { syntheticHeatmap } from './perf-slider.mjs';

test('the perf fixture is a valid 450-node heatmap with every level and UNKNOWN', () => {
  const fixture = syntheticHeatmap();
  const decoded = decodeHeatmap(fixture.heatmap);
  expect(decoded.nodeCount).toBe(450);
  expect(decoded.hourCount).toBe(49);
  expect(new Set(decoded.levels)).toEqual(new Set([0, 1, 2, 3, 4, 5]));
  expect(decoded.indices.length).toBe(6); // one rectangle, two triangles
});
