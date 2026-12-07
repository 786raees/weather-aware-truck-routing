import { limits } from '../api/limits';
import type { Place } from '../api/schemas';
import { resolveDeparture, type Departure, type DepartureProblem } from './departure';
import { haversineMi } from './geo';
import { LOAD_ERROR, parseLoad } from './load';
import { tripZone, type useTripForm } from './store';

type State = ReturnType<typeof useTripForm.getState>;

/** What the search sends (STORY-14): resolved places and one unambiguous instant. */
export interface Trip {
  readonly origin: Place;
  readonly destination: Place;
  /** ISO 8601 with the origin zone's offset. */
  readonly departure: string;
  readonly timezone: string;
  readonly loadLb: number;
  readonly intervalMi: number;
}

export const SAME_PLACE = 'Origin and destination are the same place.';
export const CHOOSE_ORIGIN = 'Choose an origin from the list.';
export const CHOOSE_DESTINATION = 'Choose a destination from the list.';

export interface Validation {
  readonly errors: {
    /** An unchosen place: the form shows it once a submit was tried. */
    readonly origin: string | null;
    /** The same place as the origin (shown at once), or unchosen. */
    readonly destination: string | null;
    readonly departure: string | null;
    readonly load: string | null;
  };
  /** What is wrong with the departure, if anything (its message is announced per kind). */
  readonly departureProblem: DepartureProblem | null;
  /** Why Find routes is unavailable, in field order; null when the trip is complete. */
  readonly reason: string | null;
  readonly trip: Trip | null;
}

/**
 * Checks the whole form at `nowMs` (S2): per-field errors, the submit reason and the trip.
 * `departure` may be passed in already resolved: the form memoises it, as it only changes with
 * the departure, the zone or the clock, not with each keystroke elsewhere.
 */
export function validateTrip(
  state: State,
  nowMs: number,
  departure: Departure = resolveDeparture(state.departure, tripZone(state), nowMs),
): Validation {
  const { origin, destination } = state;
  const zone = tripZone(state);
  const loadLb = parseLoad(state.loadText);
  const samePlace =
    origin.place && destination.place
      ? haversineMi(origin.place, destination.place) < limits.same_place_mi
      : false;

  const errors = {
    origin: origin.place ? null : CHOOSE_ORIGIN,
    destination: samePlace ? SAME_PLACE : destination.place ? null : CHOOSE_DESTINATION,
    departure: departure.ok ? null : departure.error,
    load: loadLb === null ? LOAD_ERROR : null,
  };
  let reason: string | null = null;
  if (!origin.place) reason = CHOOSE_ORIGIN;
  else if (!destination.place) reason = CHOOSE_DESTINATION;
  else if (samePlace) reason = SAME_PLACE;
  else if (!departure.ok) reason = 'Fix the departure date and time.';
  else if (state.loadText.trim() === '') reason = 'Enter the load weight.';
  else if (loadLb === null) reason = 'Fix the load weight.';

  const trip =
    reason === null && origin.place && destination.place && departure.ok && loadLb !== null
      ? {
          origin: origin.place,
          destination: destination.place,
          departure: departure.iso,
          timezone: zone,
          loadLb,
          intervalMi: state.intervalMi,
        }
      : null;
  return { errors, departureProblem: departure.ok ? null : departure.problem, reason, trip };
}
