import type {
  ApiErrorShape, ApiList, CaseRecord, CaseSummary, DashboardRecord, Entity, EvidenceContent, EvidenceRecord,
  EvaluationRecord, Finding, GlobalSearchResponse, GraphData, HealthReady, Job, OccurrenceRecord, Relationship,
  ReportRecord, SearchResult, TimelineEvent, UploadResult,
} from './types'

export class ApiError extends Error {
  status: number
  code: string
  requestId?: string
  retryable: boolean
  details: unknown

  constructor(status: number, error: NonNullable<ApiErrorShape['error']>) {
    super(error.message || 'The request could not be completed.')
    this.name = 'ApiError'
    this.status = status
    this.code = error.code || 'REQUEST_FAILED'
    this.requestId = error.request_id
    this.retryable = Boolean(error.retryable)
    this.details = error.details
  }
}

export const tokenKey = 'cybertrace.access-token'
export const getToken = () => window.localStorage.getItem(tokenKey)

async function downloadAuthorizedFile(path: string, filename: string, fallbackErrorMessage: string) {
  const headers = new Headers()
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch(`/api/v1${path}`, { headers })
  if (!response.ok) {
    const payload = await response.json().catch(() => ({})) as ApiErrorShape
    throw new ApiError(response.status, payload.error || { message: fallbackErrorMessage })
  }
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.click()
  URL.revokeObjectURL(url)
}

export function downloadEvidence(caseId: string, evidenceId: string, filename: string) {
  return downloadAuthorizedFile(
    `/cases/${caseId}/evidence/${evidenceId}/raw`,
    filename,
    'The evidence file could not be downloaded.',
  )
}

export function downloadReportPdf(caseId: string, reportId: string, filename: string) {
  return downloadAuthorizedFile(
    `/cases/${caseId}/reports/${reportId}/download`,
    filename,
    'The PDF report could not be downloaded.',
  )
}

async function requestRaw<T, M = Record<string, unknown>>(path: string, init: RequestInit = {}): Promise<{ data: T; meta?: M }> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  const response = await fetch(`/api/v1${path}`, { ...init, headers })
  const payload = await response.json().catch(() => ({})) as ApiErrorShape & { data?: T; meta?: M }
  if (!response.ok) {
    if (response.status === 401 && path !== '/auth/login') {
      window.localStorage.removeItem(tokenKey)
      window.dispatchEvent(new Event('cybertrace:session-expired'))
    }
    throw new ApiError(response.status, payload.error || { message: 'The request could not be completed.' })
  }
  return { data: payload.data as T, meta: payload.meta }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const { data } = await requestRaw<T>(path, init)
  return data
}

const query = (values: Record<string, string | number | undefined | null>) => {
  const params = new URLSearchParams()
  Object.entries(values).forEach(([key, value]) => { if (value !== undefined && value !== null && value !== '') params.set(key, String(value)) })
  const encoded = params.toString()
  return encoded ? `?${encoded}` : ''
}

export async function fetchHealthReady(): Promise<HealthReady> {
  const response = await fetch('/api/v1/health/ready', { cache: 'no-store', headers: { Accept: 'application/json' } })
  if (!response.ok) {
    throw new Error(`API readiness check failed (${response.status})`)
  }
  const json = (await response.json()) as { data?: HealthReady } & HealthReady
  return json.data ?? json
}

