// @vitest-environment node
import { execFile } from 'node:child_process';
import { createServer } from 'node:http';
import { fileURLToPath } from 'node:url';
import { promisify } from 'node:util';
import { gzipSync } from 'node:zlib';
import { afterAll, afterEach, beforeAll, describe, expect, test } from 'vitest';
import { server as msw } from '../src/test/server.ts';
import { errorShapeProblem, formatResults, healthProblem, smoke } from './smoke-deploy.mjs';

const ASSET = '/assets/index-CD8gJ5ua.js';
const INDEX = `<!doctype html><script type="module" src="${ASSET}"></script><div id="root"></div>`;
const HEALTH = {
  status: 'ok',
  version: '0.1.0',
  upstreams: { routing: 'missing', geocoding: 'configured', weather: 'configured_free' },
};

/** A stand-in for the deployed service; `overrides[path]` replaces one route's handler. */
function fakeApp(overrides = {}) {
  const send = (res, status, type, body, headers = {}) => {
    res.writeHead(status, { 'content-type': type, ...headers });
    res.end(body);
  };
  const routes = {
    [ASSET]: (req, res) => {
      const gzip = (req.headers['accept-encoding'] ?? '').includes('gzip');
      send(res, 200, 'text/javascript', gzip ? gzipSync('export {};') : 'export {};', {
        'cache-control': 'max-age=315360000, public, immutable',
        ...(gzip ? { 'content-encoding': 'gzip' } : {}),
      });
    },
    '/api/v1/health': (req, res) => send(res, 200, 'application/json', JSON.stringify(HEALTH)),
    ...overrides,
  };
  return createServer((req, res) => {
    const handler = routes[req.url];
    if (handler) return handler(req, res);
    if (req.url.startsWith('/assets/')) return send(res, 404, 'text/plain', 'Not Found');
    if (req.url.startsWith('/api/')) {
      const error = { error: { code: 'not_found', message: 'No API endpoint at this path.' } };
      return send(res, 404, 'application/json', JSON.stringify(error));
    }
    send(res, 200, 'text/html; charset=utf-8', INDEX, { 'cache-control': 'no-cache' });
  });
}

// These tests talk to a real local HTTP server, so MSW's fetch interception is switched off.
beforeAll(() => msw.close());
afterAll(() => msw.listen({ onUnhandledFrame: 'error' })); // setup.ts closes it again

let server;
async function start(overrides) {
  server = fakeApp(overrides);
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  return `http://127.0.0.1:${server.address().port}`;
}
afterEach(() => new Promise((resolve) => (server ? server.close(resolve) : resolve())));

const failures = (results) => results.filter((r) => !r.ok).map((r) => [r.name, r.problem]);

