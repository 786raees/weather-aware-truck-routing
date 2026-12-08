import { useEffect, useMemo, useRef, useState, type FocusEvent, type FormEvent } from 'react';
import { Button, I18nProvider } from 'react-aria-components';
import { useAnnounce } from '../app/announce';
import { DepartureField } from './DepartureField';
import { IntervalSegmented } from './IntervalSegmented';
import { LoadWeightField } from './LoadWeightField';
import { PlaceCombobox } from './PlaceCombobox';
import { SwapVertical } from './icons';
import { useShallow } from 'zustand/shallow';
import { resolveDeparture } from './departure';
import { tripZone, useTripForm } from './store';
import { SubmitButton } from './SubmitButton';
import { useNow } from './useNow';
import { SAME_PLACE, validateTrip, type Trip } from './validate';
import styles from './TripForm.module.css';

interface TripFormProps {
  /** Receives a complete, valid trip (the search itself is STORY-14). */
  readonly onSubmit?: (trip: Trip) => void;
}

/** The trip form (ARCHITECTURE 5.3): only valid, unambiguous input gets through. */
export function TripForm({ onSubmit }: TripFormProps) {
  const nowMs = useNow();
  const announce = useAnnounce();
  // Blocked submits so far: after the first, every unfinished field shows why.
  const [blocked, setBlocked] = useState(0);
  const attempted = blocked > 0;
  const form = useRef<HTMLFormElement>(null);
  const wall = useTripForm((state) => state.departure);
  const zone = useTripForm(tripZone);
  // Resolving the departure is the costly check; it is done once per change, not per keystroke.
  const departure = useMemo(() => resolveDeparture(wall, zone, nowMs), [wall, zone, nowMs]);
  // Only the messages: a keystroke re-renders this form (and through it the other fields)
  // only when an error or the submit reason changes. Each field reads its own value.
  const { originError, destinationError, departureError, departureProblem, loadError, reason } =
    useTripForm(
      useShallow((state) => {
        const { errors, ...rest } = validateTrip(state, nowMs, departure);
        return {
          originError: attempted ? errors.origin : null,
          destinationError:
            attempted || errors.destination === SAME_PLACE ? errors.destination : null,
          departureError: errors.departure,
          departureProblem: rest.departureProblem,
          loadError: errors.load,
          reason: rest.reason,
        };
      }),
    );
  const tick = useTripForm((state) => state.tick);
  const swap = useTripForm((state) => state.swap);
  useEffect(() => tick(nowMs), [tick, nowMs]);

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    // The exact time, not the 10 s render clock: the window is checked at the moment of sending.
    const { trip, reason: why } = validateTrip(useTripForm.getState(), Date.now());
    if (trip) onSubmit?.(trip);
    else {
      setBlocked((count) => count + 1);
      // Assertive: a blocked submit is a blocking error, and the field errors it reveals
      // would otherwise replace it in the polite region.
      if (why) announce(why, { assertive: true });
    }
  };

  // A blocked submit moves focus to the first field in error, once the errors are shown: in a
  // date or time, to its first empty segment if it has one.
  useEffect(() => {
    if (blocked === 0) return;
    const first = form.current?.querySelector<HTMLElement>('[aria-invalid="true"]');
    const empty = first
      ?.closest('[data-field-control]')
      ?.querySelector<HTMLElement>('[role="spinbutton"][data-placeholder]');
    (empty ?? first)?.focus();
  }, [blocked]);

  // The panel scrollers keep room for the sticky Find routes bar (scroll-padding), but a
  // focused control can still end up under it where nothing scrolls on focus (WCAG 2.4.11).
  const keepClearOfBar = (event: FocusEvent<HTMLFormElement>) => {
    const target = event.target as HTMLElement;
    const bar = form.current?.querySelector('[data-submit-bar]');
    if (!bar || bar.contains(target)) return;
    // A radio's input is hidden inside its label: the label is what shows the focus.
    const control = target.closest<HTMLElement>('[data-field-control], label') ?? target;
    if (control.getBoundingClientRect().bottom > bar.getBoundingClientRect().top)
      control.scrollIntoView({ block: 'nearest' });
  };

  // Memoised: a new element each render would re-render the (memoised) destination field.
  const swapButton = useMemo(
    () => (
      <Button className={styles.textAction} onPress={swap} aria-label="Swap origin and destination">
        <SwapVertical className={styles.actionIcon} />
        Swap
      </Button>
    ),
    [swap],
  );

  return (
    // US English throughout: dates, times and numbers read the same for every visitor.
    <I18nProvider locale="en-US">
      <form
        ref={form}
        className={styles.form}
        aria-label="Trip"
        noValidate
        onSubmit={submit}
        onFocus={keepClearOfBar}
      >
        <PlaceCombobox field="origin" label="Origin" error={originError} />
        <PlaceCombobox
          field="destination"
          label="Destination"
          error={destinationError}
          action={swapButton}
        />
        <DepartureField error={departureError} problem={departureProblem} nowMs={nowMs} />
        <LoadWeightField error={loadError} showError={attempted} />
        <IntervalSegmented />
        <SubmitButton reason={reason} />
      </form>
    </I18nProvider>
  );
}
