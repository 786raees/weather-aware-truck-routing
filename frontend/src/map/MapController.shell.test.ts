import type { StyleSpecification } from 'maplibre-gl';
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';
import { tokens } from '../design/tokens';
import { READY_FALLBACK_MS } from './basemapStages';
import {
  MapController,
  STYLE_TIMEOUT_MS,
  WARM_UP_QUIET_MS,
  type ShellMapOptions,
} from './MapController';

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
  // 'rail' is a dashed line, which the dashed-line warm-up looks for.
  getLayer = (id: string) => (id === 'rail' ? { id, type: 'line' } : { id });
  setPaintProperty = vi.fn();
  triggerRepaint = () => setTimeout(() => this.emit('render'), 16);
  getLayersOrder = () => ['rail'];
  getPaintProperty = (id: string) => (id === 'rail' ? [1, 1] : undefined);
  getBounds = () => ({ getCenter: () => ({ lat: 38 }), getWest: () => -125, getEast: () => -66 });
  addSource = vi.fn();
  addLayer = vi.fn();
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

const FIT = Number.parseFloat(tokens.space[6]);
const DURATION = Number.parseFloat(tokens.duration.base);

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
  // No reduced-motion preference, so panel moves animate for `duration.base`.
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

describe('the dashed-line warm-up', () => {
  test('waits until the map has been still for WARM_UP_QUIET_MS after the cover fades', async () => {
    const options = shellOptions();
    await MapController.open(options);
    const map = FakeMap.last;
    map.arrive(POSITRON);
    map.emit('load');
    await vi.advanceTimersByTimeAsync(4 * 16);
    map.emit('idle');
    expect(options.onReady).toHaveBeenCalledOnce();

    await vi.advanceTimersByTimeAsync(WARM_UP_QUIET_MS - 1000);
    map.emit('movestart', { originalEvent: new MouseEvent('mousedown') });
    await vi.advanceTimersByTimeAsync(5000); // a long drag: nothing links during it
    map.emit('moveend');
    await vi.advanceTimersByTimeAsync(WARM_UP_QUIET_MS - 1);
    expect(map.addLayer).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(map.addLayer).toHaveBeenCalledWith(
      expect.objectContaining({
        type: 'line',
        paint: expect.objectContaining({ 'line-dasharray': [1, 1] }),
      }),
    );
  });

  test('the shell loads the basemap without its solid dash patterns', async () => {
    await MapController.open(shellOptions());
    const map = FakeMap.last;
    const transform = (
      map.setStyle.mock.lastCall?.[1] as {
        transformStyle: (p: unknown, n: StyleSpecification) => StyleSpecification;
      }
    ).transformStyle;
    const out = transform(undefined, {
      ...POSITRON,
      layers: [{ id: 'casing', type: 'line', source: 's', paint: { 'line-dasharray': [2, 0] } }],
    } as StyleSpecification);
    expect(out.layers[0]).not.toHaveProperty(['paint', 'line-dasharray']);
  });
});

describe('setInset (QA r3 #3)', () => {
  const padding = (call: unknown[] | undefined) =>
    (call?.[1] as { padding: Record<string, number> } | undefined)?.padding;

  const width = (map: FakeMap, px: number) =>
    Object.defineProperty(map.container, 'clientWidth', { value: px, configurable: true });

  test('refits the US beside the tablet panel until the user moves the map', async () => {
    const controller = await MapController.open(shellOptions());
    const map = FakeMap.last;
    width(map, 1024); // a 620 px strip beside the panel
    expect(map.fitBounds).toHaveBeenCalledOnce(); // the first view, at once
    expect(map.fitBounds.mock.lastCall?.[1]).toMatchObject({ duration: 0, absolutePadding: true });
    expect(padding(map.fitBounds.mock.lastCall)?.left).toBe(FIT);

    controller.setInset({ top: 0, left: 404 }); // the panel opens
    expect(map.fitBounds).toHaveBeenCalledTimes(2);
    expect(padding(map.fitBounds.mock.lastCall)).toEqual({
      top: FIT,
      right: FIT,
      bottom: FIT,
      left: 404 + FIT,
    });
    expect(map.fitBounds.mock.lastCall?.[1]).toMatchObject({ duration: DURATION });

    controller.setInset({ top: 0, left: 404 }); // unchanged: nothing moves
    expect(map.fitBounds).toHaveBeenCalledTimes(2);

    map.emit('movestart', {}); // the app's own camera move carries no input event
    controller.setInset({ top: 0, left: 0 });
    expect(map.fitBounds).toHaveBeenCalledTimes(3);
    expect(map.easeTo).not.toHaveBeenCalled();
  });

  test('a strip under 420 px beside the panel gets half the room (DD r3 #5)', async () => {
    const controller = await MapController.open(shellOptions());
    const map = FakeMap.last;
    width(map, 768); // portrait tablet: 364 px beside the panel
    controller.setInset({ top: 0, left: 404 });
    expect(padding(map.fitBounds.mock.lastCall)).toEqual({
      top: FIT / 2,
      right: FIT / 2,
      bottom: FIT / 2,
      left: 404 + FIT / 2,
    });
    controller.setInset({ top: 300, left: 0 }); // the US fits below the panel instead
    expect(padding(map.fitBounds.mock.lastCall)?.top).toBe(300 + FIT);
  });

  test('after a drag only the padding shifts, so the user’s view is kept', async () => {
    const controller = await MapController.open(shellOptions());
    const map = FakeMap.last;
    map.emit('movestart', { originalEvent: new MouseEvent('mousedown') });

    controller.setInset({ top: 0, left: 404 });
    expect(map.fitBounds).toHaveBeenCalledOnce(); // only the first view
    expect(map.easeTo).toHaveBeenCalledWith({
      padding: { top: 0, right: 0, bottom: 0, left: 404 },
      duration: DURATION,
    });
  });

  test('under reduced motion the move is instant', async () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: true, media: query }));
    const controller = await MapController.open(shellOptions());
    controller.setInset({ top: 120, left: 0 }); // a portrait tablet: the US fits below
    expect(FakeMap.last.fitBounds.mock.lastCall?.[1]).toMatchObject({ duration: 0 });
    expect(padding(FakeMap.last.fitBounds.mock.lastCall)?.top).toBe(120 + FIT);
  });
});
