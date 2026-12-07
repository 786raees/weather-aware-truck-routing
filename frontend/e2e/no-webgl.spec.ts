import { axeViolations, expect, openApp, test } from './helpers.ts';

// AC 5: Chrome launched with WebGL switched off.
test.use({ launchOptions: { args: ['--disable-gpu', '--disable-webgl'] } });

test('without WebGL the panel works and the map area explains why', async ({ page }, testInfo) => {
  const mapChunks: string[] = [];
  page.on('request', (request) => {
    if (/MapArea|maplibre/.test(request.url())) mapChunks.push(request.url());
  });
  await page.setViewportSize({ width: 1440, height: 900 });
  await openApp(page);

  const notice = page.getByRole('region', { name: 'Route map' }).getByText('The map needs WebGL');
  await expect(notice).toBeVisible();
  await expect(page.locator('.maplibregl-canvas')).toHaveCount(0);
  expect(mapChunks, 'the map chunk is not downloaded without WebGL').toEqual([]);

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
