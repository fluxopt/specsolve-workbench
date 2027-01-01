/** The projects of a machine: a new one, one that is there, and the way from one to another. */
import { expect, test, type Page } from '@playwright/test'

test.use({ baseURL: 'http://localhost:8771' })
test.describe.configure({ mode: 'serial' })
test.beforeEach(({ page }) => {
  page.on('pageerror', (error) => expect.soft(error.message, 'an uncaught error on the page').toBe(''))
})

const region = (page: Page, name: string) => page.getByRole('region', { name })
const switcher = (page: Page) => page.getByRole('button', { name: 'The project and its drafts' })
let home = ''

test('a machine without a project starts with a new one', async ({ page }) => {
  await page.goto('/')
  await expect(page).toHaveURL(/8771\/projects\/$/)
  await expect(page).toHaveTitle('Projects · workbench')
  await expect(page.locator('main')).toContainText('None was opened on this computer yet')
  const form = region(page, 'New project')
  home = await form.getByLabel('In the folder').inputValue()
  expect(home).toMatch(/\/workbench$/)
  await expect(form.getByRole('button', { name: 'Make the project' })).toBeDisabled()
  await expect(form.getByRole('button', { name: 'Make the project' }), 'the page is not cut off below its title').toBeInViewport()
  await form.getByLabel('Name').fill('My study')
  await form.getByLabel(/^trade/).check()
  await form.getByLabel(/^pathway/).check()
  await form.getByRole('button', { name: 'Make the project' }).click()
  await expect(page).toHaveURL(/\/projects\/My-study-[0-9a-f]{6}\/#\/dashboards$/)
  await expect(switcher(page)).toHaveText(/My study/)
  await expect(page.getByRole('button', { name: /^Solve 5 cases/ })).toBeVisible()
})

test('a draft of it leads back to all of them, and a folder that is there is opened', async ({ page, request }) => {
  const [{ at }] = (await (await request.get('/api/projects')).json()).projects
  expect((await request.post(`/${at}api/drafts`, { data: { name: 'projects' } })).ok()).toBe(true)
  await page.goto(`/${at}drafts/projects/`)
  await expect(switcher(page), 'a draft may be called as the list is').toHaveText(/My study\s*projects/)
  await switcher(page).click()
  await page.getByRole('link', { name: /Other projects/ }).click()
  await expect(page).toHaveURL(/8771\/projects\/$/)
  await expect(page.getByRole('list', { name: 'Opened before' }).getByRole('listitem')).toHaveCount(1)
  const form = region(page, 'Open a folder')
  await expect(form.getByRole('button', { name: 'Choose…' }), 'a browser does not say where a folder is').toHaveCount(0)
  await form.getByLabel('Folder').fill(home)
  await form.getByRole('button', { name: 'Open' }).click()
  await expect(form.getByRole('alert')).toContainText('has no spec.yaml to solve')
  await expect(form.getByLabel('Folder'), 'what was typed stays').toHaveValue(home)
  await form.getByLabel('Folder').fill('~/found')
  await form.getByRole('button', { name: 'Open' }).click()
  await expect(switcher(page)).toHaveText(/found/)
})

test('the list has the last one first, and one is taken off it', async ({ page }) => {
  await page.goto('/projects/')
  const list = page.getByRole('list', { name: 'Opened before' })
  await expect(list.locator('strong')).toHaveText(['found', 'My study'])
  await list.getByRole('button', { name: 'Take found off this list' }).click()
  await expect(list.locator('strong')).toHaveText(['My study'])
  await list.getByRole('link', { name: /My study/ }).click()
  await expect(switcher(page)).toHaveText(/My study/)
})

test('the page has the button of a window that can choose a folder', async ({ page }) => {
  await page.addInitScript(() => Object.assign(window, { desktop: { folder: async (title: string) => (title === 'Open a project' ? '/some/where' : null) } }))
  await page.goto('/projects/')
  await region(page, 'Open a folder').getByRole('button', { name: 'Choose…' }).click()
  await expect(region(page, 'Open a folder').getByLabel('Folder')).toHaveValue('/some/where')
  await region(page, 'New project').getByRole('button', { name: 'Choose…' }).click()
  await expect(region(page, 'New project').getByLabel('In the folder'), 'nothing was chosen').toHaveValue(home)
})

test('where git is not installed, two cases are compared and a draft says what it needs', async ({ page, request }) => {
  const [{ at }] = (await (await request.get('/api/projects')).json()).projects
  await page.route('**/api/drafts', async (route) => {
    const answer = await route.fetch()
    await route.fulfill({ response: answer, json: { ...(await answer.json()), git: false, base: null } })
  })
  await page.route('**/api/changes**', (route) => route.fulfill({ json: null }))
  await page.goto(`/${at}#/review`)
  await expect(page.locator('main'), 'two cases are compared all the same').toContainText('Solve two cases first')
  await switcher(page).click()
  await expect(page.getByRole('button', { name: /New draft/ })).toBeDisabled()
  await expect(page.getByRole('button', { name: /New draft/ })).toContainText('needs git, which is not installed here')
})
