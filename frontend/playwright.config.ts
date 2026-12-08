import { defineConfig } from '@playwright/test';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

/** Dossiers temporaires du test de bout en bout (jamais la vraie bibliothèque). */
export const E2E_ROOT = join(tmpdir(), 'photoakad-e2e');
export const E2E_PHOTOS = join(E2E_ROOT, 'originaux');
export const E2E_EXPORT = join(E2E_ROOT, 'export');
const HOME = join(E2E_ROOT, 'bibliotheque');
const PORT = 8766;

export default defineConfig({
  testDir: 'e2e',
  timeout: 60_000,
  workers: 1,
  reporter: [['list']],
  use: { baseURL: `http://127.0.0.1:${PORT}`, viewport: { width: 1440, height: 900 } },
  webServer: {
    // interface compilée + API sur un port dédié, bibliothèque vide
    command: [
      'npx ng build --configuration development',
      `cd ../backend && rm -rf "${HOME}" && uv run python scripts/make_e2e_fixtures.py "${E2E_PHOTOS}"`,
      `PHOTOAKAD_HOME="${HOME}" exec uv run uvicorn photoakad.api:make_app --factory --port ${PORT}`,
    ].join(' && '),
    url: `http://127.0.0.1:${PORT}/api/info`,
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
