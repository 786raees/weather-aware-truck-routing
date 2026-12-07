// @vitest-environment node
import type { IncomingMessage, ServerResponse } from 'node:http';
import { expect, test, vi } from 'vitest';
import { redirectToHarness } from './harness-redirect.ts';

function request(url: string) {
  const res = { writeHead: vi.fn(), end: vi.fn() };
  res.writeHead.mockReturnValue(res);
  const next = vi.fn();
  redirectToHarness({ url } as IncomingMessage, res as unknown as ServerResponse, next);
  return { res, next };
}

test('adds the trailing slash to the harness path and keeps the query', () => {
  const { res, next } = request('/__dev/heatmap?fixture=moving');
  expect(res.writeHead).toHaveBeenCalledWith(302, { Location: '/__dev/heatmap/?fixture=moving' });
  expect(res.end).toHaveBeenCalled();
  expect(next).not.toHaveBeenCalled();
});

test('passes every other path on, including the harness page itself', () => {
  for (const url of ['/__dev/heatmap/', '/__dev/heatmap/?fixture=x', '/', '/__dev/heatmapx']) {
    const { res, next } = request(url);
    expect(next, url).toHaveBeenCalledOnce();
    expect(res.writeHead, url).not.toHaveBeenCalled();
  }
});
