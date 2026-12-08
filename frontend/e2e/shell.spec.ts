import type { Page, Route, TestInfo } from '@playwright/test';
import { tokens } from '../src/design/tokens.ts';
import { readFileSync } from 'node:fs';
import {
  axeViolations,
  expect,
  hasHorizontalScroll,
  MAP_START_MS,
  openApp,
  stubBasemap,
  test,
} from './helpers.ts';

const VIEWPORTS = [
  { name: 'desktop', width: 1440, height: 900 },
  { name: 'tablet', width: 1024, height: 768 },
  { name: 'mobile', width: 360, height: 800 },
] as const;

const hexToRgb = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
  return `rgb(${r}, ${g}, ${b})`;
};
const FOCUS_COLOUR = hexToRgb(tokens.color.focus);

async function box(page: Page, selector: string) {
  const found = await page.locator(selector).first().boundingBox();
  if (!found) throw new Error(`${selector} is not visible`);
  return { ...found, right: found.x + found.width, bottom: found.y + found.height };
}

async function shot(page: Page, testInfo: TestInfo, name: string) {
  const path = testInfo.outputPath(`${name}.png`);
  await page.screenshot({ path });
  await testInfo.attach(name, { path, contentType: 'image/png' });
}

const MAP = 'section[aria-label="Route map"]';
const TIMELINE = 'section[aria-label="Forecast timeline"]';

for (const viewport of VIEWPORTS) {
  test.describe(`${viewport.name} ${viewport.width}×${viewport.height}`, () => {
    test.use({ viewport: { width: viewport.width, height: viewport.height } });

    test('AC 4: layout fills the viewport with no horizontal scroll', async ({
      page,
    }, testInfo) => {
      await openApp(page);
      await expect(page.locator('[data-layout]')).toHaveAttribute('data-layout', viewport.name);
      expect(await hasHorizontalScroll(page)).toBe(false);

      const map = await box(page, MAP);
      const timeline = await box(page, TIMELINE);
      // The map runs from the top edge to the timeline, to the right edge of the viewport.
      expect(map.y).toBe(0);
      expect(map.right).toBe(viewport.width);
      expect(map.bottom).toBe(timeline.y);
      expect(timeline.right).toBe(viewport.width);
      // The map canvas fills its region.
      const canvas = await box(page, '.maplibregl-canvas');
      expect([canvas.x, canvas.y, canvas.width, canvas.height]).toEqual([
        map.x,
        map.y,
        map.width,
        map.height,
      ]);

      const panel = await box(page, '#panel');
      if (viewport.name === 'desktop') {
        // Side panel: full height on the left; map and timeline share the rest.
        expect([panel.x, panel.y, panel.height]).toEqual([0, 0, viewport.height]);
        expect(map.x).toBe(panel.right + 1); // the panel's hairline border
        expect(timeline.bottom).toBe(viewport.height);
      } else if (viewport.name === 'tablet') {
        // Overlay panel floats over the full-width map.
        expect(map.x).toBe(0);
        expect(panel.x).toBeGreaterThan(map.x);
        expect(panel.bottom).toBeLessThan(map.bottom);
        expect(timeline.bottom).toBe(viewport.height);
      } else {
        // Map on top, timeline pinned above the sheet's peek.
        expect(map.x).toBe(0);
        expect(panel.y).toBe(timeline.bottom);
        expect(panel.width).toBe(viewport.width);
        await expect(page.getByRole('button', { name: /Try Dallas, TX/ })).toBeInViewport();
      }
      await shot(page, testInfo, `s1-${viewport.name}`);
    });

    test('AC 7: tab order is skip link, panel, map, timeline, with the token focus ring', async ({
      page,
    }) => {
      await openApp(page);
      const order = ['skip', 'panel', 'map', 'timeline'];
      const visited: string[] = [];
      for (let i = 0; i < 40 && visited.at(-1) !== 'timeline'; i++) {
        await page.keyboard.press('Tab');
        const focus = await page.evaluate(() => {
          const el = document.activeElement as HTMLElement;
          // A form field draws the ring on its whole bordered control, not on the focused
          // input or date segment inside it; the slider draws it on the thumb inside it.
          const ringed =
            el.closest('[data-field-control]') ??
            (el.matches('[role="slider"]') ? (el.firstElementChild ?? el) : el);
          const style = getComputedStyle(ringed);
          return {
            region: el.closest<HTMLElement>('[data-region]')?.dataset.region ?? 'skip',
            name: el.getAttribute('aria-label') ?? el.textContent?.trim() ?? el.tagName,
            outline: `${style.outlineStyle} ${style.outlineWidth} ${style.outlineColor}`,
          };
        });
        expect(focus.outline, `focus ring on ${focus.name}`).toBe(
          `solid ${tokens.focusRing.width} ${FOCUS_COLOUR}`,
        );
        visited.push(focus.region);
      }
      expect(visited[0]).toBe('skip');
      const regions = [...new Set(visited)];
      expect(regions).toEqual(order);
      // Never back to an earlier region once past it.
      visited.forEach((region, i) =>
        expect(order.indexOf(region)).toBeGreaterThanOrEqual(
          order.indexOf(visited[i - 1] ?? 'skip'),
        ),
      );
    });

    test('the slider focus ring crosses no tick label', async ({ page }) => {
      await openApp(page);
      await page.getByRole('slider', { name: 'Forecast hour' }).focus();
      await page.keyboard.press('Shift+Tab');
      await page.keyboard.press('Tab'); // by keyboard, so :focus-visible applies
      const crossed = await page.evaluate(() => {
        const thumb = document.activeElement?.firstElementChild as HTMLElement;
        const style = getComputedStyle(thumb);
        const grow = parseFloat(style.outlineOffset) + parseFloat(style.outlineWidth);
        const b = thumb.getBoundingClientRect();
        return [...document.querySelectorAll<HTMLElement>('[data-region="timeline"] li')]
          .filter((li) => li.checkVisibility())
          .filter((li) => {
            const r = li.getBoundingClientRect();
            return (
              r.left < b.right + grow &&
              r.right > b.left - grow &&
              r.top < b.bottom + grow &&
              r.bottom > b.top - grow
            );
          })
          .map((li) => li.textContent);
      });
      expect(crossed).toEqual([]);
    });

    test('AC 7: axe-core finds no violations on S1', async ({ page }) => {
      await openApp(page);
      expect(await axeViolations(page)).toEqual([]);
    });
  });
}

