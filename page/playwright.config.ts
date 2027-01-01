import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

import { defineConfig } from '@playwright/test'

/**
 * The built page over the pathway project, with runs of its own that every test shares and none can count on being first to,
 * and over a year of hours, which `year.spec.ts` is about. `model.spec.ts` changes the model of a copy of its own,
 * and `draft.spec.ts` has drafts of another, with a stand-in for an agent. `flows.spec.ts` has zones that trade,
 * and `archives.spec.ts` a folder with nothing but what something else has solved. `projects.spec.ts` starts without any project.
 *
 * Every server has the same key. A page finds it where it is kept, and what a test asks without a page has it in a header.
 * `key.spec.ts` is about those who do not have it yet.
 *
 * A busy machine takes seconds to answer, so an expectation waits for longer than it has to where nothing else is running.
 * It is New York here and in the browser, because in UTC a time that is read in the wrong zone looks right.
 */
process.env.TZ = 'America/New_York'
// What is opened here is not put on the list of whoever runs this.
process.env.WORKBENCH_HOME ??= mkdtempSync(join(tmpdir(), 'workbench-'))
process.env.WORKBENCH_KEY = 'of-the-tests'
const kept = [{ name: 'workbench key', value: process.env.WORKBENCH_KEY }]
const origins = [8765, 8766, 8767, 8768, 8769, 8770, 8771].map((port) => ({ origin: `http://localhost:${port}`, localStorage: kept }))
export default defineConfig({
  testDir: 'e2e',
  fullyParallel: true,
  retries: 0,
  expect: { timeout: 15_000 },
  use: {
    baseURL: 'http://localhost:8765',
    actionTimeout: 10_000,
    timezoneId: process.env.TZ,
    storageState: { cookies: [], origins },
    extraHTTPHeaders: { authorization: `Bearer ${process.env.WORKBENCH_KEY}` },
  },
  webServer: [
    { command: 'sh e2e/serve.sh', url: 'http://localhost:8765/api/project', timeout: 120_000 },
    { command: 'sh e2e/serve-year.sh', url: 'http://localhost:8766/api/project', timeout: 120_000 },
    { command: 'sh e2e/serve-model.sh', url: 'http://localhost:8767/api/project', timeout: 120_000 },
    { command: 'sh e2e/serve-draft.sh', url: 'http://localhost:8768/api/project', timeout: 120_000 },
    { command: 'sh e2e/serve-trade.sh', url: 'http://localhost:8769/api/project', timeout: 120_000 },
    { command: 'sh e2e/serve-archives.sh', url: 'http://localhost:8770/api/project', timeout: 120_000 },
    { command: 'sh e2e/serve-projects.sh', url: 'http://localhost:8771/api/projects', timeout: 120_000 },
  ],
})
