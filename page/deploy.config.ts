import { defineConfig } from '@playwright/test'

/** The tests of a project that several people share, over the servers that `deploy/test/run.sh` starts: with a real sign-in, and what is merged is there after a minute. */
export default defineConfig({
  testDir: 'e2e',
  testMatch: 'team.spec.ts',
  workers: 1,
  timeout: 200_000,
  expect: { timeout: 20_000 },
  use: { actionTimeout: 15_000 },
})
