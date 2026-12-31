/** What the page finds as `window.desktop`. The page has a declaration of it, in `page/src/desktop.ts`. */
const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('desktop', {
  folder: (title) => ipcRenderer.invoke('folder', title),
  pdf: (name) => ipcRenderer.invoke('pdf', name),
})
