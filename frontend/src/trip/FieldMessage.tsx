import { useEffect } from 'react';
import { useAnnounce } from '../app/announce';
import { AlertCircle } from './icons';
import styles from './TripForm.module.css';

interface FieldMessageProps {
  /** Referenced by the field's `aria-describedby`. */
  readonly id: string;
  readonly message: string;
}

/** An inline field error, linked to its field and spoken through the LiveRegion (rule.md 11). */
export function FieldMessage({ id, message }: FieldMessageProps) {
  const announce = useAnnounce();
  useEffect(() => announce(message), [announce, message]);
  return (
    <p id={id} className={styles.error}>
      <AlertCircle className={styles.messageIcon} />
      <span>{message}</span>
    </p>
  );
}
