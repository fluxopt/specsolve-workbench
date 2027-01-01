/** A change beside the project: a draft from its start to its end, and an agent that works in one. `agent.py` stands in for the agent, and `gh` for GitHub. */
import { appendFileSync, writeFileSync } from 'node:fs'

import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

test.use({ baseURL: 'http://localhost:8768' })
test.beforeEach(({ page }) => {
  page.on('pageerror', (error) => expect.soft(error.message, 'an uncaught error on the page').toBe(''))
  page.on('console', (message) => {
    if (message.type() === 'error') expect.soft(message.text(), 'an error in the console').toBe('')
  })
})

const panel = (page: Page) => page.getByRole('region', { name: 'This draft' })
const agent = (page: Page) => page.getByRole('region', { name: 'Agent' })
const dialog = (page: Page) => page.getByRole('dialog')
const switcher = (page: Page) => page.getByRole('button', { name: 'The project and its drafts' })
/** Another label for the draft *name*, saved as the page saves a file. */
async function label(request: APIRequestContext, name: string, row: string) {
  const file = `/drafts/${name}/api/files/data/scenario.csv`
  const { digest, text } = (await (await request.get(file)).json()) as { digest: string; text: string }
  expect((await request.put(file, { data: { digest, text: `${text}${row}\n` } })).ok()).toBe(true)
}
async function start(page: Page, name: string, task = '') {
  await page.goto('/')
  await switcher(page).click()
  await page.getByRole('button', { name: /New draft/ }).click()
  await dialog(page).getByLabel('Name').fill(name.replaceAll('-', ' '))
  await dialog(page).getByLabel('What it is for').fill(`What ${name} is for`)
  await dialog(page).getByLabel(/What an agent/).fill(task)
  await dialog(page).getByRole('button', { name: 'Start the draft' }).click()
  await expect(page).toHaveURL(new RegExp(`/drafts/${name}/#/review$`))
  await expect(panel(page)).toContainText(`What ${name} is for. A draft of main`)
}

test('a dashboard is changed beside the project, and proposed', async ({ page, request }) => {
  await start(page, 'our-dashboard')
  await expect(switcher(page)).toHaveText(/pathway\s*our-dashboard/)
  await expect(page.getByText('This draft changes nothing yet')).toBeVisible()
  await expect(panel(page).getByRole('button', { name: 'Propose…' })).toBeDisabled()
  await page.goto('/drafts/our-dashboard/#/dashboards/pathway')
  await page.getByLabel('Title of the dashboard').fill('Ours')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await page.getByRole('link', { name: '1 file changed' }).click()
  await expect(page.getByRole('region', { name: 'What it writes' })).toContainText('+title: Ours')
  await panel(page).getByText('1 commit').click()
  await expect(panel(page).getByRole('listitem')).toContainText('Change dashboards/pathway.yaml')
  await panel(page).getByRole('button', { name: 'Propose…' }).click()
  await expect(dialog(page)).toContainText('This pushes draft/our-dashboard to origin')
  await expect(dialog(page).getByLabel('Title')).toHaveValue('What our-dashboard is for')
  await dialog(page).getByLabel('Title').fill('Refuse this')
  await dialog(page).getByRole('button', { name: 'Open the pull request' }).click()
  await expect(dialog(page).getByRole('alert')).toContainText('Validation Failed')
  await expect(dialog(page)).toContainText('Open the pull request by hand, from draft/our-dashboard into main')
  await dialog(page).getByRole('button', { name: 'Close' }).click()
  await panel(page).getByRole('button', { name: 'Propose…' }).click()
  await dialog(page).getByRole('button', { name: 'Open the pull request' }).click()
  await expect(dialog(page).getByRole('link')).toHaveAttribute('href', 'https://github.com/o/r/pull/7')
  await dialog(page).getByRole('button', { name: 'Close' }).click()
  await expect(panel(page).getByRole('link', { name: 'Pull request' })).toHaveAttribute('href', 'https://github.com/o/r/pull/7')
  await expect(panel(page).getByRole('button', { name: /Propose|Push/ }), 'all of it is there').toHaveCount(0)
  await label(request, 'our-dashboard', '6,more,reference,0.9,none')
  await page.reload()
  await panel(page).getByRole('button', { name: 'Push what is new…' }).click()
  await dialog(page).getByLabel('What is new').fill('More of it')
  await dialog(page).getByRole('button', { name: 'Push', exact: true }).click()
  await expect(dialog(page)).toContainText('It is proposed')
  await dialog(page).getByRole('button', { name: 'Close' }).click()
  await panel(page).getByRole('button', { name: 'Discard…' }).click()
  await expect(dialog(page), 'nothing is lost').toContainText('All it has is on origin or in the project')
  await dialog(page).getByRole('button', { name: 'Close' }).click()
  await switcher(page).click()
  await page.getByRole('link', { name: /^pathway/ }).click()
  await expect(page).toHaveURL(/8768\/#\/review/)
  await expect(page.getByText('Every file is as it was')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Ours' }), 'the project has the dashboard as it was').toHaveCount(0)
})

test('what an agent does is followed, solved and ends in the change', async ({ page }) => {
  await start(page, 'dear', 'Add a scenario where solar is dear')
  await expect(agent(page).getByRole('status')).toContainText('Done after')
  await expect(agent(page).locator('strong'), 'what it says is Markdown').toHaveText('dear_solar')
  await expect(page.getByRole('region', { name: 'What it writes' })).toContainText('+6,dear_solar,reference,1.5,none')
  await expect(page.getByRole('button', { name: 'Compare dear_solar' }), 'the list has the new case').toBeVisible()
  await panel(page).getByRole('button', { name: 'Propose…' }).click()
  await expect(dialog(page)).toContainText('dear_solar has no answer yet')
  await dialog(page).getByRole('button', { name: 'Solve first' }).click()
  await expect(dialog(page)).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'What it does' }).getByRole('button', { name: /^Solve/ })).toHaveCount(0, { timeout: 30_000 })
  await panel(page).getByRole('button', { name: 'Propose…' }).click()
  await expect(dialog(page).getByLabel('Title')).toBeVisible()
  await expect(dialog(page)).not.toContainText('no answer yet')
})

