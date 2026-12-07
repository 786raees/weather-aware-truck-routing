import { useId, type CSSProperties } from 'react';
import styles from './TimelineBar.module.css';

const HOURS = 48;
const LABELS = [0, 12, 24, 36, HOURS] as const;

/**
 * The 0–48 h forecast timeline. In S1 it is shown disabled with a hint; the working slider,
 * play button and heatmap controls come with STORY-17. The disabled slider stays focusable
 * (`aria-disabled`) so keyboard and screen-reader users still find it and hear the hint.
 */
export function TimelineBar() {
  const hintId = useId();
  return (
    <div className={styles.bar}>
      <div className={styles.heading}>
        <span className={styles.title}>Forecast timeline</span>
        <span id={hintId} className={styles.hint}>
          Available after a search
        </span>
      </div>
      <div className={styles.scale}>
        <div
          className={styles.track}
          role="slider"
          tabIndex={0}
          aria-label="Forecast hour"
          aria-disabled="true"
          aria-valuemin={0}
          aria-valuemax={HOURS}
          aria-valuenow={0}
          aria-valuetext="Departure"
          aria-describedby={hintId}
        >
          <span className={styles.thumb} />
        </div>
        <ol className={`${styles.ticks} num`} aria-hidden="true">
          {LABELS.map((hour) => (
            <li
              key={hour}
              className={hour % 24 === 0 ? undefined : styles.minor}
              style={{ '--at': hour / HOURS } as CSSProperties}
            >
              {hour === 0 ? 'Departure' : `+${hour} h`}
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}