test.describe('tablet panel and mobile sheet', () => {
  test('the tablet panel collapses to a tab and comes back', async ({ page }, testInfo) => {
    await page.setViewportSize({ width: 1024, height: 768 });
    await openApp(page);
    const toggle = page.getByRole('button', { name: 'Trip panel' });
    await toggle.click();
    await expect(toggle).toHaveAttribute('aria-expanded', 'false');
    await expect(page.getByRole('heading', { level: 2 })).not.toBeInViewport();
    await expect(toggle).toBeInViewport();
    await page.waitForTimeout(400); // let the slide-out finish before the screenshot
    await shot(page, testInfo, 'tablet-collapsed');
    expect(await axeViolations(page)).toEqual([]);

    await toggle.click();
    await expect(page.getByRole('heading', { level: 2 })).toBeInViewport();
  });

  test('the mobile sheet expands from its peek and back', async ({ page }, testInfo) => {
    await page.setViewportSize({ width: 360, height: 800 });
    await openApp(page);
    const handle = page.getByRole('button', { name: 'Trip panel' });
    // The peek shows the statement and example; the trip form starts below it.
    const form = page.getByRole('combobox', { name: 'Origin' });
    await expect(form).not.toBeInViewport();

    await handle.click();
    await expect(handle).toHaveAttribute('aria-expanded', 'true');
    await expect(form).toBeInViewport();
    await shot(page, testInfo, 'mobile-expanded');

    await handle.click();
    await expect(handle).toHaveAttribute('aria-expanded', 'false');
    await expect(form).not.toBeInViewport();
  });

  test('at 360 px every focused element is on screen, not under the sheet', async ({ page }) => {
    await page.setViewportSize({ width: 360, height: 800 });
    await openApp(page);
    // Start from the expanded sheet, as someone reading the panel would.
    await page.getByRole('button', { name: 'Trip panel' }).click();
    for (let i = 0; i < 40; i++) {
      await page.keyboard.press('Tab');
      const focused = await page.evaluate(() => {
        const el = document.activeElement as HTMLElement;
        return {
          region: el.closest<HTMLElement>('[data-region]')?.dataset.region,
          name: el.getAttribute('aria-label') ?? el.textContent?.trim() ?? el.tagName,
        };
      });
      // The element hit at its centre is the element itself (or its content), once any sheet
      // movement has settled. A radio's input is hidden inside its label, so there the label.
      await expect
        .poll(
          () =>
            page.evaluate(() => {
              const el = document.activeElement as HTMLElement;
              const r = el.getBoundingClientRect();
              const hit = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
              const own = el.closest('label') ?? el;
              return hit !== null && own.contains(hit);
            }),
          { message: `${focused.name} is visible when focused` },
        )
        .toBe(true);
      if (focused.region === 'timeline') return;
    }
    throw new Error('Tab never reached the timeline');
  });
});

