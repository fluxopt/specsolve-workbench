/** The app from its start to its end: a new project, a solve, what is saved to files, and what is not saved yet. */
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

import { _electron, expect, test } from '@playwright/test'

test.describe.configure({ mode: 'serial' })

const program = process.env.WORKBENCH_APP
let app, page, work, running

test.beforeAll(async () => {
  work = mkdtempSync(join(tmpdir(), 'workbench-app-'))
  mkdirSync(join(work, 'data'))
  writeFileSync(join(work, 'data', 'settings.json'), JSON.stringify({ agent: 'some-agent --quietly' }))
  // Chromium has no sandbox for root, which is who runs in a container.
  const asked = process.getuid?.() === 0 ? ['--no-sandbox'] : []
  // Set here and not handed over below, since the recording of a failed test has all that is handed over.
  process.env.WORKBENCH_HOME = join(work, 'machine')
  app = await _electron.launch({
    ...(program ? { executablePath: program } : {}),
    args: [...(program ? [] : [import.meta.dirname]), `--user-data-dir=${join(work, 'data')}`, ...asked],
  })
  // The process that Playwright has is a shell on Windows, and the app goes on without it.
  running = await app.evaluate(() => process.pid)
  page = await app.firstWindow()
  // What `trace` in the settings records is a browser's page, and this is none.
  await app.context().tracing.start({ screenshots: true, snapshots: true })
  // Whether to leave a page is for the app to ask. Without this Playwright answers it.
  page.on('dialog', () => {})
  page.on('pageerror', (error) => expect.soft(error.message, 'an uncaught error on the page').toBe(''))
})
test.afterEach(async () => {
  const { status, expectedStatus } = test.info()
  if (status !== expectedStatus) await app.context().tracing.stop({ path: test.info().outputPath('app.zip') })
})
test.afterAll(() => {
  if (running) process.kill(running, 'SIGKILL')
  rmSync(work, { recursive: true, force: true, maxRetries: 20 })
})

/** Have the system's window for a file or a folder answer at once with *path*. */
const answer = (path) =>
  app.evaluate(({ dialog }, path) => {
    dialog.showOpenDialog = async () => ({ canceled: false, filePaths: [path] })
    dialog.showSaveDialog = async () => ({ canceled: false, filePath: path })
  }, path)

test('it starts on the list of projects, and makes one in a folder that is chosen', async () => {
  await expect(page).toHaveTitle('Projects · workbench')
  const form = page.getByRole('region', { name: 'New project' })
  await answer(work)
  await form.getByRole('button', { name: 'Choose…' }).click()
  await expect(form.getByLabel('In the folder')).toHaveValue(work)
  await form.getByLabel('Name').fill('Study')
  await form.getByRole('button', { name: 'Make the project' }).click()
  await expect(page.getByRole('button', { name: 'The project and its drafts' })).toHaveText(/Study/)
  expect(existsSync(join(work, 'Study', 'spec.yaml'))).toBe(true)
  const { agent, git } = await page.evaluate(() => fetch('api/drafts', { headers: { authorization: `Bearer ${localStorage.getItem('workbench key')}` } }).then((answer) => answer.json()))
  expect({ agent, git }, 'it has the agent of the settings, and finds what is installed').toEqual({ agent: true, git: true })
})

test('it solves, with what is packed in it', async () => {
  await page.getByRole('button', { name: /^Solve 5 cases/ }).click()
  const runs = join(work, 'Study', 'runs')
  const solved = () => existsSync(runs) && readdirSync(runs).filter((name) => name.endsWith('.json')).length
  await expect.poll(solved, { message: 'every case has a run', timeout: 90_000 }).toBe(5)
  await expect(page.locator('.dashboard svg').first()).toBeVisible()
  await expect(page.getByRole('link', { name: 'All that differs' }), 'the dashboard grows until each case is compared').toHaveCount(4, { timeout: 60_000 })
  await expect(page.locator('.dashboard .waiting'), 'and until its charts have each of them').toHaveCount(0)
})

