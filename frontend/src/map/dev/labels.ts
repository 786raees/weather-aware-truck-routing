import type { HeatSample } from '../heatmap/lattice';
import type { HeatVariable } from '../heatmap/types';

export const LEVEL_NAMES = ['Low', 'Moderate', 'High', 'Severe', 'No Travel', 'Unknown'] as const;

export const VARIABLE_NAMES: Record<HeatVariable, string> = {
  overall: 'Overall',
  wind: 'Wind',
  rain: 'Rain',
  snow: 'Snow',
};

/** When the trip leaves, and the IANA zone its times are shown in. */
/** The hover readout when there is no node to read: before the heatmap loads, while it is
 * hidden, and while the pointer is off the corridor. */
export const HOVER_HINTS = {
  loading: 'The readout appears once the heatmap loads.',
  hidden: 'Show the heatmap to read a node.',
  idle: 'Point at the corridor to read the nearest node.',
} as const;

export interface Trip {
  readonly departureAt: string;
  readonly timeZone: string;
}

/**
 * FR-20's slider label for each hour, `Tue 2 PM CT · +6 h after departure`: departure plus
 * `hour`, in the trip's time zone, with minutes only when they are not :00.
 */
export function hourLabeller(trip: Trip): (hour: number) => string {
  const format = new Intl.DateTimeFormat('en-US', {
    weekday: 'short',
    hour: 'numeric',
    minute: '2-digit',
    timeZone: trip.timeZone,
    timeZoneName: 'shortGeneric',
  });
  const departure = Date.parse(trip.departureAt);
  return (hour) => {
    const parts = format.formatToParts(departure + hour * 3_600_000);
    const part = (type: Intl.DateTimeFormatPartTypes) =>
      parts.find((p) => p.type === type)?.value ?? '';
    const minute = part('minute');
    const time = minute === '00' ? part('hour') : `${part('hour')}:${minute}`;
    const zone = part('timeZoneName');
    return `${part('weekday')} ${time} ${part('dayPeriod')} ${zone} · +${hour} h after departure`;
  };
}

const NBSP = ' ';
const amount = (v: number | null, digits: number, unit: string): string =>
  v === null ? 'no data' : `${v.toFixed(digits)} ${unit}`;

/**
 * The hover readout, `Snow: Low · wind 4.1 mph, gusts 6.0 mph · rain 0.00 in/h · snow 0.00
 * in/h`. The level is named with its variable; each part keeps its words together, so a
 * narrow panel wraps only between parts.
 */
export function hoverText(variable: HeatVariable, sample: HeatSample): string {
  return [
    `${VARIABLE_NAMES[variable]}: ${LEVEL_NAMES[sample.level] ?? 'Unknown'}`,
    `wind ${amount(sample.windMph, 1, 'mph')}, gusts ${amount(sample.gustMph, 1, 'mph')}`,
    `rain ${amount(sample.rainInHr, 2, 'in/h')}`,
    `snow ${amount(sample.snowInHr, 2, 'in/h')}`,
  ]
    .map((part) => part.replaceAll(' ', NBSP))
    .join(`${NBSP}· `); // a wrap leaves the dot at the end of the line
}
