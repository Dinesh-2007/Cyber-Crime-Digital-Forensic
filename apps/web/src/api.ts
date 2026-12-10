import type {
  ApiErrorShape, ApiList, CanonicalFieldSpec, CaseRecord, CaseRiskResponse, CaseSummary, DashboardRecord, Entity,
  EntityExplorerFilters, EntityExplorerItem, EntityExplorerMeta, EntityFacetsResponse,
  EntityTypeRecord, EvaluationRecord, EvidenceContent, EvidencePreviewRecord, EvidenceRecord,
  EvidenceSchemaRecord, ExtractedJsonResponse, FieldMappingRecord, FieldMappingsMeta, Finding,
  GlobalSearchResponse, GraphData, HealthReady, IdentityAliasRecord, InvestigationEventRecord,
  Job, MappingTemplateRecord, OccurrenceRecord, Relationship, ReportRecord, SearchResult,
  TimelineEvent, UploadLimitsRecord, UploadResult,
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

export function downloadExtractedJson(caseId: string, evidenceId: string, filename: string) {
  return downloadAuthorizedFile(
    `/cases/${caseId}/evidence/${evidenceId}/extracted-json?download=1`,
    filename,
    'The extracted JSON file could not be downloaded.',
  )
}

export async function fetchEvidencePreviewBlobUrl(caseId: string, evidenceId: string, mimeType: string): Promise<string> {
  const headers = new Headers()
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const response = await fetch(`/api/v1/cases/${caseId}/evidence/${evidenceId}/raw?inline=1`, { headers })
  if (!response.ok) {
    throw new Error('Image preview unavailable')
  }
  const buffer = await response.arrayBuffer()
  const blob = new Blob([buffer], { type: mimeType || 'application/octet-stream' })
  return URL.createObjectURL(blob)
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

const query = (values: Record<string, string | number | boolean | undefined | null>) => {
  const params = new URLSearchParams()
  Object.entries(values).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') params.set(key, String(value))
  })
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
  getCaseRisk: (caseId: string) => request<CaseRiskResponse>(`/cases/${caseId}/risk`),
  recalculateCaseRisk: (caseId: string, useGemini = true) =>
    request<CaseRiskResponse>(`/cases/${caseId}/risk/recalculate`, {
      method: 'POST',
      body: JSON.stringify({ use_gemini: useGemini }),
    }),
  createCase: (body: Record<string, unknown>) => request<CaseRecord>('/cases', { method: 'POST', body: JSON.stringify(body) }),
  updateCase: (caseId: string, body: Record<string, unknown>) => request<CaseRecord>(`/cases/${caseId}`, { method: 'PATCH', body: JSON.stringify(body) }),
  uploadLimits: (caseId: string) => request<UploadLimitsRecord>(`/cases/${caseId}/evidence/upload-limits`),
  evidence: (caseId: string, filters: Record<string, string | number | undefined> = {}) => request<ApiList<EvidenceRecord>>(`/cases/${caseId}/evidence${query(filters)}`),
  getEvidence: (caseId: string, evidenceId: string) => request<EvidenceRecord>(`/cases/${caseId}/evidence/${evidenceId}`),
  evidenceContent: (caseId: string, evidenceId: string) => request<EvidenceContent>(`/cases/${caseId}/evidence/${evidenceId}/content`),
  evidencePreview: (caseId: string, evidenceId: string) => request<EvidencePreviewRecord>(`/cases/${caseId}/evidence/${evidenceId}/preview`),
  evidenceExtractedJson: (caseId: string, evidenceId: string) => request<ExtractedJsonResponse>(`/cases/${caseId}/evidence/${evidenceId}/extracted-json`),
  upload: (caseId: string, files: File[], templateId?: string) => {
    const body = new FormData()
    files.forEach((file) => body.append('files', file))
    return request<UploadResult>(`/cases/${caseId}/evidence${query({ template_id: templateId })}`, { method: 'POST', body })
  },
  uploadImages: (caseId: string, files: File[]) => {
    const body = new FormData()
    files.forEach((file) => body.append('files', file))
    return request<UploadResult>(`/cases/${caseId}/evidence/images`, { method: 'POST', body })
  },
  retryEvidence: (caseId: string, evidenceId: string) => request<{ job_id: string; status: string }>(`/cases/${caseId}/evidence/${evidenceId}/retry`, { method: 'POST' }),
  checkEvidenceVirusTotal: (caseId: string, evidenceId: string, submitIfMissing = false) =>
    request<EvidenceRecord>(`/cases/${caseId}/evidence/${evidenceId}/virustotal`, {
      method: 'POST',
      body: JSON.stringify({ submit_if_missing: submitIfMissing }),
    }),
  reprocessEvidence: (caseId: string, evidenceId: string, body: { preserve_confirmed_mappings?: boolean; template_id?: string | null } = {}) =>
    request<{ job_id: string; evidence_id: string; status: string }>(`/cases/${caseId}/evidence/${evidenceId}/reprocess`, {
      method: 'POST',
      body: JSON.stringify({ preserve_confirmed_mappings: true, ...body }),
    }),
  remapEvidence: (caseId: string, evidenceId: string, body: { template_id?: string | null } = {}) =>
    request<{ evidence: EvidenceRecord; schema_id: string | null; schema_status: string; occurrences: number; entity_count: number; event_count: number; investigation_event_count: number }>(
      `/cases/${caseId}/evidence/${evidenceId}/remap`,
      { method: 'POST', body: JSON.stringify(body) },
    ),
  canonicalFields: () => request<CanonicalFieldSpec[]>('/canonical-fields'),
  schemas: (caseId: string, filters: Record<string, string | number | undefined> = {}) =>
    request<EvidenceSchemaRecord[]>(`/cases/${caseId}/schemas${query(filters)}`),
  evidenceSchema: (caseId: string, evidenceId: string) =>
    request<EvidenceSchemaRecord>(`/cases/${caseId}/evidence/${evidenceId}/schema`),
  evidenceMappings: (
    caseId: string,
    evidenceId: string,
    filters: { status?: string; ambiguous_only?: boolean; unmapped_only?: boolean } = {},
  ) => requestRaw<FieldMappingRecord[], FieldMappingsMeta>(`/cases/${caseId}/evidence/${evidenceId}/mappings${query(filters)}`),
  updateMappings: (
    caseId: string,
    evidenceId: string,
    body: {
      mappings?: Array<{
        mapping_id?: string
        source_field_path?: string
        source_field_name?: string
        action?: 'APPROVE' | 'CONFIRM' | 'OVERRIDE' | 'REJECT' | 'RESET'
        canonical_field?: string | null
        entity_type_code?: string | null
        is_locked?: boolean
        notes?: string | null
      }>
      mapping_id?: string
      action?: 'APPROVE' | 'CONFIRM' | 'OVERRIDE' | 'REJECT' | 'RESET'
      canonical_field?: string | null
      entity_type_code?: string | null
      is_locked?: boolean
      notes?: string | null
      remap?: boolean
    },
  ) => requestRaw<FieldMappingRecord[], FieldMappingsMeta>(`/cases/${caseId}/evidence/${evidenceId}/mappings`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  }),
  mappingTemplates: (caseId: string, filters: Record<string, string | undefined> = {}) =>
    request<MappingTemplateRecord[]>(`/cases/${caseId}/mapping-templates${query(filters)}`),
  createMappingTemplate: (
    caseId: string,
    body: {
      name: string
      description?: string
      is_global?: boolean
      source_evidence_id?: string
      evidence_category?: string | null
      schema_fingerprint?: string | null
      source_format?: string | null
      mappings?: Record<string, unknown>
    },
  ) => request<MappingTemplateRecord>(`/cases/${caseId}/mapping-templates`, {
    method: 'POST',
    body: JSON.stringify(body),
  }),
  applyTemplateToEvidence: (
    caseId: string,
    evidenceId: string,
    body: { template_id: string; overwrite_locked?: boolean; remap?: boolean },
  ) => requestRaw<FieldMappingRecord[], FieldMappingsMeta>(`/cases/${caseId}/evidence/${evidenceId}/apply-template`, {
    method: 'POST',
    body: JSON.stringify(body),
  }),
  jobs: (caseId: string) => request<ApiList<Job>>(`/cases/${caseId}/jobs`),
  entityTypes: (filters: { case_id?: string; category?: string; include_inactive?: boolean } = {}) =>
    requestRaw<EntityTypeRecord[], { total: number; categories: string[] }>(`/entity-types${query(filters)}`),
  createEntityType: (
    body: {
      code: string
      display_name?: string
      category?: string
      description?: string
      case_id?: string
      normalizer_key?: string
      default_canonical_field?: string
      validation_pattern?: string
    },
    caseId?: string,
  ) => request<EntityTypeRecord>(caseId ? `/cases/${caseId}/entity-types` : '/entity-types', {
    method: 'POST',
    body: JSON.stringify(body),
  }),
  entities: (caseId: string, filters: Record<string, string | number | undefined> = {}) => request<ApiList<Entity>>(`/cases/${caseId}/entities${query(filters)}`),
  entityFacets: (caseId: string, recordKind: 'ALL' | 'ENTITY' | 'ATTRIBUTE' = 'ALL') =>
    request<EntityFacetsResponse>(`/cases/${caseId}/entities/facets${query({ record_kind: recordKind })}`),
  entityExplorer: (caseId: string, filters: EntityExplorerFilters = {}) => {
    const params: Record<string, string | number | undefined> = {
      categories: filters.categories?.length ? filters.categories.join(',') : undefined,
      subcategories: filters.subcategories?.length ? filters.subcategories.join(',') : undefined,
      record_kind: filters.record_kind,
      evidence_ids: filters.evidence_ids?.length ? filters.evidence_ids.join(',') : undefined,
      datasets: filters.datasets?.length ? filters.datasets.join(',') : undefined,
      date_from: filters.date_from || undefined,
      date_to: filters.date_to || undefined,
      validation_statuses: filters.validation_statuses?.length ? filters.validation_statuses.join(',') : undefined,
      mapping_statuses: filters.mapping_statuses?.length ? filters.mapping_statuses.join(',') : undefined,
      extraction_methods: filters.extraction_methods?.length ? filters.extraction_methods.join(',') : undefined,
      min_occurrences: filters.min_occurrences,
      max_occurrences: filters.max_occurrences,
      connectivity: filters.connectivity,
      match_mode: filters.match_mode,
      search: filters.search || undefined,
      num_min: filters.num_min,
      num_max: filters.num_max,
      suspicious: filters.suspicious,
      sort_by: filters.sort_by,
      sort_dir: filters.sort_dir,
      page: filters.page,
      page_size: filters.page_size,
    }
    return requestRaw<EntityExplorerItem[], EntityExplorerMeta>(`/cases/${caseId}/entities/explorer${query(params)}`)
  },
  entity: (caseId: string, entityId: string) => request<Entity>(`/cases/${caseId}/entities/${entityId}`),
  occurrences: (caseId: string, entityId: string) => request<ApiList<OccurrenceRecord>>(`/cases/${caseId}/entities/${entityId}/occurrences`),
  identityAliases: (caseId: string, filters: { entity_id?: string; verification_status?: string } = {}) =>
    request<IdentityAliasRecord[]>(`/cases/${caseId}/identity-aliases${query(filters)}`),
  createIdentityAlias: (
    caseId: string,
    body: {
      primary_entity_id: string
      alias_entity_id?: string | null
      alias_type?: string
      alias_value: string
      link_basis?: string
      explanation?: string
      verification_status?: 'VERIFIED' | 'UNVERIFIED' | 'REJECTED'
      confidence?: number
    },
  ) => request<IdentityAliasRecord>(`/cases/${caseId}/identity-aliases`, {
    method: 'POST',
    body: JSON.stringify(body),
  }),
  verifyIdentityAlias: (
    caseId: string,
    aliasId: string,
    body: { verification_status: 'VERIFIED' | 'UNVERIFIED' | 'REJECTED'; explanation?: string },
  ) => request<IdentityAliasRecord>(`/cases/${caseId}/identity-aliases/${aliasId}`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  }),
  relationships: (caseId: string, filters: Record<string, string | number | undefined> = {}) => request<ApiList<Relationship>>(`/cases/${caseId}/relationships${query(filters)}`),
  graph: (caseId: string, filters: Record<string, string | undefined> = {}) => request<GraphData>(`/cases/${caseId}/graph${query(filters)}`),
  events: (caseId: string, filters: Record<string, string | number | undefined> = {}) => request<ApiList<TimelineEvent>>(`/cases/${caseId}/events${query({ ...filters, page_size: filters.page_size || 250 })}`),
  investigationEvents: (caseId: string, filters: Record<string, string | number | boolean | undefined> = {}) =>
    request<InvestigationEventRecord[]>(`/cases/${caseId}/investigation-events${query({ ...filters, page_size: filters.page_size || 250 })}`),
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
