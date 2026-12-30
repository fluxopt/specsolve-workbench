/**
 * The app from its start to its end: a new project, a solve, what is saved to files, and what is not saved yet.
 *
 *     npm run build && npm test
 *
 * It drives the window through the server that the feature `webdriver` adds to the app, which is the same on every
 * system. `WORKBENCH_APP` is the program, where it is not the one that `npm run build` makes.
 */
import assert from 'node:assert/strict'
import { execFileSync, spawn } from 'node:child_process'
import { once } from 'node:events'
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { after, before, test } from 'node:test'
import { setTimeout as sleep } from 'node:timers/promises'

import { Builder, By } from 'selenium-webdriver'

const windows = process.platform === 'win32'
const linux = process.platform === 'linux'
const program = process.env.WORKBENCH_APP ?? join(import.meta.dirname, 'target', 'release', `specsolve-workbench${windows ? '.exe' : ''}`)
let app, page, work

/** Look until *look* returns something, and return that. */
async function until(what, look, seconds = 30) {
  const end = Date.now() + seconds * 1000
  for (let last; ; await sleep(200)) {
    try {
      const found = await look()
      if (found) return found
    } catch (error) {
      last = error
    }
    if (Date.now() > end) assert.fail(`${what}, for ${seconds} s${last ? `: ${last.message}` : ''}`)
  }
}

async function free() {
  const server = createServer().listen(0, '127.0.0.1')
  await once(server, 'listening')
  const { port } = server.address()
  await new Promise((closed) => server.close(closed))
  return port
}

async function start() {
  const port = await free()
  app = spawn(program, { env: { ...process.env, WORKBENCH_HOME: join(work, 'home'), TAURI_WEBDRIVER_PORT: String(port) }, stdio: 'inherit' })
  const there = until('no window', async () => {
    assert.equal(app.exitCode, null, 'the app has ended')
    const driver = await new Builder().usingServer(`http://127.0.0.1:${port}`).withCapabilities({ browserName: 'tauri' }).build()
    assert.match(await driver.getTitle(), /workbench|Boards/i)
    return driver
  }, 60)
  page = await there
}

const ended = () => app.exitCode !== null || app.signalCode !== null
const run = (script, ...given) => page.executeScript(script, ...given)
const find = (path) => until(`no ${path}`, () => page.findElement(By.xpath(path)))
const click = async (path) => (await find(path)).click()
const button = (words) => `//button[starts-with(normalize-space(.), '${words}') or @aria-label='${words}']`
/** Answer the system's window for a file or a folder with *path*. */
const answer = (path) => run('window.desktop.folder = window.desktop.place = async () => arguments[0]', path)
/** Press *keys* in the window of the system that is called *name*. */
const press = async (name, ...keys) => {
  const window = await until(`no window called ${name}`, () => execFileSync('xdotool', ['search', '--onlyvisible', '--name', name], { encoding: 'utf8' }).trim())
  execFileSync('xdotool', ['windowfocus', '--sync', window, ...keys])
}

before(async () => {
  work = mkdtempSync(join(tmpdir(), 'workbench-app-'))
  mkdirSync(join(work, 'home'))
  writeFileSync(join(work, 'home', 'settings.json'), JSON.stringify({ agent: 'some-agent --quietly' }))
  await start()
})
after(async () => {
  if (!ended()) {
    app.kill('SIGKILL')
    await once(app, 'exit')
  }
  rmSync(work, { recursive: true, force: true, maxRetries: 20, retryDelay: 200 })
})

test('it starts on the list of projects, and makes one in a folder that is chosen', async () => {
  const form = "//section[.//h2[normalize-space(.)='New project']]"
  await until('another page', async () => (await page.getTitle()) === 'Projects · workbench')
  await answer(work)
  await click(`${form}//button[normalize-space(.)='Choose…']`)
  const folder = await find(`${form}//label[contains(., 'In the folder')]//input`)
  await until('the folder is not in the form', async () => (await folder.getAttribute('value')) === work)
  await (await find(`${form}//label[contains(., 'Name')]//input`)).sendKeys('Study')
  await click(form + button('Make the project'))
  await until('the project is not opened', async () => (await page.getTitle()) === 'Boards · Study')
  assert.ok(existsSync(join(work, 'Study', 'project.yaml')))
  await run("fetch('api/drafts').then((answer) => answer.json()).then(({ agent, git }) => (window.found = { agent, git }))")
  const found = await until('no answer', () => run('return window.found'))
  assert.deepEqual(found, { agent: true, git: true }, 'it has the agent of the settings, and finds what is installed')
})

