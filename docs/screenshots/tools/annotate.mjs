// Composes the raw captures into annotated figures (HTML/CSS rendered by Playwright).
// Usage (from frontend/): node ../docs/screenshots/tools/annotate.mjs [figure,...]
// Reads the captures in $SHOTS_DIR/raw and writes the figures to $SHOTS_DIR/out.
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { chromium, fromFrontend, WORK } from './lib.mjs';

const RAW = join(WORK, 'raw') + '/';
const OUT = join(WORK, 'out') + '/';
mkdirSync(OUT, { recursive: true });
const rawUrl = (name) => pathToFileURL(RAW + name).href;
const rect = (file) => JSON.parse(readFileSync(RAW + file + '.json', 'utf8'));
const FONT = fromFrontend.resolve('@fontsource-variable/inter/files/inter-latin-wght-normal.woff2');
// The app's tokens (frontend/src/design/tokens.ts), so the figures read as part of the product.
const T = {
  bg: '#eceef1', surface: '#ffffff', surfaceMuted: '#f4f5f7', border: '#e1e4e8', control: '#7b8490',
  text: '#161b22', muted: '#4e5763', accent: '#2b5a85', danger: '#b42318', land: '#f8f8f6',
  risk: { low: '#b46d0f', moderate: '#973e16', high: '#740604', severe: '#4a002a', noTravel: '#010055', unknown: '#71777d' },
  heatOpacity: { low: 0.28, moderate: 0.45, high: 0.6, severe: 0.74, noTravel: 0.88, unknown: 0.62 },
};

const CSS = `
@font-face { font-family: 'Inter Variable'; src: url('${pathToFileURL(FONT).href}') format('woff2'); font-weight: 100 900; }
* { box-sizing: border-box; }
html, body { margin: 0; background: transparent; }
body { font-family: 'Inter Variable', Inter, system-ui, sans-serif; color: ${T.text}; -webkit-font-smoothing: antialiased;
  font-feature-settings: 'cv11', 'ss01'; letter-spacing: -0.011em; }
.card { position: relative; display: inline-block; border-radius: 28px; padding: 44px 48px 48px;
  background: radial-gradient(120% 90% at 0% 0%, #fbfcfd 0%, #f1f3f6 55%, #e8ebef 100%);
  border: 1px solid #dde1e7; overflow: hidden; }
.head { margin-bottom: 28px; max-width: 980px; }
.eyebrow { font-size: 12px; font-weight: 600; letter-spacing: 0.08em; text-transform: uppercase; color: ${T.accent}; margin-bottom: 8px; }
.title { font-size: 26px; font-weight: 650; letter-spacing: -0.022em; line-height: 1.2; }
.sub { font-size: 15.5px; color: ${T.muted}; line-height: 1.5; margin-top: 8px; max-width: 860px; }
.frame { position: relative; background: ${T.surface}; border-radius: 14px; overflow: hidden;
  border: 1px solid #d5dae1; box-shadow: 0 1px 2px rgb(22 27 34 / .06), 0 18px 44px -8px rgb(22 27 34 / .18); }
.bar { height: 34px; display: flex; align-items: center; gap: 7px; padding: 0 14px; background: ${T.surfaceMuted}; border-bottom: 1px solid ${T.border}; }
.bar i { width: 10px; height: 10px; border-radius: 50%; background: #cfd4da; display: block; }
.bar span { margin: 0 auto; transform: translateX(-24px); font-size: 12px; color: ${T.muted}; font-weight: 500;
  background: ${T.surface}; border: 1px solid ${T.border}; border-radius: 999px; padding: 3px 14px; }
.shot { display: block; background-repeat: no-repeat; }
.badge { position: absolute; width: 26px; height: 26px; border-radius: 50%; background: ${T.accent}; color: #fff;
  font-size: 13px; font-weight: 650; line-height: 26px; text-align: center; letter-spacing: 0; font-variant-numeric: tabular-nums;
  box-shadow: 0 0 0 2.5px #fff, 0 3px 8px rgb(22 27 34 / .28); z-index: 3; }
.badge.danger { background: ${T.danger}; }
.badge.static { position: static; flex: none; }
svg.lines { position: absolute; inset: 0; pointer-events: none; z-index: 2; overflow: visible; }
.cap { position: absolute; display: flex; gap: 12px; width: 440px; }
.cap h4, .note h4 { margin: 2px 0 3px; font-size: 15.5px; font-weight: 620; line-height: 1.35; }
.cap p, .note p { margin: 0; font-size: 14px; line-height: 1.5; color: ${T.muted}; }
code { font-family: 'Inter Variable'; font-feature-settings: 'tnum'; font-size: 13px; background: #fff;
  border: 1px solid ${T.border}; border-radius: 5px; padding: 0 5px; color: ${T.text}; white-space: nowrap; }
.grid { display: grid; gap: 18px 32px; margin-top: 30px; }
.grid .item { display: flex; gap: 12px; }
.grid h4 { margin: 2px 0 3px; font-size: 15.5px; font-weight: 620; }
.grid p { margin: 0; font-size: 14px; line-height: 1.5; color: ${T.muted}; }
.foot { margin-top: 22px; font-size: 12.5px; color: #6b737e; }
.tag { display: inline-block; font-size: 11px; font-weight: 600; letter-spacing: .06em; text-transform: uppercase;
  color: ${T.muted}; background: #fff; border: 1px solid ${T.border}; border-radius: 999px; padding: 3px 9px; }
.legend { display: flex; gap: 6px; flex-wrap: wrap; }
.legend span { display: inline-flex; align-items: center; gap: 7px; font-size: 13px; font-weight: 550; background: #fff;
  border: 1px solid ${T.border}; border-radius: 999px; padding: 4px 11px 4px 5px; }
.legend b { width: 16px; height: 16px; border-radius: 50%; display: block; }
`;

