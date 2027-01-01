/**
 * The workbench as an app: a window on the page, and the server that it is from, which starts and ends with it.
 *
 * Everything the workbench does is in the server and the page. What is here is what a browser does not have: the
 * system's own window to choose a folder in, a dashboard as a PDF without a dialog of settings, and the start and the end
 * of the server.
 */
import { spawn, spawnSync } from 'node:child_process'
import { once } from 'node:events'
import { existsSync, writeFileSync } from 'node:fs'
import { readFile, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { createInterface } from 'node:readline'

import { app, BrowserWindow, dialog, ipcMain, Menu, shell } from 'electron'

const windows = process.platform === 'win32'
const settings = join(app.getPath('userData'), 'settings.json')
/** What a new file of settings says. `agent` is the command that a draft can ask, as `workbench serve --agent` takes it. */
const SETTINGS = { agent: '' }

/** The server's command: the Python that is packed with the app, or while working on the app the one of the repository. */
function python() {
  if (!app.isPackaged) return ['uv', 'run', '--project', join(import.meta.dirname, '..'), 'python']
  const runtime = join(process.resourcesPath, 'runtime')
  return [windows ? join(runtime, 'python.exe') : join(runtime, 'bin', 'python3')]
}

/**
 * The environment of a terminal. An app that is started from the dock of macOS, or from a menu of Linux, has a PATH
 * without what the shell adds to it, so git, gh and an agent would not be found.
 */
function environment() {
  const { PYTHONHOME, PYTHONPATH, ...mine } = process.env
  // On Windows, Python would write what it prints in the code page of the country, and the page reads UTF-8.
  const env = { ...mine, PYTHONNOUSERSITE: '1', PYTHONDONTWRITEBYTECODE: '1', PYTHONUTF8: '1' }
  if (!app.isPackaged || windows) return env
  const asked = spawnSync(env.SHELL || '/bin/sh', ['-ilc', 'printf "<path>%s</path>" "$PATH"'], { encoding: 'utf8', timeout: 5000, killSignal: 'SIGKILL', stdio: ['ignore', 'pipe', 'ignore'] })
  const path = /<path>(.+)<\/path>/s.exec(asked.stdout ?? '')?.[1]
  return path ? { ...env, PATH: path } : env
}

/** What the file of settings says, which nobody has to have. */
async function chosen() {
  if (!existsSync(settings)) return SETTINGS
  try {
    return { ...SETTINGS, ...JSON.parse(await readFile(settings, 'utf8')) }
  } catch (error) {
    throw new Error(`${settings} cannot be read: ${error.message}`)
  }
}

/** Start the server and wait for its address. It ends once its input closes, which is also when this app is killed. */
async function serve() {
  const { agent } = await chosen()
  const [command, ...before] = python()
  const asked = ['-m', 'workbench.cli', 'serve', '--port', '0', '--stop-with-stdin', ...(agent ? ['--agent', agent] : [])]
  const server = spawn(command, [...before, ...asked], { cwd: app.getPath('userData'), env: environment(), windowsHide: true })
  let said = ''
  server.stderr.on('data', (some) => (said = (said + some).slice(-4000)))
  const ended = new Promise((_, reject) => {
    server.on('error', reject)
    server.on('exit', () => reject(new Error(said.trim() || 'It said nothing.')))
  })
  const [address] = await Promise.race([once(createInterface(server.stdout), 'line'), ended])
  return { address, ended }
}

function open(address) {
  const window = new BrowserWindow({
    width: 1400,
    height: 900,
    webPreferences: { preload: join(import.meta.dirname, 'preload.cjs') },
  })
  const page = window.webContents
  page.setWindowOpenHandler(({ url }) => {
    if (/^https?:/.test(url)) void shell.openExternal(url)
    return { action: 'deny' }
  })
  page.on('will-navigate', (event, url) => {
    if (new URL(url).origin === new URL(address).origin) return
    event.preventDefault()
    if (/^https?:/.test(url)) void shell.openExternal(url)
  })
  page.on('will-prevent-unload', (event) => {
    const leave = dialog.showMessageBoxSync(window, {
      type: 'question',
      message: 'Leave without saving?',
      detail: 'What you changed on this page is in no file yet.',
      buttons: ['Leave', 'Stay'],
      defaultId: 1,
      cancelId: 1,
    })
    if (leave === 0) event.preventDefault()
  })
  void window.loadURL(address)
  return window
}

ipcMain.handle('folder', async (event, title) => {
  const { filePaths } = await dialog.showOpenDialog(BrowserWindow.fromWebContents(event.sender), { title, properties: ['openDirectory', 'createDirectory'] })
  return filePaths[0] ?? null
})
ipcMain.handle('pdf', async ({ sender }, name) => {
  const { filePath } = await dialog.showSaveDialog(BrowserWindow.fromWebContents(sender), { defaultPath: join(app.getPath('downloads'), name) })
  try {
    if (filePath) await writeFile(filePath, await sender.printToPDF({ preferCSSPageSize: true, printBackground: true }))
  } catch (error) {
    dialog.showErrorBox('The file is not written', error.message)
  }
})

function menu() {
  const own = {
    label: 'Settings…',
    click: () => {
      if (!existsSync(settings)) writeFileSync(settings, `${JSON.stringify(SETTINGS, null, 2)}\n`)
      void shell.openPath(settings)
    },
  }
  const quit = [own, { type: 'separator' }, { role: 'quit' }]
  const mac = [{ role: 'about' }, { type: 'separator' }, own, { type: 'separator' }, { role: 'hide' }, { role: 'hideOthers' }, { type: 'separator' }, { role: 'quit' }]
  Menu.setApplicationMenu(
    Menu.buildFromTemplate([
      process.platform === 'darwin' ? { label: app.name, submenu: mac } : { label: 'File', submenu: quit },
      { role: 'editMenu' },
      { role: 'viewMenu' },
      { role: 'windowMenu' },
    ]),
  )
}

async function main() {
  await app.whenReady()
  menu()
  const { address, ended } = await serve()
  open(address)
  app.on('second-instance', () => {
    const [window] = BrowserWindow.getAllWindows()
    if (window?.isMinimized()) window.restore()
    window?.focus()
  })
  await ended
}

// The page is from this machine, and so is all it needs. Chromium would ask servers of Google's for dictionaries.
app.commandLine.appendSwitch('host-resolver-rules', 'MAP * ~NOTFOUND, EXCLUDE localhost, EXCLUDE 127.0.0.1')
app.commandLine.appendSwitch('no-proxy-server')

app.on('window-all-closed', () => app.quit())
if (app.requestSingleInstanceLock())
  main().catch((error) => {
    dialog.showErrorBox('The workbench has stopped', error.message)
    app.exit(1)
  })
else app.quit()
