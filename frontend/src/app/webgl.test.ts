import { afterEach, expect, test, vi } from 'vitest';
import { hasWebGL2 } from './webgl';

afterEach(() => {
  vi.restoreAllMocks();
});

const stubContext = (impl: () => unknown) =>
  vi
    .spyOn(HTMLCanvasElement.prototype, 'getContext')
    .mockImplementation(impl as HTMLCanvasElement['getContext']);

test('reports WebGL2 when a context can be created, and releases it', () => {
  const loseContext = vi.fn();
  const getContext = stubContext(() => ({ getExtension: () => ({ loseContext }) }));
  expect(hasWebGL2()).toBe(true);
  expect(getContext).toHaveBeenCalledWith('webgl2');
  expect(loseContext).toHaveBeenCalled();
});

test('reports no WebGL2 when the browser returns no context (WebGL disabled)', () => {
  stubContext(() => null);
  expect(hasWebGL2()).toBe(false);
});

test('reports no WebGL2 when asking for a context throws', () => {
  stubContext(() => {
    throw new Error('blocked');
  });
  expect(hasWebGL2()).toBe(false);
});

test('a context without the lose-context extension still counts', () => {
  stubContext(() => ({ getExtension: () => null }));
  expect(hasWebGL2()).toBe(true);
});
