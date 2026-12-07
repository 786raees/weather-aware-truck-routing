// Lighthouse CI (rule.md section 10, NFR-P7): desktop preset against the production build.
// Runs Playwright's Chromium, which CI already installs for the e2e job.
const { chromium } = require('@playwright/test');

const ci = Boolean(process.env.CI);

// CI runners have no GPU, so Chrome draws the WebGL map in software and reads the canvas back
// every frame: about 300 ms of blocking time no real user has (README "Lighthouse and the
// GPU"). There, Performance is a regression guard at 0.80. The binding 0.90 check (story AC 2)
// is this same command on a machine with a GPU, where --enable-gpu makes headless Chrome use it.
const performanceMin = ci ? 0.8 : 0.9;

module.exports = {
  ci: {
    collect: {
      staticDistDir: './dist',
      numberOfRuns: 3,
      chromePath: chromium.executablePath(),
      settings: {
        preset: 'desktop',
        // SwiftShader stays allowed as the fallback, so the map always renders: a machine
        // without a usable GPU scores low rather than measuring the no-WebGL notice. Ubuntu's
        // AppArmor blocks Chrome's sandbox in CI; Playwright turns it off the same way for e2e.
        chromeFlags: `--headless=new --enable-unsafe-swiftshader ${ci ? '--no-sandbox' : '--enable-gpu'}`,
      },
    },
    assert: {
      assertions: {
        'categories:performance': [
          'error',
          { minScore: performanceMin, aggregationMethod: 'median-run' },
        ],
        'categories:accessibility': ['error', { minScore: 0.95, aggregationMethod: 'median-run' }],
      },
    },
    // Reports stay on disk (and in the CI artifact); never upload to public storage.
    upload: { target: 'filesystem', outputDir: './lhci-report' },
  },
};
