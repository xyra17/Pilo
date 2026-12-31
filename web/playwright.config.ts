import { defineConfig } from '@playwright/test'
export default defineConfig({
  testDir: './tests',
  timeout: 38000,
  expect: { timeout: 7000 },
  workers: 1,
  fullyParallel: false,
  retries: 0,
  reporter: 'list',
  use: {
    baseURL: 'http://127.0.0.1:8779/',
    channel: process.env.PILO_CHROME || 'chrome',
    locale: 'zh-CN',
    viewport: { width: 1340, height: 856 },
    reducedMotion: 'reduce',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    acceptDownloads: true,
  },
  webServer: {
    command: '../.venv/bin/python ../scripts/browser_fixture.py',
    url: 'http://127.0.0.1:8779/api/status',
    reuseExistingServer: false,
    timeout: 25000,
    gracefulShutdown: { signal: 'SIGTERM', timeout: 5000 },
  },
})
