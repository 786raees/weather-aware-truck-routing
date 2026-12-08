import type { Locator, Page } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { axeViolations, expect, openApp, test } from './helpers.ts';

// The recorded /places answers the backend writes; anything else has no match.
const PLACES = new URL('../src/test/fixtures/api/places/', import.meta.url);
const RECORDED = new Set(['dall', 'dallas', 'denver', 'chicago']);

async function stubPlaces(page: Page) {
  await page.route('**/api/v1/places?*', (route) => {
    const q = new URL(route.request().url()).searchParams.get('q') ?? '';
    const body = RECORDED.has(q)
      ? readFileSync(new URL(`${q}.json`, PLACES))
      : JSON.stringify({ results: [] });
    return route.fulfill({ status: 200, contentType: 'application/json', body });
  });
}

// The browser runs in Chicago, the first place the example trip starts from.
test.use({ timezoneId: 'America/Chicago' });

const origin = (page: Page) => page.getByRole('combobox', { name: 'Origin' });
const destination = (page: Page) => page.getByRole('combobox', { name: 'Destination' });
const load = (page: Page) => page.getByRole('textbox', { name: 'Load weight (cargo)' });
const submit = (page: Page) => page.getByRole('button', { name: 'Find routes' });

/** S2: a resolved origin, an unresolved destination and an invalid load. */
async function invalidForm(page: Page) {
  await origin(page).fill('dall');
  await page.getByRole('option', { name: 'Dallas, TX' }).click();
  await destination(page).fill('zzzz');
  await expect(page.getByText('No US places match.')).toBeVisible();
  await page.keyboard.press('Escape');
  await load(page).fill('4.5');
  await load(page).blur();
  const form = page.getByRole('form', { name: 'Trip' });
  await expect(form.getByText('Enter whole pounds from 0 to 80,000 lb.')).toBeVisible();
  await expect(submit(page)).toHaveAttribute('aria-disabled', 'true');
  await expect(form.getByText('Choose a destination from the list.')).toBeVisible();
}

for (const viewport of [
  { width: 1440, height: 900 },
  { width: 360, height: 800 },
]) {
  test(`AC 13: S2 has no axe violations at ${viewport.width} px`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await stubPlaces(page);
    await openApp(page);
    await invalidForm(page);
    expect(await axeViolations(page)).toEqual([]);
  });
}

for (const viewport of [
  { width: 1440, height: 900 },
  { width: 360, height: 800 },
]) {
  test(`the open suggestion list has no axe violations at ${viewport.width} px`, async ({
    page,
  }) => {
    await page.setViewportSize(viewport);
    await stubPlaces(page);
    await openApp(page);
    await origin(page).fill('dall');
    await expect(page.getByRole('option', { name: 'Dallas, TX' })).toBeVisible();
    // The list's edges are the field's border edges (DD r3 #3).
    const list = page.locator('[data-trigger="ComboBox"]');
    const field = page.locator('[data-field-control]').filter({ has: origin(page) });
    const [listBox, fieldBox] = [await list.boundingBox(), await field.boundingBox()];
    expect(listBox?.x).toBeCloseTo(fieldBox?.x ?? Number.NaN, 1);
    expect(listBox?.width).toBeCloseTo(fieldBox?.width ?? Number.NaN, 1);
    // While its list is open, React Aria hides the page outside the combobox from screen
    // readers (aria-hidden), so they stay in the field and its list. axe then reports three
    // consequences, none a WCAG failure: the page's controls are still focusable under
    // aria-hidden (aria-hidden-focus), the h1 is hidden (page-has-heading-one, best practice)
    // and the list, portalled to <body>, is outside a landmark (region, best practice). Tab
    // closes the list and un-hides the page before focus moves, so no one reaches a hidden
    // control (checked below). Everything else must be clean.
    const listId = await page.getByRole('listbox').getAttribute('id');
    const violations = await axeViolations(page);
    const expected = new Set(['aria-hidden-focus', 'page-has-heading-one', 'region']);
    expect(violations.filter(({ id }) => !expected.has(id))).toEqual([]);
    expect(violations.find(({ id }) => id === 'region')?.targets ?? [`#${listId}`]).toEqual([
      `#${listId}`,
    ]);

    await page.keyboard.press('Tab');
    await expect(page.getByRole('listbox')).toBeHidden();
    const hiddenFocus = await page.evaluate(
      () => document.activeElement?.closest('[aria-hidden="true"]') !== null,
    );
    expect(hiddenFocus).toBe(false);
    // (React Aria's own hidden date input is tabindex -1: never reached.)
    const reachable = '[aria-hidden="true"] :is(a, button, input):not([tabindex="-1"])';
    expect(await page.locator(reachable).count()).toBe(0);
  });
}

