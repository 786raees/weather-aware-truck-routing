import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useState } from 'react';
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
  );
}
