import { defineConfig, devices } from '@playwright/test';
import { HARNESS_PORT } from './e2e/harness.ts';

const PORT = 4173;

export default defineConfig({
  testDir: 'e2e',
  forbidOnly: true,
  reporter: [['list'], ['html', { open: 'never' }]],
  use: { baseURL: `http://localhost:${PORT}`, trace: 'retain-on-failure' },
  projects: [
    {
      name: 'chromium',
      use: {
        ...devices['Desktop Chrome'],
        // SwiftShader everywhere, so the heatmap pixel checks see the same GL locally and in CI.
        launchOptions: { args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] },
      },
    },
  ],
  webServer: [
    {
      command: `npm run build && npm run preview -- --port ${PORT} --strictPort`,
      url: `http://localhost:${PORT}`,
      reuseExistingServer: false,
    },
    {
      // The dev heatmap harness is not in the production build; its own build serves it.
      command: `npm run build:harness && npm run preview -- --mode harness --port ${HARNESS_PORT} --strictPort`,
      url: `http://localhost:${HARNESS_PORT}/__dev/heatmap/`,
      reuseExistingServer: false,
    },
  ],
});
