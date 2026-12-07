import { z } from 'zod';
import raw from './limits.json';

/**
 * The input limits the API validates against. `limits.json` is written by the backend
 * (`manage.py export_api_fixtures`, checked in CI) so no number is typed twice (rule.md 7).
 */
export const limits = z
  .object({
    load_min_lb: z.number().int(),
    load_max_lb: z.number().int(),
    intervals_mi: z.array(z.number().int().positive()).nonempty(),
    default_interval_mi: z.number().int(),
    same_place_mi: z.number().positive(),
    departure_earliest_s: z.number().int().nonnegative(),
    departure_latest_s: z.number().int().positive(),
    place_query_min_chars: z.number().int().positive(),
    place_query_max_chars: z.number().int().positive(),
  })
  .parse(raw);