/** Risk colour as the field draws it: the token at its heat opacity over the basemap land. */
function fieldColour(level) {
  const hex = T.risk[level], a = T.heatOpacity[level];
  const c = (i, h) => parseInt(h.slice(i, i + 2), 16);
  const mix = [1, 3, 5].map((i) => Math.round(c(i, hex) * a + c(i, T.land) * (1 - a)));
  return `rgb(${mix.join(' ')})`;
}
const LEVELS = [['low', 'Low'], ['moderate', 'Moderate'], ['high', 'High'], ['severe', 'Severe'], ['noTravel', 'No Travel'], ['unknown', 'Unknown']];
const swatch = (k) => k === 'unknown'
  ? `background: repeating-linear-gradient(135deg, ${T.risk.unknown} 0 2px, rgb(113 119 125 / .18) 2px 5px);`
  : k === 'noTravel'
    ? `background: radial-gradient(circle at 50% 50%, rgb(255 255 255 / .55) 0 1.4px, transparent 1.6px) 0 0 / 6px 6px, ${fieldColour(k)};`
    : `background: ${fieldColour(k)};`;
const legend = () => `<div class="legend">${LEVELS.map(([k, n]) => `<span><b style="${swatch(k)}"></b>${n}</span>`).join('')}</div>`;

/** A crop of a 2x raw capture, drawn at `s` CSS px per captured CSS px. */
function shot(file, vw, vh, crop, s = 1, extra = '') {
  const [x, y, w, h] = crop;
  return `<div class="shot" style="width:${w * s}px;height:${h * s}px;background-image:url('${rawUrl(file)}');
    background-size:${vw * s}px ${vh * s}px;background-position:${-x * s}px ${-y * s}px;${extra}"></div>`;
}
const header = (eyebrow, title, sub) => `<div class="head"><div class="eyebrow">${eyebrow}</div><div class="title">${title}</div>${sub ? `<div class="sub">${sub}</div>` : ''}</div>`;

