import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { defineConfig } from 'vite';
import { svelte } from '@sveltejs/vite-plugin-svelte';
import { VENDOR_DIR, vendorFiles } from './src/lib/notes/maplibreVendor.js';

/**
 * MapLibre's standalone build beside the app's own, for the live map of a note's web
 * folder, which loads it from the folder (`src/lib/notes/maplibreVendor.js`). Emitted by
 * the build, so it lands in `src/azimut/static/vendor/maplibre/` and ships with the UI.
 */
function maplibreForWebFolders() {
  return {
    name: 'azimut-maplibre-for-web-folders',
    apply: 'build',
    generateBundle() {
      const root = dirname(createRequire(import.meta.url).resolve('maplibre-gl/package.json'));
      const files = vendorFiles((path) => readFileSync(join(root, path), 'utf8'));
      for (const [name, source] of Object.entries(files)) this.emitFile({ type: 'asset', fileName: `${VENDOR_DIR}/${name}`, source });
    },
  };
}

// Builds straight into the Python package so `pip install .` ships the UI.
export default defineConfig({
  plugins: [svelte(), maplibreForWebFolders()],
  // Vitest's dependency optimiser writes beside the file whose imports it is
  // resolving, so a suite run left two `node_modules` trees inside `src/`. They
  // are ignored by git and never shipped, but they shadow module resolution in
  // an editor and answer every grep over the source with a dozen false hits.
  cacheDir: 'node_modules/.vite',
  // Under vitest, resolve Svelte's browser build so a `*.render.test.js` can mount a
  // component and drive it. Without this, `mount()` gets the server build and every
  // interaction test fails on import — which is why the suite could only ever read
  // source strings, and why "these inputs accept nothing" went unnoticed. Gated on
  // VITEST so the production build keeps resolving exactly as it did.
  resolve: process.env.VITEST ? { conditions: ['browser'] } : {},
  test: {
    include: ['src/**/*.test.js'],
    setupFiles: ['./vitest.setup.js'],
  },
  // The map engine parses GeoJSON in a web worker, and asks for it by a URL it
  // builds at runtime (`new URL('./maplibre-gl-worker.mjs', import.meta.url)`).
  // No bundler can see through that, so the URL resolved to a file that was
  // never emitted and the worker silently never started — the map drew imagery
  // and nothing else. `lib/map/engine.js` hands the engine the bundled worker's
  // real URL instead; `format: 'es'` is what makes that bundle a module worker,
  // which is how the engine loads it.
  worker: { format: 'es' },
  build: {
    outDir: '../src/azimut/static',
    emptyOutDir: true,
    // Two third-party chunks are large on purpose, and each loads only when it is
    // needed: MapLibre GL (the `basemap-*` chunk, about 1,030 kB, for the tools
    // that draw a map) and Mermaid's Langium parser (about 660 kB, when a note
    // holds a diagram whose grammar needs it). A limit below MapLibre warns on every
    // build, which trains us to ignore the warning, so the ceiling sits just
    // above it. Our own chunks top out near 310 kB (the entry), so anything
    // reaching this ceiling is still a regression worth reading.
    chunkSizeWarningLimit: 1100,
  },
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8477',
      '/files': 'http://127.0.0.1:8477',
      // a loaded plugin's files, /plugins/<id>/<version>/… (src/azimut/api/plugins.py)
      '/plugins': 'http://127.0.0.1:8477',
    },
  },
});
