import {
  CalendarDate,
  fromAbsolute,
  Time,
  toCalendarDateTime,
  toZoned,
  type ZonedDateTime,
} from '@internationalized/date';
import { limits } from '../api/limits';

const STEP_MS = 15 * 60 * 1000; // the default departure is rounded up to the next quarter hour

/** A departure as the user sees it: a wall-clock date and time, read in the trip's zone. */
export interface WallClock {
  readonly date: CalendarDate | null;
  readonly time: Time | null;
}

/** "Now" rounded up to the next 15 minutes, as a wall clock in `zone` (FR-02). */
export function defaultDeparture(nowMs: number, zone: string): WallClock {
  const zoned = fromAbsolute(Math.ceil(nowMs / STEP_MS) * STEP_MS, zone);
  return {
    date: new CalendarDate(zoned.year, zoned.month, zoned.day),
    time: new Time(zoned.hour, zoned.minute),
  };
}

// Building a DateTimeFormat costs far more than using one, and the form formats on every
// render: keep one per zone and options.
const formatters = new Map<string, Intl.DateTimeFormat>();
function formatter(zone: string, options: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
  const key = `${zone} ${JSON.stringify(options)}`;
  let found = formatters.get(key);
  if (!found) {
    found = new Intl.DateTimeFormat('en-US', { timeZone: zone, ...options });
    formatters.set(key, found);
  }
  return found;
}

const format = (ms: number, zone: string, options: Intl.DateTimeFormatOptions): string =>
  formatter(zone, options).format(ms);

const zonePart = (ms: number, zone: string, style: 'short' | 'longGeneric'): string =>
  formatter(zone, { timeZoneName: style })
    .formatToParts(ms)
    .find((part) => part.type === 'timeZoneName')?.value ?? zone;

/** "CST" or "CDT": the abbreviation in force at that instant. */
export const zoneAbbreviation = (ms: number, zone: string): string => zonePart(ms, zone, 'short');

/** "Central Time": the zone's name whatever the season. */
export const zoneName = (ms: number, zone: string): string => zonePart(ms, zone, 'longGeneric');

/** "Today", "Tomorrow", "Yesterday" or the weekday: where `date` falls from now in `zone`. */
export function relativeDay(date: CalendarDate, nowMs: number, zone: string): string {
  const now = fromAbsolute(nowMs, zone);
  const days = date.compare(new CalendarDate(now.year, now.month, now.day));
  if (days === 0) return 'Today';
  if (days === 1) return 'Tomorrow';
  if (days === -1) return 'Yesterday';
  return format(date.toDate(zone).getTime(), zone, { weekday: 'long' });
}

/** "8:00 AM" */
export const formatTime = (time: Time): string =>
  format(Date.UTC(2000, 0, 1, time.hour, time.minute), 'UTC', {
    hour: 'numeric',
    minute: '2-digit',
  });

/** Why there is no departure; the message is announced again only when this changes. */
export type DepartureProblem = 'date' | 'time' | 'gap' | 'window';

export type Departure =
  | { readonly ok: true; readonly zoned: ZonedDateTime; readonly iso: string }
  | { readonly ok: false; readonly error: string; readonly problem: DepartureProblem };

/**
 * The instant the API receives (ISO 8601 with offset), or why there is none. A wall clock in
 * the spring-forward gap does not exist; one in the fall-back hour is its first occurrence.
 */
export function resolveDeparture(wall: WallClock, zone: string, nowMs: number): Departure {
  if (!wall.date) return { ok: false, error: 'Enter a departure date.', problem: 'date' };
  if (!wall.time) return { ok: false, error: 'Enter a departure time.', problem: 'time' };
  const local = toCalendarDateTime(wall.date, wall.time);
  const zoned = toZoned(local, zone, 'earlier');
  if (toCalendarDateTime(zoned).compare(local) !== 0) {
    return {
      ok: false,
      error: `This time does not exist in ${zoneName(zoned.toDate().getTime(), zone)} on that date.`,
      problem: 'gap',
    };
  }
  const earliest = nowMs - limits.departure_earliest_s * 1000;
  const latest = nowMs + limits.departure_latest_s * 1000;
  const ms = zoned.toDate().getTime();
  if (ms < earliest || ms > latest) {
    // The ends are rounded inward to the quarter hour, so every time named is accepted and
    // the text changes every 15 minutes rather than with each clock tick.
    const first = Math.ceil(earliest / STEP_MS) * STEP_MS;
    const last = Math.floor(latest / STEP_MS) * STEP_MS;
    const when = (at: number) =>
      format(at, zone, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' });
    return {
      ok: false,
      error:
        `Departure must be between ${when(first)} and ${when(last)} ` +
        `${zoneAbbreviation(last, zone)} (up to ${limits.departure_latest_s / 3600} h ahead).`,
      problem: 'window',
    };
  }
  // toString() is "2026-12-08T08:00:00-06:00[America/Chicago]"; the API takes the offset form.
  return { ok: true, zoned, iso: zoned.toString().replace(/\[.*\]$/, '') };
}