test.describe('AC 8: 200% zoom at 1280 px', () => {
  // Browser zoom at 200% halves the CSS viewport and doubles the device pixel ratio.
  test.use({ viewport: { width: 640, height: 450 }, deviceScaleFactor: 2 });

  test('no content is lost or overlapped', async ({ page }, testInfo) => {
    await openApp(page);
    expect(await hasHorizontalScroll(page)).toBe(false);

    const map = await box(page, MAP);
    const timeline = await box(page, TIMELINE);
    const sheet = await box(page, '#panel');
    expect(map.bottom).toBeLessThanOrEqual(timeline.y);
    expect(timeline.bottom).toBeLessThanOrEqual(sheet.y);
    await shot(page, testInfo, 'zoom-200-peek');

    // Nothing is cut off sideways: no text box wider than its element.
    const clipped = await page.evaluate(() =>
      [...document.querySelectorAll<HTMLElement>('h1, h2, p, a, button, li, span')]
        .filter((el) => el.offsetParent && !el.closest('.visually-hidden'))
        .filter((el) => el.clientWidth > 1) // React Aria's 1 px visually hidden wrappers
        .filter((el) => el.scrollWidth > el.clientWidth + 1)
        .filter((el) => getComputedStyle(el).display !== 'inline')
        .map((el) => el.textContent),
    );
    expect(clipped).toEqual([]);

    // The timeline labels shown at this width keep clear of each other.
    const labels = await page
      .locator(`${TIMELINE} li:visible`)
      .evaluateAll((items) =>
        items.map((li) => li.getBoundingClientRect()).map((r) => [r.left, r.right]),
      );
    labels.slice(1).forEach(([left], i) => expect(left).toBeGreaterThan(labels[i]?.[1] ?? 0));

    // Every panel item can be reached by expanding the sheet.
    await page.getByRole('button', { name: 'Trip panel' }).click();
    for (const target of [
      page.getByRole('heading', { level: 2 }),
      page.getByRole('button', { name: /Try Dallas, TX/ }),
      page.getByRole('link', { name: /OpenStreetMap contributors/ }),
    ]) {
      await target.scrollIntoViewIfNeeded();
      await expect(target).toBeInViewport();
    }
    await shot(page, testInfo, 'zoom-200-expanded');
  });
});

test.describe('AC 9: reduced motion', () => {
  test.use({ reducedMotion: 'reduce' });

  const durations = (page: Page, selector: string) =>
    page
      .locator(selector)
      .first()
      .evaluate((el) => getComputedStyle(el).transitionDuration.split(', '));

  test('the tablet panel slides with no transition', async ({ page }) => {
    await page.setViewportSize({ width: 1024, height: 768 });
    await openApp(page);
    expect(new Set(await durations(page, '[data-region="panel"]'))).toEqual(new Set(['0s']));
    await page.getByRole('button', { name: 'Trip panel' }).click();
    // Instantly hidden: no frame where the card is half way out.
    await expect(page.locator('#panel')).toHaveCSS('visibility', 'hidden');
  });

  test('the mobile sheet jumps instead of scrolling smoothly', async ({ page }) => {
    await page.setViewportSize({ width: 360, height: 800 });
    await openApp(page);
    const scroller = page.locator('[data-region="panel"]');
    await expect(scroller).toHaveCSS('scroll-behavior', 'auto');
    expect(await durations(page, '[aria-expanded] > span')).toEqual(['0s']);
  });
});

