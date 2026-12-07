import type { Map as MapLibreMap } from 'maplibre-gl';

/** True for a literal dash pattern whose gaps are all zero: it draws a solid line. */
export function isSolidDash(value: unknown): boolean {
  return (
    Array.isArray(value) &&
    value.length >= 2 &&
    value.every((n) => typeof n === 'number') &&
    value.every((n, k) => k % 2 === 0 || n === 0)
  );
}

/**
 * Draws solid "dashed" basemap lines as plain lines. MapLibre compiles its dashed-line
 * shader the first time a zoom band shows such a layer (positron's motorway casing,
 * `[2, 0]`, from zoom 6): about 60 ms on an integrated GPU, a long task in the middle of a
 * zoom (rule.md §10). A plain line looks the same and uses a shader already compiled.
 */
export function undashSolidLines(map: MapLibreMap): void {
  for (const id of map.getLayersOrder()) {
    if (
      map.getLayer(id)?.type === 'line' &&
      isSolidDash(map.getPaintProperty(id, 'line-dasharray'))
    ) {
      map.setPaintProperty(id, 'line-dasharray', undefined);
    }
  }
}
