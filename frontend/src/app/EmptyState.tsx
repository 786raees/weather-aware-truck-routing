import { ArrowRight } from './icons';
import styles from './EmptyState.module.css';

interface EmptyStateProps {
  /** Fills the form with the example trip; wired by the trip form (STORY-13). */
  readonly onTryExample?: () => void;
}

/** S1: what the tool does, and a one-click example trip (PRD 4.2). */
export function EmptyState({ onTryExample }: EmptyStateProps) {
  return (
    <section className={styles.empty} aria-labelledby="empty-title">
      <p className={styles.overline}>Trip planner</p>
      <h2 id="empty-title" className={styles.statement}>
        Compare truck routes by the weather each one meets at your ETA.
      </h2>
      <button type="button" className={styles.example} onClick={onTryExample}>
        {/* Spaces between the inline parts keep the accessible name readable. */}
        <span className={styles.exampleLabel}>Try</span>{' '}
        <span className={styles.exampleTrip}>
          Dallas, TX <ArrowRight className={styles.exampleArrow} />
          <span className="visually-hidden">to</span> Denver, CO
        </span>
      </button>
    </section>
  );
}