test('without reduced motion the panel transition uses the 180 ms token', async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 768 });
  await openApp(page);
  await expect(page.locator('[data-region="panel"]')).toHaveCSS(
    'transition-duration',
    `${Number.parseFloat(tokens.duration.base) / 1000}s`,
  );
  const scroller = page.locator('[data-region="panel"]');
  await page.setViewportSize({ width: 360, height: 800 });
  await expect(scroller).toHaveCSS('scroll-behavior', 'smooth');
});

test.describe('AC 6: basemap style returns 500', () => {
  test.use({ basemapStatus: 500 });

  test('shows the basemap-unavailable notice and keeps working', async ({
    page,
    consoleWatch,
  }, testInfo) => {
    // The browser itself logs the failed request; the app must not add anything.
    consoleWatch.allow(/Failed to load resource: the server responded with a status of 500/);
    await page.setViewportSize({ width: 1440, height: 900 });
    await openApp(page);
    await expect(page.getByText('Basemap unavailable', { exact: true })).toBeVisible();
    await expect(page.getByRole('status').filter({ hasText: 'Basemap unavailable' })).toHaveCount(
      1,
    );
    // The map still runs on a plain background, and the panel still works.
    await expect(page.locator('.maplibregl-canvas')).toBeVisible();
    await page.getByRole('button', { name: /Try Dallas, TX/ }).click();
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    await shot(page, testInfo, 'basemap-unavailable');
    expect(await axeViolations(page)).toEqual([]);

    // Retry asks again; once the style answers, the banner goes and the change is announced.
    const retry = page.getByRole('button', { name: 'Retry' });
    expect((await retry.boundingBox())?.height).toBeGreaterThanOrEqual(
      Number.parseFloat(tokens.size.target),
    );
    await stubBasemap(page, 200);
    await retry.click();
    await expect(page.getByText('Basemap unavailable', { exact: true })).toHaveCount(0);
    // The banner held focus as it went; focus moves to the map, not back to <body>.
    await expect(page.locator('.maplibregl-canvas')).toBeFocused();
    await expect(page.getByRole('status').filter({ hasText: 'Basemap restored.' })).toHaveCount(1);
  });
});

test.describe('AC 6: a basemap retry that fails again', () => {
  test.use({ basemapStatus: 500 });

  test('shows the retry in flight, then says it is still unavailable', async ({
    page,
    consoleWatch,
  }, testInfo) => {
    consoleWatch.allow(/Failed to load resource: the server responded with a status of 500/);
    await page.setViewportSize({ width: 1440, height: 900 });
    await openApp(page);
    // Hold the retried style request until the in-flight state has been checked.
    let held: Route | undefined;
    await page.route('https://tiles.openfreemap.org/styles/**', (route) => {
      held = route;
    });
    await page.getByRole('button', { name: 'Retry' }).click();
    const waiting = page.getByRole('button', { name: 'Retrying…' });
    await expect(waiting).toHaveAttribute('aria-disabled', 'true');
    await expect(page.locator(MAP)).toHaveAttribute('aria-busy', 'true');
    await expect(page.getByRole('status').filter({ hasText: 'Retrying basemap.' })).toHaveCount(1);
    await shot(page, testInfo, 'basemap-retrying');

    await expect.poll(() => held).toBeDefined();
    await held?.fulfill({ status: 500, body: '' });
    await expect(
      page.getByText('Still unavailable. Routes and weather still draw on a plain map.'),
    ).toBeVisible();
    await expect(page.getByRole('button', { name: 'Retry', exact: true })).toBeVisible();
    await expect(page.locator(MAP)).not.toHaveAttribute('aria-busy');
    await expect(
      page.getByRole('status').filter({ hasText: 'Basemap still unavailable.' }),
    ).toHaveCount(1);
    await shot(page, testInfo, 'basemap-still-unavailable');
  });
});

