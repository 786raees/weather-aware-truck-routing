// Post-deploy smoke check: `node scripts/smoke-deploy.mjs https://truckwx.vercel.app`.
// Exits 0 only when the SPA shell, SPA fallback, hashed-asset caching/compression, the health
// endpoint (ARCHITECTURE section 3.1) and the API error shape (rule.md section 6) all hold.
import { pathToFileURL } from 'node:url';

const HEALTH_UPSTREAMS = {
  routing: ['configured', 'missing'],
  geocoding: ['configured', 'missing'],
  weather: ['configured_free', 'configured_paid'],
};
// A hashed-looking name no build produces: a missing asset must 404, never the SPA shell.
const MISSING_ASSET = '/assets/smoke-missing-00000000.js';
// Matches the hashed files WhiteNoise marks immutable (WHITENOISE_IMMUTABLE_FILE_TEST).
const HASHED_ASSET = /(?:src|href)="(\/assets\/[^"]+-[A-Za-z0-9_-]{8}\.\w+)"/;

const isObject = (value) => typeof value === 'object' && value !== null;

/** Returns why the health body breaks the contract, or null when it matches. */
export function healthProblem(body) {
  if (!isObject(body) || body.status !== 'ok') return 'status is not "ok"';
  if (typeof body.version !== 'string' || !body.version) return 'version is not a string';
  const upstreams = body.upstreams;
  if (!isObject(upstreams)) return 'upstreams missing';
  const keys = Object.keys(upstreams).sort().join(',');
  if (keys !== Object.keys(HEALTH_UPSTREAMS).sort().join(',')) return `upstreams are ${keys}`;
  for (const [name, allowed] of Object.entries(HEALTH_UPSTREAMS)) {
    if (!allowed.includes(upstreams[name])) return `upstreams.${name} is ${upstreams[name]}`;
  }
  return null;
}

/** Returns why the body is not the rule.md section 6 error shape, or null when it is. */
export function errorShapeProblem(body) {
  const error = isObject(body) ? body.error : undefined;
  if (!isObject(error)) return 'no "error" object';
  if (typeof error.code !== 'string' || !/^[a-z][a-z0-9_]*$/.test(error.code)) {
    return 'error.code is not snake_case';
  }
  if (typeof error.message !== 'string' || !error.message) return 'error.message is empty';
  return null;
}

const parseJson = (text) => {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
};

/** Runs every check against `baseUrl`; `fetchImpl` is injectable for tests. */
export async function smoke(baseUrl, fetchImpl = fetch) {
  const results = [];
  const check = async (name, path, headers, assess) => {
    const started = performance.now();
    let problem;
    try {
      const response = await fetchImpl(new URL(path, baseUrl), { headers, redirect: 'manual' });
      problem = assess(response, await response.text());
    } catch (error) {
      problem = `request failed: ${error instanceof Error ? error.message : String(error)}`;
    }
    results.push({
      name,
      path,
      ok: !problem,
      problem,
      ms: Math.round(performance.now() - started),
    });
  };
  const header = (response, name) => response.headers.get(name) ?? '';
  const expectStatus = (response, status) =>
    response.status === status ? null : `status ${response.status}, expected ${status}`;
  const shell = (response, body) =>
    expectStatus(response, 200) ??
    (header(response, 'content-type').startsWith('text/html') ? null : 'not text/html') ??
    (body.includes('id="root"') ? null : 'no #root element in the HTML');

  let asset;
  await check('index', '/', {}, (response, body) => {
    asset = HASHED_ASSET.exec(body)?.[1];
    return shell(response, body) ?? (asset ? null : 'no hashed /assets/ file referenced');
  });
  await check('spa-fallback', '/some/deep/link', {}, shell);
  const json = (response) =>
    header(response, 'content-type').startsWith('application/json') ? null : 'not JSON';
  await check('health', '/api/v1/health', {}, (response, body) => {
    return expectStatus(response, 200) ?? json(response) ?? healthProblem(parseJson(body));
  });
  await check(
    'api-error-shape',
    '/api/v1/does-not-exist-api',
    {},
    (response, body) =>
      expectStatus(response, 404) ?? json(response) ?? errorShapeProblem(parseJson(body)),
  );
  await check('missing-asset', MISSING_ASSET, {}, (response) => {
    return (
      expectStatus(response, 404) ??
      (header(response, 'cache-control').includes('immutable') ? 'cached as immutable' : null)
    );
  });
  if (asset) {
    await check('hashed-asset', asset, { 'accept-encoding': 'br, gzip' }, (response) => {
      const encoding = header(response, 'content-encoding');
      return (
        expectStatus(response, 200) ??
        (header(response, 'cache-control').includes('immutable') ? null : 'not immutable') ??
        (['br', 'gzip'].includes(encoding) ? null : `content-encoding "${encoding}"`)
      );
    });
  } else {
    results.push({ name: 'hashed-asset', path: '-', ok: false, problem: 'no asset to check' });
  }
  return results;
}

export function formatResults(results) {
  return results
    .map((r) => {
      const time = r.ms === undefined ? '' : ` (${r.ms} ms)`;
      return `${r.ok ? 'PASS' : 'FAIL'}  ${r.name}  ${r.path}${time}${r.ok ? '' : `: ${r.problem}`}`;
    })
    .join('\n');
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const baseUrl = process.argv[2];
  if (!baseUrl) {
    console.error('usage: node scripts/smoke-deploy.mjs <base-url>');
    process.exit(2);
  }
  const results = await smoke(baseUrl);
  console.log(formatResults(results));
  // exitCode, not exit(): exiting while fetch sockets close crashes Node on Windows.
  process.exitCode = results.every((r) => r.ok) ? 0 : 1;
}
