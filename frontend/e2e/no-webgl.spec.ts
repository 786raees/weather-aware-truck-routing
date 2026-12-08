import { axeViolations, expect, openApp, test } from './helpers.ts';

// AC 5: Chrome launched with WebGL switched off.
test.use({ launchOptions: { args: ['--disable-gpu', '--disable-webgl'] } });

test('without WebGL the panel works and the map area explains why', async ({ page }, testInfo) => {
  // The map's files are prefetched while the form mounts, before anything checks for WebGL2
  // (that check is a long task, run when the map starts); none of them is ever run.
  const mapFiles: string[] = [];
  page.on('request', (request) => {
    if (/MapArea|maplibre/.test(request.url())) mapFiles.push(request.resourceType());
  });
  await page.setViewportSize({ width: 1440, height: 900 });
  await openApp(page);

  const notice = page.getByRole('region', { name: 'Route map' }).getByText('The map needs WebGL');
  await expect(notice).toBeVisible();
  await expect(page.locator('.maplibregl-canvas')).toHaveCount(0);
  expect(mapFiles.length, 'the map files are prefetched').toBeGreaterThan(0);
  expect(mapFiles, 'and never run without WebGL').not.toContain('script');

  // The panel is fully usable by keyboard.
  await page.keyboard.press('Tab');
  await page.keyboard.press('Tab');
  await expect(page.getByRole('button', { name: /Try Dallas, TX/ })).toBeFocused();
  await page.keyboard.press('Enter');

  const path = testInfo.outputPath('no-webgl.png');
  await page.screenshot({ path });
  await testInfo.attach('no-webgl', { path, contentType: 'image/png' });
  expect(await axeViolations(page)).toEqual([]);
});
