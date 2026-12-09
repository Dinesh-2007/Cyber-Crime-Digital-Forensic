import { expect, test } from '@playwright/test'

test('investigator can sign in and open the case workspace', async ({ page }) => {
  await page.goto('/login')
  await page.getByLabel('Password').fill(process.env.E2E_PASSWORD || 'CyberTrace-Demo-2026')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()
  await page.getByRole('link', { name: 'Cases', exact: true }).first().click()
  await expect(page.getByRole('heading', { name: 'Investigations' })).toBeVisible()
})
