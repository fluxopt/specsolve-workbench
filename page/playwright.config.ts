import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

import { defineConfig } from '@playwright/test'

/** The projects that `e2e/serve.sh` has, each at the next port from 8765 on. All tests share them, and none can count on being the first. */
const PROJECTS = ['pathway', 'year', 'model', 'draft', 'trade', 'archives', 'projects']

/**
 * A busy machine takes seconds to answer, so an expectation waits for longer than it has to where nothing else is running.
 * It is New York here and in the browser, because in UTC a time that is read in the wrong zone looks right.
 */
process.env.TZ = 'America/New_York'
// What is opened here is not put on the list of whoever runs this.
process.env.WORKBENCH_HOME ??= mkdtempSync(join(tmpdir(), 'workbench-'))
export default defineConfig({
  testDir: 'e2e',
  fullyParallel: true,
  retries: 0,
  expect: { timeout: 15_000 },
  use: { baseURL: 'http://localhost:8765', actionTimeout: 10_000, timezoneId: process.env.TZ },
  webServer: PROJECTS.map((name, at) => ({
    command: `sh e2e/serve.sh ${name} ${8765 + at}`,
    url: `http://localhost:${8765 + at}/api/project${name === 'projects' ? 's' : ''}`,
    timeout: 120_000,
  })),
})
