import { expect, test } from 'vitest';
import { parseFixture } from './fixture';

const fixture = (basis?: unknown) => ({
  routes: {
    routes: [
      {
        coordinates: [
          [-97, 33],
          [-104, 39],
        ],
      },
    ],
  },
  ...(basis === undefined ? {} : { assessments: { basis } }),
  heatmap: {
    lattice: { lat0: 24, lon0: -125, step_deg: 0.5, i_min: 0, j_min: 0, rows: 1, cols: 1 },
    nodes: '',
    levels: '',
    values: '',
    hours: [{ offset_h: 0, slot_start: '2026-12-08T14:00:00+00:00' }],
    corridor: { type: 'MultiPolygon', coordinates: [] },
    coverage: { nodes: 0, unknown_nodes: 0, partial: false, retry_after_s: null },
  },
});

test('the trip comes from the assessments basis', () => {
  const { trip } = parseFixture(
    fixture({ departure_at: '2026-12-08T08:00:00-06:00', timezone: 'America/Chicago' }),
  );
  expect(trip).toEqual({ departureAt: '2026-12-08T08:00:00-06:00', timeZone: 'America/Chicago' });
});

test.each([undefined, { departure_at: 'soon', timezone: 'Mars/Olympus' }, { timezone: 7 }])(
  'without a usable basis (%j) the trip starts at the first forecast hour, in UTC',
  (basis) => {
    expect(parseFixture(fixture(basis)).trip).toEqual({
      departureAt: '2026-12-08T14:00:00+00:00',
      timeZone: 'UTC',
    });
  },
);

test('a JSON that is not a heatmap fixture is refused', () => {
  expect(() => parseFixture({ heatmap: {} })).toThrow(/not a heatmap fixture/);
});
