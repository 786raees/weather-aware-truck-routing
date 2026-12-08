import { expect, test } from 'vitest';
import { ApiErrorSchema, PlacesResponseSchema } from './schemas';

const denver = {
  id: 'geoapify:1',
  label: 'Denver, CO, USA',
  name: 'Denver',
  region: 'CO',
  lat: 39.74,
  lon: -104.98,
  timezone: 'America/Denver',
};
const ok = (place: object) => PlacesResponseSchema.safeParse({ results: [place] }).success;

test('a /places answer parses, without keys it does not know', () => {
  expect(PlacesResponseSchema.parse({ results: [{ ...denver, extra: 1 }] })).toEqual({
    results: [denver],
  });
  expect(ok({ ...denver, lat: 90, lon: -180 })).toBe(true);
});

test('out-of-range coordinates, an unknown time zone, a missing field or a wrong type are rejected', () => {
  expect(ok({ ...denver, lat: 90.001 })).toBe(false);
  expect(ok({ ...denver, lat: -90.001 })).toBe(false);
  expect(ok({ ...denver, lon: 180.001 })).toBe(false);
  expect(ok({ ...denver, lon: -180.001 })).toBe(false);
  expect(ok({ ...denver, timezone: '' })).toBe(false);
  expect(ok({ ...denver, timezone: 'Mars/Olympus_Mons' })).toBe(false); // the form could not format it
  expect(ok({ ...denver, label: undefined })).toBe(false);
  expect(ok({ ...denver, lat: '39.74' })).toBe(false);
  expect(PlacesResponseSchema.safeParse({}).success).toBe(false);
});

test('the error shape parses only with a code and a message', () => {
  expect(ApiErrorSchema.safeParse({ error: { code: 'x', message: 'y' } }).success).toBe(true);
  expect(ApiErrorSchema.safeParse({ error: { code: 'x' } }).success).toBe(false);
});
