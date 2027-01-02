import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

/** A colour is chosen in the legend of a chart, and is in `colors.yaml` for every other. Each test has a draft of its own, because the project is shared. */
test.use({ baseURL: 'http://localhost:8768' })
test.beforeEach(({ page }) => {
  page.on('pageerror', (error) => expect.soft(error.message, 'an uncaught error on the page').toBe(''))
})

const tile = (page: Page, name: string) => page.getByRole('region', { name, exact: true })
const swatch = (page: Page, label: string, of = 'Standing capacity') => tile(page, of).getByRole('button', { name: `Colour of ${label}`, exact: true })
const colours = (page: Page, label: string) => page.getByRole('group', { name: `Colours for ${label}`, exact: true })
/** The colour of each label in the legend of *of*. */
const legend = (page: Page, of = 'Standing capacity') =>
  tile(page, of).locator('.legend li').evaluateAll((all) => Object.fromEntries(all.map((one) => [(one.lastElementChild as HTMLElement).innerText.trim(), one.querySelector<HTMLElement>('.dot')!.style.background.replace(/var\(--|\)/g, '')])))
/** How many bars of *of* have each colour. */
const bars = (page: Page, hue: string, of = 'Standing capacity') => tile(page, of).locator(`svg [fill="var(--${hue})"]`).count()
async function start(page: Page, request: APIRequestContext, name: string) {
  const answer = await request.post('/api/drafts', { data: { name } })
  expect(answer.status(), await answer.text()).toBe(201)
  await page.goto(`/drafts/${name}/#/dashboards/pathway`)
  await expect(swatch(page, 'wind')).toBeVisible()
}

test('a colour is chosen in the legend, and two labels change places on every chart', async ({ page, request }) => {
  await start(page, request, 'color-chosen')
  expect(await legend(page)).toEqual({ solar: 'yellow', wind: 'blue', gas: 'teal' })
  const [wind, gas] = [await bars(page, 'blue'), await bars(page, 'teal')]
  await swatch(page, 'wind').click()
  await expect(colours(page, 'wind').getByRole('button')).toHaveCount(8)
  await expect(colours(page, 'wind').getByRole('button', { name: 'blue' })).toHaveAttribute('aria-pressed', 'true')
  await expect(colours(page, 'wind').getByRole('button', { name: 'teal' })).toHaveAttribute('title', 'teal, and gas gets blue')
  await colours(page, 'wind').getByRole('button', { name: 'teal' }).click()
  await expect(colours(page, 'wind')).toHaveCount(0)
  await expect.poll(() => legend(page)).toEqual({ solar: 'yellow', wind: 'teal', gas: 'blue' })
  await expect.poll(async () => [await bars(page, 'teal'), await bars(page, 'blue')], 'and so do the bars').toEqual([wind, gas])
  await expect(swatch(page, 'wind'), 'the keyboard is where it was').toBeFocused()
  await page.goto('/drafts/color-chosen/#/explore?show=p&mark=area&x=hour&color=generator&at.year=2045&over.day=mean&case=base')
  const first = page.getByRole('list', { name: 'generator' }).getByRole('listitem').filter({ hasText: 'wind' })
  await expect(first.locator('.dot')).toHaveAttribute('style', /--teal/)
  await first.getByRole('button', { name: 'wind', exact: true }).click()
  await expect(page, 'the name of a label still shows it alone').toHaveURL(/generator=wind/)
  const { commits } = (await (await request.get('/api/drafts/color-chosen')).json()) as { commits: { message: string }[] }
  expect(commits.map((one) => one.message)).toEqual(['Change colors.yaml'])
})

test('all colours of a dimension are automatic again', async ({ page, request }) => {
  await start(page, request, 'color-automatic')
  await swatch(page, 'gas').click()
  await page.getByRole('button', { name: 'Automatic for all of generator' }).click()
  await expect(colours(page, 'gas')).toHaveCount(0)
  await expect.poll(() => legend(page)).toEqual({ solar: 'blue', wind: 'orange', gas: 'teal' })
  await swatch(page, 'gas').click()
  await expect(colours(page, 'gas')).toBeVisible()
  await expect(page.getByRole('button', { name: /^Automatic/ }), 'they are').toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(colours(page, 'gas')).toHaveCount(0)
})

test('a colour that cannot be saved says why, and nothing changes', async ({ page, request }) => {
  await start(page, request, 'color-refused')
  await page.route('**/api/colors', (route) => route.fulfill({ status: 422, json: { problems: ['colors.yaml is not YAML'] } }))
  await swatch(page, 'base', 'Emissions').click()
  await colours(page, 'base').getByRole('button', { name: 'red' }).click()
  await expect(page.getByRole('alert')).toHaveText('colors.yaml is not YAML')
  expect((await legend(page, 'Emissions')).base).toBe('pink')
})

test('a chart of a query has no colours to change, whatever its labels are called', async ({ page }) => {
  await page.goto('/#/sql')
  await page.getByLabel('Query').fill("select 'constructor' as part, 1 as n union all select 'wind', 2")
  await page.getByRole('button', { name: 'Run' }).click()
  await page.getByLabel('draw as').selectOption('bar')
  for (const [channel, column] of [['x', 'part'], ['y', 'n'], ['color', 'part']] as const) await page.getByLabel(channel, { exact: true }).selectOption(column)
  await expect(page.getByRole('list', { name: 'part' }).getByRole('listitem')).toHaveCount(2)
  await expect(page.getByRole('button', { name: /^Colour of/ })).toHaveCount(0)
})
