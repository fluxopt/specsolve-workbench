import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

import { defineConfig } from '@playwright/test'

/** The projects that `e2e/serve.sh` has, each at the next port from 8765 on. All tests share them, and none can count on being the first. */
const SERVERS = ['pathway', 'year', 'model', 'draft', 'trade', 'archives', 'projects'].map((name, at) => ({ name, origin: `http://localhost:${8765 + at}` }))

/**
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
const origins = SERVERS.map(({ origin }) => ({ origin, localStorage: kept }))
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
  webServer: SERVERS.map(({ name, origin }) => ({ command: `sh e2e/serve.sh ${name} ${new URL(origin).port}`, url: `${origin}/api/project${name === 'projects' ? 's' : ''}`, timeout: 120_000 })),
})
