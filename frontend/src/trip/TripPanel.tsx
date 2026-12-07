import { startTransition, useEffect, useState } from 'react';
import { EmptyState } from '../app/EmptyState';
import { useAnnounce } from '../app/announce';
import { useTripForm } from './store';
import { TripForm } from './TripForm';
import type { Trip } from './validate';

/** The panel body before results: the S1 statement and example chip, then the trip form. */
export function TripPanel({ onSubmit }: { readonly onSubmit?: (trip: Trip) => void }) {
  const fillExample = useTripForm((state) => state.fillExample);
  const announce = useAnnounce();
  // The form's React Aria fields take a few hundred ms to mount on a slow CPU. Mounting them
  // in a transition lets React yield between them, so the first paint (the statement and
  // example) is not held up and no single task blocks input (Lighthouse TBT, NFR-P7).
  const [formMounted, setFormMounted] = useState(false);
  useEffect(() => startTransition(() => setFormMounted(true)), []);
  const tryExample = () => {
    fillExample();
    announce('Example trip filled: Dallas, TX to Denver, CO, 42,000 lb.');
  };
  return (
    <>
      <EmptyState onTryExample={tryExample} />
      {formMounted && <TripForm onSubmit={onSubmit} />}
    </>
  );
}
