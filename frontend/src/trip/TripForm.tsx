import { useEffect, useState, type FormEvent } from 'react';
import { Button } from 'react-aria-components';
import { useAnnounce } from '../app/announce';
import { DepartureField } from './DepartureField';
import { IntervalSegmented } from './IntervalSegmented';
import { LoadWeightField } from './LoadWeightField';
import { PlaceCombobox } from './PlaceCombobox';
import { SwapVertical } from './icons';
import { useTripForm } from './store';
import { SubmitButton } from './SubmitButton';
import { useNow } from './useNow';
import { validateTrip, type Trip } from './validate';
import styles from './TripForm.module.css';

interface TripFormProps {
  /** Receives a complete, valid trip (the search itself is STORY-14). */
  readonly onSubmit?: (trip: Trip) => void;
}

/** The trip form (ARCHITECTURE 5.3): only valid, unambiguous input gets through. */
export function TripForm({ onSubmit }: TripFormProps) {
  const state = useTripForm();
  const nowMs = useNow();
  const announce = useAnnounce();
  const [attempted, setAttempted] = useState(false);
  const { errors, departureProblem, reason } = validateTrip(state, nowMs);
  const { tick } = state;
  useEffect(() => tick(nowMs), [tick, nowMs]);

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    // The exact time, not the 10 s render clock: the window is checked at the moment of sending.
    const { trip, reason: why } = validateTrip(useTripForm.getState(), Date.now());
    if (trip) onSubmit?.(trip);
    else {
      setAttempted(true);
      // Assertive: a blocked submit is a blocking error, and the field errors it reveals
      // would otherwise replace it in the polite region.
      if (why) announce(why, { assertive: true });
    }
  };

  const swap = (
    <Button
      className={styles.textAction}
      onPress={state.swap}
      aria-label="Swap origin and destination"
    >
      <SwapVertical className={styles.actionIcon} />
      Swap
    </Button>
  );

  return (
    <form className={styles.form} aria-label="Trip" noValidate onSubmit={submit}>
      <PlaceCombobox field="origin" label="Origin" />
      <PlaceCombobox
        field="destination"
        label="Destination"
        error={errors.destination}
        action={swap}
      />
      <DepartureField error={errors.departure} problem={departureProblem} nowMs={nowMs} />
      <LoadWeightField error={errors.load} showError={attempted} />
      <IntervalSegmented />
      <SubmitButton reason={reason} />
    </form>
  );
}