test.describe('AC 6: basemap style never answers', () => {
  const STYLE = readFileSync(new URL('./fixtures/basemap-style.json', import.meta.url));

  test('falls back after the style timeout and ignores a late answer', async ({ page }) => {
    test.setTimeout(45_000);
    let pending: Route | undefined;
    // Registered after the fixture route, so it wins: hold the style request open.
    await page.route('https://tiles.openfreemap.org/styles/**', (route) => {
      pending = route;
    });
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto('/');
    const banner = page.getByText('Basemap unavailable', { exact: true });
    await expect(page.getByText('Loading map')).toBeVisible();
    await expect(banner).toBeVisible({ timeout: 20_000 });
    await expect(page.getByText('Loading map')).toBeHidden();

    // The answer arrives too late: the page has dropped the request, and nothing changes.
    expect(pending).toBeDefined();
    await pending
      ?.fulfill({ status: 200, contentType: 'application/json', body: STYLE })
      .catch(() => undefined);
    await page.waitForTimeout(1000);
    await expect(banner).toBeVisible();
  });
});

test.describe('the loading cover when tiles hang', () => {
  test('fades within the fallback though MapLibre never fires load', async ({ page }) => {
    test.setTimeout(45_000);
    // The fixture style plus one vector source a layer draws, so the map asks for tiles.
    const fixture = JSON.parse(
      readFileSync(new URL('./fixtures/basemap-style.json', import.meta.url), 'utf8'),
    ) as { layers: object[] };
    const style = {
      ...fixture,
      sources: {
        openmaptiles: {
          type: 'vector',
          tiles: ['https://tiles.openfreemap.org/planet/{z}/{x}/{y}.pbf'],
          maxzoom: 14,
        },
      },
      layers: [
        ...fixture.layers,
        { id: 'water', type: 'fill', source: 'openmaptiles', 'source-layer': 'water' },
      ],
    };
    // Registered after the fixture route, so these win: the style answers, every tile hangs.
    const held: string[] = [];
    await page.route('https://tiles.openfreemap.org/**', (route) => {
      if (route.request().url().endsWith('.pbf')) held.push(route.request().url());
      else return route.fulfill({ json: style });
    });
    await page.setViewportSize({ width: 1440, height: 900 });
    const start = Date.now();
    await page.goto('/');
    const cover = page.getByText('Loading map');
    await expect(cover).toBeVisible();
    // STYLE_TIMEOUT_MS after the style, the staged reveal, then READY_FALLBACK_MS; with margin.
    await expect(cover).toBeHidden({ timeout: MAP_START_MS + 10_000 + 1_500 + 5_000 });
    expect(Date.now() - start).toBeGreaterThan(10_000); // it did wait for the tiles first
    expect(held.length).toBeGreaterThan(0);
    // The map works: no notice, since the basemap style itself loaded.
    await expect(page.getByText('Basemap unavailable', { exact: true })).toHaveCount(0);
    await expect(page.locator('[data-region="map"]')).not.toHaveAttribute('aria-busy');
  });
});

test.describe('the basemap banner beside the tablet panel', () => {
  test.use({ basemapStatus: 500 });

  for (const width of [768, 799]) {
    test(`at ${width} px it starts clear of the panel toggle, open or closed`, async ({
      page,
      consoleWatch,
    }, testInfo) => {
      consoleWatch.allow(/Failed to load resource: the server responded with a status of 500/);
      await page.setViewportSize({ width, height: 1024 });
      await page.goto('/');
      const box = page
        .getByText('Basemap unavailable', { exact: true })
        .locator('xpath=ancestor::div[contains(@class, "box")][1]');
      const toggle = page.getByRole('button', { name: 'Trip panel' });
      for (const open of [true, false]) {
        await expect(toggle).toHaveAttribute('aria-expanded', String(open));
        await expect(box).toBeVisible({ timeout: MAP_START_MS + 5_000 });
        await page.waitForTimeout(400); // the panel's slide (duration.base) has settled
        const [t, b] = await Promise.all([toggle.boundingBox(), box.boundingBox()]);
        if (!t || !b) throw new Error('no toggle or banner');
        const overlapsVertically = b.y < t.y + t.height && t.y < b.y + b.height;
        if (overlapsVertically) {
          expect(b.x, `${open ? 'open' : 'closed'}: banner vs toggle`).toBeGreaterThanOrEqual(
            t.x + t.width + 8,
          );
        }
        if (open) {
          const path = testInfo.outputPath(`banner-${width}.png`);
          await page.screenshot({ path, clip: { x: 300, y: 0, width: width - 300, height: 200 } });
          await testInfo.attach(`banner-${width}`, { path, contentType: 'image/png' });
          await toggle.click();
        }
      }
    });
  }
});
