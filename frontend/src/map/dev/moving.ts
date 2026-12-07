import { decodeBase64, readUint16LE } from '../heatmap/base64';
import { UNKNOWN_LEVEL } from '../heatmap/types';

/** A storm band moving east 0.2° of longitude an hour from 106°W (design review r1). */
export const STORM = { startLon: -106, degPerHour: 0.2 } as const;

const NO_TRAVEL = 4;
const LEVEL_BAND_DEG = 0.5;
const WIND_SCALE = 10; // Int16 values are 0.1 mph (ARCHITECTURE §3.5)

/** Wind level at a longitude and hour: No Travel within 0.5° of the storm's centre line,
 * one level less for each further 0.5°, Low from 2° out. */
export function stormLevel(lon: number, hour: number): number {
  const distance = Math.abs(lon - (STORM.startLon + STORM.degPerHour * hour));
  return Math.max(0, NO_TRAVEL - Math.floor(distance / LEVEL_BAND_DEG));
}

function encodeBase64(bytes: Uint8Array): string {
  let binary = '';
  for (const byte of bytes) binary += String.fromCharCode(byte);
  return btoa(binary);
}

interface FixtureJson {
  heatmap: {
    lattice: { lon0: number; step_deg: number; j_min: number; cols: number };
    nodes: string;
    hours: unknown[];
    levels: string;
    values: string;
  };
}

/**
 * The `moving` dev fixture, made from `reference`: each node's wind level follows the storm
 * band, with wind and gust values to match, and its overall level is the worst of wind, rain
 * and snow, so the slider and the cross-fade have weather to show. Rain, snow, UNKNOWN hours,
 * the corridor and the routes stay as they are.
 */
export function movingStorm(reference: unknown): unknown {
  const fixture = structuredClone(reference) as FixtureJson;
  const { heatmap } = fixture;
  const { lattice } = heatmap;
  const nodes = readUint16LE(decodeBase64(heatmap.nodes));
  const levels = decodeBase64(heatmap.levels);
  const values = decodeBase64(heatmap.values);
  const view = new DataView(values.buffer, values.byteOffset, values.byteLength);
  const [n, hours] = [nodes.length, heatmap.hours.length];
  const at = (layer: number, hour: number, node: number) => (layer * hours + hour) * n + node;
  for (let hour = 0; hour < hours; hour++) {
    for (let node = 0; node < n; node++) {
      const col = (nodes[node] ?? 0) % lattice.cols;
      const lon = lattice.lon0 + (lattice.j_min + col) * lattice.step_deg;
      const [overall, , rain = 0, snow = 0] = [0, 1, 2, 3].map((l) => levels[at(l, hour, node)]);
      if (overall === UNKNOWN_LEVEL) continue; // no forecast stays no forecast
      const wind = stormLevel(lon, hour);
      levels[at(1, hour, node)] = wind;
      levels[at(0, hour, node)] = Math.max(wind, rain, snow);
      const mph = 8 + 12 * wind;
      view.setInt16(2 * at(0, hour, node), mph * WIND_SCALE, true);
      view.setInt16(2 * at(1, hour, node), Math.round(mph * 1.4 * WIND_SCALE), true);
    }
  }
  heatmap.levels = encodeBase64(levels);
  heatmap.values = encodeBase64(values);
  return fixture;
}
