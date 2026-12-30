/** What the desktop app lends the page, where it is one: a browser tells a page neither where a folder is nor how to print. */
declare global {
  interface Window {
    desktop?: {
      /** The folder that somebody chooses in the system's own window, or `null` where they choose none. */
      folder: (title: string) => Promise<string | null>
      /** Where somebody wants a file that would be called *name*, or `null` where they want none. */
      place: (name: string) => Promise<string | null>
      write: (path: string, bytes: Uint8Array) => Promise<void>
      /** Write the page as it prints as a PDF, on a sheet of so many pixels. */
      pdf: (path: string, sheet: { width: number; height: number; margin: number }) => Promise<void>
    }
  }
}
export const desktop = globalThis.window?.desktop
