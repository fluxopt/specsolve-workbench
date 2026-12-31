import { expect, test, type Page } from '@playwright/test'

/** A folder of archives and nothing else: each is a case by the name of its folder, and what needs a model to solve is not offered. */
test.use({ baseURL: 'http://localhost:8770' })
test.beforeEach(({ page }) => {
  page.on('pageerror', (error) => expect.soft(error.message, 'an uncaught error on the page').toBe(''))
  page.on('console', (message) => {
    if (message.type() === 'error') expect.soft(message.text(), 'an error in the console').toBe('')
  })
})

const cases = (page: Page) => page.getByRole('region', { name: 'Cases' })
const about = (page: Page, name: string) => page.getByRole('button', { name: `About ${name}` }).click()

test('archives are cases, and the page draws and compares them as any other', async ({ page }) => {
  await page.goto('/')
  await expect(cases(page).locator('.item')).toHaveText([/^large/, /^small/, /^stopped/, /^unread/])
  await expect(cases(page).getByRole('button', { name: 'Solve…' }), 'there is no model to solve').toHaveCount(0)
  await expect(page.locator('main')).toContainText('The objective of each run.')
  await page.getByRole('region', { name: 'Decisions' }).getByRole('link', { name: /^take/ }).click()
  await expect(page.locator('main figure').first()).toBeVisible()
  await page.goto('/#/review?since=cases&one=small&other=large')
  await expect(page.locator('main')).toContainText('room')
  await expect(page.getByRole('cell', { name: /^take/ }).or(page.getByRole('button', { name: 'take', exact: true })).first()).toBeVisible()
})

test('one that was stopped early is drawn, and says how it ended', async ({ page }) => {
  await page.goto('/#/explore?show=take&case=stopped')
  await expect(page.getByRole('button', { name: 'Compare stopped' })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('main figure').first()).toBeVisible()
  await about(page, 'stopped')
  await expect(page.getByRole('dialog').locator('.badge')).toContainText('time_limit, with a solution')
  await expect(page.getByRole('dialog').getByRole('button', { name: 'Solve' }), 'there is no model to solve it by').toHaveCount(0)
})

test('one that cannot be read says why, and leaves the others alone', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('button', { name: 'Compare unread' })).toBeDisabled()
  await about(page, 'unread')
  await expect(page.getByRole('dialog').getByRole('alert')).toContainText('in layout 1 and this package reads layout')
})

test('the model is the one that an archive was solved with, and there is no file of it to edit', async ({ page }) => {
  let go = () => {}
  const held = new Promise<void>((done) => (go = done))
  for (const of of ['cases', 'status'])
    await page.route(`**/api/${of}`, async (route) => {
      await held
      await route.continue()
    })
  await page.goto('/#/model')
  await expect(page.locator('main'), 'it does not ask for the model that the folder lacks').toContainText('No archive is read yet.')
  go()
  await expect(page.locator('main')).toContainText('The spec that this archive was solved with.')
  await expect(page.locator('main')).toContainText('what to take along')
  await expect(page.getByRole('group', { name: 'Show the model as' }).getByRole('button')).toHaveText(['Maths', 'YAML'])
  await page.getByLabel('Whose model').selectOption('small')
  await expect(page).toHaveURL(/of=small/)
})
