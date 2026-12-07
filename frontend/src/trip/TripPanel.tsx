import {
  Component,
  lazy,
  startTransition,
  Suspense,
  useEffect,
  useState,
  type ReactNode,
} from 'react';
import { EmptyState } from '../app/EmptyState';
import { useAnnounce } from '../app/announce';
import { formChunk } from './formChunk';
import { useTripForm } from './store';
import type { Trip } from './validate';
import styles from './TripPanel.module.css';

// The form's React Aria fields, date library and place search are a lazy chunk, so the
// first paint carries only the statement and the example (rule.md section 10 budget).
const loadForm = () => formChunk.load().then((module) => ({ default: module.TripForm }));

/** Catches a failed form-chunk download (offline, or a deploy replaced it) with a retry. */
class FormErrorBoundary extends Component<
  { readonly children: ReactNode; readonly onRetry: () => void },
  { failed: boolean }
> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    return this.state.failed ? (
      <div className={styles.failed} role="alert">
        <p>The trip form could not load. Check your connection and try again.</p>
        <button type="button" className={styles.retry} onClick={this.props.onRetry}>
          Retry
        </button>
      </div>
    ) : (
      this.props.children
    );
  }
}

/** The panel body before results: the S1 statement and example chip, then the trip form. */
export function TripPanel({ onSubmit }: { readonly onSubmit?: (trip: Trip) => void }) {
  const fillExample = useTripForm((state) => state.fillExample);
  const announce = useAnnounce();
  // A rejected lazy() import is cached, so each retry needs a new lazy component.
  const [load, setLoad] = useState(() => ({ attempt: 0, TripForm: lazy(loadForm) }));
  const retry = () =>
    setLoad(({ attempt }) => ({ attempt: attempt + 1, TripForm: lazy(loadForm) }));
  // Mounting the React Aria fields takes a few hundred ms on a slow CPU; in a transition
  // React yields between them, so no single task blocks input (Lighthouse TBT, NFR-P7).
  const [formMounted, setFormMounted] = useState(false);
  useEffect(() => startTransition(() => setFormMounted(true)), []);
  const tryExample = () => {
    fillExample();
    announce('Example trip filled: Dallas, TX to Denver, CO, 42,000 lb.');
  };
  // Holds the form's height until it mounts, so nothing below it moves (CLS).
  const placeholder = <div className={styles.formSpace} />;
  return (
    <>
      <EmptyState onTryExample={tryExample} />
      {formMounted ? (
        <FormErrorBoundary key={load.attempt} onRetry={retry}>
          <Suspense fallback={placeholder}>
            <load.TripForm onSubmit={onSubmit} />
          </Suspense>
        </FormErrorBoundary>
      ) : (
        placeholder
      )}
    </>
  );
}