test('a dashboard is a PDF of one page, as large as the dashboard', async () => {
  const file = join(work, 'dashboard.pdf')
  await answer(file)
  await page.getByRole('button', { name: 'More for this dashboard' }).click()
  await page.getByRole('button', { name: /^Print/ }).click()
  await expect.poll(() => existsSync(file) && readFileSync(file, 'latin1').endsWith('%%EOF\n')).toBe(true)
  const pdf = readFileSync(file, 'latin1')
  expect(pdf.match(/\/Type\s*\/Page\b/g), 'one page').toHaveLength(1)
  const [width, height] = /\/MediaBox\s*\[0 0 ([\d.]+) ([\d.]+)\]/.exec(pdf).slice(1).map(Number)
  const dashboard = await page.locator('.dashboard').evaluate((dashboard) => [dashboard.offsetWidth, dashboard.offsetHeight])
  expect(Math.abs(width / 0.75 - dashboard[0] - 48), 'the sheet is as wide as the dashboard and its margins').toBeLessThan(2)
  expect(Math.abs(height / 0.75 - dashboard[1] - 56), 'and as high').toBeLessThan(2)
})

test('a PDF that cannot be written says why', async () => {
  await answer(join(work, 'nowhere', 'dashboard.pdf'))
  await app.evaluate(({ dialog }) => (dialog.showErrorBox = (...said) => (globalThis.said = said)))
  await page.getByRole('button', { name: 'More for this dashboard' }).click()
  await page.getByRole('button', { name: /^Print/ }).click()
  await expect.poll(() => app.evaluate(() => globalThis.said)).toEqual(['The file is not written', expect.stringContaining('nowhere')])
})

test('the numbers of a tile are a file where somebody says', async () => {
  const file = join(work, 'numbers.csv')
  await app.evaluate(({ session }, file) => session.defaultSession.once('will-download', (_, item) => item.setSavePath(file)), file)
  await page.getByRole('button', { name: 'More for Emissions' }).click()
  await page.getByRole('button', { name: 'Numbers as CSV' }).click()
  await expect.poll(() => existsSync(file) && readFileSync(file, 'utf8').split('\r\n').length).toBeGreaterThan(2)
})

test('to start it again brings its window back', async () => {
  const done = await app.evaluate(({ app, BrowserWindow }) => {
    const [window] = BrowserWindow.getAllWindows()
    const done = []
    Object.assign(window, { isMinimized: () => true, restore: () => done.push('restore'), focus: () => done.push('focus') })
    app.emit('second-instance')
    for (const own of ['isMinimized', 'restore', 'focus']) delete window[own]
    return done
  })
  expect(done, 'a window that is minimized stays so when it is only focused').toEqual(['restore', 'focus'])
})

test('what is not saved is asked for before the window goes', async () => {
  const [window] = await app.windows()
  await page.getByLabel('Description of the dashboard').fill('Something else')
  const asked = (answer) =>
    app.evaluate(async ({ BrowserWindow, dialog }, answer) => {
      const said = []
      dialog.showMessageBoxSync = (_, { message }) => (said.push(message), answer)
      BrowserWindow.getAllWindows()[0].close()
      await new Promise((resolve) => setTimeout(resolve, 1500))
      return said
    }, answer)
  expect(await asked(1)).toEqual(['Leave without saving?'])
  expect(window.isClosed(), 'Stay keeps the window').toBe(false)
  await expect(page.locator('.dashboard')).toBeVisible()
})

test('the server ends with the app, also when the app is killed', async () => {
  const address = new URL(page.url()).origin
  expect((await fetch(`${address}/api/projects`)).status, 'it is there, and answers the app alone').toBe(401)
  process.kill(running, 'SIGKILL')
  running = null
  await expect.poll(() => fetch(`${address}/api/projects`).then(() => 'there', () => 'gone'), { timeout: 20_000 }).toBe('gone')
})
