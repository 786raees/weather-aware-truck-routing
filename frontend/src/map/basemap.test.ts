import type { Map as MapLibreMap } from 'maplibre-gl';
import { expect, test, vi } from 'vitest';
import { isSolidDash, undashSolidLines } from './basemap';

test.each([
  [[2, 0], true],
  [[1, 0, 3, 0], true],
  [[2, 1], false],
  [[1, 0, 3, 2], false],
  [[2], false],
  [[], false],
  [['literal', [2, 0]], false],
  [undefined, false],
  ['2,0', false],
])('isSolidDash(%j) is %s', (value, solid) => expect(isSolidDash(value)).toBe(solid));

test('only solid dash patterns on line layers are reset', () => {
  const layers: Record<string, { type: string; dash?: unknown }> = {
    casing: { type: 'line', dash: [2, 0] },
    border: { type: 'line', dash: [2, 2] },
    plain: { type: 'line' },
    water: { type: 'fill' },
  };
  const setPaintProperty = vi.fn();
  const map = {
    getLayersOrder: () => Object.keys(layers),
    getLayer: (id: string) => layers[id],
    getPaintProperty: (id: string) => layers[id]?.dash,
    setPaintProperty,
  } as unknown as MapLibreMap;
  undashSolidLines(map);
  expect(setPaintProperty.mock.calls).toEqual([['casing', 'line-dasharray', undefined]]);
});
