export const SUPPORTED_EVIDENCE_EXTENSIONS = ['.txt', '.log', '.csv', '.json', '.xlsx', '.pdf', '.eml'] as const
export const MAX_EVIDENCE_FILE_BYTES = 40 * 1024 * 1024
export const MAX_FILES_PER_UPLOAD = 10

export function formatDate(value?: string | null, withTime = false): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.valueOf())) return value
  return new Intl.DateTimeFormat(
    undefined,
    withTime
      ? { month: 'short', day: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit' }
      : { month: 'short', day: 'numeric', year: 'numeric' },
  ).format(date)
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 ** 2).toFixed(1)} MB`
}

export function maskHash(sha256: string, length = 12): string {
  if (!sha256) return '—'
  if (sha256.length <= length) return sha256
  return `${sha256.slice(0, length)}…`
}

export type HighlightedSnippet = {
  before: string
  match: string
  after: string
  valid: boolean
}

/**
 * Splits source text into before/match/after segments using exact character offsets.
 * Falls back cleanly with valid=false if offsets are missing or out of range.
 */
export function splitTextByOffsets(
  text: string,
  startOffset: number | null | undefined,
  endOffset: number | null | undefined,
): HighlightedSnippet {
  if (
    typeof startOffset !== 'number' ||
    typeof endOffset !== 'number' ||
    !Number.isInteger(startOffset) ||
    !Number.isInteger(endOffset) ||
    startOffset < 0 ||
    endOffset <= startOffset ||
    endOffset > text.length
  ) {
    return { before: text, match: '', after: '', valid: false }
  }
  return {
    before: text.slice(0, startOffset),
    match: text.slice(startOffset, endOffset),
    after: text.slice(endOffset),
    valid: true,
  }
}

export function validateEvidenceCandidate(
  file: { name: string; size: number },
): { ok: true; extension: string } | { ok: false; reason: string } {
  const dot = file.name.lastIndexOf('.')
  const extension = dot >= 0 ? file.name.slice(dot).toLowerCase() : ''
  if (!SUPPORTED_EVIDENCE_EXTENSIONS.includes(extension as (typeof SUPPORTED_EVIDENCE_EXTENSIONS)[number])) {
    return {
      ok: false,
      reason: `${file.name}: unsupported file type (${extension || 'no extension'}). Allowed: ${SUPPORTED_EVIDENCE_EXTENSIONS.join(', ')}.`,
    }
  }
  if (file.size > MAX_EVIDENCE_FILE_BYTES) {
    return { ok: false, reason: `${file.name}: exceeds the 40 MiB per-file limit.` }
  }
  if (file.size === 0) {
    return { ok: false, reason: `${file.name}: file is empty (0 bytes).` }
  }
  return { ok: true, extension }
}

export const ENTITY_TYPES = ['ALL', 'EMAIL', 'PHONE', 'IPV4', 'IPV6', 'URL', 'TRANSACTION_ID'] as const

export function entityLabel(value: string): string {
  const upper = value.toUpperCase()
  if (upper === 'TRANSACTION_ID') return 'Transaction ID'
  if (upper === 'IPV4') return 'IPv4'
  if (upper === 'IPV6') return 'IPv6'
  if (upper === 'URL') return 'URL'
  return upper[0] + upper.slice(1).toLowerCase()
}

export function entityColor(value: string): string {
  switch (value.toUpperCase()) {
    case 'EMAIL':
      return '#0ea5e9'
    case 'PHONE':
      return '#10b981'
    case 'IPV4':
    case 'IPV6':
      return '#8b5cf6'
    case 'URL':
      return '#f59e0b'
    case 'TRANSACTION_ID':
      return '#f97316'
    default:
      return '#14b8a6'
  }
}

export function hasMissingTimezoneWarning(timestampSource: string | null | undefined, precision: string | null | undefined): boolean {
  if (precision && precision !== 'EXACT') return true
  if (!timestampSource) return false
  const trimmed = timestampSource.trim()
  if (/^\d{4}-\d{2}-\d{2}$/.test(trimmed)) return true
  return !/(Z|[+-]\d{2}:?\d{2}|UTC|GMT|IST|EST|PST|CET|IST)\b/i.test(trimmed)
}