// In-page layout: side captions are stacked without overlap, then each badge is joined to its
// target with an elbow leader; on-image badges get a straight leader to their target.
const LAYOUT = `
function layout() {
  const card = document.querySelector('.card');
  const cr = card.getBoundingClientRect();
  const svg = card.querySelector('svg.lines');
  const line = (d, dashed) => { const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    p.setAttribute('d', d); p.setAttribute('fill', 'none'); p.setAttribute('stroke', '${T.accent}');
    p.setAttribute('stroke-width', '1.5'); p.setAttribute('stroke-linejoin', 'round'); if (dashed) p.setAttribute('stroke-dasharray', '3 3'); svg.append(p); return p; };
  const dot = (x, y, danger) => { const c = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    c.setAttribute('cx', x); c.setAttribute('cy', y); c.setAttribute('r', 4.5); c.setAttribute('fill', danger ? '${T.danger}' : '${T.accent}');
    c.setAttribute('stroke', '#fff'); c.setAttribute('stroke-width', 2); svg.append(c); };
  // Side captions
  const caps = [...card.querySelectorAll('.cap')];
  const col = card.querySelector('[data-col]');
  if (caps.length) {
    const top0 = col.getBoundingClientRect().top - cr.top, bottom = col.getBoundingClientRect().bottom - cr.top;
    let prev = top0 - 999;
    const placed = caps.map((c) => { const want = +c.dataset.ty - 13; const t = Math.max(want, prev + 18); prev = t + c.offsetHeight; return t; });
    let over = prev - bottom;
    for (let i = caps.length - 1; i >= 0 && over > 0; i--) {
      const gap = i > 0 ? placed[i] - (placed[i - 1] + caps[i - 1].offsetHeight) - 18 : placed[i] - top0;
      for (let j = i; j < caps.length; j++) placed[j] -= Math.min(over, Math.max(gap, 0));
      over -= Math.min(over, Math.max(gap, 0));
    }
    const last = placed[caps.length - 1] + caps[caps.length - 1].offsetHeight;
    const room = card.clientHeight - 48 - last;
    if (room < 0) card.style.paddingBottom = (48 - room) + 'px';
    caps.forEach((c, i) => {
      c.style.top = placed[i] + 'px';
      const tx = +c.dataset.tx, ty = +c.dataset.ty, bx = c.offsetLeft, by = placed[i] + 13;
      const mx = bx - 26;
      line(Math.abs(by - ty) < 1 ? 'M' + tx + ',' + ty + 'H' + (bx - 2) : 'M' + tx + ',' + ty + 'H' + mx + 'V' + by + 'H' + (bx - 2));
      dot(tx, ty, c.dataset.tone === 'danger');
    });
  }
  // On-image badges
  for (const b of card.querySelectorAll('.badge[data-tx]')) {
    const tx = +b.dataset.tx, ty = +b.dataset.ty, bx = b.offsetLeft + 13, by = b.offsetTop + 13;
    if (Math.hypot(tx - bx, ty - by) > 16) { line('M' + bx + ',' + by + 'L' + tx + ',' + ty); dot(tx, ty, b.classList.contains('danger')); }
  }
  document.body.dataset.done = '1';
}
document.fonts.ready.then(() => requestAnimationFrame(layout));
`;

/** Keeps a number with its unit (and ≥ with its number) on one line. */
const nb = (html) => html.replace(/(\d) (min|h|mi|mph|lb|s|ms|px|×)(?=[\s.,;:)<”]|$)/g, '$1&nbsp;$2').replace(/(≥|×|−|\+) (\d)/g, '$1&nbsp;$2');
function page(body, width, style = '') {
  return `<!doctype html><html><head><meta charset="utf-8"><style>${CSS}</style></head><body>
  <div class="card" style="width:${width}px;${style}">${nb(body)}<svg class="lines"></svg></div><script>${LAYOUT}</script></body></html>`;
}

/**
 * A panel crop on the left and stacked captions on the right, each joined to its field.
 * `items`: { n, x, y (capture CSS px), title, body, tone }.
 */
