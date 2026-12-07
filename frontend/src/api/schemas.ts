import { z } from 'zod';

/** One `/places` suggestion (ARCHITECTURE 3.2). Every response is parsed before use (rule.md 9). */
export const PlaceSchema = z.object({
  id: z.string(),
  label: z.string(),
  name: z.string(),
  region: z.string(),
  lat: z.number().min(-90).max(90),
  lon: z.number().min(-180).max(180),
  timezone: z.string().min(1),
});

export const PlacesResponseSchema = z.object({ results: z.array(PlaceSchema) });

/** The API's one error shape (rule.md section 6). */
export const ApiErrorSchema = z.object({
  error: z.object({ code: z.string(), message: z.string() }),
});

export type Place = z.infer<typeof PlaceSchema>;
