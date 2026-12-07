import type { HeatmapInput } from '../heatmap/types';

/** Committed API fixtures the harness can show, by name (`?fixture=long_trip`). */
export const FIXTURE_URLS: Readonly<Record<string, string>> = Object.fromEntries(
  Object.entries(
    import.meta.glob<string>('../../test/fixtures/api/*.json', {
      query: '?url',
      import: 'default',
      eager: true,
    }),
  ).map(([path, url]) => [/([\w-]+)\.json$/.exec(path)?.[1] ?? path, url]),
);

export interface HarnessHeatmap extends HeatmapInput {
  readonly hours: readonly { readonly offset_h: number; readonly slot_start: string }[];
  readonly coverage: {
    readonly nodes: number;
    readonly unknown_nodes: number;
    readonly partial: boolean;
    readonly retry_after_s: number | null;
  };
}

export interface HarnessFixture {
  readonly heatmap: HarnessHeatmap;
  readonly routeLines: readonly (readonly [number, number])[][];
}

const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null;

/** Checks the parts of a fixture the harness reads; the worker checks the array sizes. */
export function parseFixture(json: unknown): HarnessFixture {
  const heatmap = isObject(json) ? json.heatmap : undefined;
  const routes = isObject(json) && isObject(json.routes) ? json.routes.routes : undefined;
  const lattice = isObject(heatmap) ? heatmap.lattice : undefined;
  const latticeOk =
    isObject(lattice) &&
    ['lat0', 'lon0', 'step_deg', 'i_min', 'j_min', 'rows', 'cols'].every(
      (key) => typeof lattice[key] === 'number',
    );
  const ok =
    isObject(heatmap) &&
    latticeOk &&
    ['nodes', 'levels', 'values'].every((key) => typeof heatmap[key] === 'string') &&
    Array.isArray(heatmap.hours) &&
    isObject(heatmap.corridor) &&
    heatmap.corridor.type === 'MultiPolygon' &&
    isObject(heatmap.coverage) &&
    Array.isArray(routes);
  if (!ok) throw new Error('not a heatmap fixture (expected routes and heatmap)');
  return {
    heatmap: heatmap as unknown as HarnessHeatmap,
    routeLines: routes.flatMap((route: unknown) =>
      isObject(route) && Array.isArray(route.coordinates)
        ? [route.coordinates as [number, number][]]
        : [],
    ),
  };
}
