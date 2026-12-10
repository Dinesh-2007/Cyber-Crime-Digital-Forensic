import { expect, test, type ConsoleMessage, type Page } from '@playwright/test'
import fs from 'node:fs'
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

test.describe('Phase 1 Schema Discovery, Field Mapping, Expanded Entities & 5W1H Events', () => {
  test('schema discovery, ambiguous field review, unknown attributes, mapping templates, and 5W1H timeline', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    const errors = trackErrors(page)
    const suffix = Date.now()

    await signIn(page)

    // Create a fresh Phase 1 case
    await page.getByRole('link', { name: 'New case' }).first().click()
    await page.getByLabel(/Case title/).fill(`Phase 1 Schema E2E ${suffix}`)
    await page.getByLabel(/Incident type/).selectOption('Financial Fraud')
    await page.getByLabel('Priority').selectOption('HIGH')
    await page.getByRole('button', { name: 'Create case' }).click()
    await expect(page.getByRole('heading', { name: `Phase 1 Schema E2E ${suffix}` })).toBeVisible({ timeout: 10000 })

    // Upload ambiguous CSV, XML with attributes, and 5-field CSV from data/phase1_synthetic
    await page.getByRole('link', { name: 'Upload', exact: true }).first().click()
    await expect(page.getByRole('heading', { name: 'Upload evidence' })).toBeVisible()

    const fileInput = page.getByLabel('Evidence file input')
    await fileInput.setInputFiles([
      path.join(SYNTH_DIR, 'edge_cases_ambiguous.csv'),
      path.join(SYNTH_DIR, 'incident_records.xml'),
      path.join(SYNTH_DIR, 'csv_5_fields.csv'),
    ])
    await page.getByRole('button', { name: 'Upload and process' }).click()
    await expect(page.getByText(/3 files accepted for processing/)).toBeVisible({ timeout: 10000 })

    // Wait for all 3 files to finish processing in Evidence Vault
    await page.getByRole('link', { name: 'Evidence Vault', exact: true }).first().click()
    await expect(async () => {
      const text = await page.locator('.metric-grid').textContent()
      expect(text).toContain('Total files3')
      expect(text).toContain('Processed3')
    }).toPass({ timeout: 20000 })

    // Navigate to Schema & Mapping workspace
    await page.locator('nav.case-tabs').getByRole('link', { name: 'Schema & Mapping', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Evidence schema & dynamic mapping' })).toBeVisible()
    await assertCleanLayout(page, 'phase1-schemas-initial')

    // Select edge_cases_ambiguous.csv in the schema selector
    const schemaSelect = page.getByLabel('Select evidence schema')
    const ambiguousOptValue = await schemaSelect.evaluate((el) => {
      const select = el as HTMLSelectElement
      const opt = Array.from(select.options).find((o) => o.text.includes('edge_cases_ambiguous.csv'))
      return opt ? opt.value : ''
    })
    expect(ambiguousOptValue).toBeTruthy()
    await schemaSelect.selectOption(ambiguousOptValue)

    // Verify ambiguous field warning is shown and NOT auto-approved
    await expect(page.locator('.schema-mapping-table')).toContainText('address')
    await expect(page.locator('.schema-mapping-table')).toContainText('Ambiguous — confirmation required')

    // Filter ambiguous / pending review and override `address` -> EMAIL
    await page.getByLabel('Search schema fields').fill('address')
    const addressRow = page.locator('.schema-mapping-table tbody tr').filter({ hasText: 'address' }).first()
    await addressRow.getByRole('button', { name: 'Override' }).click()
    await addressRow.getByLabel('Canonical field for address').fill('EMAIL')
    await addressRow.getByRole('button', { name: 'Save override' }).click()
    await expect(page.getByRole('status')).toContainText(/Updated 1 field mapping/)
    await page.getByLabel('Search schema fields').fill('')

    // Inspect Unknown Fields tab (x_analyst_bucket, x_model_score)
    await page.getByRole('tab', { name: /Unknown Fields/ }).click()
    await expect(page.getByText('Unknown & unmapped field inspection')).toBeVisible()
    await expect(page.locator('table').first()).toContainText('x_analyst_bucket')
    await expect(page.locator('table').first()).toContainText('Searchable raw attribute')

    // Inspect Original Evidence Preview tab
    await page.getByRole('tab', { name: /Original Evidence Preview/ }).click()
    await expect(page.getByRole('heading', { name: 'Original evidence preview' })).toBeVisible()
    await expect(page.locator('.preview-container')).toContainText('edge_cases_ambiguous.csv')

    // Save a reusable Mapping Template
    await page.getByRole('tab', { name: /Mapping Templates/ }).click()
    await page.getByPlaceholder('e.g. PaySim Transfer Export').fill(`E2E Template ${suffix}`)
    await page.getByRole('button', { name: 'Save mapping template' }).click()
    await expect(page.getByRole('status')).toContainText(`Saved reusable mapping template "E2E Template ${suffix}"`)
    await expect(page.locator('table').first()).toContainText(`E2E Template ${suffix}`)

    // Verify Remap & re-extract button works idempotently
    await page.getByRole('button', { name: 'Remap & re-extract' }).click()
    await expect(page.getByRole('status')).toContainText(/Remapped edge_cases_ambiguous\.csv/)

    // Verify XML schema discovery preserves XML attributes
    const xmlOptValue = await schemaSelect.evaluate((el) => {
      const select = el as HTMLSelectElement
      const opt = Array.from(select.options).find((o) => o.text.includes('incident_records.xml'))
      return opt ? opt.value : ''
    })
    expect(xmlOptValue).toBeTruthy()
    await schemaSelect.selectOption(xmlOptValue)
    await page.getByRole('tab', { name: /Field Mappings/ }).click()
    await expect(page.locator('.schema-mapping-table')).toContainText('XML_ATTRIBUTE')
    await expect(page.locator('.schema-mapping-table')).toContainText('Network.@src_ip')

    // Entities Explorer: hierarchical filtering + Correlatable Entities
    await page.locator('nav.case-tabs').getByRole('link', { name: 'Entities', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Extracted entities' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Primary Category' })).toBeVisible()
    await expect(page.getByRole('tab', { name: /Correlatable Entities/ })).toBeVisible()
    await expect(page.locator('table').first()).toContainText('rahul.sharma.one@example.test')
    await expect(page.locator('table').first()).toContainText('rahul.sharma.two@example.test')

    // Timeline: switch to Unified events (5W1H)
    await page.locator('nav.case-tabs').getByRole('link', { name: 'Timeline', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Investigation timeline' })).toBeVisible()
    await page.getByRole('button', { name: 'Unified events (5W1H)' }).click()
    await expect(page.getByText(/WHO/).first()).toBeVisible({ timeout: 10000 })
    await assertCleanLayout(page, 'phase1-timeline-5w1h')

    expect(fs.existsSync(path.join(SYNTH_DIR, 'csv_105_fields.csv'))).toBe(true)
    errors.assertZeroErrors()
  })
})
