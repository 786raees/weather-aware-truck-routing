import type { Map as MapLibreMap } from 'maplibre-gl';

/**
 * The basemap's first label layer: layers added before it draw above every fill and road
 * but under the place names, so town names stay readable through them.
 */
export function firstSymbolLayer(map: MapLibreMap): string | undefined {
  return map.getLayersOrder().find((id) => map.getLayer(id)?.type === 'symbol');
}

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

const WARM_UP_ID = 'warm-up-dashed-line';

/** True when the style still draws a dashed line layer after `undashSolidLines`. */
function hasDashedLines(map: MapLibreMap): boolean {
  return map
    .getLayersOrder()
    .some(
      (id) =>
        map.getLayer(id)?.type === 'line' &&
        map.getPaintProperty(id, 'line-dasharray') !== undefined,
    );
}

/**
 * Compiles MapLibre's dashed-line shader while the map loads, so the first zoom-in does
 * not. MapLibre links it the first time a dashed layer is drawn: positron's county
 * boundaries from zoom 8 and its rail from zoom 13, a 55–80 ms main-thread task in the
 * middle of the zoom. Their paint is constant or zoom-only, so all of them share one shader
 * program, which one transparent dashed line across the view compiles. Resolves once that
 * frame is drawn and the warm-up line is gone.
 */
export async function warmDashedLines(map: MapLibreMap): Promise<void> {
  if (!hasDashedLines(map)) return;
  const view = map.getBounds();
  const lat = view.getCenter().lat;
  map.addSource(WARM_UP_ID, {
    type: 'geojson',
    data: {
      type: 'Feature',
      properties: {},
      geometry: {
        type: 'LineString',
        coordinates: [
          [view.getWest(), lat],
          [view.getEast(), lat],
        ],
      },
    },
  });
  map.addLayer({
    id: WARM_UP_ID,
    type: 'line',
    source: WARM_UP_ID,
    paint: { 'line-color': 'transparent', 'line-dasharray': [1, 1] },
  });
  await new Promise<void>((resolve) => map.once('idle', () => resolve()));
  map.removeLayer(WARM_UP_ID);
  map.removeSource(WARM_UP_ID);
}
