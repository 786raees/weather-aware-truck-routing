import type { CustomRenderMethodInput, Map as MapLibreMap } from 'maplibre-gl';
import { beforeEach, describe, expect, test, vi } from 'vitest';
import { tokens } from '../../design/tokens';
import { mapTokens } from '../mapTokens';
import { cubicBezier } from './easing';
import { HeatmapLayer } from './HeatmapLayer';
import { decodeHeatmap } from './pack';
import { fixtures } from './testing';

const data = decodeHeatmap(fixtures.reference);

/** A WebGL2 stand-in that records calls; uniform locations carry their names. */
function fakeGl() {
  const calls: { name: string; args: unknown[] }[] = [];
  const results: Record<string, (...args: unknown[]) => unknown> = {
    getShaderParameter: () => true,
    getProgramParameter: () => true,
    getAttribLocation: () => 0,
    getUniformLocation: (_program, name) => ({ name }),
    isContextLost: () => false,
  };
  const fields: Record<string, number> = { drawingBufferWidth: 2880, drawingBufferHeight: 1800 };
  const gl = new Proxy(
    {},
    {
      get: (_, prop: string) =>
        /^[A-Z0-9_]+$/.test(prop)
          ? prop
          : (fields[prop] ??
            ((...args: unknown[]) => {
              calls.push({ name: prop, args });
              return results[prop]?.(...args) ?? {};
            })),
    },
  ) as WebGL2RenderingContext;
  const uniformArgs = (name: string) =>
    calls
      .filter((c) => (c.args[0] as { name?: string } | null)?.name === name)
      .map((c) => c.args.slice(1));
  const uniform = (name: string) => uniformArgs(name).map((a) => a[0]);
  const count = (name: string) => calls.filter((c) => c.name === name).length;
  return { gl, calls, uniform, uniformArgs, count };
}

const args = {
  defaultProjectionData: { mainMatrix: new Float64Array(16) },
} as unknown as CustomRenderMethodInput;

let clock = 0;
let reduced = false;
let map: { triggerRepaint: ReturnType<typeof vi.fn> } & Record<string, unknown>;

function setup() {
  const layer = new HeatmapLayer({ fadeMs: 150, now: () => clock, reducedMotion: () => reduced });
  map = { triggerRepaint: vi.fn(), getPixelRatio: () => 2, on: vi.fn(), off: vi.fn() };
  const fake = fakeGl();
  layer.onAdd(map as unknown as MapLibreMap, fake.gl);
  layer.setData(data);
  return { layer, ...fake };
}

beforeEach(() => {
  clock = 1000;
  reduced = false;
});

describe('hour changes', () => {
  test('cross-fade uMix from 0 to 1 on the standard easing and repaint until done', () => {
    const { layer, gl, uniform } = setup();
    layer.render(gl, args);
    map.triggerRepaint.mockClear();

    layer.setHour(6);
    expect(map.triggerRepaint).toHaveBeenCalledTimes(1);
    for (const t of [0, 75, 150, 300]) {
      clock = 1000 + t;
      layer.render(gl, args);
    }
    const [start, middle, end, after] = uniform('uMix').slice(-4);
    expect([start, end, after]).toEqual([0, 1, 1]);
    expect(middle).toBeCloseTo(cubicBezier(tokens.easing.standard)(0.5), 5);
    expect(middle).toBeGreaterThan(0.5); // decelerating: most of the change lands early
    expect(uniform('uHour').slice(-1)).toEqual([6]);
    expect(uniform('uHourPrev').slice(-1)).toEqual([0]);
    // one repaint per frame still fading (t = 0 and 75), none once it is done
    expect(map.triggerRepaint).toHaveBeenCalledTimes(3);
  });

  test('an hour that arrives mid-fade switches at once, so a drag tracks the thumb', () => {
    const { layer, gl, uniform } = setup();
    layer.setHour(1);
    clock += 16;
    layer.render(gl, args);
    expect(uniform('uMix').at(-1)).toBeLessThan(1); // the first step fades
    for (const hour of [2, 3, 4]) {
      layer.setHour(hour);
      layer.render(gl, args);
      clock += 16;
    }
    expect(uniform('uMix').slice(-3)).toEqual([1, 1, 1]);
    expect(uniform('uHour').slice(-3)).toEqual([2, 3, 4]);

    clock += 500; // the drag ends; a key press later fades again
    layer.setHour(5);
    clock += 16;
    layer.render(gl, args);
    expect(uniform('uMix').at(-1)).toBeLessThan(1);
  });

  test('under reduced motion are instant: no intermediate uMix frame', () => {
    reduced = true;
    const { layer, gl, uniform } = setup();
    layer.setHour(10);
    layer.render(gl, args);
    clock += 16;
    layer.render(gl, args);
    expect(uniform('uMix')).toEqual([1, 1]);
    expect(uniform('uHour')).toEqual([10, 10]);
  });

  test('clamp to the data, round, and skip a repeat', () => {
    const { layer, gl, uniform } = setup();
    map.triggerRepaint.mockClear();
    layer.setHour(0); // already shown
    expect(map.triggerRepaint).not.toHaveBeenCalled();
    layer.setHour(99);
    layer.render(gl, args);
    layer.setHour(-5);
    layer.render(gl, args);
    layer.setHour(2.6);
    layer.render(gl, args);
    expect(uniform('uHour')).toEqual([48, 0, 3]);
  });

  test('ignore an hour that is not a finite number', () => {
    const { layer, gl, uniform } = setup();
    layer.setHour(7);
    map.triggerRepaint.mockClear();
    for (const hour of [NaN, Infinity, -Infinity]) layer.setHour(hour);
    expect(map.triggerRepaint).not.toHaveBeenCalled();
    layer.render(gl, args);
    expect(uniform('uHour')).toEqual([7]);
  });
});