test('a replaced place text never offers the old suggestions, and Enter cannot pick one', async ({
  page,
}) => {
  await stubPlaces(page);
  // "chicago" answers only when released, so the window where the old list could show is long.
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route(
    (url) => url.pathname === '/api/v1/places' && url.searchParams.get('q') === 'chicago',
    async (route) => {
      await held;
      await route.fallback();
    },
  );
  await openApp(page);
  await origin(page).click();
  await page.keyboard.type('denver');
  await expect(page.getByRole('option', { name: /^Denver, CO/ })).toBeVisible();
  await page.keyboard.press('ControlOrMeta+A');
  await page.keyboard.type('chicago', { delay: 40 });
  for (let i = 0; i < 20; i += 1) {
    expect(await page.getByRole('option', { name: /Denver/ }).count()).toBe(0);
    await page.waitForTimeout(50);
  }
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Enter');
  await expect(origin(page)).toHaveValue('chicago'); // not resolved to Denver
  release();
  await expect(page.getByRole('option', { name: /^Chicago, IL/ })).toBeVisible();
  expect(await page.getByRole('option', { name: /Denver/ }).count()).toBe(0);
});

test('↓ after Esc reopens the list on its first option, so Enter picks it', async ({ page }) => {
  await stubPlaces(page);
  await openApp(page);
  await origin(page).click();
  await page.keyboard.type('denver');
  await expect(page.getByRole('option', { name: /^Denver, CO/ })).toBeVisible();
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('ArrowDown'); // a highlight before Esc, as in QA's probe
  await page.keyboard.press('Escape');
  await expect(origin(page)).toHaveAttribute('aria-expanded', 'false');
  await page.keyboard.press('ArrowDown');
  const first = page.getByRole('option').first();
  await expect(origin(page)).toHaveAttribute(
    'aria-activedescendant',
    (await first.getAttribute('id')) ?? '',
  );
  await page.keyboard.press('Enter');
  await expect(origin(page)).toHaveValue(/^Denver, CO/);
});

test('AC 13: every input has a visible <label>', async ({ page }) => {
  await stubPlaces(page);
  await openApp(page);
  const form = page.getByRole('form', { name: 'Trip' });
  // React Aria adds a `hidden` input and an aria-hidden date input to its date fields, for
  // form values and autofill; neither is shown or reachable.
  const inputs = form.locator('input:not([hidden]):not([aria-hidden="true"] *)');
  await expect(inputs).toHaveCount(6); // origin, destination, load, three radios (lazy form)
  for (const input of await inputs.all()) {
    const label = await input.evaluate((element) => {
      const found = (element as HTMLInputElement).labels?.[0];
      return found ? { text: found.textContent, visible: found.checkVisibility() } : null;
    });
    expect(label?.visible, `label of ${await input.getAttribute('id')}`).toBe(true);
    expect(label?.text?.trim()).not.toBe('');
  }
  // The date and time fields are segment groups, named by a visible <label>.
  for (const name of ['Departure date', 'Time']) {
    const group = form.getByRole('group', { name, exact: true });
    const labelId = (await group.getAttribute('aria-labelledby'))?.split(' ').at(-1) ?? '';
    const label = page.locator(`label[id="${labelId}"]`);
    await expect(label).toBeVisible();
    await expect(label).toHaveText(name);
  }
});

