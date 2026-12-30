/**
 * A project that several people share: who is signed in, changes that go into drafts, and drafts that catch up with what is
 * merged. `gh` stands in for GitHub. The test says itself who asks, as the proxy does, unless `TEAM` has the address of
 * servers with a real one, which `deploy/test/run.sh` starts.
 */
import { execFileSync } from 'node:child_process'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'

import { expect, test as base, type Page } from '@playwright/test'

const { TEAM } = process.env
/** What the proxy sends along with every request of somebody who has signed in. */
const signed = (person: string, secret = 'the secret of the tests') => ({ authorization: `Basic ${Buffer.from(`${person}:${secret}`).toString('base64')}` })
async function signIn(page: Page, person: string) {
  if (!TEAM) return page.context().setExtraHTTPHeaders(signed(person))
  await page.goto('/')
  await page.getByRole('button', { name: 'Sign in with GitHub' }).click()
  await page.getByRole('link', { name: person }).click()
  await page.waitForURL(`${TEAM}/**`)
}
const signOut = (page: Page) => (TEAM ? page.context().clearCookies() : page.context().setExtraHTTPHeaders({}))

/** The page as each person has it, in a browser of their own. */
const test = base.extend<{ as: (person: string) => Promise<Page> }>({
  as: async ({ browser }, use) => {
    await use(async (person) => {
      const context = await browser.newContext({ baseURL: TEAM ?? 'http://localhost:8770', ignoreHTTPSErrors: true })
      const page = await context.newPage()
      await signIn(page, person)
      page.on('pageerror', (error) => expect.soft(error.message, `an uncaught error on the page of ${person}`).toBe(''))
      return page
    })
  },
})
/** What is merged is there for everybody, so one test at a time, in order. */
test.describe.configure({ mode: 'default' })

const BEHIND = 'since this draft was started or last brought up to date'
const panel = (page: Page) => page.getByRole('region', { name: 'This draft' })
const dialog = (page: Page) => page.getByRole('dialog')
const switcher = (page: Page) => page.getByRole('button', { name: 'The project and its drafts' })
const text = (page: Page) => page.getByRole('textbox', { name: 'The model, in YAML' })
const model = async (page: Page, of = '') => ((await (await page.request.get(`${of}/api/model`)).json()) as { text: string }).text
const wrote = (page: Page) => page.getByRole('region', { name: 'What it writes' })

/** Put *typed* in place of *from* in the model, and save it, which asks for a draft. */
async function retype(page: Page, from: string, typed: string) {
  await page.goto('/#/model?as=edit')
  await expect(text(page)).toContainText('typical days, each standing for many real ones')
  await text(page).press('Control+f')
  const find = page.locator('.cm-search input[name=search]')
  await find.pressSequentially(from)
  await find.press('Enter')
  await find.press('Escape')
  await page.keyboard.type(typed)
  await page.getByRole('button', { name: 'Save in a draft…' }).click()
}
async function name(page: Page, called: string) {
  await dialog(page).getByLabel('Name', { exact: true }).fill(called)
  await dialog(page).getByRole('button', { name: 'Start it and save' }).click()
  await expect(dialog(page)).toHaveCount(0)
  await expect(page).toHaveURL(new RegExp(`/drafts/${called}/#/`))
}
async function propose(page: Page, called: string) {
  await page.goto(`/drafts/${called}/#/review`)
  await panel(page).getByRole('button', { name: 'Propose…' }).click()
  await dialog(page).getByLabel('Title').fill(called)
  await dialog(page).getByRole('button', { name: 'Open the pull request' }).click()
  await expect(dialog(page)).toContainText('It is proposed')
  await dialog(page).getByRole('button', { name: 'Close' }).click()
}
/** Merge the branch of a draft on origin as GitHub does with *Squash and merge*. */
async function merge(page: Page, called: string) {
  const { path } = (await (await page.request.get(`/api/drafts/${called}`)).json()) as { path: string }
  const origin = TEAM ? 'git://localhost/owner/name' : join(dirname(path.split('/runs/')[0]!), 'origin.git')
  const folder = mkdtempSync(join(tmpdir(), 'merge-'))
  const git = (...command: string[]) => execFileSync('git', ['-c', 'user.name=reviewer', '-c', 'user.email=r@example.com', ...command], { cwd: folder, stdio: 'pipe' })
  git('clone', '-q', origin, '.')
  git('merge', '-q', '--squash', `origin/draft/${called}`)
  git('commit', '-qm', called)
  git('push', '-q')
}

