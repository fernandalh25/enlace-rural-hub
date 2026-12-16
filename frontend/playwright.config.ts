import { defineConfig } from "@playwright/test";

// Pruebas de extremo a extremo contra la demo (datos ficticios, base aparte):
//   docker compose -f docker-compose.e2e.yml up -d --build --wait
//   npx playwright install --only-shell chromium   # una vez
//   npm run e2e
export default defineConfig({
  testDir: "e2e",
  workers: 1, // comparten la misma base demo
  use: { baseURL: process.env.E2E_URL ?? "http://127.0.0.1:5175", viewport: { width: 1280, height: 900 } },
});