function panelFigure({ eyebrow, title, sub, file, vw = 1440, vh = 900, crop, items, extra = '', foot = '', after = '', width = 1120 }) {
  const PAD_L = 48, HEAD = 0; // positions are resolved in-page relative to the card
  const [cx, cy, cw, ch] = crop;
  const colLeft = PAD_L + cw + 120;
  const caps = items.map((it) => `<div class="cap" data-tone="${it.tone ?? ''}" data-tx="__X${it.n}" data-ty="__Y${it.n}" style="left:${colLeft}px;width:${width - colLeft - 48}px">
      <div class="badge static ${it.tone ?? ''}">${it.n}</div><div><h4>${it.title}</h4><p>${it.body}</p></div></div>`).join('');
  const body = `${header(eyebrow, title, sub)}
    <div style="display:flex;gap:120px;position:relative" data-row>
      <div class="frame" data-frame style="flex:none">${shot(file, vw, vh, crop)}</div>
      <div data-col style="position:relative;flex:1;height:${ch}px">${extra}</div>
    </div>${after}${foot ? `<div class="foot">${foot}</div>` : ''}${caps}`;
  // Target coordinates depend on where the frame lands; patch them in-page before layout.
  const targets = Object.fromEntries(items.map((it) => [it.n, [it.x - cx, it.y - cy]]));
  return page(body, width).replace('<script>', `<script>
    {
      const card = document.querySelector('.card'); const f = card.querySelector('[data-frame]');
      const fr = f.getBoundingClientRect(), cr = card.getBoundingClientRect();
      const T = ${JSON.stringify(targets)};
      for (const c of card.querySelectorAll('.cap')) { const n = c.querySelector('.badge').textContent;
        c.dataset.tx = fr.left - cr.left + 1 + T[n][0]; c.dataset.ty = fr.top - cr.top + 1 + T[n][1]; }
    }
  `);
}

/** A framed full screenshot with badges on it and a caption grid below. */
function fullFigure({ eyebrow, title, sub, file, vw = 1440, vh = 900, crop = [0, 0, vw, vh], s, barText, items, cols = 3, width = 1120, after = '' }) {
  const [cx, cy, cw, ch] = crop;
  const fw = width - 96;
  const scale = s ?? (fw - 2) / cw;
  const BAR = barText ? 34 : 0;
  const badges = items.map((it) => {
    const tx = (it.x - cx) * scale + 1, ty = (it.y - cy) * scale + 1 + BAR;
    const bx = tx + (it.dx ?? 0) - 13, by = ty + (it.dy ?? 0) - 13;
    return `<div class="badge ${it.tone ?? ''}" data-tx="${tx}" data-ty="${ty}" style="left:${bx}px;top:${by}px">${it.n}</div>`;
  }).join('');
  const grid = items.filter((it) => it.title).map((it) => `<div class="item"><div class="badge static ${it.tone ?? ''}">${it.n}</div><div><h4>${it.title}</h4><p>${it.body}</p></div></div>`).join('');
  const body = `${header(eyebrow, title, sub)}
    <div class="frame" data-frame style="width:${cw * scale + 2}px">${barText ? `<div class="bar"><i></i><i></i><i></i><span>${barText}</span></div>` : ''}
      ${shot(file, vw, vh, crop, scale)}
      <svg class="lines"></svg>${badges}</div>
    <div class="grid" style="grid-template-columns:repeat(${cols},1fr)">${grid}</div>${after}`;
  // Badges and their leaders live inside the frame: draw them in the frame's own svg.
  return page(body, width).replace(`<svg class="lines"></svg></div><script>`, `</div><script>`).replace('function layout() {\n  const card = document.querySelector(\'.card\');', 'function layout() {\n  const card = document.querySelector(\'[data-frame]\') ;');
}

// ---------------------------------------------------------------- figures
const F = {};
const mid = (r, side = 'right', pad = 0) => ({ x: side === 'right' ? r.x + r.width + pad : side === 'left' ? r.x - pad : r.x + r.width / 2, y: r.y + r.height / 2 });

