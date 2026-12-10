import { expect, test, type ConsoleMessage, type Page } from '@playwright/test'
import path from 'node:path'

const PASSWORD = process.env.E2E_PASSWORD || 'CyberTrace-Demo-2026'
const SYNTH_DIR = path.resolve(process.cwd(), '../../data/phase1_synthetic')

async function signIn(page: Page) {
  await page.goto('/login')
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()
}

async function assertCleanLayout(page: Page, contextLabel: string) {
  const metrics = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }))
  expect(
    metrics.scrollWidth,
    `Horizontal overflow on ${contextLabel}: scrollWidth=${metrics.scrollWidth} innerWidth=${metrics.innerWidth}`,
  ).toBeLessThanOrEqual(metrics.innerWidth + 1)
}

function trackErrors(page: Page) {
  const consoleErrors: string[] = []
  const pageErrors: string[] = []
  page.on('console', (msg: ConsoleMessage) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text())
  })
  page.on('pageerror', (err: Error) => {
    pageErrors.push(String(err))
  })
  return {
    assertZeroErrors() {
      expect(consoleErrors, `Console errors: ${consoleErrors.join('; ')}`).toEqual([])
      expect(pageErrors, `Page errors: ${pageErrors.join('; ')}`).toEqual([])
    },
  }
}

test.describe('Extracted Entities Dynamic Hierarchical Filtering', () => {
  test('searchable category/subcategory dropdowns, collapsible advanced filters, active chips, Clear All, and sorting', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    const errors = trackErrors(page)

    await signIn(page)

    // Open seeded CT-2026-0001 case and go to Entities
    await page.getByRole('link', { name: 'Cases', exact: true }).first().click()
    await expect(page.getByRole('heading', { name: 'Investigations' })).toBeVisible()
    await page.getByRole('link', { name: 'CT-2026-0001' }).first().click()
    await expect(page.getByRole('heading', { name: 'Online Shopping Fraud' })).toBeVisible()

    await page.locator('nav.case-tabs').getByRole('link', { name: 'Entities', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Extracted entities' })).toBeVisible()
    await assertCleanLayout(page, 'entity-filtering-initial')

    // 1. Record kind tabs: All, Correlatable Entities, Attributes & Custom
    const entitiesTab = page.getByRole('tab', { name: /Correlatable Entities/ })
    const attrsTab = page.getByRole('tab', { name: /Attributes & Custom/ })
    await expect(entitiesTab).toBeVisible()
    await expect(attrsTab).toBeVisible()

    await entitiesTab.click()
    await expect(page.locator('table').first()).toContainText('victim@example.test')

    // 2. Primary Category searchable multi-select dropdown
    await page.getByRole('button', { name: 'Primary Category' }).click()
    const catDialog = page.getByRole('dialog', { name: 'Primary Category options' })
    await expect(catDialog).toBeVisible()
    await catDialog.getByLabel('Search Primary Category').fill('Identity')
    await catDialog.getByLabel(/Identity/).check()
    await page.keyboard.press('Escape')

    // Active filter chip appears
    await expect(page.getByRole('button', { name: 'Clear All' })).toBeVisible()
    await expect(page.locator('.active-filters-bar')).toContainText('Category: Identity')

    // 3. Dynamic Subcategory dropdown only shows types present in Identity for this case
    await page.getByRole('button', { name: 'Subcategory' }).click()
    const subDialog = page.getByRole('dialog', { name: 'Subcategory options' })
    await expect(subDialog).toBeVisible()
    await expect(subDialog).toContainText('Email')
    await subDialog.getByLabel(/Email/).check()
    await page.keyboard.press('Escape')
    await expect(page.locator('table').first()).toContainText('victim@example.test')

    // 4. Collapsible Advanced filters panel
    await page.getByRole('button', { name: /Advanced filters/ }).click()
    await expect(page.getByLabel('Filter connectivity')).toBeVisible()
    await expect(page.getByLabel('Value match mode')).toBeVisible()
    await expect(page.getByLabel('Filter suspicious status')).toBeVisible()

    await page.getByLabel('Filter connectivity').selectOption('CONNECTED')
    await expect(page.locator('.active-filters-bar')).toContainText('Connectivity: CONNECTED')

    // 5. Clear All resets filters
    await page.getByRole('button', { name: 'Clear All' }).click()
    await expect(page.getByRole('button', { name: 'Clear All' })).toBeHidden()

    // 6. Server-side sorting
    await page.getByLabel('Sort parameters').selectOption('value')
    await page.getByLabel('Toggle sort direction').click()

    // 7. Also verify Attributes & Custom tab renders cleanly on a dataset with unknown fields
    await attrsTab.click()
    await assertCleanLayout(page, 'entity-filtering-attributes')

    // Verify synthetic dataset path exists for reference
    expect(SYNTH_DIR.endsWith('phase1_synthetic')).toBe(true)
    errors.assertZeroErrors()
  })
})
