import { expect, test, type Page } from '@playwright/test'

const KEY = process.env.WORKBENCH_KEY!
// Nobody has told these pages the key.
test.use({ storageState: { cookies: [], origins: [] }, extraHTTPHeaders: {} })
const locked = (page: Page) => page.getByRole('status').filter({ hasText: 'The server has a key, and this page does not have it' })
/** Start anew without the key that this page has, as where the server was started again. */
const forget = (page: Page) => page.evaluate(() => localStorage.setItem('workbench key', 'of-the-server-before'))

for (const at of ['/', '/#/explore?show=p', 'http://localhost:8771/projects/'])
  test(`${at} without the key says where it is, and shows nothing else`, async ({ page }) => {
    await page.goto(at)
    await expect(locked(page)).toBeVisible()
    await page.waitForTimeout(2_500)
    await expect(locked(page), 'it is still said once the page has asked again').toBeVisible()
    await expect(page.getByRole('heading')).toHaveCount(0)
    await expect(page.getByRole('alert')).toHaveCount(0)
  })

test('the address with the key opens every page, and no address has the key from there on', async ({ page, context }) => {
  const asked: string[] = []
  page.on('request', (request) => asked.push(request.url()))
  await page.goto(`/#key=${KEY}`)
  await expect(page.locator('.dashboard')).toBeVisible()
  expect(page.url()).not.toContain('key')
  for (const tab of ['explore', 'review', 'model', 'sql']) {
    await page.goto(`/#/${tab}`)
    await expect(page.locator('main h1')).toBeVisible()
    await expect(page.getByRole('alert')).toHaveCount(0)
  }
  expect(asked.filter((url) => url.includes(KEY)), 'the server is told in a header').toEqual([])
  const other = await context.newPage()
  await other.goto('/')
  await expect(other.locator('.dashboard'), 'another tab has it too').toBeVisible()
  expect(await context.cookies(), 'a cookie would go to other servers of this machine').toEqual([])
})

test('the list of projects opens with the key too', async ({ page }) => {
  await page.goto(`http://localhost:8771/#key=${KEY}`)
  await expect(page.getByRole('heading', { name: 'Projects', level: 1 })).toBeVisible()
  expect(page.url()).toBe('http://localhost:8771/projects/')
})

test('a page that is open when the server gets another key keeps what is on it, and goes on once any tab has the key', async ({ page, context }) => {
  await page.goto(`/#key=${KEY}`)
  await page.goto('/#/dashboards/dispatch')
  const title = page.getByRole('textbox', { name: 'Title of the dashboard' })
  await title.fill('Not saved yet')
  await forget(page)
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(locked(page)).toBeVisible()
  await expect(page.getByRole('alert')).toHaveText('The server has another key now. Try again with its new address.')
  await expect(title).toHaveValue('Not saved yet')
  const other = await context.newPage()
  await other.goto(`/#key=${KEY}`)
  await expect(locked(page)).toHaveCount(0)
  await expect(title).toHaveValue('Not saved yet')
  expect(page.url()).toContain('/#/dashboards/dispatch')
})

test('the address with the key can be opened over a page that waits for it, which stays where it is', async ({ page }) => {
  await page.goto('/#/explore?show=emissions')
  await expect(locked(page)).toBeVisible()
  await page.evaluate((key) => void (window.location.hash = `#key=${key}`), KEY)
  await expect(page.getByRole('heading', { name: 'emissions', level: 1 })).toBeVisible()
  await expect(locked(page)).toHaveCount(0)
  expect(page.url()).toMatch(/#\/explore\?show=emissions/)
  expect(page.url()).not.toContain(KEY)
})