F['overview-desktop'] = () => {
  const r = rect('desktop');
  return fullFigure({
    eyebrow: 'Tour · 1 of 7', title: 'Plan a trip on one screen',
    sub: 'Desktop layout at 1440 × 900: the trip planner on the left, the US map beside it and the 0–48 h forecast timeline underneath.',
    file: 'desktop.png', barText: 'Weather-Aware Truck Routing', cols: 2,
    items: [
      { n: 1, x: 399, y: 330, dx: 44, dy: 0, title: 'Trip planner panel', body: 'The value statement, a one-click example trip and the trip form. Its DOM order is the tab order: skip link → panel → map → timeline.' },
      { n: 2, ...mid(r.chip), dx: 40, dy: 0, title: 'Try the example', body: 'Fills Dallas, TX → Denver, CO with a 42,000 lb load, so a first-time visitor can see a full trip without typing.' },
      { n: 3, x: 1357, y: 510, dx: 0, dy: 0, title: 'Map (MapLibre GL, lazy-loaded)', body: 'OpenFreeMap Positron, muted with the app\'s tokens so that risk is the only saturated colour on screen. Routes and the heatmap are drawn here in later stories.' },
      { n: 4, x: 640, y: 868, dx: 0, dy: -44, title: 'Forecast timeline', body: 'Departure to +48 h. It reads “Available after a search” until the search flow lands; the heatmap scrubber it will drive is shown in the dev harness below.' },
    ],
  });
};

const formItems = (r) => [
  { n: 1, ...mid(r.origin), title: 'Origin', body: 'Live US place search (<code>/api/v1/places</code>, lower 48 only). Starts at 3 letters, waits 250 ms after the last key, shows up to 5 places. The ✓ means a suggestion was chosen; editing un-resolves it.' },
  { n: 2, ...mid(r.destination), title: 'Destination and Swap', body: 'Same search. Must be at least 1 mi from the origin. Swap exchanges the two fields.' },
  { n: 3, ...mid(r.time), title: 'Departure date and time', body: 'A wall clock in the <b>origin\'s</b> time zone (CST/CDT shown). Window: now − 15 min to now + 48 h. Defaults to now, rounded up to the next 15 min; <b>Now</b> resets it.' },
  { n: 4, x: r.departureHelp.x + 290, y: r.departureHelp.y + r.departureHelp.height / 2, title: 'Day and zone, in words', body: '“Tomorrow · Central Time, the origin\'s time zone.” The API gets one ISO 8601 instant with its offset.' },
  { n: 5, ...mid(r.load), title: 'Load weight (cargo)', body: '<code>0–80,000 lb</code>, whole pounds, commas allowed. Drives the wind load rules: <code>45–54 mph + &gt;30,000 lb → No Travel</code>, <code>35–44 mph + &gt;40,000 lb → Severe</code>. Routes are always for an 80,000 lb gross truck.' },
  { n: 6, ...mid(r.interval), title: 'Checkpoint every 10 / 25 / 50 mi', body: 'How often weather is sampled along each route, at the truck\'s ETA there. 25 mi by default: a 612 mi route gets 26 checkpoints.' },
  { n: 7, ...mid(r.submit), title: 'Find routes', body: 'Active once every field is valid. Until then it stays focusable and names the first thing to fix. (The search itself is the next story.)' },
];

F['trip-form-fields'] = () => {
  const r = rect('desktop');
  return panelFigure({
    eyebrow: 'Tour · 2 of 7', title: 'The trip form, field by field',
    sub: 'Only valid, unambiguous input gets through: resolved places, a departure instant in the origin\'s time zone, a cargo weight and a checkpoint interval.',
    file: 'desktop.png', crop: [0, r.origin.y - 46, 400, 836 - (r.origin.y - 46)], items: formItems(r), width: 1160,
  });
};

F['place-autocomplete'] = () => {
  const r = rect('autocomplete');
  return panelFigure({
    eyebrow: 'Tour · 3 of 7', title: 'Place search with real suggestions',
    sub: 'Typing “denver” in Destination, answered live by the Django API from Geoapify. Keyboard: ↓ opens and moves, Enter chooses, Esc closes.',
    file: 'autocomplete.png', crop: [0, r.origin.y - 46, 400, 836 - (r.origin.y - 46)], width: 1120,
    items: [
      { n: 1, ...mid(r.origin), title: 'Resolved origin', body: 'Chosen from the list, so it carries coordinates and its IANA time zone (<code>America/Chicago</code>).' },
      { n: 2, ...mid(r.destination), title: 'Typed text', body: 'Searches start at 3 characters, 250 ms after the last key. A search the text has moved past is cancelled.' },
      { n: 3, ...mid(r.option0), title: 'Highlighted suggestion', body: 'Same-named places are told apart by state. Only lower-48 places are offered; states and countries are dropped because a centroid is no trip end.' },
      { n: 4, ...mid(r.lastOption), title: 'At most 5 results', body: 'Answers are validated with Zod before they reach the list and cached for 24 h on the server, so a repeated query costs nothing.' },
      { n: 5, x: 300, y: 806, title: 'Why Find routes is not ready', body: '“Choose a destination from the list.” Typed text alone never counts as a place.' },
    ],
  });
};

