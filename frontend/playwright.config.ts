import { defineConfig } from '@playwright/test';

// Runs the UAT task script against the real backend, with a throwaway database, made-up
// residents and no paid calls. Uses the Edge already on Windows: npm run e2e
const dbPath = `${process.env.TEMP ?? '/tmp'}/sandbox-e2e-${Date.now()}.db`;

export default defineConfig({
  testDir: './e2e',
  timeout: 180_000,
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: 'http://localhost:5173',
    channel: process.env.E2E_CHANNEL ?? 'msedge',
    viewport: { width: 1440, height: 1000 },
    colorScheme: 'light',
    acceptDownloads: true,
  },
  webServer: [
    {
      command: '..\\.venv\\Scripts\\python.exe -m uvicorn sandbox.api.app:app --port 8000',
      url: 'http://localhost:8000/api/health',
      reuseExistingServer: true,
      env: { DATABASE_PATH: dbPath, RESPONDENTS: 'synthetic' },
    },
    {
      command: 'npm run dev -- --port 5173 --strictPort',
      url: 'http://localhost:5173',
      reuseExistingServer: true,
    },
  ],
});
