import { toCalendarDateTime, toZoned } from '@internationalized/date';
import { memo, useEffect, useId } from 'react';
import { Button, DateField, DateInput, DateSegment, Label, TimeField } from 'react-aria-components';
import { useAnnounce } from '../app/announce';
import {
  formatTime,
  relativeDay,
  zoneAbbreviation,
  zoneName,
  type DepartureProblem,
} from './departure';
import { FieldMessage } from './FieldMessage';
import { Info } from './icons';
import { tripZone, useTripForm } from './store';
import styles from './TripForm.module.css';

const Segments = () => (
  <DateInput className={styles.dateInput}>
    {(segment) => <DateSegment segment={segment} className={styles.segment} />}
  </DateInput>
);

interface DepartureFieldProps {
  readonly error: string | null;
  /** The kind of error: the message is announced again only when it changes. */
  readonly problem: DepartureProblem | null;
  readonly nowMs: number;
}

/**
 * Departure date and time, read in the origin's zone (the browser's before an origin is
 * chosen) with the zone shown beside the time (FR-02). A zone change keeps a wall clock the
 * user set, with a note; an untouched default moves to the next quarter hour in the new zone.
 */
export const DepartureField = memo(function DepartureField({
  error,
  problem,
  nowMs,
}: DepartureFieldProps) {
  const departure = useTripForm((state) => state.departure);
  const zone = useTripForm(tripZone);
  const hasOrigin = useTripForm((state) => state.origin.zone !== null);
  const zoneNote = useTripForm((state) => state.zoneNote);
  const { setDate, setTime, resetDeparture } = useTripForm.getState();
  const announce = useAnnounce();
  const ids = { helper: useId(), note: useId(), error: useId() };

  // The zone's name and abbreviation at the chosen departure (CST in winter, CDT in summer).
  const at =
    departure.date && departure.time
      ? toZoned(toCalendarDateTime(departure.date, departure.time), zone, 'earlier')
          .toDate()
          .getTime()
      : nowMs;
  const name = zoneName(at, zone);

  // Any date or time edit clears the note, so the time it names is the one in the field.
  const kept = departure.time ? ` Departure kept at ${formatTime(departure.time)}.` : '';
  const note = zoneNote ? `Time zone changed to ${name}.${kept}` : null;
  useEffect(() => {
    if (note) announce(note);
  }, [announce, note]);

  const describedBy = [ids.helper, note && ids.note, error && ids.error].filter(Boolean).join(' ');

  return (
    <div className={styles.field} role="group" aria-label="Departure">
      <div className={styles.departureRow}>
        <DateField
          className={styles.dateField}
          value={departure.date}
          onChange={setDate}
          shouldForceLeadingZeros
          // Each field is marked for its own problems, so a blocked submit focuses the one at
          // fault; a departure out of the window is both.
          isInvalid={problem === 'date' || problem === 'window'}
          aria-describedby={describedBy}
        >
          <Label className={styles.label} elementType="label">
            Departure date
          </Label>
          <div className={styles.control} data-field-control>
            <Segments />
          </div>
        </DateField>
        <TimeField
          className={styles.dateField}
          value={departure.time}
          onChange={setTime}
          shouldForceLeadingZeros
          isInvalid={problem === 'time' || problem === 'gap' || problem === 'window'}
          aria-describedby={describedBy}
        >
          <div className={styles.labelRow}>
            <Label className={styles.label} elementType="label">
              Time
            </Label>
            <Button className={styles.textAction} onPress={() => resetDeparture(Date.now())}>
              Now
            </Button>
          </div>
          <div className={styles.control} data-field-control>
            <Segments />
            <abbr className={styles.zone} title={name}>
              {zoneAbbreviation(at, zone)}
            </abbr>
          </div>
        </TimeField>
      </div>
      {/* The day first, kept whole, so it never ends a line on its own. */}
      <p id={ids.helper} className={styles.helper}>
        {departure.date && (
          <span className={styles.nowrap}>{relativeDay(departure.date, nowMs, zone)} · </span>
        )}
        {hasOrigin
          ? `${name}, the origin's time zone.`
          : `${name}, your time zone until you choose an origin.`}
      </p>
      {note && (
        <p id={ids.note} className={styles.note}>
          <Info className={styles.messageIcon} />
          <span>{note}</span>
        </p>
      )}
      {error && <FieldMessage id={ids.error} message={error} announceKey={problem ?? error} />}
    </div>
  );
});