F['form-validation'] = () => {
  const r = rect('validation');
  const errs = Object.fromEntries(r.errors.map((e) => [e.text.slice(0, 12), e]));
  const e = (k) => r.errors.find((x) => x.text.startsWith(k));
  const sameMsg = r.errors.filter((x) => x.text.startsWith('Origin and'))[0];
  const reason = r.errors.filter((x) => x.text.startsWith('Origin and'))[1];
  void errs;
  const inset = `<div style="display:flex;gap:118px;align-items:center;margin-top:28px">
      <div class="frame" style="flex:none">${shot('validation-dst.png', 1440, 900, [0, 427, 400, 146])}</div>
      <div style="display:flex;gap:12px"><div class="badge static danger">5</div><div class="note"><div><h4>Times that do not exist</h4>
      <p>2:30 AM on the spring-forward night (here Mar 14, 2027) is rejected: “This time does not exist in Central Time on that date.” A fall-back time takes its first occurrence.</p></div></div></div></div>`;
  return panelFigure({
    eyebrow: 'Tour · 4 of 7', title: 'Validation that explains itself',
    sub: 'A blocked submit marks every unfinished field and moves focus to the first. Each message sits under its field, is linked with <code>aria-describedby</code> and is announced.',
    file: 'validation.png', crop: [0, r.origin.y - 46, 400, 836 - (r.origin.y - 46)], width: 1180,
    items: [
      { n: 1, x: sameMsg.x + sameMsg.width + 8, y: sameMsg.y + 9, tone: 'danger', title: 'Same place', body: 'Origin and destination less than 1 mi apart (haversine, same radius as the API).' },
      { n: 2, x: 380, y: e('Departure').y + 18, tone: 'danger', title: 'Outside the 48 h window', body: 'The message names the exact quarter hours that are allowed, in the trip\'s zone.' },
      { n: 3, x: e('Enter whole').x + e('Enter whole').width + 8, y: e('Enter whole').y + 9, tone: 'danger', title: 'Load out of range', body: 'Whole pounds from 0 to 80,000 only. An empty load is flagged only after a submit is tried.' },
      { n: 4, x: reason.x + reason.width - 40, y: reason.y + 9, title: 'Find routes says why', body: 'It stays focusable (<code>aria-disabled</code>) with the first reason, in field order.' },
    ],
    after: inset,
  });
};

F['heatmap-corridor'] = () => {
  const r = rect('heatmap');
  return fullFigure({
    eyebrow: 'Tour · 5 of 7', title: 'Forecast risk along the corridor, hour by hour',
    sub: 'The WebGL2 heatmap layer on its dev harness (<code>/__dev/heatmap/</code>), with a synthetic storm band moving east across the Dallas → Denver corridor. Shown at departure + 10 h.',
    file: 'heatmap.png', barText: 'Heatmap dev harness · /__dev/heatmap/?fixture=moving', cols: 3,
    items: [
      { n: 1, x: 1235, y: 420, dx: 75, dy: 0, title: 'Corridor field', body: 'Lattice nodes whose 0.5° cells touch the 30 mi buffer around the routes, each classified for 49 hours. One texture upload per response.' },
      { n: 2, x: 680, y: 250, dx: 62, dy: 60, title: 'No Travel', body: 'Navy with sparse dots, so the worst level never rests on hue alone.' },
      { n: 3, x: 805, y: 380, dx: 58, dy: 22, title: 'Unknown', body: 'A node without data is hatched, never painted Low.' },
      { n: 4, x: 432, y: r.slider.y + 22, dx: 30, dy: 0, title: 'Hour slider and Play, 0–48 h', body: 'Labelled in the trip\'s zone (“Tue 6 PM CT · +10 h”). Play runs at 2 h/s. Scrubbing changes one shader uniform: no request, no layer rebuilt.' },
      { n: 5, x: 432, y: r.variable.y + 22, dx: 30, dy: 0, title: 'Variable', body: 'Overall, or the level wind, rain or snow alone gives (wind after the load rules).' },
      { n: 6, x: 432, y: r.lattice.y + 9, dx: 30, dy: 0, title: 'Lattice and coverage', body: '0.5° here; 1.0° or 2.0° when a corridor is large or the weather quota is short. Unknown nodes are counted.' },
    ],
    after: `<div style="margin-top:26px;display:flex;align-items:center;gap:14px"><span class="tag">Field colours</span>${legend()}</div>`,
  });
};

