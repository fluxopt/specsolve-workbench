import { expect, type Page } from '@playwright/test'

/** The line of *dim* in the dialog that solves. */
export const line = (page: Page, dim: string) => page.getByRole('dialog').getByRole('group', { name: dim, exact: true })
/** Unfold, or fold, how *dim* is solved. */
export const how = (page: Page, dim: string) => line(page, dim).getByRole('button', { name: `How ${dim} is solved` }).click()
/** Which labels of *dim* are solved, as a panel that is open. */
export const which = (page: Page, dim: string) => line(page, dim).getByRole('button', { name: `Which ${dim}` }).click()
/** Tick *labels* of *dim*, or take the ticks away. */
export async function pick(page: Page, dim: string, ...labels: string[]) {
  await which(page, dim)
  for (const one of labels) await line(page, dim).getByRole('checkbox', { name: one, exact: true }).click()
  await page.keyboard.press('Escape')
  await expect(line(page, dim).getByRole('checkbox'), 'the panel alone is closed').toHaveCount(0)
}
