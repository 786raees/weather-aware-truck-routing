import type { LayerSpecification, Map as MapLibreMap, StyleSpecification } from 'maplibre-gl';
import { tokens } from '../design/tokens';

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

/**
 * `undashSolidLines` for a style not yet loaded: the same rule applied to the JSON, as part of
 * `transformStyle`. On a loaded map each reset is a paint change MapLibre redoes work for
 * during start-up; here the layers are simply created without it.
 */
export function undashStyle(style: StyleSpecification): StyleSpecification {
  return {
    ...style,
    layers: style.layers.map((layer) => {
      if (layer.type !== 'line' || !isSolidDash(layer.paint?.['line-dasharray'])) return layer;
      const paint = { ...layer.paint };
      delete paint['line-dasharray'];
      return { ...layer, paint };
    }),
  };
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
  // A style swapped in meanwhile (the shell's blank fallback) has dropped them already.
  if (map.getLayer(WARM_UP_ID)) map.removeLayer(WARM_UP_ID);
  if (map.getSource(WARM_UP_ID)) map.removeSource(WARM_UP_ID);
}

/** The contiguous United States, `[west, south, east, north]`: the S1 view (PRD 4.1). */
export const US_BOUNDS: [number, number, number, number] = [-124.8, 24.4, -66.9, 49.4];

const colour = tokens.map;
const STRONG_PLACES = /^label_(city|state|country|town)/;

/** Paint values that move a Positron layer onto the token neutrals, or none to keep it. */
function overrides(layer: LayerSpecification): Record<string, string> | undefined {
  const sourceLayer = 'source-layer' in layer ? layer['source-layer'] : undefined;
  switch (layer.type) {
    case 'background':
      return { 'background-color': colour.land };
    case 'fill':
      if (sourceLayer === 'water') return { 'fill-color': colour.water };
      if (sourceLayer === 'building') {
        return { 'fill-color': colour.landAlt, 'fill-outline-color': colour.landAlt };
      }
      if (sourceLayer === 'park' || sourceLayer === 'landcover' || sourceLayer === 'landuse') {
        return { 'fill-color': colour.landAlt };
      }
      return { 'fill-color': colour.land };
    case 'line':
      if (sourceLayer === 'waterway') return { 'line-color': colour.water };
      if (sourceLayer === 'boundary') return { 'line-color': colour.boundary };
      // Casings and the low-zoom "subtle" lines are what shows a highway on near-white land.
      if (/casing|subtle/.test(layer.id)) return { 'line-color': colour.roadCasing };
      if (/minor|path|rail|taxiway/.test(layer.id)) return { 'line-color': colour.roadMinor };
      return { 'line-color': colour.road };
    case 'symbol':
      return {
        'text-color': STRONG_PLACES.test(layer.id) ? colour.labelStrong : colour.label,
        'text-halo-color': colour.labelHalo,
      };
    default:
      return undefined;
  }
}

/**
 * Layers that start at a higher zoom than in Positron. Dashed lines need their own shader
 * (MapLibre's line SDF program, about 130 ms to compile on an integrated GPU), and the only
 * dashed layer at overview zoom has no features in the US view: S1 renders pixel-identical
 * without it at 360 to 1920 px. It still draws once the map is zoomed in.
 */
const MIN_ZOOM: Readonly<Record<string, number>> = { boundary_disputed: 5 };

/**
 * Desaturates the Positron basemap to the token neutrals so risk stays the only saturated
 * colour on screen (PRD 4.4). Used as MapLibre's `transformStyle`, so it runs once per style
 * load, never per frame.
 */
export function muteBasemap(style: StyleSpecification): StyleSpecification {
  return {
    ...style,
    layers: style.layers.map((layer) => {
      const paint = overrides(layer);
      const minzoom = MIN_ZOOM[layer.id];
      if (!paint && minzoom === undefined) return layer;
      return {
        ...layer,
        ...(paint ? { paint: { ...layer.paint, ...paint } } : {}),
        ...(minzoom === undefined ? {} : { minzoom: Math.max(layer.minzoom ?? 0, minzoom) }),
      };
    }) as LayerSpecification[],
  };
}

/** A plain land-coloured style for when the basemap style cannot load (risk R4). */
export function blankStyle(): StyleSpecification {
  return {
    version: 8,
    sources: {},
    layers: [{ id: 'background', type: 'background', paint: { 'background-color': colour.land } }],
  };
}