F['heatmap-closeup'] = () => {
  const r = rect('closeup');
  return fullFigure({
    eyebrow: 'Tour · 6 of 7', title: 'Close up: how the field encodes risk',
    sub: 'Zoomed in between Raton Pass and Amarillo at the same hour. Each node\'s cell shows its own level\'s exact colour at its core; colours blend only in a narrow band between nodes.',
    file: 'closeup.png', crop: [0, 0, 1440, 900], cols: 2,
    items: [
      { n: 1, x: r.hover.x, y: r.hover.y, dx: 64, dy: -60, title: 'Pointer here: No Travel', body: 'Hover reads the nearest node: <code>wind 56.0 mph, gusts 78.4 mph</code>. Wind of 55 mph or more is No Travel for any load.' },
      { n: 2, x: 700, y: 300, dx: 80, dy: -70, title: 'Unknown hatch', body: 'Diagonal stripes in the neutral Unknown token, at full strength up to the blend band.' },
      { n: 3, x: 492, y: 387, dx: 83, dy: -87, title: 'Blend band', body: '±0.33 cell around the midline between two nodes; it mixes colours, never invents an in-between level.' },
      { n: 4, x: 432, y: r.readout.y + r.readout.height / 2, dx: 34, dy: 0, title: 'Readout', body: 'The same numbers a checkpoint card shows, each inside its own level\'s band.' },
    ],
    after: `<div style="margin-top:26px;display:flex;align-items:center;gap:14px"><span class="tag">Field colours</span>${legend()}</div>`,
  });
};

F['responsive-layouts'] = () => {
  const H = 540;
  const device = (file, vw, vh, label, note, radius) => {
    const s = H / vh;
    return `<div style="display:flex;flex-direction:column;align-items:center;gap:18px">
      <div style="padding:10px;background:#161b22;border-radius:${radius}px;box-shadow:0 22px 50px -12px rgb(22 27 34 / .35), inset 0 0 0 1.5px #3a414b">
        <div style="border-radius:${radius - 9}px;overflow:hidden;background:#fff">${shot(file, vw, vh, [0, 0, vw, vh], s)}</div></div>
      <div style="text-align:center;max-width:${vw * s + 40}px"><div style="font-size:15.5px;font-weight:620">${label}</div>
      <div style="font-size:13.5px;color:${T.muted};line-height:1.45;margin-top:3px">${note}</div></div></div>`;
  };
  const body = `${header('Tour · 7 of 7', 'From 360 px phones to desktop', 'The layout is picked from the token breakpoints. Every control keeps a 44 px target.')}
    <div style="display:flex;gap:40px;align-items:flex-start;justify-content:center">
      ${device('tablet.png', 768, 1024, 'Tablet · 768 × 1024', 'A floating panel that hugs its content; the tab collapses it.', 30)}
      ${device('phone-peek.png', 360, 780, 'Phone · 360 × 780', 'Map on top, timeline pinned above a bottom sheet at its peek.', 38)}
      ${device('phone.png', 360, 780, 'Phone · sheet expanded', 'The sheet snaps open with CSS scroll-snap; its header toggles it.', 38)}
    </div>`;
  return page(body, 1160);
};

