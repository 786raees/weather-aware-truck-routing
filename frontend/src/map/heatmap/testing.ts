// Test helpers: the committed API fixtures (written by the backend's export_api_fixtures).
import longTrip from '../../test/fixtures/api/long_trip.json?raw';
import reference from '../../test/fixtures/api/reference.json?raw';
import withheld from '../../test/fixtures/api/withheld.json?raw';
import type { HeatmapInput } from './types';

const heatmapOf = (raw: string): HeatmapInput =>
  (JSON.parse(raw) as { heatmap: HeatmapInput }).heatmap;

export const fixtures = {
  reference: heatmapOf(reference),
  longTrip: heatmapOf(longTrip),
  withheld: heatmapOf(withheld),
};

/** Scenario nodes in the reference fixture (backend tests/api/scenarios.py). */
export const NODES = {
  /** CANADIAN_RIVER_WIND: 47.2 mph (gust 61.4) at every hour; No Travel with 42,000 lb. */
  gusty: { lat: 35.5, lon: -101.5 },
  /** PASSING_SNOW: 1.2 in/hr (High) from departure + 6 h to + 17 h, none before or after. */
  snow: { lat: 36.5, lon: -102.0 },
  /** BOISE_CITY_GAP: no forecast at any hour, UNKNOWN in every layer. */
  gap: { lat: 37.0, lon: -102.5 },
} as const;
