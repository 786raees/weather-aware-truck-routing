import { browser, page, fillTrip, formRects, rects, save, setDeparture, choosePlace, BASE, OUT } from './lib.mjs';
const only = process.argv[2];
const want = (k) => !only || only.split(',').includes(k);
const b = await browser();

async function open(w, h, path = '/', opts) {
  const p = await page(b, w, h, opts);
  await p.goto(BASE + path);
  return p;
}
async function ready(p) {
  await p.getByRole('combobox', { name: 'Origin' }).waitFor();
  await p.waitForTimeout(2500);
}
/** Scroll the panel so the statement sits cleanly under the header (no half-cut eyebrow). */
async function panelTo(p, eyebrow = false) {
  await p.evaluate((eyebrow) => {
    const form = document.querySelector('form[aria-label=Trip]');
    let s = form.parentElement;
    while (s && !(s.scrollHeight > s.clientHeight + 2 && getComputedStyle(s).overflowY !== 'visible')) s = s.parentElement;
    if (!s) return;
    const heading = eyebrow
      ? [...document.querySelectorAll('p, span, div, h2')].find((e) => e.children.length === 0 && /^trip planner$/i.test(e.textContent.trim()))
      : [...document.querySelectorAll('p, h1, h2')].find((e) => /Compare truck routes/.test(e.textContent));
    const top = s.getBoundingClientRect().top;
    s.scrollTop += heading.getBoundingClientRect().top - top - (eyebrow ? 10 : 14);
  }, eyebrow);
  await p.waitForTimeout(300);
}
const settle = async (p, ms = 1500) => { await p.mouse.move(1, 1); await p.waitForTimeout(ms); };

if (want('desktop')) {
  const p = await open(1440, 900); await ready(p);
  await fillTrip(p); await p.evaluate(() => document.activeElement?.blur()); await panelTo(p, true); await settle(p, 2500);
  await p.screenshot({ path: OUT + 'desktop.png' });
  save('desktop', await formRects(p));
  await p.context().close();
}

if (want('autocomplete')) {
  const p = await open(1440, 900); await ready(p);
  await choosePlace(p, 'Origin', 'Dallas', /^Dallas, TX/);
  const box = p.getByRole('combobox', { name: 'Destination' });
  await box.click();
  await box.pressSequentially('denver', { delay: 90 });
  await p.getByRole('option').first().waitFor({ timeout: 15000 });
  await p.waitForTimeout(800);
  await p.keyboard.press('ArrowDown');
  await p.waitForTimeout(400);
  await p.screenshot({ path: OUT + 'autocomplete.png' });
  const r = await formRects(p);
  Object.assign(r, await rects(p, { listbox: p.getByRole('listbox'), option0: p.getByRole('option').nth(0), option1: p.getByRole('option').nth(1), lastOption: p.getByRole('option').last() }));
  r.options = await p.getByRole('option').allInnerTexts();
  save('autocomplete', r);
  await p.context().close();
}

if (want('validation')) {
  const p = await open(1440, 900); await ready(p);
  await choosePlace(p, 'Origin', 'Dallas', /^Dallas, TX/);
  await choosePlace(p, 'Destination', 'Dallas', /^Dallas, TX/);
  await setDeparture(p, { daysAhead: 3, hour: 9 });
  await p.getByRole('textbox', { name: /Load weight/ }).fill('95,000');
  await p.getByRole('button', { name: 'Find routes' }).click({ force: true });
  await p.waitForTimeout(600);
  await panelTo(p);
  await settle(p, 800);
  await p.screenshot({ path: OUT + 'validation.png' });
  const r = await formRects(p);
  r.errors = await p.evaluate(() => [...document.querySelectorAll('form [id]')].filter((e) => /error|must|same|exist|between|Choose|Enter|Fix/i.test(e.textContent) && e.children.length < 3 && e.textContent.length < 160).map((e) => { const b = e.getBoundingClientRect(); return { text: e.textContent, x: b.x, y: b.y, width: b.width, height: b.height }; }));
  r.submitText = await p.locator('[data-submit-bar]').innerText();
  save('validation', r);
  // DST: 2:30 AM on the spring-forward night does not exist in Central Time.
  await setDeparture(p, { date: new Date(2027, 2, 14), hour: 2, minute: 30 });
  await p.evaluate(() => document.activeElement?.blur());
  await p.waitForTimeout(600);
  await settle(p, 500);
  await p.screenshot({ path: OUT + 'validation-dst.png' });
  const d = await formRects(p);
  d.departureText = await p.getByRole('group', { name: 'Departure', exact: true }).innerText();
  save('validation-dst', d);
  await p.context().close();
}

