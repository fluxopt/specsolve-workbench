import { expect, test, type Page } from '@playwright/test'

import { column } from './columns'

/** What the model has no name for is typed as its math, and is drawn, looked at and kept as any entry is. */
test.beforeEach(({ page }) => {
  page.on('pageerror', (error) => expect.soft(error.message, 'an uncaught error on the page').toBe(''))
})

const shown = (page: Page) => page.getByLabel('Shown, an entry or an expression')
const mind = (page: Page) => page.locator('main .note.warning')
const OUTPUT = '/#/explore?show=p&mark=bar&x=year&color=generator&facet=scenario&over.day=sum&over.hour=sum&case=base&case=cheap_solar'

test('a sum that leaves out what the model counts by says so, and one click draws what the model counts', async ({ page, request }) => {
  await page.goto(OUTPUT)
  await expect(mind(page)).toHaveText('The model counts each day by weight, and here each counts once. weight * p is what the model counts.Draw that')
  await mind(page).getByRole('button', { name: 'Draw that' }).click()
  await expect(shown(page)).toHaveValue('weight * p')
  await expect(mind(page)).toHaveCount(0)
  await expect(column(page, 'day'), 'and all else is as it was').toContainText('sum of all')
  await expect(page.locator('main figure')).toHaveCount(2)
  await expect(page.getByRole('complementary', { name: 'Details' })).toContainText('How it is worked out')
  await expect(page.getByRole('complementary', { name: 'Details' }).getByRole('link')).toHaveText(['weight', 'p'])

  await page.getByRole('button', { name: 'Add to dashboard' }).click()
  await page.getByLabel('Title of a new dashboard').fill('Counted')
  await page.getByRole('button', { name: 'Create' }).click()
  await expect(page).toHaveURL(/dashboards\/counted/)
  await expect(page.locator('.tile figure').first()).toBeVisible()
  const { tiles } = await (await request.get('/api/dashboards/counted')).json()
  expect(tiles.map((tile: { show: string }) => tile.show)).toEqual(['weight * p'])

  await page.locator('.tile').hover()
  await page.locator('.tile').getByRole('button', { name: 'Open' }).click()
  await expect(shown(page)).toHaveValue('weight * p')
  await shown(page).fill('weight * p / 1000')
  await shown(page).press('Enter')
  await expect(page.locator('main figure').first()).toBeVisible()
  await page.getByRole('button', { name: /^Update / }).click()
  await expect(page).toHaveURL(/dashboards\/counted/)
  const { tiles: after } = await (await request.get('/api/dashboards/counted')).json()
  expect(after.map((tile: { show: string }) => tile.show), 'the tile it came from has the new one').toEqual(['weight * p / 1000'])
})

test('what is typed is drawn, an entry by its name included', async ({ page }) => {
  let go = () => {}
  const held = new Promise<void>((done) => (go = done))
  await page.route('**/api/expression?*', async (route) => {
    await held
    await route.continue()
  })
  await page.goto('/#/explore?show=p&case=base')
  await expect(shown(page)).toHaveValue('p')
  await expect(page.getByRole('button', { name: 'Draw', exact: true }), 'nothing is typed yet').toHaveCount(0)
  await shown(page).fill('dual(balance) / weight')
  await page.getByRole('button', { name: 'Draw', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'dual(balance) / weight', level: 1 })).toBeVisible()
  await expect(page.locator('main'), 'the model has not answered').toContainText('Reading the model…')
  await expect(shown(page), 'what would be typed now would be lost').toHaveCount(0)
  go()
  await expect(page.locator('main figure').first()).toBeVisible()
  await expect(column(page, 'generator'), 'a price has no technology').toHaveCount(0)
  await shown(page).fill('emissions')
  await shown(page).press('Enter')
  await expect(page.getByRole('heading', { name: 'emissions', level: 1 })).toBeVisible()
  await shown(page).fill('something')
  await shown(page).press('Escape')
  await expect(shown(page), 'Escape takes it back').toHaveValue('emissions')
  await page.goBack()
  await expect(shown(page)).toHaveValue('dual(balance) / weight')
})

test('what no scenario can work out says why, and stays to be put right', async ({ page }) => {
  await page.goto('/#/explore?show=weight * power&case=base')
  await expect(page.getByRole('alert')).toContainText("'power' not found")
  await expect(shown(page)).toHaveValue('weight * power')
  await shown(page).fill('weight * p')
  await shown(page).press('Enter')
  await expect(page.locator('main figure').first()).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
})
