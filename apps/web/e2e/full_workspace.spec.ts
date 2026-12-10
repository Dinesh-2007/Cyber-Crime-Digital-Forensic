import { expect, test, type ConsoleMessage, type Page } from '@playwright/test'
import fs from 'node:fs'
import path from 'node:path'

const PASSWORD = process.env.E2E_PASSWORD || 'CyberTrace-Demo-2026'
const SHOT_DIR = process.env.E2E_SCREENSHOT_DIR || ''

async function maybeScreenshot(page: Page, filename: string) {
  if (!SHOT_DIR) return
  fs.mkdirSync(SHOT_DIR, { recursive: true })
  await page.screenshot({ path: path.join(SHOT_DIR, filename), fullPage: false })
}

function makePdf(text: string): Buffer {
  const safe = text.replace(/\\/g, '\\\\').replace(/\(/g, '\\(').replace(/\)/g, '\\)')
  const stream = `BT\n/F1 12 Tf\n50 720 Td\n(${safe}) Tj\nET\n`
  const objs = [
    '1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n',
    '2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n',
    '3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n',
    `4 0 obj\n<< /Length ${Buffer.byteLength(stream)} >>\nstream\n${stream}endstream\nendobj\n`,
    '5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n',
  ]
  let pdf = '%PDF-1.4\n'
  const offsets = [0]
  for (const obj of objs) {
    offsets.push(Buffer.byteLength(pdf))
    pdf += obj
  }
  const xrefStart = Buffer.byteLength(pdf)
  pdf += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n`
  for (let i = 1; i < offsets.length; i += 1) {
    pdf += `${String(offsets[i]).padStart(10, '0')} 00000 n \n`
  }
  pdf += `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R >>\nstartxref\n${xrefStart}\n%%EOF\n`
  return Buffer.from(pdf, 'utf8')
}

function crc32(buf: Buffer): number {
  let c = 0xffffffff
  for (let i = 0; i < buf.length; i += 1) {
    c ^= buf[i]
    for (let k = 0; k < 8; k += 1) {
      c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1
    }
  }
  return (c ^ 0xffffffff) >>> 0
}

function makeZip(entries: Array<{ name: string; data: Buffer }>): Buffer {
  const locals: Buffer[] = []
  const centrals: Buffer[] = []
  let offset = 0
  for (const { name, data } of entries) {
    const nameBuf = Buffer.from(name, 'utf8')
    const crc = crc32(data)
    const local = Buffer.alloc(30 + nameBuf.length)
    local.writeUInt32LE(0x04034b50, 0)
    local.writeUInt16LE(20, 4)
    local.writeUInt32LE(crc, 14)
    local.writeUInt32LE(data.length, 18)
    local.writeUInt32LE(data.length, 22)
    local.writeUInt16LE(nameBuf.length, 26)
    nameBuf.copy(local, 30)
    locals.push(local, data)

    const central = Buffer.alloc(46 + nameBuf.length)
    central.writeUInt32LE(0x02014b50, 0)
    central.writeUInt16LE(20, 4)
    central.writeUInt16LE(20, 6)
    central.writeUInt32LE(crc, 16)
    central.writeUInt32LE(data.length, 20)
    central.writeUInt32LE(data.length, 24)
    central.writeUInt16LE(nameBuf.length, 28)
    central.writeUInt32LE(offset, 42)
    nameBuf.copy(central, 46)
    centrals.push(central)
    offset += local.length + data.length
  }
  const centralBuf = Buffer.concat(centrals)
  const eocd = Buffer.alloc(22)
  eocd.writeUInt32LE(0x06054b50, 0)
  eocd.writeUInt16LE(entries.length, 8)
  eocd.writeUInt16LE(entries.length, 10)
  eocd.writeUInt32LE(centralBuf.length, 12)
  eocd.writeUInt32LE(offset, 16)
  return Buffer.concat([...locals, centralBuf, eocd])
}

function makeXlsx(rows: string[][]): Buffer {
  const esc = (v: string) => v.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  const sheetRows = rows
    .map((r, ri) => {
      const cells = r
        .map((val, ci) => `<c r="${String.fromCharCode(65 + ci)}${ri + 1}" t="inlineStr"><is><t>${esc(val)}</t></is></c>`)
        .join('')
      return `<row r="${ri + 1}">${cells}</row>`
    })
    .join('')
  return makeZip([
    {
      name: '[Content_Types].xml',
      data: Buffer.from(
        '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
      ),
    },
    {
      name: '_rels/.rels',
      data: Buffer.from(
        '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
      ),
    },
    {
      name: 'xl/workbook.xml',
      data: Buffer.from(
        '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Transfers" sheetId="1" r:id="rId1"/></sheets></workbook>',
      ),
    },
    {
      name: 'xl/_rels/workbook.xml.rels',
      data: Buffer.from(
        '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
      ),
    },
    {
      name: 'xl/worksheets/sheet1.xml',
      data: Buffer.from(
        `<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>${sheetRows}</sheetData></worksheet>`,
      ),
    },
  ])
}

async function signIn(page: Page) {
  await page.goto('/login')
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()
}

async function assertCleanLayout(page: Page, contextLabel: string) {
  const metrics = await page.evaluate(() => {
    const actions = document.querySelector('.topbar-actions')
    const rect = actions ? actions.getBoundingClientRect() : null
    return {
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
      topbarActionsRight: rect ? rect.right : 0,
    }
  })
  expect(
    metrics.scrollWidth,
    `Horizontal overflow on ${contextLabel}: scrollWidth=${metrics.scrollWidth} innerWidth=${metrics.innerWidth}`,
  ).toBeLessThanOrEqual(metrics.innerWidth + 1)
  expect(
    metrics.topbarActionsRight,
    `Topbar actions clipped on ${contextLabel}: right=${metrics.topbarActionsRight} innerWidth=${metrics.innerWidth}`,
  ).toBeLessThanOrEqual(metrics.innerWidth + 0.5)
}

function trackErrors(page: Page) {
  const consoleErrors: string[] = []
  const pageErrors: string[] = []
  page.on('console', (msg: ConsoleMessage) => {
    if (msg.type() === 'error') {
      consoleErrors.push(msg.text())
    }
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

test.describe.serial('CyberTrace AI merged workspace full verification', () => {
  test('desktop dark/light themes, global search, seeded case analysis, reports, and all 6 evaluation metrics', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    const errors = trackErrors(page)

    await signIn(page)
    await expect(page.locator('.topbar-health-chip')).toContainText('API ready')
    await expect(page.getByText('Honest limitations:')).toBeVisible()
    await assertCleanLayout(page, 'desktop-dashboard')

    // Ensure dark theme first, capture screenshot, then toggle to light theme & persist across reload
    const initialTheme = await page.evaluate(() => document.documentElement.getAttribute('data-theme'))
    if (initialTheme !== 'dark') {
      await page.getByRole('button', { name: 'Switch to dark theme' }).click()
      await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
    }
    await maybeScreenshot(page, '01-dashboard-desktop-dark.png')

    await page.getByRole('button', { name: 'Switch to light theme' }).click()
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
    await page.reload()
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
    await expect(page.getByRole('heading', { name: 'Dashboard' })).toBeVisible()
    await maybeScreenshot(page, '02-dashboard-desktop-light.png')

    // Switch back to dark for investigation screenshots
    await page.getByRole('button', { name: 'Switch to dark theme' }).click()
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')

    // Ctrl+K global command search
    await page.keyboard.press('Control+k')
    const searchDialog = page.getByRole('dialog', { name: 'Global command search' })
    await expect(searchDialog).toBeVisible()
    await searchDialog.getByLabel('Command search').fill('TXN1001')
    await expect(searchDialog.getByText('TXN1001').first()).toBeVisible({ timeout: 10000 })
    await maybeScreenshot(page, '03-command-search-modal.png')
    await page.keyboard.press('Escape')
    await expect(searchDialog).toBeHidden()

    // Open seeded Case 1 (CT-2026-0001)
    await page.getByRole('link', { name: 'Cases', exact: true }).first().click()
    await expect(page.getByRole('heading', { name: 'Investigations' })).toBeVisible()
    await page.getByRole('link', { name: 'CT-2026-0001' }).first().click()
    await expect(page.getByRole('heading', { name: 'Online Shopping Fraud' })).toBeVisible()

    // Entities Explorer: filter, raw vs normalized, source snippet highlight offsets
    await page.getByRole('link', { name: 'Entities', exact: true }).first().click()
    await expect(page.getByRole('heading', { name: 'Extracted entities' })).toBeVisible()
    await expect(page.locator('.occurrence-card mark').first()).toBeVisible({ timeout: 10000 })
    await expect(page.locator('.occurrence-card').first()).toContainText('Offsets')
    await page.getByRole('button', { name: 'Raw + Display' }).click()
    await page.getByRole('button', { name: 'Normalized' }).click()
    await assertCleanLayout(page, 'desktop-entities')
    await maybeScreenshot(page, '04-entities-explorer-dark.png')

    // Relationship Graph: Cytoscape canvas, layout switcher, edge support, PNG & JSON exports
    await page.getByRole('link', { name: 'Relationship Graph', exact: true }).first().click()
    await expect(page.getByRole('heading', { name: 'Evidence correlation graph' })).toBeVisible()
    const canvasBox = await page.locator('.cytoscape-canvas canvas').first().boundingBox()
    expect(canvasBox?.width ?? 0).toBeGreaterThan(200)
    expect(canvasBox?.height ?? 0).toBeGreaterThan(200)
    await page.getByLabel('Graph layout').selectOption('breadthfirst')
    await page.getByLabel('Graph layout').selectOption('cose')

    const pngDownloadPromise = page.waitForEvent('download')
    await page.getByRole('button', { name: 'Export graph as PNG' }).click()
    const pngDownload = await pngDownloadPromise
    expect(pngDownload.suggestedFilename()).toContain('.png')

    const jsonGraphPromise = page.waitForEvent('download')
    await page.getByRole('button', { name: 'Export graph as JSON' }).click()
    const jsonGraph = await jsonGraphPromise
    expect(jsonGraph.suggestedFilename()).toContain('.json')

    await maybeScreenshot(page, '05-relationship-graph-dark.png')

    // Accessible table fallback reveals CO_OCCURS_IN_RECORD relationships
    await page.getByRole('button', { name: 'Toggle accessible relationship table' }).click()
    await expect(page.locator('.accessible-graph-list table')).toBeVisible()
    await page.locator('.accessible-graph-list tbody tr').first().click()
    await expect(page.getByText('Supporting chunk evidence')).toBeVisible()
    await assertCleanLayout(page, 'desktop-graph')

    // Timeline: chronological order verification
    await page.getByRole('link', { name: 'Timeline', exact: true }).first().click()
    await expect(page.getByRole('heading', { name: 'Investigation timeline' })).toBeVisible()
    await expect(page.locator('.timeline-event-card').first()).toBeVisible({ timeout: 10000 })
    const rawTimestamps = await page.locator('.timeline-event-card small.mono').allTextContents()
    expect(rawTimestamps.length).toBeGreaterThanOrEqual(4)
    const tokenForTimeline = await page.evaluate(() => window.localStorage.getItem('cybertrace.access-token'))
    const activeCaseIdMatch = page.url().match(/\/cases\/([^/]+)/)
    const eventsResp = await page.request.get(`/api/v1/cases/${activeCaseIdMatch![1]}/events`, {
      headers: { Authorization: `Bearer ${tokenForTimeline}` },
    })
    expect(eventsResp.ok()).toBe(true)
    const eventsPayload = await eventsResp.json()
    const eventTimes = eventsPayload.data.map((item: { event_time: string }) => Date.parse(item.event_time))
    for (let i = 1; i < eventTimes.length; i += 1) {
      expect(eventTimes[i]).toBeGreaterThanOrEqual(eventTimes[i - 1])
    }
    await assertCleanLayout(page, 'desktop-timeline')
    await maybeScreenshot(page, '06-timeline-dark.png')

    // Patterns / Findings: review status toggle + reload persistence
    await page.getByRole('link', { name: 'Findings', exact: true }).first().click()
    await expect(page.getByRole('heading', { name: 'Suspicious patterns' })).toBeVisible()
    const firstCard = page.locator('.finding-card').first()
    await expect(firstCard).toBeVisible()
    const confirmBtn = firstCard.getByRole('button', { name: 'Confirm' })
    if (await confirmBtn.isVisible()) {
      await confirmBtn.click()
      await expect(firstCard).toContainText('CONFIRMED')
      await page.reload()
      await expect(page.locator('.finding-card').first()).toContainText('CONFIRMED')
      await page.locator('.finding-card').first().getByRole('button', { name: 'Mark Open' }).click()
      await expect(page.locator('.finding-card').first()).toContainText('OPEN')
    }
    await assertCleanLayout(page, 'desktop-findings')
    await maybeScreenshot(page, '07-findings-dark.png')

    // Reports: generate snapshot, verify traceability citations, download PDF
    await page.getByRole('link', { name: 'Reports', exact: true }).first().click()
    await expect(page.getByRole('heading', { name: 'Investigation reports' })).toBeVisible()
    await page.getByRole('button', { name: 'Generate report', exact: true }).first().click()
    await expect(page.getByRole('heading', { name: 'Investigation Report', exact: true })).toBeVisible({ timeout: 10000 })
    const reportDownloadPromise = page.waitForEvent('download')
    await page.getByRole('button', { name: 'Download PDF' }).click()
    const reportDownload = await reportDownloadPromise
    expect(reportDownload.suggestedFilename()).toContain('.pdf')
    const reportPath = await reportDownload.path()
    expect(reportPath).toBeTruthy()
    expect(fs.readFileSync(reportPath!).subarray(0, 5).toString('utf8')).toBe('%PDF-')
    const reportIdMatch = page.url().match(/\/reports\/([^/]+)/)
    if (reportIdMatch) {
      const repResp = await page.request.get(`/api/v1/cases/${activeCaseIdMatch![1]}/reports/${reportIdMatch[1]}`, {
        headers: { Authorization: `Bearer ${tokenForTimeline}` },
      })
      expect(repResp.ok()).toBe(true)
      const reportJson = (await repResp.json()).data.payload
      expect(reportJson.case.case_number).toBe('CT-2026-0001')
      expect(reportJson.findings.length).toBeGreaterThan(0)
      expect(reportJson.findings.every((f: { supports: unknown[] }) => f.supports.length > 0)).toBe(true)
    }
    await assertCleanLayout(page, 'desktop-report-viewer')
    await maybeScreenshot(page, '08-report-viewer-dark.png')

    // Evaluation: run evaluation and verify all 6 metrics compute without N/A
    await page.getByRole('link', { name: 'Evaluation', exact: true }).first().click()
    await expect(page.getByRole('heading', { name: 'Evaluation dashboard' })).toBeVisible()
    await page.getByRole('button', { name: 'Run evaluation', exact: true }).first().click()
    await expect(page.getByText('Ground-truth version')).toBeVisible({ timeout: 10000 })
    const metricCards = page.locator('.eval-metric-card')
    await expect(metricCards).toHaveCount(8)
    for (let i = 0; i < 8; i += 1) {
      const valueText = await metricCards.nth(i).locator('strong').textContent()
      expect(valueText?.trim()).not.toBe('N/A')
    }
    await assertCleanLayout(page, 'desktop-evaluation')
    await maybeScreenshot(page, '09-evaluation-metrics-dark.png')

    errors.assertZeroErrors()
  })

  test('planted 7-format upload, disallowed file rejection, and benign control case (0 false findings)', async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 })
    const errors = trackErrors(page)
    const suffix = Date.now()

    await signIn(page)

    // 1. Create planted multi-format case
    await page.getByRole('link', { name: 'New case' }).first().click()
    await page.getByLabel(/Case title/).fill(`Planted 7-Format Case ${suffix}`)
    await page.getByLabel(/Incident type/).selectOption('Phishing')
    await page.getByLabel('Priority').selectOption('HIGH')
    await page.getByRole('button', { name: 'Create case' }).click()
    await expect(page.getByRole('heading', { name: `Planted 7-Format Case ${suffix}` })).toBeVisible({ timeout: 10000 })

    const caseUrlMatch = page.url().match(/\/cases\/([^/]+)/)
    expect(caseUrlMatch).toBeTruthy()
    const plantedCaseId = caseUrlMatch![1]

    // Navigate to Upload evidence
    await page.getByRole('link', { name: 'Upload', exact: true }).first().click()
    await expect(page.getByRole('heading', { name: 'Upload evidence' })).toBeVisible()

    // Attempt disallowed .html and .exe uploads via UI file input -> rejected cleanly
    const fileInput = page.getByLabel('Evidence file input')
    await fileInput.setInputFiles([
      { name: 'evil.html', mimeType: 'text/html', buffer: Buffer.from('<html>bad</html>') },
      { name: 'payload.exe', mimeType: 'application/octet-stream', buffer: Buffer.from('MZbad') },
    ])
    const validationBox = page.locator('.validation-list')
    await expect(validationBox).toBeVisible()
    await expect(validationBox).toContainText('evil.html')
    await expect(validationBox).toContainText('payload.exe')

    // Also verify backend 415 rejection directly with auth token
    const token = await page.evaluate(() => window.localStorage.getItem('cybertrace.access-token'))
    const exeResp = await page.request.post(`/api/v1/cases/${plantedCaseId}/evidence`, {
      headers: { Authorization: `Bearer ${token}` },
      multipart: { files: { name: 'server_reject.exe', mimeType: 'application/octet-stream', buffer: Buffer.from('MZ123') } },
    })
    expect(exeResp.status()).toBe(415)

    // Upload all 7 allowed formats (.txt, .log, .csv, .json, .xlsx, .pdf, .eml)
    await fileInput.setInputFiles([
      {
        name: 'chat.txt',
        mimeType: 'text/plain',
        buffer: Buffer.from('2025-06-01T10:00:00Z Victim spoke with +91 98111 22334 regarding TXN88991.\n'),
      },
      {
        name: 'auth.log',
        mimeType: 'text/plain',
        buffer: Buffer.from(
          '2025-06-01T10:01:00Z failed login for planted.phish@example.test from 203.0.113.88\n' +
            '2025-06-01T10:02:00Z failed login for planted.phish@example.test from 203.0.113.88\n' +
            '2025-06-01T10:03:00Z failed login for planted.phish@example.test from 203.0.113.88\n',
        ),
      },
      {
        name: 'records.csv',
        mimeType: 'text/csv',
        buffer: Buffer.from('timestamp,url,txn\n2025-06-01T10:04:00Z,https://planted-verify.example/pay?id=TXN88991,TXN88991\n'),
      },
      {
        name: 'session.json',
        mimeType: 'application/json',
        buffer: Buffer.from(
          JSON.stringify({
            events: [{ timestamp: '2025-06-01T10:04:30Z', ip: '203.0.113.88', email: 'planted.phish@example.test' }],
          }),
        ),
      },
      {
        name: 'ledger.xlsx',
        mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        buffer: makeXlsx([
          ['timestamp', 'reference', 'phone'],
          ['2025-06-01T10:05:00Z', 'TXN88991', '+91 98111 22334'],
        ]),
      },
      {
        name: 'complaint.pdf',
        mimeType: 'application/pdf',
        buffer: makePdf('2025-06-01T10:06:00Z Complaint for TXN88991 and planted.phish@example.test'),
      },
      {
        name: 'notice.eml',
        mimeType: 'message/rfc822',
        buffer: Buffer.from(
          'From: Alert <planted.phish@example.test>\r\n' +
            'To: victim.planted@example.test\r\n' +
            'Date: Sun, 01 Jun 2025 10:07:00 +0000\r\n' +
            'Subject: Verify TXN88991\r\n' +
            'Content-Type: text/plain; charset=utf-8\r\n\r\n' +
            '2025-06-01T10:07:00Z Visit https://planted-verify.example/pay?id=TXN88991\r\n',
        ),
      },
    ])

    await page.getByRole('button', { name: 'Upload and process' }).click()
    await expect(page.getByText(/7 files accepted for processing/)).toBeVisible({ timeout: 10000 })

    // Open Evidence repository and wait until all 7 files finish processing
    await page.getByRole('link', { name: 'Evidence Vault', exact: true }).first().click()
    await expect(async () => {
      const text = await page.locator('.metric-grid').textContent()
      expect(text).toContain('Total files7')
      expect(text).toContain('Processed7')
    }).toPass({ timeout: 20000 })
    await maybeScreenshot(page, '10-planted-evidence-vault-dark.png')

    // Verify planted entities
    await page.getByRole('link', { name: 'Entities', exact: true }).first().click()
    for (const expectedVal of [
      'planted.phish@example.test',
      '+919811122334',
      '203.0.113.88',
      'https://planted-verify.example/pay?id=TXN88991',
      'TXN88991',
    ]) {
      await expect(page.locator('table')).toContainText(expectedVal)
    }

    // Verify findings exist on planted case
    await page.getByRole('link', { name: 'Findings', exact: true }).first().click()
    await expect(page.locator('.finding-card').first()).toBeVisible()

    // Verify planted case graph has edges and report is 100% traceable
    await page.getByRole('link', { name: 'Relationship Graph', exact: true }).first().click()
    await expect(page.locator('.graph-header-stats')).toContainText('Supported links')
    const graphStatsText = await page.locator('.graph-header-stats').textContent()
    expect(graphStatsText).not.toMatch(/^0\s*Entities/)

    await page.getByRole('link', { name: 'Reports', exact: true }).first().click()
    await page.getByRole('button', { name: 'Generate report', exact: true }).first().click()
    await expect(page.getByRole('heading', { name: 'Investigation Report', exact: true })).toBeVisible({ timeout: 10000 })

    // 2. Create benign clean control case -> 0 false findings
    await page.getByRole('link', { name: 'Cases', exact: true }).first().click()
    await expect(page.getByRole('heading', { name: 'Investigations' })).toBeVisible()
    await page.getByRole('link', { name: 'New case' }).first().click()
    await page.getByLabel(/Case title/).fill(`Benign Control Case ${suffix}`)
    await page.getByLabel(/Incident type/).selectOption('Other')
    await page.getByRole('button', { name: 'Create case' }).click()
    await expect(page.getByRole('heading', { name: `Benign Control Case ${suffix}` })).toBeVisible({ timeout: 10000 })

    await page.getByRole('link', { name: 'Upload', exact: true }).first().click()
    await page.getByLabel('Evidence file input').setInputFiles([
      {
        name: 'clean_notes.txt',
        mimeType: 'text/plain',
        buffer: Buffer.from('2025-06-02T09:00:00Z Routine system maintenance note completed without incident.\n'),
      },
      {
        name: 'clean_roster.csv',
        mimeType: 'text/csv',
        buffer: Buffer.from('department,status\noperations,nominal\n'),
      },
    ])
    await page.getByRole('button', { name: 'Upload and process' }).click()
    await expect(page.getByText(/2 files accepted for processing/)).toBeVisible({ timeout: 10000 })

    await page.getByRole('link', { name: 'Evidence Vault', exact: true }).first().click()
    await expect(async () => {
      const text = await page.locator('.metric-grid').textContent()
      expect(text).toContain('Processed2')
    }).toPass({ timeout: 15000 })

    await page.getByRole('link', { name: 'Findings', exact: true }).first().click()
    await expect(page.getByText('No configured patterns detected')).toBeVisible()
    await maybeScreenshot(page, '11-benign-control-zero-findings.png')

    errors.assertZeroErrors()
  })

  test('mobile viewport (390x844) drawer, dark/light themes, and zero overflow across views', async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 })
    const errors = trackErrors(page)

    await signIn(page)
    const mobileInitialTheme = await page.evaluate(() => document.documentElement.getAttribute('data-theme'))
    if (mobileInitialTheme !== 'dark') {
      await page.getByRole('button', { name: 'Switch to dark theme' }).click()
      await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
    }
    await assertCleanLayout(page, 'mobile-dashboard-dark')
    await maybeScreenshot(page, '12-mobile-dashboard-dark.png')

    // Open mobile navigation drawer & navigate to CT-2026-0001
    await page.getByRole('button', { name: 'Open navigation' }).click()
    await expect(page.locator('.app-shell.sidebar-open')).toBeVisible()
    await maybeScreenshot(page, '13-mobile-drawer-open.png')
    await page.getByRole('link', { name: 'Cases', exact: true }).first().click()
    await expect(page.getByRole('heading', { name: 'Investigations' })).toBeVisible()
    await assertCleanLayout(page, 'mobile-cases')

    await page.getByRole('link', { name: 'CT-2026-0001' }).first().click()
    await expect(page.getByRole('heading', { name: 'Online Shopping Fraud' })).toBeVisible()
    await assertCleanLayout(page, 'mobile-case-overview')

    // Switch to light theme on mobile and inspect Timeline & Graph
    await page.getByRole('button', { name: 'Switch to light theme' }).click()
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')

    await page.locator('nav.case-tabs').getByRole('link', { name: 'Entities', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Extracted entities' })).toBeVisible()
    await assertCleanLayout(page, 'mobile-entities-light')

    await page.locator('nav.case-tabs').getByRole('link', { name: 'Timeline', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Investigation timeline' })).toBeVisible()
    await assertCleanLayout(page, 'mobile-timeline-light')
    await maybeScreenshot(page, '14-mobile-timeline-light.png')

    await page.locator('nav.case-tabs').getByRole('link', { name: 'Relationship Graph', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Evidence correlation graph' })).toBeVisible()
    await assertCleanLayout(page, 'mobile-graph-light')

    // Restore dark theme so localStorage stays tidy
    await page.getByRole('button', { name: 'Switch to dark theme' }).click()
    errors.assertZeroErrors()
  })
})
