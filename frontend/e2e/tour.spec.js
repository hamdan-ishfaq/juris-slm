import { test, expect } from '@playwright/test'

// The guided path, done by doing, on a desktop and on a phone. Needs the API and the upload worker.
for (const [name, viewport] of [['desktop', { width: 1280, height: 800 }], ['phone', { width: 390, height: 844 }]]) {
  test(`guided path on a ${name}`, async ({ page }) => {
    await page.setViewportSize(viewport)
    await page.goto('/')
    const tour = page.getByTestId('tour')
    await expect(tour).toContainText('Step 1 of 5')

    await tour.getByRole('button', { name: 'Show me where' }).click()
    await expect(page.getByRole('button', { name: 'New matter' })).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(tour).toContainText('Step 2 of 5')

    await page.getByTestId('sample-contract').click()
    await expect(tour).toContainText('Step 3 of 5', { timeout: 120_000 })

    await page.getByRole('button', { name: /analyze clauses/i }).click()
    await expect(tour).toContainText('Step 4 of 5', { timeout: 240_000 })

    if (name === 'phone') await page.getByRole('button', { name: /see sources/i }).click()
    await page.locator('.source-card').first().click()
    await expect(tour).toContainText('Step 5 of 5')
    if (name === 'phone') {
      await page.getByRole('button', { name: 'Close', exact: true }).click()
      await page.getByRole('button', { name: 'Menu' }).click()
    }

    await page.getByRole('button', { name: 'Audit', exact: true }).click()
    await expect(tour).toContainText('That is the whole path')
    await expect(page.locator('.audit-table tbody tr').first()).toContainText('Asked about a document')
    await expect(page.locator('body')).toHaveJSProperty('scrollWidth', viewport.width)

    await tour.getByRole('button', { name: 'Close' }).click()
    await expect(tour).toHaveCount(0)
    if (name === 'phone') await page.getByRole('button', { name: 'Menu' }).click()
    await page.getByRole('button', { name: 'Help', exact: true }).click()
    await page.getByRole('button', { name: 'Restart the guided path' }).click()
    await expect(tour).toContainText('Step 1 of 5')
    await tour.getByRole('button', { name: 'Skip the guided path' }).click()
    await expect(tour).toHaveCount(0)
  })
}
