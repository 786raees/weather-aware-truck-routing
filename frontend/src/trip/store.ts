import { getLocalTimeZone, type CalendarDate, type Time } from '@internationalized/date';
import { create } from 'zustand';
import { limits } from '../api/limits';
import type { Place } from '../api/schemas';
import { defaultDeparture, type WallClock } from './departure';
import { EXAMPLE_TRIP } from './example';

export type PlaceFieldName = 'origin' | 'destination';

/** A place field: what is typed, and the place it resolves to (only by choosing one, FR-01). */
export interface PlaceField {
  readonly text: string;
  readonly place: Place | null;
  /** The last chosen place's zone, kept while the text is edited and dropped once it is empty. */
  readonly zone: string | null;
}

interface TripFormState {
  readonly origin: PlaceField;
  readonly destination: PlaceField;
  readonly departure: WallClock;
  /**
   * Whether the user set the date or time. Until then the departure is the default (the next
   * quarter hour in the trip's zone) and follows the clock and the zone; after, it is theirs.
   */
  readonly departureTouched: boolean;
  /** The zone changed under a departure the user set, which kept its wall clock (FR-02). */
  readonly zoneNote: boolean;
  readonly loadText: string;
  readonly intervalMi: number;
}

interface TripFormActions {
  setText(field: PlaceFieldName, text: string): void;
  choose(field: PlaceFieldName, place: Place): void;
  swap(): void;
  setDate(date: CalendarDate | null): void;
  setTime(time: Time | null): void;
  /** "Now": the current time rounded up to the next 15 minutes, in the trip's zone. */
  resetDeparture(nowMs: number): void;
  /** The clock moved: an untouched default moves with it, so it never falls out of range. */
  tick(nowMs: number): void;
  setLoadText(text: string): void;
  setIntervalMi(mi: number): void;
  fillExample(): void;
}

/** Suggestions read "Dallas, TX": every place is in the US (A-08). */
export const placeText = (place: Place): string => place.label.replace(/, USA$/, '');

/** The zone the departure is read in: the origin's, else the browser's (FR-02). */
export const tripZone = (state: Pick<TripFormState, 'origin'>): string =>
  state.origin.zone ?? getLocalTimeZone();

export const initialTripForm = (nowMs: number): TripFormState => ({
  origin: { text: '', place: null, zone: null },
  destination: { text: '', place: null, zone: null },
  departure: defaultDeparture(nowMs, getLocalTimeZone()),
  departureTouched: false,
  zoneNote: false,
  loadText: '',
  intervalMi: limits.default_interval_mi,
});

const resolved = (place: Place): PlaceField => ({
  text: placeText(place),
  place,
  zone: place.timezone,
});

const sameWallClock = (a: WallClock, b: WallClock): boolean =>
  a.date !== null &&
  b.date !== null &&
  a.time !== null &&
  b.time !== null &&
  a.date.compare(b.date) === 0 &&
  a.time.compare(b.time) === 0;

/**
 * `next` after a change that may move the trip's zone. An untouched default is recomputed in
 * the new zone (the next quarter hour there); a departure the user set keeps its wall clock
 * and the change is noted.
 */
function rezone(
  previous: TripFormState,
  next: TripFormState,
  nowMs: number,
): Partial<TripFormState> {
  const zone = tripZone(next);
  if (zone === tripZone(previous)) return next;
  return next.departureTouched
    ? { ...next, zoneNote: true }
    : { ...next, departure: defaultDeparture(nowMs, zone), zoneNote: false };
}

/** The trip form (ARCHITECTURE 5.2). */
export const useTripForm = create<TripFormState & TripFormActions>()((set) => ({
  ...initialTripForm(Date.now()),
  // Changing a resolved field's text un-resolves it; RAC echoes a chosen place's text back.
  setText: (field, text) =>
    set((state) => {
      const { place, zone } = state[field];
      const next = {
        text,
        place: place && placeText(place) === text ? place : null,
        zone: text.trim() === '' ? null : zone,
      };
      return rezone(state, { ...state, [field]: next }, Date.now());
    }),
  choose: (field, place) =>
    set((state) => rezone(state, { ...state, [field]: resolved(place) }, Date.now())),
  swap: () =>
    set((state) =>
      rezone(state, { ...state, origin: state.destination, destination: state.origin }, Date.now()),
    ),
  setDate: (date) =>
    set((state) => ({
      departure: { ...state.departure, date },
      departureTouched: true,
      zoneNote: false,
    })),
  setTime: (time) =>
    set((state) => ({
      departure: { ...state.departure, time },
      departureTouched: true,
      zoneNote: false,
    })),
  resetDeparture: (nowMs) =>
    set((state) => ({
      departure: defaultDeparture(nowMs, tripZone(state)),
      departureTouched: false,
      zoneNote: false,
    })),
  tick: (nowMs) =>
    set((state) => {
      if (state.departureTouched) return state;
      const departure = defaultDeparture(nowMs, tripZone(state));
      return sameWallClock(departure, state.departure) ? state : { departure };
    }),
  setLoadText: (loadText) => set({ loadText }),
  setIntervalMi: (intervalMi) => set({ intervalMi }),
  fillExample: () =>
    set((state) =>
      rezone(
        state,
        {
          ...state,
          origin: resolved(EXAMPLE_TRIP.origin),
          destination: resolved(EXAMPLE_TRIP.destination),
          loadText: EXAMPLE_TRIP.loadText,
        },
        Date.now(),
      ),
    ),
}));
