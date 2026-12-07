import type { LayerSpecification, StyleSpecification } from 'maplibre-gl';
import { afterEach, describe, expect, test, vi } from 'vitest';
import { onceOrAfter, READY_FALLBACK_MS, stageBasemap, type StagedMap } from './basemapStages';

const layer = (spec: object): LayerSpecification => spec as LayerSpecification;

const style: StyleSpecification = {
  version: 8,
  sources: {},
  layers: [
    layer({ id: 'land', type: 'background', paint: { 'background-color': 'white' } }),
    layer({ id: 'water', type: 'fill', source: 's', paint: { 'fill-color': 'blue' } }),
    layer({
      id: 'border',
      type: 'line',
      source: 's',
      paint: { 'line-opacity': ['interpolate', ['linear'], ['zoom'], 0, 0.4, 4, 1] },
    }),
    layer({ id: 'city', type: 'symbol', source: 's', paint: { 'text-color': 'black' } }),
  ],
};

const paintOf = (s: StyleSpecification, id: string): Record<string, unknown> => {
  const found = s.layers.find((l) => l.id === id);
  return (found && 'paint' in found ? found.paint : undefined) ?? {};
};

/** A map that records paint calls and lets the test fire `render` frames. */
function fakeMap(missing: readonly string[] = []) {
  const calls: [string, string, unknown][] = [];
  let onRender: (() => void) | undefined;
  const map: StagedMap = {
    getLayer: (id) => (missing.includes(id) ? undefined : { id }),
    setPaintProperty: (id, name, value) => calls.push([id, name, value]),
    once: (_type, listener) => {
      onRender = listener;
    },
    triggerRepaint: () => undefined,
  };
  const frame = () => {
    const next = onRender;
    onRender = undefined;
    next?.();
  };
  return { map, calls, frame, pending: () => onRender !== undefined };
}

test('loads lines and labels transparent, and leaves fills, background and the input alone', () => {
  const { style: hidden } = stageBasemap(style);
  expect(paintOf(hidden, 'border')['line-opacity']).toBe(0);
  expect(paintOf(hidden, 'city')).toEqual({
    'text-color': 'black',
    'text-opacity': 0,
    'icon-opacity': 0,
  });
  expect(hidden.layers[0]).toBe(style.layers[0]);
  expect(hidden.layers[1]).toBe(style.layers[1]);
  expect(paintOf(style, 'border')['line-opacity']).toEqual(expect.arrayContaining(['interpolate']));
});

test('reveals lines, then text, then icons, one frame apart, with their original values', () => {
  const { reveal } = stageBasemap(style);
  const { map, calls, frame, pending } = fakeMap();
  const done = vi.fn();

  reveal(map, done);
  expect(calls).toEqual([['border', 'line-opacity', paintOf(style, 'border')['line-opacity']]]);

  frame();
  expect(calls.at(-1)).toEqual(['city', 'text-opacity', undefined]); // undefined = default
  frame();
  expect(calls.at(-1)).toEqual(['city', 'icon-opacity', undefined]);
  expect(calls).toHaveLength(3);
  // done waits for the frame that draws the icons.
  expect(done).not.toHaveBeenCalled();
  frame();
  expect(done).toHaveBeenCalledOnce();
  expect(pending()).toBe(false);
});

test('skips layers that are no longer in the map (blank fallback style)', () => {
  const { reveal } = stageBasemap(style);
  const { map, calls, frame } = fakeMap(['border', 'city']);
  const spy = vi.spyOn(map, 'setPaintProperty');
  const repaint = vi.spyOn(map, 'triggerRepaint');
  const done = vi.fn();
  reveal(map, done);
  frame();
  frame();
  frame();
  expect(spy).not.toHaveBeenCalled();
  expect(calls).toEqual([]);
  // Nothing changed, so each stage asks for the frame it waits on, and done still runs.
  expect(repaint).toHaveBeenCalledTimes(3);
  expect(done).toHaveBeenCalledOnce();
});

describe('onceOrAfter', () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  /** A map whose `idle` the test fires by hand. */
  function idleMap() {
    let onIdle: (() => void) | undefined;
    const map = { once: (_type: string, listener: () => void) => (onIdle = listener) };
    return { map, idle: () => onIdle?.() };
  }

  test('without an idle event the cover fades at the fallback, and a late idle does nothing', () => {
    vi.useFakeTimers();
    const { map, idle } = idleMap();
    const ready = vi.fn();
    onceOrAfter(map, 'idle', READY_FALLBACK_MS, ready);

    vi.advanceTimersByTime(READY_FALLBACK_MS - 1);
    expect(ready).not.toHaveBeenCalled();
    vi.advanceTimersByTime(1);
    expect(ready).toHaveBeenCalledOnce();

    idle(); // the map settles after all
    expect(ready).toHaveBeenCalledOnce();
  });

  test('an idle before the fallback fades the cover at once, and the timer then does nothing', () => {
    vi.useFakeTimers();
    const { map, idle } = idleMap();
    const ready = vi.fn();
    onceOrAfter(map, 'idle', READY_FALLBACK_MS, ready);

    idle();
    expect(ready).toHaveBeenCalledOnce();
    vi.advanceTimersByTime(READY_FALLBACK_MS);
    expect(ready).toHaveBeenCalledOnce();
  });
});
