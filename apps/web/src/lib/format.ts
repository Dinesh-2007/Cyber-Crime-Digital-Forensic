export const SUPPORTED_EVIDENCE_EXTENSIONS = [
  '.txt', '.log', '.csv', '.json', '.xml', '.xlsx', '.pdf', '.eml', '.png', '.jpg', '.jpeg',
] as const
export const SUPPORTED_IMAGE_EXTENSIONS = [
  '.png', '.jpg', '.jpeg', '.jfif', '.jpe',
  '.webp', '.gif', '.apng',
  '.bmp', '.dib',
  '.tif', '.tiff',
  '.ico', '.cur', '.icns',
  '.avif', '.avifs',
  '.jp2', '.j2k', '.jpc', '.jpf', '.jpx',
  '.tga', '.icb', '.vda', '.vst',
  '.ppm', '.pgm', '.pbm', '.pnm', '.pfm',
  '.psd', '.qoi', '.pcx', '.sgi', '.rgb', '.rgba', '.bw', '.xbm', '.xpm', '.ras', '.dds',
  '.svg',
] as const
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

export function validateImageEvidenceCandidate(
  file: { name: string; size: number },
): { ok: true; extension: string } | { ok: false; reason: string } {
  const dot = file.name.lastIndexOf('.')
  const extension = dot >= 0 ? file.name.slice(dot).toLowerCase() : ''
  if (!SUPPORTED_IMAGE_EXTENSIONS.includes(extension as (typeof SUPPORTED_IMAGE_EXTENSIONS)[number])) {
    return {
      ok: false,
      reason: `${file.name}: unsupported image type (${extension || 'no extension'}). Allowed: PNG, JPG, JPEG, WEBP, GIF, BMP, TIFF, AVIF, ICO, SVG, and other standard image formats.`,
    }
  }
  if (file.size > MAX_EVIDENCE_FILE_BYTES) {
    return { ok: false, reason: `${file.name}: exceeds the 40 MiB per-file limit.` }
  }
  if (file.size === 0) {
    return { ok: false, reason: `${file.name}: image file is empty (0 bytes).` }
  }
  return { ok: true, extension }
}

export const ENTITY_TYPES = ['ALL', 'EMAIL', 'PHONE', 'IPV4', 'IPV6', 'URL', 'TRANSACTION_ID'] as const

export const ENTITY_CATEGORIES = [
  'ALL',
  'Identity',
  'Communication',
  'Device & Network',
  'Financial',
  'Location',
  'Digital Artifacts',
  'Custom',
] as const

const SPECIAL_ENTITY_LABELS: Record<string, string> = {
  TRANSACTION_ID: 'Transaction ID',
  IPV4: 'IPv4',
  IPV6: 'IPv6',
  URL: 'URL',
  UPI_ID: 'UPI ID',
  MAC_ADDRESS: 'MAC Address',
  IMEI: 'IMEI',
  IMSI: 'IMSI',
  USER_ID: 'User ID',
  ACCOUNT_ID: 'Account ID',
  CONTACT_ID: 'Contact ID',
  MESSAGE_ID: 'Message ID',
  DEVICE_ID: 'Device ID',
  COMPUTER_ID: 'Computer ID',
  SESSION_ID: 'Session ID',
  CELL_TOWER_ID: 'Cell Tower ID',
  BANK_ACCOUNT: 'Bank Account',
  PAYMENT_REFERENCE: 'Payment Reference',
  NAMED_LOCATION: 'Named Location',
  FILE_PATH: 'File Path',
  FILE_HASH: 'File Hash',
  DIGITAL_ARTIFACT: 'Digital Artifact',
  COMMUNICATION_PLATFORM: 'Communication Platform',
}

export function entityLabel(value: string): string {
  const upper = value.toUpperCase()
  if (SPECIAL_ENTITY_LABELS[upper]) return SPECIAL_ENTITY_LABELS[upper]
  return upper
    .split('_')
    .filter(Boolean)
    .map((part) => part[0] + part.slice(1).toLowerCase())
    .join(' ')
}

export function entityColor(value: string, category?: string | null): string {
  switch (value.toUpperCase()) {
    case 'EMAIL':
    case 'PERSON':
    case 'USERNAME':
    case 'USER_ID':
    case 'ACCOUNT_ID':
    case 'ORGANIZATION':
    case 'CONTACT_ID':
      return '#0ea5e9'
    case 'PHONE':
    case 'GROUP':
    case 'CONVERSATION':
    case 'MESSAGE':
    case 'CALL':
    case 'MESSAGE_ID':
    case 'ATTACHMENT':
    case 'COMMUNICATION_PLATFORM':
      return '#10b981'
    case 'IPV4':
    case 'IPV6':
    case 'MAC_ADDRESS':
    case 'DEVICE_ID':
    case 'COMPUTER_ID':
    case 'HOSTNAME':
    case 'IMEI':
    case 'IMSI':
    case 'SESSION_ID':
    case 'DOMAIN':
    case 'CELL_TOWER_ID':
      return '#8b5cf6'
    case 'URL':
    case 'FILENAME':
    case 'FILE_PATH':
    case 'FILE_HASH':
    case 'APPLICATION':
    case 'PROCESS':
    case 'DIGITAL_ARTIFACT':
      return '#f59e0b'
    case 'TRANSACTION_ID':
    case 'BANK_ACCOUNT':
    case 'UPI_ID':
    case 'PAYMENT_REFERENCE':
    case 'MERCHANT':
    case 'BENEFICIARY':
      return '#f97316'
    case 'COORDINATES':
    case 'ADDRESS':
    case 'CITY':
    case 'COUNTRY':
    case 'NAMED_LOCATION':
    case 'GEOFENCE':
      return '#ec4899'
    default:
      if (category === 'Identity') return '#0ea5e9'
      if (category === 'Communication') return '#10b981'
      if (category === 'Device & Network') return '#8b5cf6'
      if (category === 'Financial') return '#f97316'
      if (category === 'Location') return '#ec4899'
      if (category === 'Digital Artifacts') return '#f59e0b'
      return '#14b8a6'
  }
}

export function evidenceCategoryLabel(value?: string | null): string {
  if (!value) return 'Unclassified'
  return value
    .split('_')
    .filter(Boolean)
    .map((part) => part[0] + part.slice(1).toLowerCase())
    .join(' ')
}

export function hasMissingTimezoneWarning(timestampSource: string | null | undefined, precision: string | null | undefined): boolean {
  if (precision && precision !== 'EXACT') return true
  if (!timestampSource) return false
  const trimmed = timestampSource.trim()
  if (/^\d{4}-\d{2}-\d{2}$/.test(trimmed)) return true
  return !/(Z|[+-]\d{2}:?\d{2}|UTC|GMT|IST|EST|PST|CET|IST)\b/i.test(trimmed)
}
