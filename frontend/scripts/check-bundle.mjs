// Fails when the initial load (entry chunk + its static imports + their CSS) exceeds the
// gzip budget (rule.md section 10). Lazy chunks, such as the map library, are reported only.
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { gzipSync } from 'node:zlib';

export const BUDGET_BYTES = 250 * 1000;

/** Files the browser loads before any dynamic import, from a Vite build manifest. */
export function initialFiles(manifest) {
  const files = new Set();
  const seen = new Set();
  const visit = (key) => {
    const chunk = manifest[key];
    if (!chunk || seen.has(key)) return;
    seen.add(key);
    files.add(chunk.file);
    for (const css of chunk.css ?? []) files.add(css);
    for (const imported of chunk.imports ?? []) visit(imported);
  };
  for (const [key, chunk] of Object.entries(manifest)) if (chunk.isEntry) visit(key);
  return files;
}

/** `gzipSize(file)` returns a file's gzip size in bytes; injected so tests are exact. */
export function checkBundle(manifest, gzipSize, budget = BUDGET_BYTES) {
  const initial = initialFiles(manifest);
  const all = new Set(Object.values(manifest).flatMap((c) => [c.file, ...(c.css ?? [])]));
  const chunks = [...all].map((file) => ({
    file,
    gzipBytes: gzipSize(file),
    initial: initial.has(file),
  }));
  const initialBytes = chunks.filter((c) => c.initial).reduce((sum, c) => sum + c.gzipBytes, 0);
  return { chunks, initialBytes, budget, ok: initialBytes <= budget };
}

const kb = (bytes) => `${(bytes / 1000).toFixed(1)} KB`;

export function formatReport({ chunks, initialBytes, budget, ok }) {
  const rows = chunks.map(
    (c) => `${c.initial ? 'initial' : 'lazy   '}  ${kb(c.gzipBytes).padStart(10)}  ${c.file}`,
  );
  const verdict = ok ? 'OK' : 'OVER BUDGET';
  return [
    ...rows,
    `initial total ${kb(initialBytes)} gzip / budget ${kb(budget)}: ${verdict}`,
  ].join('\n');
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  // Optional dist path argument, used by the CLI test; defaults to frontend/dist.
  const dist = process.argv[2] ?? join(dirname(fileURLToPath(import.meta.url)), '..', 'dist');
  const manifest = JSON.parse(readFileSync(join(dist, '.vite', 'manifest.json'), 'utf8'));
  const result = checkBundle(manifest, (file) => gzipSync(readFileSync(join(dist, file))).length);
  console.log(formatReport(result));
  process.exit(result.ok ? 0 : 1);
}
