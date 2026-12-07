import raw from './limits.json';

/**
 * The input limits the API validates against. `limits.json` is written by the backend
 * (`manage.py export_api_fixtures`, checked in CI) so no number is typed twice (rule.md 7).
 * It is bundled, not fetched: the compiler checks its shape here and `limits.test.ts` its
 * values, so it needs no runtime parse (which would put Zod in the initial bundle).
 */
export interface Limits {
  readonly load_min_lb: number;
  readonly load_max_lb: number;
  readonly intervals_mi: readonly number[];
  readonly default_interval_mi: number;
  readonly same_place_mi: number;
  readonly departure_earliest_s: number;
  readonly departure_latest_s: number;
  readonly place_query_min_chars: number;
  readonly place_query_max_chars: number;
}

export const limits: Limits = raw;
