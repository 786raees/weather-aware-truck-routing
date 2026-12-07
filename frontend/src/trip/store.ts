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
}

interface TripFormState {
  readonly origin: PlaceField;
  readonly destination: PlaceField;
  readonly departure: WallClock;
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
  setLoadText(text: string): void;
  setIntervalMi(mi: number): void;
  fillExample(): void;
}

/** Suggestions read "Dallas, TX": every place is in the US (A-08). */
export const placeText = (place: Place): string => place.label.replace(/, USA$/, '');

/** The zone the departure is read in: the origin's, else the browser's (FR-02). */
export const tripZone = (state: Pick<TripFormState, 'origin'>): string =>
  state.origin.place?.timezone ?? getLocalTimeZone();

export const initialTripForm = (nowMs: number): TripFormState => ({
  origin: { text: '', place: null },
  destination: { text: '', place: null },
  departure: defaultDeparture(nowMs, getLocalTimeZone()),
  loadText: '',
  intervalMi: limits.default_interval_mi,
});

const resolved = (place: Place): PlaceField => ({ text: placeText(place), place });

/** The trip form (ARCHITECTURE 5.2). */
export const useTripForm = create<TripFormState & TripFormActions>()((set) => ({
  ...initialTripForm(Date.now()),
  // Changing a resolved field's text un-resolves it; RAC echoes a chosen place's text back.
  setText: (field, text) =>
    set((state) => {
      const { place } = state[field];
      return { [field]: { text, place: place && placeText(place) === text ? place : null } };
    }),
  choose: (field, place) => set({ [field]: resolved(place) }),
  swap: () => set((state) => ({ origin: state.destination, destination: state.origin })),
  setDate: (date) => set((state) => ({ departure: { ...state.departure, date } })),
  setTime: (time) => set((state) => ({ departure: { ...state.departure, time } })),
  resetDeparture: (nowMs) =>
    set((state) => ({ departure: defaultDeparture(nowMs, tripZone(state)) })),
  setLoadText: (loadText) => set({ loadText }),
  setIntervalMi: (intervalMi) => set({ intervalMi }),
  fillExample: () =>
    set({
      origin: resolved(EXAMPLE_TRIP.origin),
      destination: resolved(EXAMPLE_TRIP.destination),
      loadText: EXAMPLE_TRIP.loadText,
    }),
}));