test('it solves, with what is packed in it', async () => {
  await click(button('Solve 5 cases'))
  const runs = join(work, 'Study', 'runs')
  await until('not every case has a run', () => existsSync(runs) && readdirSync(runs).filter((name) => name.endsWith('.json')).length === 5, 90)
  await find("//*[contains(@class, 'board-page')]//*[local-name()='svg']")
})

test('a board is a PDF of one page, as large as the board', async () => {
  const file = join(work, 'board.pdf')
  await answer(file)
  const [width, height] = await run("const { offsetWidth, offsetHeight } = document.querySelector('.board-page'); return [offsetWidth, offsetHeight]")
  await click(button('More for this board'))
  await click(button('Print'))
  const pdf = await until('no PDF', () => existsSync(file) && /%%EOF\s*$/.test(readFileSync(file, 'latin1')) && readFileSync(file, 'latin1'))
  assert.equal(pdf.match(/\/Type\s*\/Page\b/g)?.length, 1, 'it is one page')
  const sheet = /\/MediaBox\s*\[\s*0 0 ([\d.]+) ([\d.]+)\s*\]/.exec(pdf).slice(1).map((points) => points / 0.75)
  assert.ok(Math.abs(sheet[0] - width - 48) < 2 && Math.abs(sheet[1] - height - 56) < 2, `the board is ${[width, height]}, and the sheet is ${sheet}`)
})

test('the numbers and the picture of a tile are files where somebody says', async () => {
  const [numbers, picture] = [join(work, 'numbers.csv'), join(work, 'picture.png')]
  await answer(numbers)
  await click(button('More for Emissions'))
  await click(button('Numbers as CSV'))
  await until('no numbers', () => existsSync(numbers) && readFileSync(numbers, 'utf8').split('\r\n').length > 2)
  await answer(picture)
  await click(button('More for Emissions'))
  await click(button('Picture as PNG'))
  await until('no picture', () => existsSync(picture) && readFileSync(picture).length > 1000)
  assert.equal(readFileSync(picture).subarray(1, 4).toString(), 'PNG')
})

test('a folder and a file are chosen in the windows of the system', { skip: !linux && 'nothing presses keys here' }, async () => {
  const ask = (command, given) => run('window.said = null; window.__TAURI_INTERNALS__.invoke(...arguments).then((path) => (window.said = [path]))', command, given)
  const said = async () => (await until('no answer', () => run('return window.said')))[0]
  const [folder, file] = ['Where it goes', 'Save the file']
  await ask('folder', { title: folder })
  const home = join(work, 'home')
  await press(folder, 'key', 'slash', 'sleep', '1', 'type', '--args', '1', home.slice(1), 'sleep', '1', 'key', 'Return')
  assert.equal(await said(), home)
  await ask('folder', { title: folder })
  await press(folder, 'key', 'Escape')
  assert.equal(await said(), null, 'a window that is closed chooses nothing')
  await ask('place', { name: 'overview.pdf' })
  await press(file, 'key', 'Return')
  assert.match(await said(), /\/overview\.pdf$/, 'it has the name that was proposed')
  await ask('write', { path: join(work, 'nowhere', 'x.csv'), bytes: [1] })
  await press('The file is not written', 'key', 'Return')
  await said()
})

test('what is not saved is asked for before the window closes', async () => {
  await (await find("//*[@aria-label='Description of the board']")).sendKeys('Something else')
  await find(button('Discard'))
  const close = async () => {
    await page.close().catch(() => {})
    await sleep(4000)
    assert.equal(ended(), false, 'the app waits for an answer')
  }
  await close()
  if (!linux) return
  await press('Leave without saving', 'key', 'Return')
  await find(button('Discard'))
  await close()
  await press('Leave without saving', 'key', 'Escape')
  await find(button('Discard'))
  await close()
  await press('Leave without saving', 'key', 'Tab', 'key', 'Return')
  await until('the app is still there', ended)
})

test('the server ends with the app, when it is closed and when it is killed', async () => {
  for (const end of [() => page.close().catch(() => {}), () => app.kill('SIGKILL')]) {
    if (!ended()) app.kill('SIGKILL')
    await until('the app is still there', ended)
    await start()
    const { origin } = new URL(await page.getCurrentUrl())
    const there = () => fetch(`${origin}/api/projects`).then(({ ok }) => ok, () => false)
    assert.equal(await there(), true)
    await end()
    await until('the app is still there', ended)
    await until('the server is still there', async () => !(await there()))
  }
})
