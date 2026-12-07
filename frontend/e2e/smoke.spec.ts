import { expect, test } from './helpers.ts';

test('app shell loads without console errors or warnings', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('Weather-Aware Truck Routing');
});
