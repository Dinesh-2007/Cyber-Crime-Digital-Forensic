import { describe, expect, it } from 'vitest'
import {
  ENTITY_CATEGORIES,
  entityColor,
  entityLabel,
  evidenceCategoryLabel,
  hasMissingTimezoneWarning,
  maskHash,
  splitTextByOffsets,
  SUPPORTED_EVIDENCE_EXTENSIONS,
  SUPPORTED_IMAGE_EXTENSIONS,
  validateEvidenceCandidate,
  validateImageEvidenceCandidate,
} from './lib/format'

describe('splitTextByOffsets', () => {
  it('slices text accurately for valid character offsets', () => {
    const text = 'Sender fraud@example.com contacted victim'
    const result = splitTextByOffsets(text, 7, 24)
    expect(result).toEqual({
      before: 'Sender ',
      match: 'fraud@example.com',
      after: ' contacted victim',
      valid: true,
    })
    expect(result.before + result.match + result.after).toBe(text)
  })

  it('falls back safely when offsets are missing or invalid', () => {
    expect(splitTextByOffsets('abc', null, 2).valid).toBe(false)
    expect(splitTextByOffsets('abc', -1, 2).valid).toBe(false)
    expect(splitTextByOffsets('abc', 2, 2).valid).toBe(false)
    expect(splitTextByOffsets('abc', 0, 10).valid).toBe(false)
  })
})

describe('validateEvidenceCandidate', () => {
  it('accepts all supported allowlisted extensions', () => {
    for (const ext of SUPPORTED_EVIDENCE_EXTENSIONS) {
      expect(validateEvidenceCandidate({ name: `sample${ext.toUpperCase()}`, size: 128 }).ok).toBe(true)
    }
  })

  it('rejects disallowed extensions, empty files, and oversized files', () => {
    expect(validateEvidenceCandidate({ name: 'payload.exe', size: 100 })).toMatchObject({ ok: false })
    expect(validateEvidenceCandidate({ name: 'page.html', size: 100 })).toMatchObject({ ok: false })
    expect(validateEvidenceCandidate({ name: 'archive.zip', size: 100 })).toMatchObject({ ok: false })
    expect(validateEvidenceCandidate({ name: 'macro.docm', size: 100 })).toMatchObject({ ok: false })
    expect(validateEvidenceCandidate({ name: 'empty.txt', size: 0 })).toMatchObject({ ok: false })
    expect(validateEvidenceCandidate({ name: 'huge.log', size: 41 * 1024 * 1024 })).toMatchObject({ ok: false })
  })
})

describe('validateImageEvidenceCandidate', () => {
  it('accepts all supported image extensions including PNG, JPG, WEBP, GIF, BMP, TIFF, AVIF, ICO, SVG', () => {
    for (const ext of SUPPORTED_IMAGE_EXTENSIONS) {
      expect(validateImageEvidenceCandidate({ name: `evidence${ext.toUpperCase()}`, size: 256 }).ok).toBe(true)
    }
  })

  it('rejects non-image, empty, and oversized files', () => {
    expect(validateImageEvidenceCandidate({ name: 'payload.exe', size: 100 })).toMatchObject({ ok: false })
    expect(validateImageEvidenceCandidate({ name: 'notes.txt', size: 100 })).toMatchObject({ ok: false })
    expect(validateImageEvidenceCandidate({ name: 'empty.png', size: 0 })).toMatchObject({ ok: false })
    expect(validateImageEvidenceCandidate({ name: 'huge.png', size: 41 * 1024 * 1024 })).toMatchObject({ ok: false })
  })
})

describe('hasMissingTimezoneWarning', () => {
  it('flags date-only, inferred, and timezone-naive timestamps', () => {
    expect(hasMissingTimezoneWarning('2026-11-14', 'DATE_ONLY')).toBe(true)
    expect(hasMissingTimezoneWarning('2026-11-14T10:00:00Z', 'INFERRED')).toBe(true)
    expect(hasMissingTimezoneWarning('2026-11-14 10:30:00', 'EXACT')).toBe(true)
  })

  it('does not warn when exact timestamp includes explicit timezone', () => {
    expect(hasMissingTimezoneWarning('2026-11-14T10:30:00Z', 'EXACT')).toBe(false)
    expect(hasMissingTimezoneWarning('2026-11-14T10:30:00+05:30', 'EXACT')).toBe(false)
  })
})

describe('formatting helpers', () => {
  it('formats entity labels and masks SHA-256 digests', () => {
    expect(entityLabel('TRANSACTION_ID')).toBe('Transaction ID')
    expect(entityLabel('IPV4')).toBe('IPv4')
    expect(entityLabel('EMAIL')).toBe('Email')
    expect(entityLabel('MAC_ADDRESS')).toBe('MAC Address')
    expect(entityLabel('UPI_ID')).toBe('UPI ID')
    expect(entityLabel('CELL_TOWER_ID')).toBe('Cell Tower ID')
    expect(entityLabel('CUSTOM_WALLET_ID')).toBe('Custom Wallet Id')
    expect(maskHash('abcdef0123456789abcdef', 12)).toBe('abcdef012345…')
  })

  it('supports Phase 1 evidence extensions, 6 entity categories, colors, and category labels', () => {
    expect(SUPPORTED_EVIDENCE_EXTENSIONS).toContain('.xml')
    expect(SUPPORTED_EVIDENCE_EXTENSIONS).toContain('.png')
    expect(SUPPORTED_EVIDENCE_EXTENSIONS).toContain('.jpg')
    expect(SUPPORTED_EVIDENCE_EXTENSIONS).toContain('.jpeg')
    expect(ENTITY_CATEGORIES).toEqual([
      'ALL',
      'Identity',
      'Communication',
      'Device & Network',
      'Financial',
      'Location',
      'Digital Artifacts',
      'Custom',
    ])
    expect(entityColor('PERSON')).toBe('#0ea5e9')
    expect(entityColor('UNKNOWN_CUSTOM', 'Financial')).toBe('#f97316')
    expect(evidenceCategoryLabel('NETWORK_AUTH_LOG')).toBe('Network Auth Log')
    expect(evidenceCategoryLabel('IMAGE_OCR')).toBe('Image Ocr')
    expect(evidenceCategoryLabel(null)).toBe('Unclassified')
  })
})