export const api = {
  healthReady: fetchHealthReady,
  login: (email: string, password: string) => request<{ access_token: string; user: { email: string; role: string } }>('/auth/login', {
    method: 'POST', body: JSON.stringify({ email, password }),
  }),
  dashboard: () => request<DashboardRecord>('/dashboard'),
  cases: (filters: Record<string, string | number | undefined> = {}) => request<ApiList<CaseRecord>>(`/cases${query(filters)}`),
  case: (caseId: string) => request<CaseRecord>(`/cases/${caseId}`),
  caseSummary: (caseId: string) => request<CaseSummary>(`/cases/${caseId}/summary`),
  createCase: (body: Record<string, unknown>) => request<CaseRecord>('/cases', { method: 'POST', body: JSON.stringify(body) }),
  updateCase: (caseId: string, body: Record<string, unknown>) => request<CaseRecord>(`/cases/${caseId}`, { method: 'PATCH', body: JSON.stringify(body) }),
  evidence: (caseId: string, filters: Record<string, string | number | undefined> = {}) => request<ApiList<EvidenceRecord>>(`/cases/${caseId}/evidence${query(filters)}`),
  evidenceContent: (caseId: string, evidenceId: string) => request<EvidenceContent>(`/cases/${caseId}/evidence/${evidenceId}/content`),
  upload: (caseId: string, files: File[]) => {
    const body = new FormData()
    files.forEach((file) => body.append('files', file))
    return request<UploadResult>(`/cases/${caseId}/evidence`, { method: 'POST', body })
  },
  retryEvidence: (caseId: string, evidenceId: string) => request<{ job_id: string; status: string }>(`/cases/${caseId}/evidence/${evidenceId}/retry`, { method: 'POST' }),
  jobs: (caseId: string) => request<ApiList<Job>>(`/cases/${caseId}/jobs`),
  entities: (caseId: string, filters: Record<string, string | number | undefined> = {}) => request<ApiList<Entity>>(`/cases/${caseId}/entities${query(filters)}`),
  entity: (caseId: string, entityId: string) => request<Entity>(`/cases/${caseId}/entities/${entityId}`),
  occurrences: (caseId: string, entityId: string) => request<ApiList<OccurrenceRecord>>(`/cases/${caseId}/entities/${entityId}/occurrences`),
  relationships: (caseId: string, filters: Record<string, string | number | undefined> = {}) => request<ApiList<Relationship>>(`/cases/${caseId}/relationships${query(filters)}`),
  graph: (caseId: string, filters: Record<string, string | undefined> = {}) => request<GraphData>(`/cases/${caseId}/graph${query(filters)}`),
  events: (caseId: string, filters: Record<string, string | number | undefined> = {}) => request<ApiList<TimelineEvent>>(`/cases/${caseId}/events${query({ ...filters, page_size: filters.page_size || 250 })}`),
  findings: (caseId: string, filters: Record<string, string | number | undefined> = {}) => request<ApiList<Finding>>(`/cases/${caseId}/findings${query(filters)}`),
  reviewFinding: (caseId: string, findingId: string, status: string) => request<Finding>(`/cases/${caseId}/findings/${findingId}`, { method: 'PATCH', body: JSON.stringify({ status }) }),
  reports: (caseId: string) => request<ApiList<ReportRecord>>(`/cases/${caseId}/reports`),
  createReport: (caseId: string) => request<ReportRecord>(`/cases/${caseId}/reports`, { method: 'POST' }),
  report: (caseId: string, reportId: string) => request<ReportRecord>(`/cases/${caseId}/reports/${reportId}`),
  evaluations: (caseId: string) => request<ApiList<EvaluationRecord>>(`/cases/${caseId}/evaluations`),
  runEvaluation: (caseId: string) => request<EvaluationRecord>(`/cases/${caseId}/evaluations`, { method: 'POST', body: JSON.stringify({}) }),
  search: (caseId: string, q: string) => request<ApiList<SearchResult>>(`/cases/${caseId}/search${query({ query: q })}`),
  globalSearch: async (q: string, caseId?: string): Promise<GlobalSearchResponse> => {
    const { data, meta } = await requestRaw<
      SearchResult[],
      { matching_cases?: GlobalSearchResponse['matching_cases']; total?: number }
    >(`/search${query({ query: q, case_id: caseId })}`)
    return {
      results: data ?? [],
      matching_cases: meta?.matching_cases ?? [],
      total: meta?.total ?? (data?.length ?? 0),
    }
  },
}

export const shouldRetry = (failureCount: number, error: unknown) => {
  if (error instanceof ApiError && !error.retryable) return false
  return failureCount < 2 && (error instanceof ApiError ? error.retryable : true)
}