test('the form can be completed and submitted with the keyboard alone', async ({ page }) => {
  await stubPlaces(page);
  await openApp(page);
  await origin(page).focus();

  await page.keyboard.type('dall');
  await expect(page.getByRole('option', { name: 'Dallas, TX' })).toBeVisible();
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Enter');
  await expect(origin(page)).toHaveValue('Dallas, TX');

  await page.keyboard.press('Tab'); // Swap
  await expect(page.getByRole('button', { name: 'Swap origin and destination' })).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(destination(page)).toBeFocused();
  await page.keyboard.type('denver');
  await expect(page.getByRole('option', { name: 'Denver, CO' })).toBeVisible();
  await page.keyboard.press('ArrowDown');
  await page.keyboard.press('Enter');
  await expect(destination(page)).toHaveValue('Denver, CO');

  // Date (month, day, year), Now, time (hour, minute, AM/PM), then the load weight.
  for (let i = 0; i < 8; i += 1) await page.keyboard.press('Tab');
  await expect(load(page)).toBeFocused();
  await page.keyboard.type('42000');
  await page.keyboard.press('Tab');
  await expect(load(page)).toHaveValue('42,000');
  await expect(page.getByRole('radio', { name: '25 mi' })).toBeFocused();
  await page.keyboard.press('ArrowLeft');
  await expect(page.getByRole('radio', { name: '10 mi' })).toBeChecked();
  await page.keyboard.press('Tab');
  await expect(submit(page)).toBeFocused();
  await expect(submit(page)).not.toHaveAttribute('aria-disabled');

  // Enter in a field submits a valid form: the page stays as it is (the search is STORY-14).
  await load(page).focus();
  await page.keyboard.press('Enter');
  await expect(load(page)).toHaveValue('42,000');
});

test('a geocoder failure shows the inline message and a reachable retry', async ({
  page,
  consoleWatch,
}) => {
  consoleWatch.allow(/status of 503/); // Chrome logs the failed request the test sends
  let down = true;
  await page.route('**/api/v1/places?*', (route) =>
    down
      ? route.fulfill({
          status: 503,
          contentType: 'application/json',
          body: JSON.stringify({ error: { code: 'upstream_unavailable', message: 'x' } }),
        })
      : route.fulfill({
          contentType: 'application/json',
          body: readFileSync(new URL('dall.json', PLACES)),
        }),
  );
  await openApp(page);
  await origin(page).fill('dall');
  const form = page.getByRole('form', { name: 'Trip' });
  await expect(form.getByText('Place search is unavailable. Try again.')).toBeVisible();
  down = false;
  await page.keyboard.press('Tab');
  await expect(page.getByRole('button', { name: 'Retry' })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(origin(page)).toBeFocused();
  await expect(origin(page)).toHaveValue('dall');
  await expect(page.getByRole('option', { name: 'Dallas, TX' })).toBeVisible();
});

/** The span of points around `target`'s centre that hit it (elementFromPoint), in px. */
const hitArea = (target: Locator) =>
  target.evaluate((element) => {
    const box = element.getBoundingClientRect();
    const hits = (x: number, y: number) => {
      const found = document.elementFromPoint(x, y);
      return found !== null && element.contains(found);
    };
    const x = box.left + box.width / 2;
    let top = box.top + box.height / 2;
    let bottom = top;
    while (hits(x, top - 1)) top -= 1;
    while (hits(x, bottom + 1)) bottom += 1;
    const y = (top + bottom) / 2;
    let left = x;
    let right = x;
    while (hits(left - 1, y)) left -= 1;
    while (hits(right + 1, y)) right += 1;
    return { width: right - left + 1, height: bottom - top + 1 };
  });

test('mobile: 44 px targets and a numeric keyboard for the weight', async ({
  page,
  consoleWatch,
}) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await stubPlaces(page);
  await openApp(page);
  await expect(load(page)).toHaveAttribute('inputmode', 'numeric');
  const form = page.getByRole('form', { name: 'Trip' });
  for (const control of [origin(page), destination(page), load(page), submit(page)]) {
    const box = await control.boundingBox();
    expect(box?.height).toBeGreaterThanOrEqual(42); // 44 px control less its 1 px border
  }
  // Each checkpoint option is a full 44 px target, edge to edge in its track.
  for (const radio of await form.locator('label:has(input[type=radio])').all()) {
    expect((await radio.boundingBox())?.height).toBeGreaterThanOrEqual(44);
  }
  const formBox = await form.boundingBox();
  const originBox = await origin(page).boundingBox();
  expect(originBox && formBox && originBox.width).toBeGreaterThan((formBox?.width ?? 0) - 30);

  // The small text actions: 44 px of the page answers to each, not only its box.
  const swap = page.getByRole('button', { name: 'Swap origin and destination' });
  const now = page.getByRole('button', { name: 'Now' });
  const retry = page.getByRole('button', { name: 'Retry' });
  consoleWatch.allow(/status of 503/);
  await page.route('**/api/v1/places?*', (route) =>
    route.fulfill({
      status: 503,
      contentType: 'application/json',
      body: JSON.stringify({ error: { code: 'upstream_unavailable', message: 'x' } }),
    }),
  );
  await origin(page).fill('dall');
  await expect(retry).toBeVisible();
  for (const action of [swap, now, retry]) {
    await action.scrollIntoViewIfNeeded();
    const area = await hitArea(action);
    expect(area.width, await action.innerText()).toBeGreaterThanOrEqual(44);
    expect(area.height, await action.innerText()).toBeGreaterThanOrEqual(44);
  }
});

