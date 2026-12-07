import { AppShell } from './app/AppShell';
import { Attributions } from './app/Attributions';
import { Brand } from './app/Brand';
import { EmptyState } from './app/EmptyState';
import { LiveRegion } from './app/LiveRegion';
import { MapSlot } from './app/MapSlot';
import { TimelineBar } from './app/TimelineBar';

export function App() {
  return (
    <LiveRegion>
      <AppShell
        brand={<Brand />}
        main={<EmptyState />}
        footer={<Attributions sources={['basemap']} />}
        map={<MapSlot />}
        timeline={<TimelineBar />}
      />
    </LiveRegion>
  );
}
