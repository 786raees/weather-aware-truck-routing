import { http, HttpResponse } from 'msw';
import chicago from './fixtures/api/places/chicago.json';
import dall from './fixtures/api/places/dall.json';
import dallas from './fixtures/api/places/dallas.json';
import denver from './fixtures/api/places/denver.json';

// The recorded `/places` answers the backend writes (manage.py export_api_fixtures).
const RECORDED: Record<string, unknown> = { dall, dallas, denver, chicago };

export const PLACES_URL = '/api/v1/places';

/** `/places` answered from the fixtures (no match: no results); `seen` lists each `q` sent. */
export function placesHandler(seen: string[] = []) {
  return http.get(PLACES_URL, ({ request }) => {
    const q = new URL(request.url).searchParams.get('q') ?? '';
    seen.push(q);
    return HttpResponse.json(RECORDED[q] ?? { results: [] });
  });
}
