import { QueryClient } from '@tanstack/react-query';

/** A fresh client per test: no cache shared between tests, no retries. */
export const testQueryClient = (): QueryClient =>
  new QueryClient({ defaultOptions: { queries: { retry: false } } });
