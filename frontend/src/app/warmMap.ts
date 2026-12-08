import { tokens } from '../design/tokens';
import { MAP_STYLE_URL } from '../map/styleUrl';
import { US_BOUNDS } from '../map/usBounds';
import { currentLayout } from './useLayout';

// Filled at build with the map's prefetch links (scripts/prefetch-map.ts).
const TEMPLATE_ID = 'map-prefetch';
// The shell's first view: the US fitted with this room (MapController's FIT_PADDING).
const FIT_PADDING = Number.parseFloat(tokens.space[6]);
const TILE_SIZE = 512; // MapLibre's vector tiles

interface StyleRefs {
  readonly sources?: Record<string, { readonly url?: string }>;
  readonly sprite?: string | readonly { readonly url: string }[];
  readonly glyphs?: string;
  readonly layers?: readonly { readonly layout?: Record<string, unknown> }[];
}

const mercatorX = (lng: number) => (lng + 180) / 360;
const mercatorY = (lat: number) =>
  (1 - Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360)) / Math.PI) / 2;

/**
 * The `z/x/y` tiles MapLibre requests first for the US fitted in a `width` × `height` map
 * with `padding` on each side: its fit zoom, floored, over the whole viewport.
 */
export function firstViewTiles(width: number, height: number, padding: number): string[] {
  const [west, south, east, north] = US_BOUNDS;
  const [x0, x1, y0, y1] = [mercatorX(west), mercatorX(east), mercatorY(north), mercatorY(south)];
  const zoom = Math.log2(
    Math.min((width - 2 * padding) / (x1 - x0), (height - 2 * padding) / (y1 - y0)) / TILE_SIZE,
  );
  if (!Number.isFinite(zoom)) return [];
  const z = Math.max(0, Math.floor(zoom));
  const n = 2 ** z;
  const world = TILE_SIZE * 2 ** zoom; // px
  const [cx, cy] = [(x0 + x1) / 2, (y0 + y1) / 2];
  // The first and last tile index the viewport touches along one axis.
  const span = (px: number, centre: number): [number, number] => [
    Math.floor((centre - px / 2 / world) * n),
    Math.floor((centre + px / 2 / world) * n),
  ];
  const clampY = (y: number) => Math.min(n - 1, Math.max(0, y));
  const [left, right] = span(width, cx);
  const [top, bottom] = span(height, cy);
  const tiles = new Set<string>();
  for (let x = left; x <= right; x += 1) {
    for (let y = clampY(top); y <= clampY(bottom); y += 1)
      tiles.add(`${z}/${((x % n) + n) % n}/${y}`);
  }
  return [...tiles];
}

const prefetch = (doc: Document, href: string) => {
  const link = doc.createElement('link');
  Object.assign(link, { rel: 'prefetch', href, crossOrigin: 'anonymous' });
  link.setAttribute('fetchpriority', 'low');
  doc.head.append(link);
};

const json = async <T>(url: string): Promise<T> => (await fetch(url)).json() as Promise<T>;

/**
 * Downloads what the map needs first while the form mounts, which uses the CPU and leaves the
 * network idle: MapLibre and the map chunks, then the basemap style, its TileJSON, sprites, the
 * first view's tiles and the labels' Latin glyphs, all cacheable. The map, started after the
 * form, finds them in the HTTP cache. Call it once the form's chunk has arrived, so none of it
 * takes bandwidth from the form. Prefetch links keep the bodies off the main thread; only the
 * style and TileJSON, which name the rest, are read here.
 */
export async function warmMap(
  doc: Document = document,
  pixelRatio: number = window.devicePixelRatio,
): Promise<void> {
  const template = doc.getElementById(TEMPLATE_ID);
  if (template instanceof HTMLTemplateElement) doc.head.append(template.content);
  try {
    const style = await json<StyleRefs>(MAP_STYLE_URL);
    const scale = pixelRatio > 1 ? '@2x' : '';
    const sprites =
      typeof style.sprite === 'string' ? [style.sprite] : (style.sprite ?? []).map((s) => s.url);
    for (const sprite of sprites) {
      prefetch(doc, `${sprite}${scale}.json`);
      prefetch(doc, `${sprite}${scale}.png`);
    }
    const fonts = new Set(
      (style.layers ?? []).flatMap(({ layout }) => {
        const font = layout?.['text-font'];
        // A list of font names; an expression starts with its operator ("get", "step").
        const names =
          Array.isArray(font) &&
          font.every((f) => typeof f === 'string') &&
          !/^[a-z-]+$/.test(String(font[0]));
        return names ? [font.join(',')] : [];
      }),
    );
    for (const font of style.glyphs ? fonts : []) {
      const url = style.glyphs?.replace('{fontstack}', encodeURIComponent(font));
      if (url) prefetch(doc, url.replace('{range}', '0-255'));
    }
    const map = doc.querySelector<HTMLElement>('[data-region="map"]');
    // shortcut: the tablet's first view sits beside or under the panel, which the form has not
    // sized yet, so its tiles are left to the map; measure the panel here to warm them too.
    if (!map || currentLayout() === 'tablet') return;
    const tiles = firstViewTiles(map.clientWidth, map.clientHeight, FIT_PADDING);
    for (const url of Object.values(style.sources ?? {}).flatMap((s) => s.url ?? [])) {
      const tileUrl = (await json<{ tiles?: readonly string[] }>(url)).tiles?.[0];
      if (!tileUrl) continue;
      for (const tile of tiles) {
        const [z = '', x = '', y = ''] = tile.split('/');
        prefetch(doc, tileUrl.replace('{z}', z).replace('{x}', x).replace('{y}', y));
      }
    }
  } catch {
    // Only a head start: the map loads these itself and reports its own failures.
  }
}