test('two people change the model at once, one change is merged, and the other catches up', async ({ as }) => {
  const [ada, ben] = [await as('ada'), await as('ben')]
  const before = await model(ada)
  await Promise.all([retype(ada, 'p <= total * avail', 'p <= 0.9 * total * avail'), retype(ben, 'typical days, each standing', 'usual days, each standing')])
  await Promise.all([name(ada, 'less-output'), name(ben, 'usual-days')])
  await expect(ada.getByRole('button', { name: 'Save in a draft…' }), 'it is saved').toHaveCount(0)
  expect(await model(ada), 'the project stays as it is').toBe(before)
  await Promise.all([propose(ada, 'less-output'), propose(ben, 'usual-days')])
  await merge(ada, 'less-output')

  await expect(async () => expect(await model(ben)).toContain('0.9 * total * avail'), 'the project follows').toPass()
  await ada.reload()
  await expect(panel(ada)).toContainText('main has all of it.')
  await expect(panel(ada).getByRole('button', { name: /Propose|Push/ })).toHaveCount(0)
  await ben.reload()
  await expect(panel(ben)).toContainText(`main has got 1 commit ${BEHIND}`)
  await expect(wrote(ben)).not.toContainText('0.9 * total * avail')
  await panel(ben).getByRole('button', { name: 'Bring it up to date' }).click()
  await expect(panel(ben)).not.toContainText(BEHIND)
  expect(await model(ben, '/drafts/usual-days'), 'it has both').toBe((await model(ben)).replace('typical days, each', 'usual days, each'))
  await expect(wrote(ben), 'and is still a change of its own line alone').toContainText('+ ')
  await expect(wrote(ben)).not.toContainText('0.9 * total * avail')
  await expect(panel(ben).getByRole('button', { name: 'Push what is new…' })).toBeVisible()
  await panel(ada).getByRole('button', { name: 'Discard…' }).click()
  await dialog(ada).getByRole('button', { name: 'Discard it' }).click()
  await expect(ada).toHaveURL(/\/\/[^/]+\/#\/boards/)
})

test('where both have changed the same lines, somebody says whose stay', async ({ as }) => {
  const [ada, ben] = [await as('ada'), await as('ben')]
  await Promise.all([retype(ada, 'each standing for many', 'each one for many'), retype(ben, 'each standing for many', 'each being many')])
  await Promise.all([name(ada, 'one-for-many'), name(ben, 'being-many')])
  await propose(ada, 'one-for-many')
  await merge(ada, 'one-for-many')
  await expect(async () => expect(await model(ben)).toContain('each one for many')).toPass()
  await ben.goto('/drafts/being-many/#/review')
  await panel(ben).getByRole('button', { name: 'Bring it up to date' }).click()
  await expect(panel(ben)).toContainText('Whose lines should stay?')
  await expect(panel(ben).locator('.clash')).toContainText('model.yaml')
  await expect(panel(ben).locator('.clash .removed')).toContainText('each one for many')
  await expect(panel(ben).locator('.clash .added')).toContainText('each being many')
  expect(await model(ben, '/drafts/being-many'), 'nothing is changed until then').toContain('each being many')
  await panel(ben).getByRole('button', { name: 'Those of this draft (+)' }).click()
  await expect(panel(ben)).not.toContainText(BEHIND)
  await expect(wrote(ben)).toContainText('each being many')
})

test('a board of the project is saved in a draft, which the page goes on in', async ({ as }) => {
  const page = await as('ada')
  await page.goto('/#/boards/pathway')
  await expect(page.getByRole('button', { name: 'Signed in as ada' })).toBeVisible()
  await page.getByLabel('Title of the board').fill('Ours')
  await page.getByRole('button', { name: 'Save in a draft…' }).click()
  await expect(dialog(page)).toContainText('Everybody here works on this project')
  await dialog(page).getByRole('button', { name: 'Close' }).click()
  await expect(page.getByRole('alert')).toContainText('It is not saved, because here only a draft changes the project.')
  await expect(page.getByLabel('Title of the board'), 'nothing is lost').toHaveValue('Ours')
  await page.getByRole('button', { name: 'Save in a draft…' }).click()
  await name(page, 'our-board')
  await expect(page.getByRole('link', { name: 'Ours' }), 'the draft has it').toBeVisible()
  await expect(switcher(page)).toHaveText(/pathway\s*our-board/)
  await expect(page.getByRole('link', { name: '1 file changed' })).toBeVisible()
  await expect(page.getByRole('status').filter({ hasText: 'Your changes are not in' }), 'it is saved').toHaveCount(0)
  await page.getByLabel('Title of the board').fill('Ours again')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByRole('link', { name: 'Ours again' }), 'the next save goes there without a question').toBeVisible()
  await page.goBack()
  await expect(page).toHaveURL(/\/\/[^/]+\/#\/boards\/pathway/)
  await expect(page.getByRole('link', { name: 'Ours' }), 'the project is as it was').toHaveCount(0)
  await expect(switcher(page)).not.toContainText('our-board')
})

test('what a draft was like before a save is not taken for what it is like after it', async ({ as }) => {
  const page = await as('ada')
  await page.goto('/#/boards/pathway')
  await page.getByLabel('Title of the board').fill('Early')
  await page.evaluate(() => {
    const { fetch } = window
    const [read, saved] = [Promise.withResolvers<void>(), Promise.withResolvers<void>()]
    const early = new Set(['drafts/early', 'changes?since=main'])
    window.fetch = async (asked, how) => {
      const isSave = how?.method === 'PUT'
      if (isSave) await read.promise
      const response = await fetch(asked, how)
      if (isSave) setTimeout(saved.resolve, 500)
      if (early.delete(String(asked).split('api/')[1]!)) {
        if (early.size === 0) read.resolve()
        await saved.promise
      }
      return response
    }
  })
  await page.getByRole('button', { name: 'Save in a draft…' }).click()
  await name(page, 'early')
  await expect(page.getByRole('link', { name: '1 file changed' })).toBeVisible({ timeout: 5_000 })
  await page.getByRole('link', { name: 'Review' }).click()
  await expect(panel(page).getByRole('button', { name: 'Propose…' })).toBeEnabled({ timeout: 5_000 })
})

test('a second save right after the first is of what the first has written', async ({ as }) => {
  const page = await as('ada')
  await page.request.post('/api/drafts', { data: { name: 'twice' } })
  await page.goto('/drafts/twice/#/boards/pathway')
  const title = page.getByLabel('Title of the board')
  await title.fill('Once')
  await page.route('**/api/dashboards/pathway?**', async (route) => {
    await page.waitForTimeout(1_500)
    await route.continue()
  })
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Your changes are not in' })).toHaveCount(0)
  await title.fill('Twice')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByRole('link', { name: 'Twice' })).toBeVisible()
  await page.unrouteAll({ behavior: 'ignoreErrors' })
})

