// zod/mini: the same checks as zod's chained API at a fraction of the bytes the form loads.
import { z } from 'zod/mini';

/** One `/places` suggestion (ARCHITECTURE 3.2). Every response is parsed before use (rule.md 9). */
export const PlaceSchema = z.object({
  id: z.string(),
  label: z.string(),
  name: z.string(),
  region: z.string(),
  lat: z.number().check(z.gte(-90), z.lte(90)),
  lon: z.number().check(z.gte(-180), z.lte(180)),
  timezone: z.string().check(z.minLength(1)),
});

export const PlacesResponseSchema = z.object({ results: z.array(PlaceSchema) });

/** The API's one error shape (rule.md section 6). */
export const ApiErrorSchema = z.object({
  error: z.object({ code: z.string(), message: z.string() }),
});

export type Place = z.infer<typeof PlaceSchema>;
