import { expect, test, type ConsoleMessage, type Page } from '@playwright/test'

const PASSWORD = process.env.E2E_PASSWORD || 'CyberTrace-Demo-2026'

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

test.describe('Risk Score, Gemini Advisory & VirusTotal Malware Check UI', () => {
  test('case risk breakdown, recalculate risk, evidence VT check, and entity risk sorting', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    const errors = trackErrors(page)

    await signIn(page)

    // Open seeded CT-2026-0001
    await page.getByRole('link', { name: 'Cases', exact: true }).first().click()
    await expect(page.getByRole('heading', { name: 'Investigations' })).toBeVisible()
    await page.getByRole('link', { name: 'CT-2026-0001' }).first().click()
    await expect(page.getByRole('heading', { name: 'Online Shopping Fraud' })).toBeVisible()

    // 1. CaseShell header Risk KPI & Case Overview Risk Breakdown card
    await expect(page.getByLabel('Case counts')).toContainText('Risk')
    await expect(page.getByRole('heading', { name: 'Risk score & threat breakdown' })).toBeVisible()
    await assertCleanLayout(page, 'risk-overview-desktop')

    // Recalculate Risk (AI + Rules)
    await page.getByRole('button', { name: /Recalculate Risk/ }).click()
    await expect(page.getByRole('heading', { name: 'Risk score & threat breakdown' })).toBeVisible()

    // 2. Evidence Vault: File risk & VT status columns + Evidence Viewer VT panel
    await page.locator('nav.case-tabs').getByRole('link', { name: 'Evidence Vault', exact: true }).click()
    await expect(page.locator('table').first()).toContainText('File risk')
    await expect(page.locator('table').first()).toContainText('VT status')

    // Open first evidence file viewer
    await page.locator('table tbody tr a').first().click()
    await expect(page.getByRole('heading', { name: 'File risk & VirusTotal' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Check VirusTotal' })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Upload & Scan VT' })).toBeVisible()

    // Mock VT endpoint + subsequent evidence content refetch so E2E deterministically tests MALICIOUS badge rendering
    let vtMocked = false
    const applyMockVt = (evObj: Record<string, unknown>) => {
      evObj.vt_status = 'MALICIOUS'
      evObj.vt_malicious_count = 4
      evObj.vt_suspicious_count = 1
      evObj.vt_harmless_count = 50
      evObj.vt_undetected_count = 5
      evObj.risk_score = 82
      evObj.risk_level = 'CRITICAL'
      evObj.vt_report = {
        vt_link: 'https://www.virustotal.com/gui/file/test',
        flagging_engines: [{ engine: 'MockEngine', category: 'malicious', result: 'Trojan.Mock' }],
      }
    }
    await page.route('**/api/v1/cases/*/evidence/*/virustotal', async (route) => {
      vtMocked = true
      const resp = await route.fetch()
      const body = await resp.json()
      applyMockVt(body.data)
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
    })
    await page.route('**/api/v1/cases/*/evidence/*/content', async (route) => {
      const resp = await route.fetch()
      const body = await resp.json()
      if (vtMocked && body?.data?.evidence) {
        applyMockVt(body.data.evidence)
      }
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) })
    })

    await page.getByRole('button', { name: 'Check VirusTotal' }).click()
    await expect(page.getByText(/MALICIOUS/).first()).toBeVisible({ timeout: 10000 })
    await expect(page.getByText('MockEngine').first()).toBeVisible()

    // 3. Entities Explorer: Risk score sort option & Risk badge
    await page.locator('nav.case-tabs').getByRole('link', { name: 'Entities', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Extracted entities' })).toBeVisible()
    await page.getByLabel('Sort parameters').selectOption('risk_score')
    await expect(page.locator('table').first()).toContainText('Risk')
    await assertCleanLayout(page, 'risk-entities-desktop')

    errors.assertZeroErrors()
  })
})