if (want('heatmap')) {
  const p = await open(1440, 900, '/__dev/heatmap/?fixture=moving');
  await p.waitForFunction(() => window.__heatmapHarness?.controller?.map?.loaded?.());
  await p.waitForTimeout(4000);
  const s = p.getByRole('slider');
  await s.focus();
  for (let i = 0; i < 10; i++) await p.keyboard.press('ArrowRight');
  await settle(p, 1500);
  await p.screenshot({ path: OUT + 'heatmap.png' });
  const r = await rects(p, { slider: s, play: p.getByRole('button', { name: 'Play' }), variable: p.getByRole('combobox', { name: /Variable/ }), fixture: p.getByRole('combobox', { name: /Fixture/ }), toggle: p.getByText('Show heatmap'), hour: p.getByText(/after departure/), lattice: p.getByText(/lattice/) });
  r.hourText = await p.getByText(/after departure/).innerText();
  save('heatmap', r);
  await p.context().close();
}

if (want('closeup')) {
  const p = await open(1440, 900, '/__dev/heatmap/?fixture=moving');
  await p.waitForFunction(() => window.__heatmapHarness?.controller?.map?.loaded?.());
  await p.waitForTimeout(3000);
  const s = p.getByRole('slider');
  await s.focus();
  for (let i = 0; i < 10; i++) await p.keyboard.press('ArrowRight');
  const center = JSON.parse(process.env.CLOSEUP ?? '{"lng":-102.6,"lat":36.6,"zoom":7.1}');
  await p.evaluate((c) => window.__heatmapHarness.controller.map.jumpTo({ center: [c.lng, c.lat], zoom: c.zoom }), center);
  await p.evaluate(() => document.activeElement?.blur());
  await p.waitForTimeout(3500);
  const hx = Number(process.env.HOVER_X ?? 436), hy = Number(process.env.HOVER_Y ?? 250);
  await p.mouse.move(hx, hy, { steps: 5 });
  await p.waitForTimeout(1200);
  await p.screenshot({ path: OUT + 'closeup.png' });
  const r = await rects(p, { readout: p.getByText(/· wind/).first(), hour: p.getByText(/after departure/) });
  r.readoutText = await p.getByText(/· wind/).first().innerText().catch(() => null);
  r.hover = { x: hx, y: hy };
  save('closeup', r);
  await p.context().close();
}

if (want('devices')) {
  for (const [name, w, h] of [['tablet', 768, 1024], ['phone', 360, 780]]) {
    const p = await open(w, h, '/', { isMobile: name === 'phone', hasTouch: name === 'phone' }); await ready(p);
    if (name === 'phone') {
      await settle(p, 2500);
      await p.screenshot({ path: OUT + 'phone-peek.png' });
    }
    await fillTrip(p);
    await p.evaluate(() => document.activeElement?.blur());
    if (name === 'phone') await panelTo(p);
    await settle(p, 2500);
    await p.screenshot({ path: OUT + name + '.png' });
    save(name, await formRects(p));
    await p.context().close();
  }
}

if (want('a11y')) {
  const p = await open(1440, 900); await ready(p);
  await fillTrip(p);
  await panelTo(p);
  await p.getByRole('textbox', { name: /Load weight/ }).focus();
  await p.keyboard.press('Tab');
  await p.waitForTimeout(500);
  await p.screenshot({ path: OUT + 'focus.png' });
  save('focus', await formRects(p));
  await p.context().close();

  // A browser without WebGL2: the map never loads and the map area says why.
  const q = await page(b, 1440, 900);
  await q.addInitScript(() => {
    const get = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (type, ...a) { return /webgl/.test(type) ? null : get.call(this, type, ...a); };
  });
  await q.goto(BASE + '/'); await ready(q);
  await q.screenshot({ path: OUT + 'nowebgl.png' });
  save('nowebgl', await rects(q, { notice: q.getByRole('region', { name: /map/i }).getByText(/WebGL/).first(), map: q.getByRole('region', { name: /map/i }).first() }));
  await q.context().close();

  // The basemap style cannot be reached: plain land fill, a banner and Retry.
  const r = await page(b, 1440, 900);
  await r.route(/openfreemap\.org/, (route) => route.abort());
  await r.goto(BASE + '/'); await ready(r);
  await r.waitForTimeout(4000);
  await r.screenshot({ path: OUT + 'nobasemap.png' });
  save('nobasemap', await rects(r, { notice: r.getByText(/Basemap unavailable/).first(), retry: r.getByRole('button', { name: /Retry/ }).first(), map: r.getByRole('region', { name: /map/i }).first() }));
  await r.context().close();
}
await b.close();
