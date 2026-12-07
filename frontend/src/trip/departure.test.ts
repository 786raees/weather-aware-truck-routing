import { CalendarDate, parseDate, Time } from '@internationalized/date';
import { describe, expect, test } from 'vitest';
import {
  defaultDeparture,
  relativeDay,
  resolveDeparture,
  zoneAbbreviation,
  zoneName,
} from './departure';

const CHICAGO = 'America/Chicago';
const DENVER = 'America/Denver';
// 2026-12-08 07:52 CST
const NOW = Date.parse('2026-12-08T07:52:00-06:00');
const at = (date: string, time: string) => {
  const [y, m, d] = date.split('-').map(Number) as [number, number, number];
  const [hh, mm] = time.split(':').map(Number) as [number, number];
  return { date: new CalendarDate(y, m, d), time: new Time(hh, mm) };
};

describe('default departure (AC 6)', () => {
  test('07:52 in Chicago rounds up to 08:00 CST', () => {
    const wall = defaultDeparture(NOW, CHICAGO);
    expect(wall.date?.toString()).toBe('2026-12-08');
    expect(wall.time?.toString()).toBe('08:00:00');
    expect(zoneAbbreviation(NOW, CHICAGO)).toBe('CST');
  });

  test.each([
    ['2026-12-08T08:00:00.000-06:00', '08:00:00'], // on a quarter hour: kept
    ['2026-12-08T08:00:00.001-06:00', '08:15:00'],
    ['2026-12-08T23:50:00-06:00', '00:00:00'], // into the next day
  ])('%s → %s', (now, time) => {
    expect(defaultDeparture(Date.parse(now), CHICAGO).time?.toString()).toBe(time);
  });

  test('rounding over midnight moves the date too', () => {
    expect(
      defaultDeparture(Date.parse('2026-12-08T23:50:00-06:00'), CHICAGO).date?.toString(),
    ).toBe('2026-12-09');
  });
});

describe('the instant sent to the API (AC 7)', () => {
  test('08:00 in Denver is -07:00, the same wall clock in Chicago is -06:00', () => {
    const wall = at('2026-12-08', '08:00');
    expect(resolveDeparture(wall, DENVER, NOW)).toMatchObject({
      ok: true,
      iso: '2026-12-08T08:00:00-07:00',
    });
    expect(resolveDeparture(wall, CHICAGO, NOW)).toMatchObject({
      ok: true,
      iso: '2026-12-08T08:00:00-06:00',
    });
    expect(zoneAbbreviation(NOW, DENVER)).toBe('MST');
    expect(zoneName(NOW, CHICAGO)).toBe('Central Time');
  });

  test('summer time carries the daylight offset', () => {
    const july = Date.parse('2026-07-01T07:52:00-05:00');
    expect(resolveDeparture(at('2026-07-01', '08:00'), DENVER, july)).toMatchObject({
      iso: '2026-07-01T08:00:00-06:00',
    });
    expect(zoneAbbreviation(july, DENVER)).toBe('MDT');
  });
});

describe('allowed window: now − 15 min to now + 48 h (AC 8)', () => {
  const windowError =
    'Departure must be between Dec 8, 7:45 AM and Dec 10, 7:45 AM CST (up to 48 h ahead).';

  test.each([
    ['49 h ahead', '2026-12-10', '08:52'],
    ['20 min in the past', '2026-12-08', '07:32'],
    ['48 h 1 min ahead', '2026-12-10', '07:53'],
    ['16 min in the past', '2026-12-08', '07:36'],
  ])('%s is rejected with the window', (_, date, time) => {
    expect(resolveDeparture(at(date, time), CHICAGO, NOW)).toEqual({
      ok: false,
      error: windowError,
      problem: 'window',
    });
  });

  test('the window names quarter hours inside it, so its text holds for minutes', () => {
    // 7:37 and 7:52 round inward to 7:45: both named times are accepted.
    expect(resolveDeparture(at('2026-12-08', '07:45'), CHICAGO, NOW).ok).toBe(true);
    expect(resolveDeparture(at('2026-12-10', '07:45'), CHICAGO, NOW).ok).toBe(true);
    const later = resolveDeparture(at('2026-12-11', '08:00'), CHICAGO, NOW + 5 * 60_000);
    expect(later).toMatchObject({ error: windowError });
  });

  test.each([
    ['exactly 15 min ago', '2026-12-08', '07:37'],
    ['exactly 48 h ahead', '2026-12-10', '07:52'],
  ])('%s is accepted', (_, date, time) => {
    expect(resolveDeparture(at(date, time), CHICAGO, NOW).ok).toBe(true);
  });

  test('a missing date or time is its own error', () => {
    expect(resolveDeparture({ date: null, time: new Time(8) }, CHICAGO, NOW)).toEqual({
      ok: false,
      error: 'Enter a departure date.',
      problem: 'date',
    });
    expect(
      resolveDeparture({ date: new CalendarDate(2026, 12, 8), time: null }, CHICAGO, NOW),
    ).toEqual({ ok: false, error: 'Enter a departure time.', problem: 'time' });
  });
});

test('the departure date reads as a day relative to now in the zone', () => {
  const day = (iso: string) => relativeDay(parseDate(iso), NOW, CHICAGO);
  expect(day('2026-12-08')).toBe('Today');
  expect(day('2026-12-09')).toBe('Tomorrow');
  expect(day('2026-12-07')).toBe('Yesterday');
  expect(day('2026-12-10')).toBe('Thursday');
  // 07:52 in Chicago is already 03:52 on the 9th in Kiritimati (UTC+14).
  expect(relativeDay(parseDate('2026-12-09'), NOW, 'Pacific/Kiritimati')).toBe('Today');
});

describe('daylight saving (AC 9)', () => {
  test('02:30 on 2027-03-14 does not exist in Central Time', () => {
    const now = Date.parse('2027-03-13T12:00:00-06:00');
    expect(resolveDeparture(at('2027-03-14', '02:30'), CHICAGO, now)).toEqual({
      ok: false,
      error: 'This time does not exist in Central Time on that date.',
      problem: 'gap',
    });
    // Either side of the gap is fine.
    expect(resolveDeparture(at('2027-03-14', '01:59'), CHICAGO, now)).toMatchObject({
      iso: '2027-03-14T01:59:00-06:00',
    });
    expect(resolveDeparture(at('2027-03-14', '03:00'), CHICAGO, now)).toMatchObject({
      iso: '2027-03-14T03:00:00-05:00',
    });
  });

  test('01:30 on 2026-11-01 happens twice; the first (CDT, -05:00) is used', () => {
    const now = Date.parse('2026-10-31T12:00:00-05:00');
    expect(resolveDeparture(at('2026-11-01', '01:30'), CHICAGO, now)).toMatchObject({
      ok: true,
      iso: '2026-11-01T01:30:00-05:00',
    });
  });
});
