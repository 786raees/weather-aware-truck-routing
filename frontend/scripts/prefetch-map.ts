import type { HtmlTagDescriptor, IndexHtmlTransformContext, Plugin } from 'vite';

// The entry's lazy map modules: MapArea, MapLibre and its CSS (loadMapLibre), the map's CSS.
const MAP_MODULE = /(^|\/)(src\/app\/MapArea\.tsx$|src\/map\/|node_modules\/maplibre-gl\/)/;

/** The template src/app/warmMap.ts moves the links from (the same id there). */
export const MAP_PREFETCH_ID = 'map-prefetch';

/**
 * Prefetch tags for the map: the entry's lazy map chunks and everything they load (their CSS
 * and workers, MapLibre's included), minus what the entry already loads. The browser downloads
 * them at low priority and runs nothing, so the form still mounts first and the map, started
 * once the form is ready, finds its files in the cache. Only for a page whose entry loads the
 * map lazily.
 */
export function mapPrefetchTags(ctx: Pick<IndexHtmlTransformContext, 'bundle' | 'chunk'>) {
  const entry = ctx.chunk;
  if (!entry) return [];
  const chunks = Object.values(ctx.bundle ?? {}).filter((c) => c.type === 'chunk');
  const byFile = new Map(chunks.map((c) => [c.fileName, c]));
  const loaded = new Set([entry.fileName, ...entry.imports]);
  const scripts = new Set<string>();
  const addWorkers = (assets: Iterable<string> = []) => {
    for (const asset of assets) if (/\.m?js$/.test(asset)) scripts.add(asset);
  };
  const visit = (file: string) => {
    const chunk = byFile.get(file);
    if (!chunk || loaded.has(file) || scripts.has(file)) return;
    scripts.add(file);
    addWorkers(chunk.viteMetadata?.importedAssets);
    [...chunk.imports, ...chunk.dynamicImports].forEach(visit);
  };
  const roots = entry.dynamicImports.filter((file) =>
    MAP_MODULE.test(byFile.get(file)?.facadeModuleId?.replaceAll('\\', '/') ?? ''),
  );
  if (roots.length === 0) return [];
  roots.forEach(visit);
  addWorkers(entry.viteMetadata?.importedAssets); // MapLibre's worker, whose URL loadMapLibre sets
  // By now Vite has folded the CSS-only chunks into their imports: find the CSS by its source.
  const styles = Object.values(ctx.bundle ?? {})
    .filter((a) => a.type === 'asset' && a.fileName.endsWith('.css'))
    .filter((a) => a.type === 'asset' && a.originalFileNames.some((src) => MAP_MODULE.test(src)))
    .map((a) => a.fileName);
  const tag = (href: string, as: 'script' | 'style'): HtmlTagDescriptor => ({
    tag: 'link',
    attrs: { rel: 'prefetch', as, fetchpriority: 'low', href: `/${href}` },
    injectTo: 'head',
  });
  return [
    ...[...scripts].map((file) => tag(file, 'script')),
    ...styles.map((file) => tag(file, 'style')),
  ];
}

/**
 * Adds the map's prefetch tags to the built index.html inside an inert `<template>`, which
 * fetches nothing: the app moves them into the page once the form's chunk has arrived, so they
 * never take bandwidth from it.
 */
export function mapPrefetchPlugin(): Plugin {
  return {
    name: 'truckwx-map-prefetch',
    apply: 'build',
    transformIndexHtml: {
      order: 'post',
      handler: (_html, ctx): HtmlTagDescriptor[] => {
        const links = mapPrefetchTags(ctx);
        if (links.length === 0) return [];
        return [
          { tag: 'template', attrs: { id: MAP_PREFETCH_ID }, children: links, injectTo: 'head' },
        ];
      },
    },
  };
}