describe('smoke-deploy', () => {
  test('every check passes against a correct deploy', async () => {
    const results = await smoke(await start());

    expect(results.map((r) => r.name)).toEqual([
      'index',
      'spa-fallback',
      'health',
      'api-error-shape',
      'missing-asset',
      'hashed-asset',
    ]);
    expect(failures(results)).toEqual([]);
    expect(formatResults(results)).toContain(`PASS  hashed-asset  ${ASSET}`);
  });

  test('a deep link that is not the SPA shell fails', async () => {
    const html404 = (req, res) => res.writeHead(404, { 'content-type': 'text/html' }).end('nope');
    const results = await smoke(await start({ '/some/deep/link': html404 }));

    expect(failures(results)).toEqual([['spa-fallback', 'status 404, expected 200']]);
  });

  test('an index without a hashed asset fails both index and asset checks', async () => {
    const bare = (req, res) =>
      res.writeHead(200, { 'content-type': 'text/html' }).end('<div id="root"></div>');
    const results = await smoke(await start({ '/': bare }));

    expect(failures(results)).toEqual([
      ['index', 'no hashed /assets/ file referenced'],
      ['hashed-asset', 'no asset to check'],
    ]);
  });

  test('an asset without immutable caching fails', async () => {
    const mutable = (req, res) =>
      res.writeHead(200, { 'cache-control': 'max-age=60', 'content-encoding': 'identity' }).end();
    const results = await smoke(await start({ [ASSET]: mutable }));

    expect(failures(results)).toEqual([['hashed-asset', 'not immutable']]);
  });

  test('an uncompressed asset fails', async () => {
    const plain = (req, res) =>
      res.writeHead(200, { 'cache-control': 'public, immutable' }).end('export {};');
    const results = await smoke(await start({ [ASSET]: plain }));

    expect(failures(results)).toEqual([['hashed-asset', 'content-encoding ""']]);
  });

  test('a Django debug page for an unknown API path fails', async () => {
    const debugPage = (req, res) =>
      res.writeHead(404, { 'content-type': 'text/html' }).end('<h1>Page not found</h1>');
    const results = await smoke(await start({ '/api/v1/does-not-exist-api': debugPage }));

    expect(failures(results)).toEqual([['api-error-shape', 'not JSON']]);
  });

  test('an API error that is not served as JSON fails', async () => {
    const error = JSON.stringify({ error: { code: 'not_found', message: 'No API endpoint.' } });
    const asText = (req, res) => res.writeHead(404, { 'content-type': 'text/plain' }).end(error);
    const results = await smoke(await start({ '/api/v1/does-not-exist-api': asText }));

    expect(failures(results)).toEqual([['api-error-shape', 'not JSON']]);
  });

  test('a missing asset answered with the SPA shell fails', async () => {
    const shell = (req, res) =>
      res
        .writeHead(200, { 'content-type': 'text/html', 'cache-control': 'public, immutable' })
        .end(INDEX);
    const results = await smoke(await start({ '/assets/smoke-missing-00000000.js': shell }));

    expect(failures(results)).toEqual([['missing-asset', 'status 200, expected 404']]);
  });

  test('a missing asset 404 cached as immutable fails', async () => {
    const immutable404 = (req, res) =>
      res.writeHead(404, { 'cache-control': 'public, max-age=31536000, immutable' }).end();
    const results = await smoke(await start({ '/assets/smoke-missing-00000000.js': immutable404 }));

    expect(failures(results)).toEqual([['missing-asset', 'cached as immutable']]);
  });

  test('a health response off the contract fails', async () => {
    const bad = (req, res) =>
      res.writeHead(200, { 'content-type': 'application/json' }).end('{"status":"ok"}');
    const results = await smoke(await start({ '/api/v1/health': bad }));

    expect(failures(results)).toEqual([['health', 'version is not a string']]);
  });

  test('an unreachable host fails every check without throwing', async () => {
    const results = await smoke('http://127.0.0.1:1');

    expect(results).toHaveLength(6);
    expect(results.every((r) => !r.ok)).toBe(true);
    expect(results[0].problem).toMatch(/^request failed/);
  });

  test('the CLI exits 0 on a good deploy and 1 on a bad one', async () => {
    const script = fileURLToPath(new URL('./smoke-deploy.mjs', import.meta.url));
    const run = promisify(execFile);

    const ok = await run(process.execPath, [script, await start()]);
    expect(ok.stdout).not.toContain('FAIL');

    await new Promise((resolve) => server.close(resolve));
    const broken = (req, res) => res.writeHead(500).end();
    const failed = run(process.execPath, [script, await start({ '/api/v1/health': broken })]);
    await expect(failed).rejects.toMatchObject({ code: 1 });
    // Two Node start-ups: under a loaded machine they alone can pass the default 5 s.
  }, 20_000);
});

describe('healthProblem', () => {
  test.each([
    [HEALTH, null],
    [{ ...HEALTH, status: 'degraded' }, 'status is not "ok"'],
    [{ ...HEALTH, version: '' }, 'version is not a string'],
    [{ ...HEALTH, upstreams: null }, 'upstreams missing'],
    [{ ...HEALTH, upstreams: { routing: 'missing' } }, 'upstreams are routing'],
    [
      { ...HEALTH, upstreams: { ...HEALTH.upstreams, weather: 'missing' } },
      'upstreams.weather is missing',
    ],
    [undefined, 'status is not "ok"'],
  ])('%j -> %s', (body, problem) => expect(healthProblem(body)).toBe(problem));
});

describe('errorShapeProblem', () => {
  test.each([
    [{ error: { code: 'not_found', message: 'No API endpoint.' } }, null],
    [{ error: { code: 'NotFound', message: 'x' } }, 'error.code is not snake_case'],
    [{ error: { code: 'not_found', message: '' } }, 'error.message is empty'],
    [{ detail: 'Not found.' }, 'no "error" object'],
  ])('%j -> %s', (body, problem) => expect(errorShapeProblem(body)).toBe(problem));
});
