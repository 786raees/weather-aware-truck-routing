import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';
import { I18nProvider } from 'react-aria-components';
import { AppShell } from './app/AppShell';
import { Attributions } from './app/Attributions';
import { Brand } from './app/Brand';
import { LiveRegion } from './app/LiveRegion';
import { MapSlot } from './app/MapSlot';
import { TimelineBar } from './app/TimelineBar';
import { TripPanel } from './trip/TripPanel';

export function App() {
  const [queryClient] = useState(() => new QueryClient());
  return (
    // US English throughout: dates, times and numbers read the same for every visitor.
    <I18nProvider locale="en-US">
      <QueryClientProvider client={queryClient}>
        <LiveRegion>
          <AppShell
            brand={<Brand />}
            main={<TripPanel />}
            footer={<Attributions sources={['basemap']} />}
            map={<MapSlot />}
            timeline={<TimelineBar />}
          />
        </LiveRegion>
      </QueryClientProvider>
    </I18nProvider>
  );
}
