/** The columns of the explorer, as a reader finds them: a card each, with a menu of all that can be done with it. */
import type { Page } from '@playwright/test'

export const column = (page: Page, dim: string) => page.getByRole('group', { name: `Column ${dim}`, exact: true })
export const feature = (page: Page, dim: string) => column(page, dim).locator('button.feature')
/** A row of the menu that is open. */
export const row = (page: Page, name: string) => page.locator('.pop').getByRole('group', { name, exact: true })
export const open = (page: Page, dim: string) => column(page, dim).getByRole('button', { name: new RegExp(`^${dim}: `) }).click()

/** Do one thing with a column by its menu, such as `['year as', 'Colour']`. */
export async function put(page: Page, dim: string, to: string, words: string) {
  await open(page, dim)
  await row(page, to).getByRole('button', { name: new RegExp(`^${words}`) }).click()
}

/** Look at one label of a column alone, by the list in its menu. */
export async function select(page: Page, dim: string, label: string) {
  await open(page, dim)
  await page.getByLabel(`Select ${dim}`, { exact: true }).selectOption(label)
}

/** Pull what is at *from* to *to*, and look *before* it is let go. */
export async function pull(page: Page, from: ReturnType<typeof column>, to: ReturnType<typeof column>, before?: () => Promise<void>) {
  const middle = async (of: typeof from) => {
    const { x, y, width, height } = (await of.boundingBox())!
    return [x + width / 2, y + height / 2] as const
  }
  await page.mouse.move(...(await middle(from)))
  await page.mouse.down()
  await page.mouse.move(...(await middle(to)), { steps: 4 })
  await before?.()
  await page.mouse.up()
}
