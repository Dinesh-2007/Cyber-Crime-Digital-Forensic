import { describe, expect, it } from 'vitest'
import {
  entityLabel,
  hasMissingTimezoneWarning,
  maskHash,
  splitTextByOffsets,
  SUPPORTED_EVIDENCE_EXTENSIONS,
  validateEvidenceCandidate,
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
    expect(maskHash('abcdef0123456789abcdef', 12)).toBe('abcdef012345…')
  })
})