test('what was tried on the project is kept in a draft, with its answer', async ({ as }) => {
  const page = await as('ada')
  await page.request.post('/api/jobs', { data: { scenario: 'base', levers: { solar_cost: 0.8 } } })
  await page.goto('/')
  await page.getByRole('button', { name: 'About base solar_cost=0.8' }).click({ timeout: 30_000 })
  await dialog(page).getByLabel('Name of the scenario').fill('cheaper')
  await dialog(page).getByRole('button', { name: 'Save scenarios/cheaper.yaml' }).click()
  await name(page, 'cheaper-solar').catch(() => undefined)
  await expect(page).toHaveURL(/\/drafts\/cheaper-solar\/#\//)
  await expect(page.getByRole('button', { name: 'Compare cheaper', exact: true })).toBeEnabled()
})

test('the drafts of others are there to look at, and theirs to discard', async ({ as }) => {
  const [ada, ben] = [await as('ada'), await as('ben')]
  await ada.request.post('/api/drafts', { data: { name: 'of-ada', about: 'what Ada tries' } })
  await ben.request.post('/api/drafts', { data: { name: 'of-ben' } })
  await ben.goto('/')
  await switcher(ben).click()
  await expect(ben.locator('.pop p')).toHaveText(['Your drafts', 'Drafts of others'])
  await ben.getByRole('link', { name: 'of-ada what Ada tries, ada' }).click()
  await ben.goto('/drafts/of-ada/#/review')
  await expect(panel(ben)).toContainText('what Ada tries. A draft of main, started by ada')
  await expect(panel(ben).getByRole('button', { name: 'Discard…' })).toBeDisabled()
  await ben.request.put('/drafts/of-ada/api/scenarios/bens', { data: { levers: { solar_cost: 0.9 } } })
  await ada.goto('/drafts/of-ada/#/review')
  await expect(panel(ada)).toContainText('started by you')
  await panel(ada).getByText('1 commit').click()
  await expect(panel(ada).getByRole('listitem')).toContainText('ben, ')
  await expect(panel(ada).getByRole('button', { name: 'Discard…' })).toBeEnabled()
})

test('a solve says how many come first', async ({ as }) => {
  const [ada, ben] = [await as('ada'), await as('ben')]
  await ada.request.post('/api/drafts', { data: { name: 'busy' } })
  await Promise.all([0.5, 0.55, 0.6, 0.65].map((solar_cost) => ada.request.post('/drafts/busy/api/jobs', { data: { scenario: 'base', levers: { solar_cost } } })))
  await ada.request.post('/api/jobs', { data: { scenario: 'base', levers: { solar_cost: 0.45 } } })
  await ben.goto('/')
  await expect(ben.locator('.solving')).toContainText(/base solar_cost=0.45 waits for (\d other solves|another solve), asked by ada/)
})

test('whoever is signed out signs in again and goes on', async ({ as }) => {
  const page = await as('ada')
  await page.goto('/#/boards/pathway')
  await page.getByLabel('Title of the board').fill('Mine')
  await signOut(page)
  await page.getByRole('button', { name: 'Save in a draft…' }).click()
  await dialog(page).getByLabel('Name', { exact: true }).fill('too-late')
  await dialog(page).getByRole('button', { name: 'Start it and save' }).click()
  await expect(dialog(page).getByRole('alert')).toContainText('You are no longer signed in')
  await expect(page.locator('.away').getByRole('link', { name: 'Sign in' })).toHaveAttribute('target', '_blank')
  await signIn(TEAM ? await page.context().newPage() : page, 'ada')
  await expect(page.locator('.away')).toHaveCount(0)
  await dialog(page).getByRole('button', { name: 'Start it and save' }).click()
  await expect(page).toHaveURL(/\/drafts\/too-late\/#\/boards\/pathway/)
  await expect(page.getByRole('link', { name: 'Mine' })).toBeVisible()
})

test('a project that cannot follow its repository says so', async ({ as }) => {
  const page = await as('ada')
  await page.route('**/api/drafts', async (route) => {
    const response = await route.fetch()
    await route.fulfill({ response, json: { ...(await response.json()), problem: 'git says: Not possible to fast-forward' } })
  })
  await page.goto('/')
  await expect(page.locator('main').getByRole('alert')).toHaveText('The project here does not follow its repository. git says: Not possible to fast-forward')
})

test.describe('the proxy', () => {
  test.skip(!TEAM, 'there is none')

  test('lets in whoever may work on the repository, and nobody else', async ({ as, browser }) => {
    const nobody = (await browser.newContext({ baseURL: TEAM, ignoreHTTPSErrors: true })).request
    expect((await nobody.get('/api/project')).status()).toBe(401)
    expect((await nobody.get('/drafts/one/api/project')).status()).toBe(401)
    expect(await (await nobody.get('/')).text(), 'the page to sign in at').toContain('Sign in with GitHub')
    expect((await nobody.get('/api/project', { headers: { ...signed('ada', 'a secret that only a test has'), 'x-forwarded-user': 'ada' } })).status(), 'even with the secret').toBe(401)
    const eve = await as('eve')
    await expect(eve.getByText('Internal Server Error').or(eve.getByText('Forbidden')).first()).toBeVisible()
    expect((await eve.request.get('/api/project')).status()).toBe(401)
  })

  test('says who asks, whatever they say themselves', async ({ as }) => {
    const ada = await as('ada')
    await expect(ada.getByRole('button', { name: 'Signed in as ada' })).toBeVisible()
    for (const secret of ['a guess', 'a secret that only a test has'])
      expect(await (await ada.request.get('/api/project', { headers: { ...signed('ben', secret), 'x-forwarded-user': 'ben' } })).json()).toMatchObject({ person: 'ada', fixed: true })
  })

  test('signs out', async ({ as }) => {
    const ada = await as('ada')
    await ada.getByRole('button', { name: 'Signed in as ada' }).click()
    await ada.getByRole('link', { name: 'Sign out' }).click()
    await expect(ada.getByRole('button', { name: 'Sign in with GitHub' })).toBeVisible()
    expect((await ada.request.get('/api/project')).status()).toBe(401)
  })
})
