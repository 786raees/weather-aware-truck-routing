import optimizeLocales from '@react-aria/optimize-locales-plugin';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';
import { harnessRedirectPlugin } from './scripts/harness-redirect.ts';
import { mapPrefetchPlugin } from './scripts/prefetch-map.ts';
import { tokensPlugin } from './scripts/tokens-plugin.ts';

export default defineConfig(({ command, mode, isPreview }) => ({
  plugins: [
    react(),
    // The app is English (US) only: React Aria's strings for its 33 other locales are dropped.
    optimizeLocales.vite({ locales: ['en-US'] }),
    tokensPlugin(),
    mapPrefetchPlugin(),
    // The harness page exists in dev and in harness builds; production previews have none.
    ...((command === 'serve' && !isPreview) || mode === 'harness' ? [harnessRedirectPlugin()] : []),
  ],
  build: {
    manifest: true, // read by scripts/check-bundle.mjs
    // MapLibre's lazy chunk is about 1.1 MB minified; check-bundle budgets the initial load.
    chunkSizeWarningLimit: 1200,
    // The dev heatmap harness (/__dev/heatmap/) ships only in `--mode harness` builds,
    // which the e2e specs and perf:slider serve; production builds never contain it.
    ...(mode === 'harness' && {
      outDir: 'dist-harness',
      rolldownOptions: { input: ['index.html', '__dev/heatmap/index.html'] },
    }),
  },
  // Same-origin API in dev, matching the single-service deploy.
  server: { proxy: { '/api': 'http://localhost:8000' } },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.{ts,tsx}', 'scripts/**/*.test.{ts,mjs}'],
    setupFiles: ['src/test/setup.ts'],
  },
}));