test('the Find routes bar keeps its height as the last reason goes (QA r3 #4)', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await stubPlaces(page);
  await openApp(page);
  await page.getByRole('button', { name: /Try Dallas, TX/ }).click();
  await load(page).fill('');
  const bar = page.locator('[data-submit-bar]');
  await expect(bar).toContainText('Enter the load weight.');
  const before = (await bar.boundingBox())?.height;
  await load(page).pressSequentially('42000');
  await expect(bar).not.toContainText('Enter the load weight.');
  expect((await bar.boundingBox())?.height).toBe(before);
});

/** How far the focused control reaches under the Find routes bar, in px (0: clear of it). */
const underBar = (page: Page) =>
  page.evaluate(() => {
    const active = document.activeElement as HTMLElement | null;
    const bar = document.querySelector('[data-submit-bar]');
    if (!active || !bar || bar.contains(active)) return 0;
    const control = active.closest('[data-field-control], label') ?? active;
    const box = control.getBoundingClientRect();
    const barBox = bar.getBoundingClientRect();
    return box.bottom > barBox.top && box.top < barBox.bottom ? box.bottom - barBox.top : 0;
  });

for (const viewport of [
  { width: 1280, height: 720 },
  { width: 1024, height: 768 },
  { width: 360, height: 640 },
  { width: 360, height: 800 },
]) {
  test(`no focused control is hidden by the Find routes bar at ${viewport.width}×${viewport.height}`, async ({
    page,
  }) => {
    await page.setViewportSize(viewport);
    await stubPlaces(page);
    await openApp(page);
    await page.getByRole('button', { name: /Try Dallas, TX/ }).click(); // every control shows
    await origin(page).focus();
    const visited: string[] = [];
    for (;;) {
      const inForm = await page.evaluate(
        () => document.activeElement?.closest('form[aria-label="Trip"]') !== null,
      );
      if (!inForm) break;
      const name = await page.evaluate(() => {
        const active = document.activeElement as HTMLElement;
        return active.getAttribute('aria-label') ?? active.textContent ?? active.tagName;
      });
      visited.push(name);
      // The sheet scrolls smoothly on mobile: wait for it to settle.
      await expect.poll(() => underBar(page), { message: name }).toBe(0);
      await page.keyboard.press('Tab');
    }
    // Origin, Swap, Destination, 3 date and 3 time segments, Now, load, interval, Find routes.
    expect(visited.length).toBeGreaterThanOrEqual(13);
  });
}

test('at 360 px, tabbing into the form from the sheet peek shows the focused field', async ({
  page,
}) => {
  await page.setViewportSize({ width: 360, height: 800 });
  await openApp(page);
  // The chip shows in the peek; Origin is below it, under the fold.
  await page.getByRole('button', { name: /Try Dallas, TX/ }).focus();
  await page.keyboard.press('Tab');
  await expect(origin(page)).toBeFocused();
  // The mandatory snap must not pull the sheet back to the peek with the field off screen.
  await expect
    .poll(() =>
      origin(page).evaluate((el) => {
        const r = el.getBoundingClientRect();
        return el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
      }),
    )
    .toBe(true);
});

test.describe('suggestion list motion', () => {
  test('opens within the 120 ms token', async ({ page }) => {
    await stubPlaces(page);
    await openApp(page);
    await origin(page).fill('dall');
    const popover = page.locator('[data-trigger="ComboBox"]');
    await expect(popover).toBeVisible();
    const duration = await popover.evaluate((el) => getComputedStyle(el).animationDuration);
    expect(['0.12s', '0s']).toContain(duration); // 0s once the entry animation is over
  });

  test.describe('with reduced motion', () => {
    test.use({ reducedMotion: 'reduce' });
    test('has no animation', async ({ page }) => {
      await stubPlaces(page);
      await openApp(page);
      await origin(page).fill('dall');
      const popover = page.locator('[data-trigger="ComboBox"]');
      await expect(popover).toBeVisible();
      const durationVar = await popover.evaluate((el) =>
        getComputedStyle(el).getPropertyValue('--duration-fast').trim(),
      );
      expect(durationVar).toBe('0s');
    });
  });
});
