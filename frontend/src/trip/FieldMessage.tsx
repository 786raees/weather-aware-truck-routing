import { useEffect, useEffectEvent } from 'react';
import { useAnnounce } from '../app/announce';
import { AlertCircle } from './icons';
import styles from './TripForm.module.css';

interface FieldMessageProps {
  /** Referenced by the field's `aria-describedby`. */
  readonly id: string;
  readonly message: string;
  /**
   * Spoken again only when this changes (default: the message). The departure window names
   * times that move with the clock; its key is the kind of problem, so it is said once.
   */
  readonly announceKey?: string;
}

/** An inline field error, linked to its field and spoken through the LiveRegion (rule.md 11). */
export function FieldMessage({ id, message, announceKey = message }: FieldMessageProps) {
  const announce = useAnnounce();
  const speak = useEffectEvent(() => announce(message));
  useEffect(() => {
    speak();
  }, [announceKey]);
  return (
    <p id={id} className={styles.error}>
      <AlertCircle className={styles.messageIcon} />
      <span>{message}</span>
    </p>
  );
}
