import { expect, test } from 'vitest';
import type { HeatSample } from '../heatmap/lattice';
import { hourLabeller, hoverText } from './labels';

test.each([
  [0, 'Tue 8 AM CT · +0 h after departure'],
  [6, 'Tue 2 PM CT · +6 h after departure'],
  [16, 'Wed 12 AM CT · +16 h after departure'],
  [48, 'Thu 8 AM CT · +48 h after departure'],
])('FR-20 label at +%i h', (hour, label) => {
  const labelAt = hourLabeller({
    departureAt: '2026-12-08T08:00:00-06:00',
    timeZone: 'America/Chicago',
  });
  expect(labelAt(hour)).toBe(label);
});

test('the label shows minutes when departure is not on the hour, in the trip’s own zone', () => {
  const label = hourLabeller({ departureAt: '2026-12-08T15:30:00Z', timeZone: 'America/Denver' });
  expect(label(1)).toBe('Tue 9:30 AM MT · +1 h after departure');
});

const sample: HeatSample = {
  row: 0,
  col: 0,
  level: 0,
  windMph: 4.1,
  gustMph: 6,
  rainInHr: 0,
  snowInHr: 0,
};

test('the hover names the level with its variable, then the values', () => {
  const text = hoverText('snow', sample);
  expect(text.replaceAll('\u00a0', ' ')).toBe(
    'Snow: Low · wind 4.1 mph, gusts 6.0 mph · rain 0.00 in/h · snow 0.00 in/h',
  );
  // A narrow panel may wrap only after a separator, so a line never starts with its dot.
  const parts = text.split(' · ');
  expect(parts).toHaveLength(4);
  for (const part of parts) expect(part).not.toContain(' ');
});

test('the hover says when a value or the level is missing', () => {
  const text = hoverText('overall', { ...sample, level: 5, gustMph: null, snowInHr: null });
  expect(text.replaceAll('\u00a0', ' ')).toBe(
    'Overall: Unknown · wind 4.1 mph, gusts no data · rain 0.00 in/h · snow no data',
  );
});
