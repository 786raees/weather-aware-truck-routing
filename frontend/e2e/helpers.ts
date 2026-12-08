import AxeBuilder from '@axe-core/playwright';
import { test as base, expect, type Page } from '@playwright/test';
import { readFileSync } from 'node:fs';

const BASEMAP_STYLE = readFileSync(new URL('./fixtures/basemap-style.json', import.meta.url));

// SwiftShader, Chrome's software WebGL on GPU-less runners, logs this GL driver note while
// the map loads, with or without a screenshot. A real GPU never logs it.
const HARNESS_NOISE = /GPU stall due to ReadPixels/;

export interface ConsoleWatch {
  /** Console errors and warnings, and uncaught page errors, seen so far. */
  readonly problems: string[];
  /** Ignore messages matching `pattern` for the rest of this test. */
  allow(pattern: RegExp): void;
}

/** Serves the basemap style from a fixture; `status` other than 200 simulates an outage. */
export async function stubBasemap(page: Page, status = 200): Promise<void> {
  await page.route('https://tiles.openfreemap.org/**', (route) =>
    status === 200 && route.request().url().includes('/styles/')
      ? route.fulfill({ status, contentType: 'application/json', body: BASEMAP_STYLE })
      : route.fulfill({ status: status === 200 ? 404 : status, body: '' }),
  );
}

/**
 * Every test gets the fixture basemap (no network, rule.md section 12) and fails on any
 * console error or warning (rule.md section 9, STORY-12 AC 10).
 */
export const test = base.extend<{ consoleWatch: ConsoleWatch; basemapStatus: number }>({
  basemapStatus: [200, { option: true }],
  consoleWatch: [
    async ({ page, basemapStatus }, use) => {
      await stubBasemap(page, basemapStatus);
      const allowed: RegExp[] = [HARNESS_NOISE];
      const problems: string[] = [];
      const record = (text: string) => {
        if (!allowed.some((pattern) => pattern.test(text))) problems.push(text);
      };
      page.on('console', (message) => {
        if (message.type() === 'error' || message.type() === 'warning') record(message.text());
      });
      page.on('pageerror', (error) => record(`pageerror: ${error.message}`));
      await use({ problems, allow: (pattern) => allowed.push(pattern) });
      expect(problems, 'console errors or warnings').toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };

/**
 * How late the map may start: MapSlot waits for the trip form to commit, then for idle time
 * (at most 1.5 s), so the form is interactive first. Five seconds covers both on a busy runner.
 */
export const MAP_START_MS = 5_000;

/** Opens the app and waits until the map (or its fallback notice) has settled. */
export async function openApp(page: Page): Promise<void> {
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Weather-Aware Truck Routing');
  // The cover may last STYLE_TIMEOUT_MS after the style, the staged reveal, then
  // READY_FALLBACK_MS: the same budget as the "tiles hang" test in shell.spec.ts.
  await expect(page.getByText('Loading map')).toBeHidden({
    timeout: MAP_START_MS + 10_000 + 1_500 + 5_000,
  });
}

/** axe-core scan for WCAG 2.1 A/AA (plus 2.2 target size) and best practices. */
export async function axeViolations(page: Page) {
  const { violations } = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa', 'best-practice'])
    .analyze();
  return violations.map(({ id, impact, nodes }) => ({
    id,
    impact,
    targets: nodes.map((node) => node.target.join(' ')),
  }));
}

/** True when the page can scroll sideways (STORY-12 AC 4, 8). */
export const hasHorizontalScroll = (page: Page) =>
  page.evaluate(
    () =>
      document.documentElement.scrollWidth > document.documentElement.clientWidth ||
      document.body.scrollWidth > document.body.clientWidth,
  );
