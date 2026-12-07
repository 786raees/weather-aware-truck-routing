import type { Connect, Plugin } from 'vite';

const PAGE = '/__dev/heatmap';

/** `/__dev/heatmap` → `/__dev/heatmap/`, keeping the query: without the slash, Vite answers
 * with the app shell instead of the harness page. */
export const redirectToHarness: Connect.NextHandleFunction = (req, res, next) => {
  const url = new URL(req.url ?? '/', 'http://localhost');
  if (url.pathname !== PAGE) return next();
  res.writeHead(302, { Location: `${PAGE}/${url.search}` }).end();
};

/** Adds the redirect to `vite` (dev) and `vite preview`. */
export function harnessRedirectPlugin(): Plugin {
  return {
    name: 'truckwx-harness-redirect',
    configureServer: (server) => void server.middlewares.use(redirectToHarness),
    configurePreviewServer: (server) => void server.middlewares.use(redirectToHarness),
  };
}