for (const [name, of, says, isLate] of [
  ['early', 'entries', 'is done before the page has loaded', false],
  ['late', 'project', 'is done while an answer from before is on its way', true],
] as const)
  test(`the list has the case of an agent that ${says}`, async ({ page, request }) => {
    let isAnswered = false
    const isDone = () => expect.poll(async () => (await (await request.get(`/api/drafts/${name}`)).json()).busy).toBe(false)
    await page.route(`**/drafts/${name}/api/${of}`, async (route) => {
      const before = isLate ? await route.fetch() : undefined
      await isDone()
      // The page asks once a second how far the agent is.
      if (isLate) await page.waitForTimeout(1500)
      await route.fulfill({ response: before ?? (await route.fetch()) })
      isAnswered = true
    }, { times: 1 }) // prettier-ignore
    await start(page, name, 'Add a scenario where solar is dear')
    await expect(page.getByRole('region', { name: 'What it writes' })).toContainText('+6,dear_solar,reference,1.5,none')
    await expect.poll(() => isAnswered).toBe(true)
    await page.waitForTimeout(200)
    await expect(page.getByRole('button', { name: 'Compare dear_solar' })).toBeVisible()
  })

test('a draft that nothing is heard of says so, and the rest of the page is there', async ({ page, request }) => {
  await request.post('/api/drafts', { data: { name: 'unheard' } })
  page.removeAllListeners('console')
  await page.route('**/api/drafts/unheard', (route) => route.fulfill({ status: 500, body: 'git is not there' }))
  await page.goto('/drafts/unheard/#/review')
  await expect(page.getByText('git is not there').first()).toBeVisible()
  await expect(page.getByRole('link', { name: 'Review' })).toBeVisible()
  await page.evaluate(() => {
    const seen = { gone: 0 }
    new MutationObserver(() => (seen.gone += Number(document.querySelector('main.alone') !== null))).observe(document.body, { subtree: true, childList: true })
    Object.assign(window, { seen })
  })
  await page.waitForTimeout(2000)
  expect(await page.evaluate(() => (window as unknown as { seen: { gone: number } }).seen.gone), 'it never goes back to loading').toBe(0)
})

