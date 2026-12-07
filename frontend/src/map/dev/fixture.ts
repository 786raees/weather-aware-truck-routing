import type { HeatmapInput } from '../heatmap/types';
import type { Trip } from './labels';
import { movingStorm } from './moving';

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

/** Fixtures made in the page, by name; each resolves to a blob URL loaded like a file. */
const GENERATED: Readonly<Record<string, () => Promise<string>>> = {
  moving: async () => {
    const reference = FIXTURE_URLS.reference;
    if (!reference) throw new Error('the moving fixture needs the reference fixture');
    const json = movingStorm(await (await fetch(reference)).json());
    // shortcut: never revoked; one small blob per page load on a dev-only page.
    return URL.createObjectURL(new Blob([JSON.stringify(json)], { type: 'application/json' }));
  },
};

export const FIXTURE_NAMES = [...Object.keys(FIXTURE_URLS), ...Object.keys(GENERATED)];

/** The URL of a fixture by name, or undefined for an unknown name. */
export async function fixtureUrl(name: string): Promise<string | undefined> {
  return FIXTURE_URLS[name] ?? (await GENERATED[name]?.());
}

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
  /** From the assessments' basis; without one, the first forecast hour in UTC. */
  readonly trip: Trip;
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
  const basis =
    isObject(json) && isObject(json.assessments) && isObject(json.assessments.basis)
      ? json.assessments.basis
      : {};
  const first: unknown = Array.isArray(heatmap.hours) ? heatmap.hours[0] : undefined;
  const firstHour = isObject(first) ? first.slot_start : undefined;
  const departureAt = [basis.departure_at, firstHour].find(
    (v): v is string => typeof v === 'string' && !Number.isNaN(Date.parse(v)),
  );
  return {
    heatmap: heatmap as unknown as HarnessHeatmap,
    trip: {
      departureAt: departureAt ?? new Date(0).toISOString(),
      timeZone: isTimeZone(basis.timezone) ? basis.timezone : 'UTC',
    },
    routeLines: routes.flatMap((route: unknown) =>
      isObject(route) && Array.isArray(route.coordinates)
        ? [route.coordinates as [number, number][]]
        : [],
    ),
  };
}

function isTimeZone(value: unknown): value is string {
  if (typeof value !== 'string') return false;
  try {
    new Intl.DateTimeFormat('en-US', { timeZone: value });
    return true;
  } catch {
    return false; // RangeError: not an IANA zone this browser knows
  }
}
