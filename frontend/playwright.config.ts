import { defineConfig } from '@playwright/test';

// Runs the UAT task script against the real backend, with a throwaway database, made-up
// residents and no paid calls. Uses the Edge already on Windows: npm run e2e
const dbPath = `${process.env.TEMP ?? '/tmp'}/sandbox-e2e-${Date.now()}.db`;
// E2E_API_PORT / E2E_WEB_PORT let two worktrees run the walk-through at once.
const api = process.env.E2E_API_PORT ?? '8000';
const web = process.env.E2E_WEB_PORT ?? '5173';

export default defineConfig({
  testDir: './e2e',
  timeout: 180_000,
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: `http://localhost:${web}`,
    channel: process.env.E2E_CHANNEL ?? 'msedge',
    viewport: { width: 1440, height: 1000 },
    colorScheme: 'light',
    acceptDownloads: true,
  },
  webServer: [
    {
      command: '..\\.venv\\Scripts\\python.exe -m uvicorn sandbox.api.app:app --port ' + api,
      url: `http://localhost:${api}/api/health`,
      reuseExistingServer: true,
      env: { DATABASE_PATH: dbPath, RESPONDENTS: 'synthetic' },
    },
    {
      command: `npm run dev -- --port ${web} --strictPort`,
      url: `http://localhost:${web}`,
      env: { SANDBOX_API: `http://127.0.0.1:${api}` },
      reuseExistingServer: true,
    },
  ],
});
