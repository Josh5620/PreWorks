import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// SANDBOX_API points the dev proxy at another backend (default: the usual port 8000).
const env = (globalThis as { process?: { env: Record<string, string | undefined> } }).process?.env ?? {};

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: env.SANDBOX_API ?? 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
});
