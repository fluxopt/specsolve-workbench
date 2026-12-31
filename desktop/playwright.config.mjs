/** The app as a person runs it: from the repository, or the packed one that `WORKBENCH_APP` is the program of. */
import { defineConfig } from '@playwright/test'

export default defineConfig({ testDir: '.', timeout: 120_000, workers: 1, reporter: 'list', use: { trace: 'retain-on-failure' } })
