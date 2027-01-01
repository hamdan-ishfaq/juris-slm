import { test, expect } from '@playwright/test'
import { readFile } from 'fs/promises'

// The public start page: no account, stored sample answers, and nothing loaded from another host.
test.use({ storageState: { cookies: [], origins: [] } })

const sample = JSON.parse(await readFile(new URL('../src/sample/sample.json', import.meta.url)))
const answered = sample.questions.find((q) => q.answer)
const unanswered = sample.questions.find((q) => !q.answer)

test('a visitor reads a sample answer, opens its source and sees a refusal', async ({ page }) => {
  const hosts = new Set()
  const apiPosts = []
  page.on('request', (r) => {
    hosts.add(new URL(r.url()).host)
    if (r.method() === 'POST') apiPosts.push(r.url())
  })
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toContainText('may not paste client contracts')
  await expect(page.getByTestId('sample-label')).toContainText('No model is running')

  await page.getByRole('button', { name: answered.question }).click()
  await expect(page.getByTestId('sample-answer')).toContainText('Stored sample answer')
  await page.getByRole('button', { name: /show source 1/i }).click()
  await expect(page.getByTestId('highlight')).toHaveText(answered.sources[0].quote)
  await expect(page.getByTestId('highlight')).toBeInViewport()
  await expect(page.getByTestId('sample-answer')).toContainText('is not checked')

  await page.getByRole('button', { name: unanswered.question }).click()
  await expect(page.getByTestId('sample-answer')).toContainText(sample.refusal)
  await expect(page.getByTestId('highlight')).toHaveCount(0)

  expect([...hosts]).toEqual([new URL(page.url()).host])
  expect(apiPosts).toEqual([])
})

test('the page says when a cloud model is on', async ({ page }) => {
  await page.route('**/api/v1/config/branding', async (route) => {
    const response = await route.fetch()
    await route.fulfill({ response, json: { ...(await response.json()), model_location: 'cloud' } })
  })
  await page.goto('/')
  await expect(page.getByTestId('data-location')).toHaveText('Cloud model is on')
  await expect(page.getByTestId('cloud-warning')).toContainText('sent to a service outside your network')
})