F['accessibility-fallbacks'] = () => {
  const f = rect('focus');
  const tile = (title, note, inner) => `<div style="display:flex;flex-direction:column;gap:16px;width:336px">
      <div class="frame" style="width:338px">${inner}</div>
      <div><div style="font-size:15.5px;font-weight:620">${title}</div><div style="font-size:13.5px;color:${T.muted};line-height:1.5;margin-top:3px">${note}</div></div></div>`;
  const y0 = f.load.y - 38, fh = f.submit.y + f.submit.height + 24 - y0, oh = Math.round((fh * 0.84 * 440) / 336);
  const body = `${header('Accessibility and failure states', 'Works by keyboard, and says so when something is missing', 'WCAG 2.1 AA: text at least 4.5:1, controls and the focus ring at least 3:1, risk never told by colour alone. Accessibility&nbsp;≥&nbsp;95 is a hard Lighthouse gate in CI.')}
    <div style="display:flex;gap:28px;align-items:flex-start;justify-content:space-between">
      ${tile('Visible focus', 'Tab from Load weight lands on the checkpoint interval: a 2 px ring with a 2 px offset. Arrow keys move between 10, 25 and 50 mi.', shot('focus.png', 1440, 900, [0, y0, 400, fh], 0.84))}
      ${tile('No WebGL2', 'The map chunk never runs; the map area explains why, and trip planning still works.', shot('nowebgl.png', 1440, 900, [700, 405 - oh / 2, 440, oh], 336 / 440))}
      ${tile('Basemap unavailable', 'If the style fails or takes over 10 s, the map falls back to plain land and offers Retry.', shot('nobasemap.png', 1440, 900, [1000, 0, 440, oh], 336 / 440))}
    </div>`;
  return page(body, 1160);
};

F['banner'] = () => {
  const W = 1280, H = 420;
  const body = `<div style="position:relative;height:${H - 88}px">
    <div style="position:absolute;left:0;top:18px;width:560px;z-index:2">
      <div style="display:flex;align-items:center;gap:12px;margin-bottom:22px">
        <div style="width:44px;height:44px;border-radius:11px;background:#161b22;display:grid;place-items:center">
          <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="6" cy="18" r="2.2"/><circle cx="18" cy="6" r="2.2"/><path d="M7.6 16.4 16.4 7.6"/></svg></div>
        <span class="tag">React · Django · WebGL2</span></div>
      <div style="font-size:48px;font-weight:700;letter-spacing:-0.035em;line-height:1.05">Weather-Aware<br>Truck Routing</div>
      <div style="font-size:19px;color:${T.muted};line-height:1.45;margin-top:18px;max-width:500px">Compare truck routes by the weather each one meets at your ETA, with a 0–48 h risk heatmap along the corridor.</div>
      <div style="margin-top:26px">${legend()}</div>
    </div>
    <div style="position:absolute;right:-48px;top:-44px;width:640px;height:${H}px;overflow:hidden;
      -webkit-mask-image:linear-gradient(90deg,transparent 0,#000 120px);mask-image:linear-gradient(90deg,transparent 0,#000 120px)">
      ${shot('heatmap.png', 1440, 900, [520, 20, 860, 571], 640 / 860)}</div>
  </div>`;
  return page(body, W, `padding:44px 48px;height:${H}px`);
};

// ---------------------------------------------------------------- render
const only = process.argv[2]?.split(',');
const b = await chromium.launch();
const ctx = await b.newContext({ deviceScaleFactor: 2, viewport: { width: 1400, height: 900 } });
const p = await ctx.newPage();
for (const [name, make] of Object.entries(F)) {
  if (only && !only.includes(name)) continue;
  const file = OUT + name + '.html';
  writeFileSync(file, make());
  await p.goto(pathToFileURL(file).href);
  await p.waitForFunction(() => document.body.dataset.done === '1');
  await p.waitForTimeout(150);
  await p.locator('.card').screenshot({ path: OUT + name + '.png', omitBackground: true });
  console.log('wrote', name);
}
await b.close();
