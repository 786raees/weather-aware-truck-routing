import { expect, test } from 'vitest';
import { limits } from './limits';

test('the generated limits are whole, positive and consistent', () => {
  const whole = [
    limits.load_min_lb,
    limits.load_max_lb,
    limits.default_interval_mi,
    limits.departure_earliest_s,
    limits.departure_latest_s,
    limits.place_query_min_chars,
    limits.place_query_max_chars,
    ...limits.intervals_mi,
  ];
  for (const value of whole) expect(Number.isInteger(value) && value >= 0).toBe(true);
  expect(limits.load_max_lb).toBeGreaterThan(limits.load_min_lb);
  expect(limits.intervals_mi.length).toBeGreaterThan(0);
  expect(limits.intervals_mi).toContain(limits.default_interval_mi);
  expect(limits.same_place_mi).toBeGreaterThan(0);
  expect(limits.departure_latest_s).toBeGreaterThan(0);
  expect(limits.place_query_max_chars).toBeGreaterThanOrEqual(limits.place_query_min_chars);
});
