/**
 * The key of the server, without which it answers nothing.
 *
 * The address that the server prints has it behind the `#`, which a browser sends to nobody. From there it is kept for
 * every page of this server, and not as a cookie, which would go to whatever else is served on the same machine.
 */
const NAME = 'workbench key'

/** Keep the key that the address has, if it has one, and go back to *before*, so that no link has it. */
function take(before: string): void {
  const given = /^#key=(.+)$/.exec(window.location.hash)?.[1]
  if (!given) return
  window.localStorage.setItem(NAME, decodeURIComponent(given))
  window.history.replaceState(null, '', before)
}
if (globalThis.window) {
  take(window.location.pathname)
  // An address that differs behind the `#` alone loads no page, so the one that is open takes the key and stays where it is.
  window.addEventListener('hashchange', ({ oldURL }) => take(oldURL))
}

/** What every question to the server says in its `authorization`. */
export const known = () => `Bearer ${window.localStorage.getItem(NAME) ?? ''}`
