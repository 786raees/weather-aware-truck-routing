import { expect, test } from 'vitest';
import { haversineMi } from './geo';

test('Dallas to Denver matches the backend haversine_mi (662.3957 mi)', () => {
  const miles = haversineMi(
    { lat: 32.7762719, lon: -96.7968559 },
    { lat: 39.7392364, lon: -104.984862 },
  );
  expect(miles).toBeCloseTo(662.3957, 3);
});

test('0.4 mi north is 0.4 mi', () => {
  const north = 0.4 / 69.09; // miles per degree of latitude
  expect(haversineMi({ lat: 32.7, lon: -96.8 }, { lat: 32.7 + north, lon: -96.8 })).toBeCloseTo(
    0.4,
    2,
  );
});
