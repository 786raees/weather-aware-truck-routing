import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';
import { tokensPlugin } from './scripts/tokens-plugin.ts';

export default defineConfig(({ mode }) => ({
  plugins: [react(), tokensPlugin()],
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
