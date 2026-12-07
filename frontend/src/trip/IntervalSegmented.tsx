import { memo } from 'react';
import { Label, Radio, RadioGroup } from 'react-aria-components';
import { limits } from '../api/limits';
import { useTripForm } from './store';
import styles from './TripForm.module.css';

/** Checkpoint spacing, 10 / 25 / 50 mi, default 25 (FR-04): a radio group drawn as segments. */
export const IntervalSegmented = memo(function IntervalSegmented() {
  const intervalMi = useTripForm((state) => state.intervalMi);
  const setIntervalMi = useTripForm((state) => state.setIntervalMi);
  return (
    <RadioGroup
      className={styles.field}
      orientation="horizontal"
      value={String(intervalMi)}
      onChange={(value) => setIntervalMi(Number(value))}
    >
      <Label className={styles.label}>Checkpoint every</Label>
      <div className={styles.segmented}>
        {limits.intervals_mi.map((mi) => (
          <Radio key={mi} value={String(mi)} className={styles.segmentOption}>
            {mi} mi
          </Radio>
        ))}
      </div>
    </RadioGroup>
  );
});
