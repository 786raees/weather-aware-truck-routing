// Run from frontend/ (its node_modules provide Playwright and Inter):
//   node ../docs/screenshots/tools/capture.mjs [desktop,autocomplete,...]
import { mkdirSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

export const fromFrontend = createRequire(join(process.cwd(), 'package.json'));
export const { chromium } = fromFrontend('@playwright/test');
export const BASE = process.env.SHOTS_BASE ?? 'http://localhost:4790';
/** Raw captures and rendered figures go outside the repo. */
export const WORK = process.env.SHOTS_DIR ?? join(tmpdir(), 'truckwx-shots');
export const OUT = join(WORK, 'raw') + '/';
mkdirSync(OUT, { recursive: true });

export async function browser() {
  // Headed Chrome so the map and heatmap render on the real GPU, not SwiftShader.
  return chromium.launch({ channel: 'chrome', headless: false, args: ['--enable-gpu', '--ignore-gpu-blocklist', '--hide-scrollbars'] });
}
export async function page(b, width, height, opts = {}) {
  const c = await b.newContext({ viewport: { width, height }, deviceScaleFactor: 2, timezoneId: 'America/Chicago', locale: 'en-US', ...opts });
  return c.newPage();
}
/** Rect of every element matched, in CSS px of the viewport. */
export async function rects(p, map) {
  const out = {};
  for (const [k, loc] of Object.entries(map)) {
    const bb = await loc.boundingBox({ timeout: 1500 }).catch(() => null);
    if (bb) out[k] = bb;
  }
  return out;
}
export function save(name, data) { writeFileSync(`${OUT}${name}.json`, JSON.stringify(data, null, 1)); }

const pad = (n) => String(n).padStart(2, '0');
/** A departure tomorrow at 06:00 Central, typed into React Aria's segments. */
export async function setDeparture(p, { daysAhead = 1, hour = 6, minute = 0, pm = false, date } = {}) {
  const d = date ?? new Date(Date.now() + daysAhead * 86400e3);
  const month = p.getByRole('spinbutton', { name: /^month/i });
  await month.click();
  await p.keyboard.type(`${pad(d.getMonth() + 1)}${pad(d.getDate())}${d.getFullYear()}`);
  await p.getByRole('spinbutton', { name: /^hour/i }).click();
  await p.keyboard.type(`${pad(hour)}${pad(minute)}${pm ? 'P' : 'A'}`);
}
export async function choosePlace(p, field, query, option) {
  const box = p.getByRole('combobox', { name: field });
  await box.click();
  await box.fill('');
  await box.pressSequentially(query, { delay: 60 });
  const opt = p.getByRole('option', { name: option }).first();
  await opt.waitFor({ timeout: 15000 });
  await opt.click();
}
export async function fillTrip(p, load = '42,000') {
  await choosePlace(p, 'Origin', 'Dallas', /^Dallas, TX/);
  await choosePlace(p, 'Destination', 'Denver', /^Denver, CO/);
  await setDeparture(p);
  const l = p.getByRole('textbox', { name: /Load weight/ });
  await l.fill(load);
  await p.getByText('25 mi', { exact: true }).click();
}
export const formRects = (p) => rects(p, {
  header: p.getByRole('banner'),
  chip: p.getByRole('button', { name: /Dallas, TX.*Denver/ }).first(),
  origin: p.locator('[data-field-control]').nth(0),
  destination: p.locator('[data-field-control]').nth(1),
  swap: p.getByRole('button', { name: 'Swap origin and destination' }),
  date: p.locator('[data-field-control]').nth(2),
  time: p.locator('[data-field-control]').nth(3),
  now: p.getByRole('button', { name: /^Now/ }),
  departureHelp: p.getByRole('group', { name: 'Departure', exact: true }).locator('p, [slot=description]').last(),
  load: p.locator('[data-field-control]').nth(4),
  interval: p.getByRole('radiogroup'),
  submit: p.getByRole('button', { name: 'Find routes' }),
  submitBar: p.locator('[data-submit-bar]'),
  form: p.locator('form[aria-label=Trip]'),
  map: p.getByRole('region', { name: /map/i }).first(),
  timeline: p.getByRole('region', { name: /timeline/i }).first(),
});
