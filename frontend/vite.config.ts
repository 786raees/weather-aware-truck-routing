import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';
import { tokensPlugin } from './scripts/tokens-plugin.ts';

export default defineConfig({
  plugins: [react(), tokensPlugin()],
  build: { manifest: true }, // read by scripts/check-bundle.mjs
  // Same-origin API in dev, matching the single-service deploy.
  server: { proxy: { '/api': 'http://localhost:8000' } },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.{ts,tsx}', 'scripts/**/*.test.{ts,mjs}'],
    setupFiles: ['src/test/setup.ts'],
  },
});
