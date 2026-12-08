import type { z } from 'zod/mini';
import { ApiErrorSchema } from './schemas';

/** A failed API call: the HTTP status and, when the body has the error shape, its code. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}

/** GETs `path` and returns the body parsed by `schema`; anything else throws. */
export async function getJson<T>(path: string, schema: z.ZodMiniType<T>, signal?: AbortSignal) {
  const response = await fetch(path, { signal, headers: { Accept: 'application/json' } });
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const parsed = ApiErrorSchema.safeParse(body);
    throw parsed.success
      ? new ApiError(response.status, parsed.data.error.code, parsed.data.error.message)
      : new ApiError(response.status, 'http_error', `Request failed (${response.status}).`);
  }
  return schema.parse(body);
}
