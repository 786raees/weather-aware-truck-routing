import type { OutputAsset, OutputBundle, OutputChunk } from 'rolldown';
import { expect, test } from 'vitest';
import { mapPrefetchTags } from './prefetch-map.ts';

const meta = (assets: string[] = []) =>
  ({ importedCss: new Set(), importedAssets: new Set(assets) }) as OutputChunk['viteMetadata'];
const chunk = (fileName: string, extra: Partial<OutputChunk> = {}) =>
  ({
    type: 'chunk',
    fileName,
    imports: [],
    dynamicImports: [],
    viteMetadata: meta(),
    ...extra,
  }) as OutputChunk;
const css = (fileName: string, source: string) =>
  ({ type: 'asset', fileName, originalFileNames: [source] }) as unknown as OutputAsset;

const entry = chunk('assets/index-a.js', {
  imports: ['assets/react-b.js'],
  dynamicImports: ['assets/maplibre-gl-c.js', 'assets/MapArea-d.js', 'assets/TripForm-e.js'],
  viteMetadata: meta(['assets/maplibre-gl-worker-f.mjs', 'assets/inter-g.woff2']),
});
const bundle = {
  a: entry,
  b: chunk('assets/react-b.js'),
  c: chunk('assets/maplibre-gl-c.js', {
    facadeModuleId: '/app/node_modules/maplibre-gl/dist/maplibre-gl.mjs',
  }),
  d: chunk('assets/MapArea-d.js', {
    facadeModuleId: 'C:\\app\\frontend\\src\\app\\MapArea.tsx',
    imports: ['assets/react-b.js', 'assets/controller-h.js'],
    viteMetadata: meta(['assets/heatmap.worker-i.js']),
  }),
  e: chunk('assets/TripForm-e.js', { facadeModuleId: '/app/frontend/src/trip/TripForm.tsx' }),
  h: chunk('assets/controller-h.js'),
  j: css('assets/maplibre-gl-j.css', 'node_modules/maplibre-gl/dist/maplibre-gl.css'),
  k: css('assets/mapChrome-k.css', 'src/map/mapChrome.css'),
  l: css('assets/TripForm-l.css', 'src/trip/TripForm.tsx'),
} as unknown as OutputBundle;

test('the map chunks, their imports and workers, and the map CSS are prefetched at low priority', () => {
  const tags = mapPrefetchTags({ bundle, chunk: entry });
  expect(tags.map((tag) => [tag.attrs?.as, tag.attrs?.href])).toEqual([
    ['script', '/assets/maplibre-gl-c.js'],
    ['script', '/assets/MapArea-d.js'],
    ['script', '/assets/heatmap.worker-i.js'],
    ['script', '/assets/controller-h.js'],
    ['script', '/assets/maplibre-gl-worker-f.mjs'],
    ['style', '/assets/maplibre-gl-j.css'],
    ['style', '/assets/mapChrome-k.css'],
  ]);
  expect(
    tags.every((tag) => tag.attrs?.rel === 'prefetch' && tag.attrs.fetchpriority === 'low'),
  ).toBe(true);
});

test('a page whose entry loads no map lazily gets no tags', () => {
  expect(mapPrefetchTags({ bundle, chunk: chunk('assets/harness-m.js') })).toEqual([]);
  expect(mapPrefetchTags({ bundle: undefined, chunk: entry })).toEqual([]);
});
