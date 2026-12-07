import { memo, useId, useState } from 'react';
import { Input, Label, Text, TextField } from 'react-aria-components';
import { FieldMessage } from './FieldMessage';
import { formatLoad, parseLoad } from './load';
import { useTripForm } from './store';
import styles from './TripForm.module.css';

interface LoadWeightFieldProps {
  readonly error: string | null;
  /** Show the error even if the field was never left (after a submit attempt). */
  readonly showError: boolean;
}

/** Cargo weight in whole pounds, 0–80,000 (FR-03, A-04). */
export const LoadWeightField = memo(function LoadWeightField({
  error,
  showError,
}: LoadWeightFieldProps) {
  const loadText = useTripForm((state) => state.loadText);
  const setLoadText = useTripForm((state) => state.setLoadText);
  const [left, setLeft] = useState(false);
  const errorId = useId();
  // Leaving an empty field is not an error until a submit is tried.
  const shown = (showError || (left && loadText.trim() !== '')) && error !== null;

  const onBlur = () => {
    setLeft(true);
    const lb = parseLoad(loadText);
    if (lb !== null) setLoadText(formatLoad(lb));
  };

  return (
    <TextField
      className={styles.field}
      value={loadText}
      onChange={setLoadText}
      onBlur={onBlur}
      isInvalid={shown}
      aria-describedby={shown ? errorId : undefined}
    >
      <Label className={styles.label}>Load weight (cargo)</Label>
      <div className={styles.control} data-field-control>
        <Input
          className={styles.input}
          inputMode="numeric"
          placeholder="e.g. 42,000"
          autoComplete="off"
        />
        <span className={styles.suffix} aria-hidden="true">
          lb
        </span>
      </div>
      <Text slot="description" className={styles.helper}>
        Cargo only, not gross vehicle weight.
      </Text>
      {shown && <FieldMessage id={errorId} message={error} />}
    </TextField>
  );
});
