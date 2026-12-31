/** What the desktop app lends the page, where it is one: a browser tells a page neither where a folder is nor how to print. */
declare global {
  interface Window {
    desktop?: {
      /** The folder that somebody chooses in the system's own window, or `null` where they choose none. */
      folder: (title: string) => Promise<string | null>
      /** Ask where to, and write the page as it prints as a PDF there. */
      pdf: (name: string) => Promise<void>
    }
  }
}
export const desktop = globalThis.window?.desktop
