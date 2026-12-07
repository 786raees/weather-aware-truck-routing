import type { LayerSpecification, StyleSpecification } from 'maplibre-gl';
import { tokens } from './tokens';

/** The contiguous United States, `[west, south, east, north]`: the S1 view (PRD 4.1). */
export const US_BOUNDS: [number, number, number, number] = [-124.8, 24.4, -66.9, 49.4];

const { map } = tokens;
const STRONG_PLACES = /^label_(city|state|country|town)/;

/** Paint values that move a Positron layer onto the token neutrals, or none to keep it. */
function overrides(layer: LayerSpecification): Record<string, string> | undefined {
  const sourceLayer = 'source-layer' in layer ? layer['source-layer'] : undefined;
  switch (layer.type) {
    case 'background':
      return { 'background-color': map.land };
    case 'fill':
      if (sourceLayer === 'water') return { 'fill-color': map.water };
      if (sourceLayer === 'building') {
        return { 'fill-color': map.landAlt, 'fill-outline-color': map.landAlt };
      }
      if (sourceLayer === 'park' || sourceLayer === 'landcover' || sourceLayer === 'landuse') {
        return { 'fill-color': map.landAlt };
      }
      return { 'fill-color': map.land };
    case 'line':
      if (sourceLayer === 'waterway') return { 'line-color': map.water };
      if (sourceLayer === 'boundary') return { 'line-color': map.boundary };
      // Casings and the low-zoom "subtle" lines are what shows a highway on near-white land.
      if (/casing|subtle/.test(layer.id)) return { 'line-color': map.roadCasing };
      if (/minor|path|rail|taxiway/.test(layer.id)) return { 'line-color': map.roadMinor };
      return { 'line-color': map.road };
    case 'symbol':
      return {
        'text-color': STRONG_PLACES.test(layer.id) ? map.labelStrong : map.label,
        'text-halo-color': map.labelHalo,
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
    layers: [{ id: 'background', type: 'background', paint: { 'background-color': map.land } }],
  };
}
