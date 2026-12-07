import { expect, test } from 'vitest';
import { sampleHeatmap } from '../heatmap/lattice';
import { decodeHeatmap } from '../heatmap/pack';
import { fixtures, NODES } from '../heatmap/testing';
import type { HeatmapInput, HeatVariable } from '../heatmap/types';
import { movingStorm, stormLevel } from './moving';

const RATON = { lat: 37.0, lon: -104.5 };
const OKC = { lat: 35.5, lon: -97.5 };

test.each([
  [0.1, 4],
  [0.6, 3],
  [1.2, 2],
  [1.7, 1],
  [2.1, 0],
  [7, 0],
])('%f° from the storm is level %i', (distance, level) => {
  // At +10 h the storm is at 104°W.
  expect(stormLevel(-104 + distance, 10)).toBe(level);
  expect(stormLevel(-104 - distance, 10)).toBe(level);
});

const moving = movingStorm({ heatmap: fixtures.reference }) as { heatmap: HeatmapInput };
const decoded = decodeHeatmap(moving.heatmap);
const at = (node: { lat: number; lon: number }, hour: number, variable: HeatVariable = 'overall') =>
  sampleHeatmap(decoded, node.lat, node.lon, hour, variable);

test('the storm crosses the corridor: No Travel at Raton at +7 h, at Oklahoma City at +42 h', () => {
  expect([at(RATON, 7, 'wind')?.level, at(OKC, 7, 'wind')?.level]).toEqual([4, 0]);
  expect([at(RATON, 42, 'wind')?.level, at(OKC, 42, 'wind')?.level]).toEqual([0, 4]);
  expect([at(RATON, 7)?.level, at(OKC, 42)?.level]).toEqual([4, 4]);
  expect(at(RATON, 7)?.windMph).toBe(56); // wind values match the level
});

test('overall is the worst of wind, rain and snow, and UNKNOWN stays UNKNOWN', () => {
  // PASSING_SNOW is High from +6 h; the storm is far east of it by +40 h.
  expect(at(NODES.snow, 10, 'snow')?.level).toBe(2);
  expect(at(NODES.snow, 10)?.level).toBeGreaterThanOrEqual(2);
  expect(at(NODES.gap, 20)?.level).toBe(5);
});

test('the reference fixture itself is left as it was', () => {
  expect(moving.heatmap.levels).not.toBe(fixtures.reference.levels);
  const reference = decodeHeatmap(fixtures.reference);
  expect(sampleHeatmap(reference, RATON.lat, RATON.lon, 7, 'overall')?.level).not.toBe(4);
});
