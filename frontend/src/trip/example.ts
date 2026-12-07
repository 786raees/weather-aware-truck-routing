import type { Place } from '../api/schemas';

/** The S1 example trip (PRD 4.1): the first `/places` answers for "dall" and "denver". */
export const EXAMPLE_TRIP: {
  readonly origin: Place;
  readonly destination: Place;
  readonly loadText: string;
} = {
  origin: {
    id: 'geoapify:51fa87e3afff3258c059e2a6abe05c634040f00101f9016d46640000000000c0020892030644616c6c6173',
    label: 'Dallas, TX, USA',
    name: 'Dallas',
    region: 'TX',
    lat: 32.7762719,
    lon: -96.7968559,
    timezone: 'America/Chicago',
  },
  destination: {
    id: 'geoapify:51af44a0fa073f5ac059a301614c9fde4340f00101f9010b89150000000000c0020892030644656e766572',
    label: 'Denver, CO, USA',
    name: 'Denver',
    region: 'CO',
    lat: 39.7392364,
    lon: -104.984862,
    timezone: 'America/Denver',
  },
  loadText: '42,000',
};
