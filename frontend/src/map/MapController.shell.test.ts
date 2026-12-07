import type { StyleSpecification } from 'maplibre-gl';
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';
import { READY_FALLBACK_MS } from './basemapStages';
import { MapController, STYLE_TIMEOUT_MS, type ShellMapOptions } from './MapController';

type Listener = (event?: unknown) => void;

/** The slice of MapLibre's Map that `MapController.open` drives; the test fires its events. */
class FakeMap {
  static last: FakeMap;
  readonly listeners = new Map<string, Listener[]>();
  readonly fitBounds = vi.fn();
  readonly easeTo = vi.fn();
  readonly setStyle = vi.fn<(style: unknown, options?: { transformStyle?: unknown }) => void>();
  readonly touchZoomRotate = { disableRotation: vi.fn() };
  readonly keyboard = { disableRotation: vi.fn() };
  readonly container = document.createElement('div');

  constructor() {
    FakeMap.last = this;
  }

  on(type: string, listener: Listener) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }

  once(type: string, listener: Listener) {
    const wrapped: Listener = (event) => {
      this.off(type, wrapped);
      listener(event);
    };
    this.on(type, wrapped);
  }

  off(type: string, listener: Listener) {
    this.listeners.set(
      type,
      (this.listeners.get(type) ?? []).filter((l) => l !== listener),
    );
  }

  emit(type: string, event?: unknown) {
    for (const listener of this.listeners.get(type) ?? []) listener(event);
  }

  // The staged reveal: every layer exists, and each repaint draws a frame a tick later.
  getLayer = (id: string) => ({ id });
  setPaintProperty = vi.fn();
  triggerRepaint = () => setTimeout(() => this.emit('render'), 16);
  getLayersOrder = () => [];
  getContainer = () => this.container;
  getCanvasContainer = () => this.container;
  addControl = vi.fn();
  remove = vi.fn();

  /** The basemap style arrives: MapLibre runs `transformStyle`, then fires `style.load`. */
  arrive(style: StyleSpecification) {
    const options = this.setStyle.mock.lastCall?.[1] as
      { transformStyle?: (previous: unknown, next: StyleSpecification) => unknown } | undefined;
    options?.transformStyle?.(undefined, style);
    this.emit('style.load');
  }
}

vi.mock('./loadMapLibre', () => ({
  loadMapLibre: () =>
    Promise.resolve({
      Map: FakeMap,
      NavigationControl: class {},
    } as unknown as typeof import('maplibre-gl')),
}));

const POSITRON: StyleSpecification = {
  version: 8,
  sources: {},
  layers: [
    { id: 'road', type: 'line', source: 's', paint: {} },
    { id: 'city', type: 'symbol', source: 's' },
  ] as StyleSpecification['layers'],
};

function shellOptions(): ShellMapOptions {
  return {
    container: document.createElement('div'),
    inset: { top: 0, left: 0 },
    onReady: vi.fn(),
    onBasemapUnavailable: vi.fn(),
    onBasemapRestored: vi.fn(),
  };
}

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: false, media: query }));
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('the loading cover (QA r3 #2)', () => {
  test('falls back without load: a hung tile holds load back, and the cover still fades', async () => {
    const options = shellOptions();
    await MapController.open(options);
    const map = FakeMap.last;
    map.arrive(POSITRON); // the style loads; its tiles never do, so `load` never fires

    await vi.advanceTimersByTimeAsync(STYLE_TIMEOUT_MS - 1);
    expect(options.onReady).not.toHaveBeenCalled();
    // Then the staged reveal runs on what has drawn (three stages and the frame after), and
    // with no `idle` either, READY_FALLBACK_MS later the cover fades.
    await vi.advanceTimersByTimeAsync(1 + 4 * 16 + READY_FALLBACK_MS);
    expect(options.onReady).toHaveBeenCalledOnce();
    // The reveal brought the lines and labels back.
    expect(map.setPaintProperty.mock.calls.map(([id, name]) => `${id} ${name}`)).toEqual([
      'road line-opacity',
      'city text-opacity',
      'city icon-opacity',
    ]);

    map.emit('load'); // the tile arrives after all
    map.emit('idle');
    await vi.advanceTimersByTimeAsync(STYLE_TIMEOUT_MS);
    expect(options.onReady).toHaveBeenCalledOnce();
    expect(options.onBasemapUnavailable).not.toHaveBeenCalled();
  });

  test('with load and idle on time, the cover fades without waiting for either fallback', async () => {
    const options = shellOptions();
    await MapController.open(options);
    const map = FakeMap.last;
    map.arrive(POSITRON);
    map.emit('load');
    await vi.advanceTimersByTimeAsync(4 * 16);
    expect(options.onReady).not.toHaveBeenCalled();
    map.emit('idle');
    expect(options.onReady).toHaveBeenCalledOnce();
  });

  test('a map destroyed while it waits does nothing when the fallback fires', async () => {
    const options = shellOptions();
    const controller = await MapController.open(options);
    FakeMap.last.arrive(POSITRON);
    controller.destroy();
    await vi.advanceTimersByTimeAsync(STYLE_TIMEOUT_MS + READY_FALLBACK_MS);
    expect(FakeMap.last.setPaintProperty).not.toHaveBeenCalled();
    expect(options.onReady).not.toHaveBeenCalled();
  });
});
