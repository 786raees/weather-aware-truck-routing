import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { MAP_STYLE_URL } from '../map/styleUrl';
import { mockViewport } from '../test/viewport';
import { firstViewTiles, warmMap } from './warmMap';

const STYLE = {
  sources: { openmaptiles: { url: 'https://tiles.example/planet' }, shade: { type: 'raster' } },
  sprite: 'https://tiles.example/sprites/ofm',
  glyphs: 'https://tiles.example/fonts/{fontstack}/{range}.pbf',
  layers: [
    { layout: { 'text-font': ['Noto Sans Regular'] } },
    { layout: { 'text-font': ['Noto Sans Regular'] } },
    { layout: { 'text-font': ['Noto Sans Bold', 'Noto Sans Regular'] } },
    { layout: { 'text-font': ['get', 'font'] } }, // an expression: left to the map
    {},
  ],
};
const TILEJSON = { tiles: ['https://tiles.example/planet/v1/{z}/{x}/{y}.pbf'] };
let fetched: string[];

const prefetched = () =>
  [...document.head.querySelectorAll(':scope > link[rel="prefetch"]')].map((l) =>
    l.getAttribute('href'),
  );

beforeEach(() => {
  fetched = [];
  document.head.innerHTML =
    '<template id="map-prefetch"><link rel="prefetch" as="script" href="/assets/maplibre-gl-a.js"></template>';
  document.body.innerHTML = '<section data-region="map"></section>';
  const map = document.body.firstElementChild as HTMLElement;
  Object.defineProperty(map, 'clientWidth', { value: 360 });
  Object.defineProperty(map, 'clientHeight', { value: 476 });
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string) => {
      fetched.push(url);
      return Promise.resolve(Response.json(url === MAP_STYLE_URL ? STYLE : TILEJSON));
    }),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
  document.head.innerHTML = '';
  document.body.innerHTML = '';
});

test('the first view’s tiles are the ones MapLibre requests (checked in Chrome)', () => {
  // The map section at 360×780, 1280×800 and 1920×1080, with the 24 px fit padding.
  expect(firstViewTiles(360, 476, 24)).toEqual(['1/0/0', '1/0/1']);
  expect(firstViewTiles(880, 736, 24)).toEqual(['3/1/2', '3/1/3', '3/2/2', '3/2/3']);
  expect(firstViewTiles(1520, 1016, 24).sort()).toEqual(
    ['2', '3', '4', '5'].flatMap((x) => ['5', '6', '7'].map((y) => `4/${x}/${y}`)),
  );
  expect(firstViewTiles(0, 0, 24)).toEqual([]); // no map area
});

test('prefetches the map files, sprites, Latin glyphs and first tiles; reads only the style and TileJSON', async () => {
  mockViewport(360);
  await warmMap(document, 2);
  expect(fetched).toEqual([MAP_STYLE_URL, 'https://tiles.example/planet']);
  expect(prefetched()).toEqual([
    '/assets/maplibre-gl-a.js',
    'https://tiles.example/sprites/ofm@2x.json',
    'https://tiles.example/sprites/ofm@2x.png',
    'https://tiles.example/fonts/Noto%20Sans%20Regular/0-255.pbf',
    'https://tiles.example/fonts/Noto%20Sans%20Bold%2CNoto%20Sans%20Regular/0-255.pbf',
    'https://tiles.example/planet/v1/1/0/0.pbf',
    'https://tiles.example/planet/v1/1/0/1.pbf',
  ]);
});

test('on a tablet the tiles are left to the map, whose view the panel decides', async () => {
  mockViewport(800);
  await warmMap(document, 1);
  expect(fetched).toEqual([MAP_STYLE_URL]);
  expect(prefetched().some((href) => href?.endsWith('0.pbf'))).toBe(false);
});

test('a failed style fetch is only a lost head start', async () => {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => Promise.reject(new TypeError('offline'))),
  );
  await expect(warmMap(document, 1)).resolves.toBeUndefined();
});
