import type { LayerSpecification, StyleSpecification } from 'maplibre-gl';

/** The slice of MapLibre's `Map` the reveal needs, so tests can pass a fake. */
export interface StagedMap {
  getLayer(id: string): unknown;
  setPaintProperty(layerId: string, name: string, value: unknown): unknown;
  once(type: 'render' | 'idle' | 'load', listener: () => void): unknown;
  triggerRepaint(): void;
}

/**
 * Held back in this order, one frame apart. MapLibre skips drawing these at a constant opacity
 * of 0 (`draw_line.ts`, `draw_symbol.ts`), so it does not compile their shaders yet either.
 */
const STAGES = [
  { type: 'line', property: 'line-opacity' },
  { type: 'symbol', property: 'text-opacity' },
  { type: 'symbol', property: 'icon-opacity' },
] as const;

const paintValue = (layer: LayerSpecification, property: string): unknown =>
  'paint' in layer && layer.paint ? (layer.paint as Record<string, unknown>)[property] : undefined;

/**
 * Splits the basemap's first full frame into one task per shader group. MapLibre compiles a
 * shader on the first frame that draws it. On an integrated GPU the line, text and icon
 * programs take 60–200 ms each, so compiling them with the fills made one task of about 500 ms
 * that blocked input. The style loads with lines and labels transparent; `reveal`, called once
 * the basemap has drawn, brings back lines, then label text, then icons, one frame apart, so
 * each compile is its own task. They appear within a few frames, under the loading notice;
 * `done` runs after the frame that drew the last stage, so what follows starts on light frames.
 */
export function stageBasemap(style: StyleSpecification): {
  style: StyleSpecification;
  reveal: (map: StagedMap, done?: () => void) => void;
} {
  const held = (layer: LayerSpecification) => STAGES.filter((s) => s.type === layer.type);
  const hidden: StyleSpecification = {
    ...style,
    layers: style.layers.map((layer) => {
      const stages = held(layer);
      if (stages.length === 0) return layer;
      const zeroed = Object.fromEntries(stages.map((s) => [s.property, 0]));
      return { ...layer, paint: { ...('paint' in layer ? layer.paint : {}), ...zeroed } };
    }) as LayerSpecification[],
  };

  const reveal = (map: StagedMap, index: number, done: () => void): void => {
    const stage = STAGES[index];
    if (!stage) {
      done();
      return;
    }
    for (const layer of style.layers) {
      // Skips layers the blank fallback style replaced; undefined restores MapLibre's default.
      if (layer.type === stage.type && map.getLayer(layer.id)) {
        map.setPaintProperty(layer.id, stage.property, paintValue(layer, stage.property));
      }
    }
    map.once('render', () => reveal(map, index + 1, done));
    // A stage that changed nothing (the blank fallback) would not draw a frame by itself.
    map.triggerRepaint();
  };

  return { style: hidden, reveal: (map, done = () => undefined) => reveal(map, 0, done) };
}

/** Longest wait for the map to go idle after the reveal before the loading cover fades anyway. */
export const READY_FALLBACK_MS = 1500;

/**
 * Calls `fn` once: on the map's next `type` event, or after `ms`, whichever is first. A drag
 * during load or a tile that never arrives delays `idle` and `load` indefinitely.
 */
export function onceOrAfter(
  map: Pick<StagedMap, 'once'>,
  type: 'idle' | 'load',
  ms: number,
  fn: () => void,
): void {
  let called = false;
  const once = () => {
    if (called) return;
    called = true;
    clearTimeout(timer);
    fn();
  };
  const timer = setTimeout(once, ms);
  map.once(type, once);
}
