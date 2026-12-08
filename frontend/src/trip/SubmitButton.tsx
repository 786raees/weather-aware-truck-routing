import { memo, useId } from 'react';
import { Info } from './icons';
import styles from './TripForm.module.css';

/**
 * "Find routes". While the trip is incomplete it stays focusable but `aria-disabled`, with
 * the reason shown under it and linked, so keyboard and screen-reader users learn why (S2).
 */
export const SubmitButton = memo(function SubmitButton({
  reason,
}: {
  readonly reason: string | null;
}) {
  const reasonId = useId();
  return (
    <div className={styles.submitArea} data-submit-bar>
      <button
        type="submit"
        className={styles.submit}
        aria-disabled={reason !== null || undefined}
        aria-describedby={reason ? reasonId : undefined}
      >
        Find routes
      </button>
      {reason && (
        <p id={reasonId} className={styles.reason}>
          <Info className={styles.messageIcon} />
          <span>{reason}</span>
        </p>
      )}
    </div>
  );
});