describe('other setters', () => {
  test('variable and opacity are uniforms', () => {
    const { layer, gl, uniform } = setup();
    layer.setVariable('snow');
    layer.setOpacity(1.7);
    layer.render(gl, args);
    layer.setVariable('overall');
    layer.setOpacity(0.4);
    layer.render(gl, args);
    expect(uniform('uChannel')).toEqual([3, 0]);
    expect(uniform('uOpacity')).toEqual([1, 0.4]);
  });

  test('a hidden layer draws nothing until shown again', () => {
    const { layer, gl, count } = setup();
    layer.setVisible(false);
    layer.render(gl, args);
    expect(count('drawElements')).toBe(0);
    layer.setVisible(true);
    layer.render(gl, args);
    expect(count('drawElements')).toBe(1);
  });

  test('hatch size follows the device pixel ratio', () => {
    const { layer, gl, uniformArgs } = setup();
    layer.render(gl, args);
    const { hatchPeriodPx, hatchWidthPx, hatchGapAlpha } = mapTokens;
    expect(uniformArgs('uHatch')).toEqual([[hatchPeriodPx * 2, hatchWidthPx * 2, hatchGapAlpha]]);
  });

  test('the edge fringe gets its attribute and the drawing buffer size in device pixels', () => {
    const { layer, gl, calls, uniformArgs } = setup();
    layer.render(gl, args);
    const attributes = calls.filter((c) => c.name === 'getAttribLocation').map((c) => c.args[1]);
    expect(attributes).toEqual(['aPosition', 'aEdge']);
    expect(uniformArgs('uViewport')).toEqual([[2880, 1800]]);
  });

  test('No Travel dots: size follows the device pixel ratio, colour is the surface token', () => {
    const { layer, gl, uniformArgs } = setup();
    layer.render(gl, args);
    expect(uniformArgs('uMark')).toEqual([
      [
        2 * mapTokens.noTravelMarkPeriodPx,
        2 * mapTokens.noTravelMarkRadiusPx,
        mapTokens.noTravelMarkStrength,
      ],
    ]);
    const surface = [1, 3, 5].map((k) => parseInt(tokens.color.surface.slice(k, k + 2), 16) / 255);
    expect(uniformArgs('uMarkColour')).toEqual([surface]);
  });

  test('the colour transition band between nodes is the map token', () => {
    const { layer, gl, uniform } = setup();
    layer.render(gl, args);
    expect(uniform('uBlend')).toEqual([mapTokens.heatBlendHalfWidth]);
  });
});

describe('uploads', () => {
  test('the shader links when the layer is added, before any data', () => {
    const { count } = setup();
    expect(count('linkProgram')).toBe(1);
    expect(count('texImage3D')).toBe(0);
  });

  test('happen once per setData, not per frame', () => {
    const { layer, gl, count } = setup();
    layer.render(gl, args);
    layer.setHour(5);
    layer.render(gl, args);
    layer.render(gl, args);
    expect(count('texImage3D')).toBe(1);
    expect(count('compileShader')).toBe(2);
    layer.setData(data);
    layer.render(gl, args);
    expect(count('texImage3D')).toBe(2);
    expect(count('compileShader')).toBe(2);
  });

  test('nothing is drawn before data arrives', () => {
    const layer = new HeatmapLayer({ now: () => clock, reducedMotion: () => false });
    const { gl, count } = fakeGl();
    layer.render(gl, args);
    expect(count('drawElements')).toBe(0);
    expect(count('createProgram')).toBe(0);
  });
});