test('what changed in a draft before it was first heard of is in the list', async ({ page, request }) => {
  await request.post('/api/drafts', { data: { name: 'heard' } })
  page.removeAllListeners('console')
  let isHeard = false
  await page.route('**/api/drafts/heard', (route) => (isHeard ? route.continue() : route.fulfill({ status: 500, body: 'git is not there' })))
  await page.goto('/drafts/heard/#/review')
  await expect(page.getByRole('button', { name: 'Compare base' })).toBeVisible()
  await label(request, 'heard', '6,more,reference,0.9,none')
  isHeard = true
  await page.getByRole('link', { name: 'Dashboards' }).click()
  await page.getByRole('link', { name: 'Review' }).click()
  await expect(panel(page)).toContainText('1 commit')
  await expect(page.getByRole('button', { name: 'Compare more' })).toBeVisible()
})

test('an agent is stopped, or fails, and is asked again', async ({ page }) => {
  await start(page, 'slow', 'Wait for me')
  await expect(agent(page).locator('pre')).toHaveText('I look at the scenarios.')
  await expect(page.getByRole('region', { name: 'What it writes' })).toContainText('+not done yet')
  await expect(panel(page).getByRole('button', { name: 'Propose…' }), 'it is not done').toBeDisabled()
  await expect(panel(page), 'nor is it for anybody to commit').not.toContainText('not committed')
  await expect(switcher(page).getByRole('img', { name: 'An agent is at work' })).toBeVisible()
  await agent(page).getByRole('button', { name: 'Stop' }).click()
  await expect(agent(page).getByRole('status')).toContainText('Stopped after')
  await expect(panel(page)).toContainText('1 commit')
  await agent(page).getByLabel('What the agent should do').fill('Fail at it')
  await agent(page).getByRole('button', { name: 'Ask the agent' }).click()
  await expect(agent(page).getByRole('status')).toContainText('Failed after')
  await expect(agent(page)).toContainText('I cannot do that.')
  await expect(agent(page).getByLabel('What the agent should do')).toHaveValue('')
})

test('a file that is changed by hand is committed, and a draft that is discarded says what goes', async ({ page, request }) => {
  await start(page, 'by-hand')
  const { path } = await (await request.get('/api/drafts/by-hand')).json()
  appendFileSync(`${path}/data/scenario.csv`, '6,mine,reference,0.9,none\n')
  await page.reload()
  await expect(panel(page)).toContainText('data/scenario.csv is changed and not committed')
  await expect(page.getByRole('group', { name: 'What to review' }).getByRole('button')).toHaveText(['This draft', 'Not committed', 'Two cases'])
  await panel(page).getByRole('button', { name: 'Commit' }).click()
  await expect(panel(page)).toContainText('1 commit')
  await expect(panel(page)).not.toContainText('not committed')
  await panel(page).getByRole('button', { name: 'Discard…' }).click()
  await expect(dialog(page)).toContainText('Nothing else has its 1 commit.')
  page.removeAllListeners('console')
  await dialog(page).getByRole('button', { name: 'Discard it all the same' }).click()
  await expect(page).toHaveURL(/8768\/#\/dashboards/)
  await switcher(page).click()
  await expect(page.locator('.pop')).not.toContainText('by-hand')
})

test('a draft that cannot start says why', async ({ page, request }) => {
  await request.post('/api/drafts', { data: { name: 'taken' } })
  page.removeAllListeners('console')
  await page.goto('/')
  await switcher(page).click()
  await page.getByRole('button', { name: /New draft/ }).click()
  await dialog(page).getByLabel('Name').fill('taken')
  await dialog(page).getByRole('button', { name: 'Start the draft' }).click()
  await expect(dialog(page).getByRole('alert')).toContainText("'draft/taken' already")
  await expect(dialog(page).getByLabel('Name'), 'what was typed stays').toHaveValue('taken')
})

test('what the server refuses is said where it was asked for', async ({ page, request }) => {
  await start(page, 'refused')
  const { path } = await (await request.get('/api/drafts/refused')).json()
  writeFileSync(`${path}/views/mine.sql`, 'select no_such_column from total')
  page.removeAllListeners('console')
  await page.route('**/api/drafts/refused/agent', (route) => route.fulfill({ status: 422, json: { problems: ['The agent does not start'] } }))
  await page.reload()
  await agent(page).getByLabel('What the agent should do').fill('Anything')
  await agent(page).getByRole('button', { name: 'Ask the agent' }).click()
  await expect(agent(page).getByRole('alert')).toHaveText('The agent does not start')
  await panel(page).getByRole('button', { name: 'Propose…' }).click()
  await dialog(page).getByRole('button', { name: 'Open the pull request' }).click()
  await expect(dialog(page).getByRole('alert')).toContainText('no_such_column')
})
