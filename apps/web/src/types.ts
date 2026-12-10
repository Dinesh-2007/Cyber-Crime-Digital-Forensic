export type CaseRecord = {
  id: string
  case_number: string
  title: string
  description: string
  incident_type: string
  status: string
  priority: string
  occurred_at: string | null
  investigator: string
  created_at: string
  updated_at: string
  evidence_count: number
  processed_evidence_count?: number
  entity_count: number
  relationship_count?: number
  event_count?: number
  finding_count: number
  normalization_version?: string
  risk_score?: number
  risk_level?: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL' | string
  risk_breakdown?: Record<string, unknown>
  risk_updated_at?: string | null
}

export type EvidenceRecord = {
  id: string
  case_id: string
  original_filename: string
  file_extension: string
  detected_mime_type: string
  byte_size: number
  sha256: string
  source_type?: string
  status: string
  evidence_category?: string | null
  detected_encoding?: string | null
  schema_status?: string | null
  ocr_status?: string | null
  metadata?: Record<string, unknown>
  schema_id?: string | null
  field_count?: number
  ambiguous_field_count?: number
  unmapped_field_count?: number
  uploaded_at: string
  processing_ms: number | null
  failure_code: string | null
  failure_message: string | null
  parser_warning: string | null
  has_extracted_json?: boolean
  extracted_json_filename?: string | null
  entity_count: number
  event_count: number
  investigation_event_count?: number
  duplicate_hash_warning?: boolean
  risk_score?: number
  risk_level?: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL' | string
  risk_factors?: RiskFactor[]
  vt_status?: string
  vt_malicious_count?: number
  vt_suspicious_count?: number
  vt_harmless_count?: number
  vt_undetected_count?: number
  vt_report?: VirusTotalReport
  vt_checked_at?: string | null
}

export type VirusTotalReport = {
  vt_status?: string
  vt_link?: string
  reputation?: number | null
  meaningful_name?: string | null
  popular_threat_classification?: Record<string, unknown> | null
  last_analysis_stats?: Record<string, number>
  flagging_engines?: { engine: string; category: string; result: string }[]
  error?: string
}

export type RiskFactor = {
  code?: string
  label?: string
  points?: number
  detail?: string
}

export type AiAdvisory = {
  status: string
  provider?: string
  model?: string
  summary?: string
  key_risk_drivers?: string[]
  recommended_checks?: string[]
  confidence_note?: string
  message?: string
  error?: string
}

export type VirusTotalSummary = {
  total_files?: number
  checked?: number
  malicious_files?: number
  suspicious_files?: number
  clean_files?: number
  not_found?: number
  total_malicious_detections?: number
}

export type CaseRiskResponse = {
  case_id: string
  risk_score: number
  risk_level: 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL' | string
  factors: RiskFactor[]
  virustotal_summary: VirusTotalSummary
  ai_advisory?: AiAdvisory | null
  risk_updated_at: string | null
  case_risk?: {
    case_id: string
    case_number?: string
    risk_score: number
    risk_level: string
    factors: RiskFactor[]
    virustotal_summary: VirusTotalSummary
    ai_advisory?: AiAdvisory | null
    risk_updated_at: string | null
    breakdown?: Record<string, unknown>
  }
  evidence_risks: {
    evidence_id: string
    filename: string
    risk_score: number
    risk_level: string
    vt_status: string
    vt_malicious_count: number
    vt_suspicious_count: number
    risk_factors: RiskFactor[]
  }[]
  top_risk_entities: {
    entity_id: string
    entity_type: string
    canonical_value: string
    risk_score: number
    risk_level: string
  }[]
  gemini_configured?: boolean
}

export type UploadLimitsRecord = {
  max_file_bytes: number
  max_files_per_request: number
  max_request_bytes: number
  supported_extensions: string[]
  supported_ocr_image_extensions?: string[]
  supported_image_ai_extensions?: string[]
  ocr_engine?: string
  ocr_available?: boolean
}

export type EvidencePreviewRecord = {
  evidence_id: string
  original_filename: string
  file_extension: string
  mime_type: string
  byte_size: number
  preview_type: 'text' | 'table' | 'pdf' | 'image'
  encoding?: string
  text_preview?: string
  sheets?: string[]
  headers?: string[]
  rows?: (string | null)[][]
  page_count?: number
  pages?: { page_number: number; text: string }[]
  width?: number | null
  height?: number | null
  raw_url?: string
  truncated: boolean
}

export type ExtractedJsonResponse = {
  evidence_id: string
  filename: string
  content: Record<string, unknown>
}

export type EntityTypeRecord = {
  id: string
  code: string
  display_name: string
  category: string
  description: string
  is_builtin: boolean
  is_active: boolean
  case_id: string | null
  normalizer_key: string | null
  default_canonical_field: string | null
  validation_pattern: string | null
  created_by: string | null
  created_at: string
}

export type EntityAttributeRecord = {
  id: string
  entity_id: string
  evidence_id: string | null
  chunk_id: string | null
  attribute_name: string
  attribute_value: string | null
  value_json: unknown
  value_type: string | null
  source_field_path: string | null
  is_unknown_field: boolean
  confidence: number | null
  observed_at: string | null
  created_at: string
}

export type IdentityAliasRecord = {
  id: string
  case_id: string
  primary_entity_id: string
  primary_entity_type: string | null
  primary_entity_value: string | null
  alias_entity_id: string | null
  alias_entity_type: string | null
  alias_entity_value: string | null
  alias_type: string
  alias_value: string
  canonical_alias_value: string | null
  verification_status: 'VERIFIED' | 'UNVERIFIED' | 'REJECTED' | string
  confidence: number | null
  link_basis: string
  explanation: string
  evidence_id: string | null
  chunk_id: string | null
  verified_by: string | null
  verified_at: string | null
  created_at: string
}

export type EntityEventParticipation = {
  id: string
  event_type: string
  event_category: string
  title: string
  description: string
  start_timestamp: string | null
  end_timestamp: string | null
  duration_seconds: number | null
  original_timezone: string | null
  location_label: string | null
  communication_channel: string | null
  amount: number | null
  currency: string | null
  status: string | null
  classification: string
  verification_status: string
  source_reference: string
  roles: { role: string; source_field: string | null; confidence: number | null }[]
}

export type Entity = {
  id: string
  case_id?: string
  entity_type: string
  category?: string | null
  canonical_value: string
  display_value: string
  confidence?: number | null
  is_verified?: boolean
  occurrence_count: number
  evidence_count: number
  relationship_count: number
  attribute_count?: number
  alias_count?: number
  event_count?: number
  first_seen_at: string | null
  last_seen_at: string | null
  normalization_version?: string
  risk_score?: number
  risk_level?: string
  metadata?: Record<string, unknown>
  attributes?: EntityAttributeRecord[]
  aliases?: IdentityAliasRecord[]
  events?: EntityEventParticipation[]
  relationships?: Relationship[]
}

export type Support = {
  id: string
  evidence_id: string
  filename: string
  chunk_id: string | null
  event_id?: string | null
  source_reference: string
  reason: string
}

export type OccurrenceRecord = {
  id: string
  entity_id: string
  entity_type?: string
  evidence_id: string
  evidence_filename: string
  chunk_id: string
  field_name?: string | null
  canonical_field?: string | null
  raw_value: string
  normalized_value: string
  extraction_method: string
  extraction_rule: string
  confidence?: number | null
  char_start: number | null
  char_end: number | null
  source_reference: string
  source_text: string
  observed_at: string | null
}

export type EvidenceChunkRecord = {
  id: string
  sequence_number: number
  chunk_type: string
  text: string
  page_number: number | null
  row_number: number | null
  line_start: number | null
  line_end: number | null
  message_id: string | null
  field_name: string | null
  source_reference: string
  metadata: Record<string, unknown>
  raw_record?: Record<string, unknown> | null
}

export type EvidenceContent = { evidence: EvidenceRecord; chunks: EvidenceChunkRecord[] }

export type CaseCounts = {
  evidence_count: number
  processed_evidence_count: number
  entity_count: number
  relationship_count: number
  event_count: number
  finding_count: number
}

export type CaseSummary = {
  case: CaseRecord
  counts: CaseCounts
  recent_evidence: Pick<EvidenceRecord, 'id' | 'original_filename' | 'status' | 'uploaded_at'>[]
  recent_findings: Pick<Finding, 'id' | 'title' | 'severity' | 'status' | 'rule_id'>[]
  recent_events: { id: string; title: string; event_time: string; source_reference: string }[]
}

export type RecentActivity = {
  job_id: string
  evidence_id: string
  filename: string
  case_id: string
  status: string
  completed_at: string | null
  started_at: string | null
  error_message: string | null
}

export type DashboardRecord = {
  active_cases: number
  total_evidence: number
  processed_evidence: number
  entities_extracted: number
  open_high_severity_findings: number
  total_relationships: number
  timeline_events: number
  recent_cases: CaseRecord[]
  recent_activity: RecentActivity[]
}

export type UploadResult = {
  accepted: { evidence: EvidenceRecord; job_id: string; duplicate_hash_warning: boolean }[]
  rejected: { filename: string; status: number; code: string; message: string; details?: Record<string, unknown> }[]
  counts: { accepted: number; rejected: number }
}

export type SearchResult = {
  case_id?: string
  case_number?: string
  case_title?: string
  evidence_id: string
  evidence_filename: string
  file_extension: string
  chunk_id: string
  source_reference: string
  text: string
  raw_record?: Record<string, unknown> | null
  matched_unknown_fields?: Record<string, unknown>
  matched_values: string[]
  entities: Pick<Entity, 'id' | 'entity_type' | 'canonical_value'>[]
  uploaded_at: string
}

export type GlobalSearchResponse = {
  results: SearchResult[]
  matching_cases: Pick<CaseRecord, 'id' | 'case_number' | 'title' | 'status' | 'priority' | 'incident_type'>[]
  total: number
}

export type Relationship = {
  id: string
  source: string
  target: string
  source_entity: string
  source_type: string
  target_entity: string
  target_type: string
  relationship_type: string
  link_type: 'EXACT' | 'INFERRED'
  confidence: number | null
  rule_id: string
  explanation: string
  support_count: number
  supports: Support[]
}

export type TimelineEvent = {
  id: string
  event_type: string
  title: string
  description: string
  event_time: string
  timestamp_source: string
  timestamp_precision: string
  evidence_id: string
  evidence_filename: string
  chunk_id: string | null
  source_reference: string
  entities: Pick<Entity, 'id' | 'entity_type' | 'canonical_value'>[]
}

export type EventParticipantRecord = {
  id: string
  entity_id: string | null
  role: string
  participant_label: string | null
  entity_type: string | null
  source_field: string | null
  confidence: number | null
  attributes: Record<string, unknown>
}

export type InvestigationEventRecord = {
  id: string
  case_id: string
  evidence_id: string
  evidence_filename: string
  chunk_id: string | null
  legacy_event_id: string | null
  event_fingerprint: string
  event_type: string
  event_category: string
  title: string
  description: string
  status: string | null
  amount: number | null
  currency: string | null
  message_content: string | null
  actor_entity_id: string | null
  actor_label: string | null
  target_entity_id: string | null
  target_label: string | null
  start_timestamp: string | null
  end_timestamp: string | null
  duration_seconds: number | null
  original_timezone: string | null
  timestamp_raw: string | null
  timestamp_precision: string | null
  location_entity_id: string | null
  location_label: string | null
  latitude: number | null
  longitude: number | null
  communication_channel: string | null
  protocol: string | null
  classification: string
  verification_status: string
  confidence: number | null
  source_reference: string
  evidence_references: Record<string, unknown>[]
  attributes: Record<string, unknown>
  unknown_fields: Record<string, unknown>
  participants: EventParticipantRecord[]
  who: {
    actor_entity_id: string | null
    actor_label: string | null
    target_entity_id: string | null
    target_label: string | null
    participants: EventParticipantRecord[]
  }
  when: {
    start_timestamp: string | null
    end_timestamp: string | null
    duration_seconds: number | null
    original_timezone: string | null
    timestamp_raw: string | null
    timestamp_precision: string | null
  }
  where: {
    location_entity_id: string | null
    location_label: string | null
    latitude: number | null
    longitude: number | null
  }
  what: {
    event_type: string
    event_category: string
    title: string
    description: string
    status: string | null
    amount: number | null
    currency: string | null
    message_content: string | null
    attributes: Record<string, unknown>
    unknown_fields: Record<string, unknown>
  }
  how: {
    communication_channel: string | null
    protocol: string | null
  }
  created_at: string
  updated_at: string
}

export type Finding = {
  id: string
  finding_type: string
  severity: string
  title: string
  explanation: string
  status: string
  rule_id: string
  score: number | null
  entities: Pick<Entity, 'id' | 'entity_type' | 'canonical_value'>[]
  supports: Support[]
  created_at: string
}

export type ApiList<T> = T[]

export type ApiErrorShape = {
  error?: { code?: string; message?: string; details?: unknown; request_id?: string; retryable?: boolean }
}

export type GraphData = {
  nodes: (Entity & { risk_summary: string | null })[]
  edges: Relationship[]
  stats: { node_count: number; edge_count: number; exact_count: number; inferred_count: number }
}

export type ReportRecord = {
  id: string
  case_id: string
  version: number
  title: string
  generated_at: string
  generated_by: string
  summary: string
  status: string
  payload: ReportPayload
}

export type ReportPayload = {
  case: { case_id: string; case_number: string; title: string; description: string; incident_type: string;
    priority: string; status: string; occurred_at: string | null }
  evidence_inventory: { evidence_id: string; filename: string; file_extension: string; byte_size: number;
    sha256: string; status: string; processing_ms: number | null }[]
  processing_summary: { total_files: number; processed_files: number; failed_files: number; queued_files: number; total_job_attempts: number }
  key_entities: { entity_id: string; entity_type: string; canonical_value: string; occurrence_count: number;
    evidence_references: { evidence_id: string; filename: string; chunk_id: string; source_reference: string; raw_value: string }[] }[]
  exact_correlations: Relationship[]
  inferred_correlations: Relationship[]
  timeline: { event_id: string; event_time: string; event_type: string; title: string; description: string;
    timestamp_source: string; timestamp_precision: string; evidence_id: string; evidence_filename: string; source_reference: string }[]
  findings: Finding[]
  methodology_and_limitations: string[]
  evaluation: { evaluation_run_id: string; ground_truth_version: string; metrics: Record<string, unknown> } | null
  source_reference_appendix: { evidence_id: string; filename: string; sha256: string }[]
  risk_assessment?: {
    risk_score: number
    risk_level: string
    factors: RiskFactor[]
    virustotal_summary: VirusTotalSummary
    top_risk_evidence?: { evidence_id: string; filename: string; risk_score: number; risk_level: string; vt_status: string }[]
    top_risk_entities?: { entity_id: string; entity_type: string; canonical_value: string; risk_score: number; risk_level: string }[]
    ai_advisory?: AiAdvisory | null
    risk_updated_at?: string | null
  }
}

export type MetricDetails = {
  entities?: { true_positives: number; false_positives: number; false_negatives: number; precision_denominator: number; recall_denominator: number }
  relationships?: { correct_expected: number; expected_denominator: number; predicted_count: number; precision: number | null }
  timeline?: { correct_pairs: number; comparable_pairs: number; unmatched_ground_truth_events: string[] }
  processing?: { total_processing_ms: number; processed_files: number }
  retrieval?: { relevant_retrieved: number; relevant_total: number }
  report_traceability?: { traceable_findings: number; report_findings: number }
  methodology?: Record<string, string>
}

export type EvaluationRecord = {
  id: string
  case_id: string
  ground_truth_version: string
  entity_precision: number | null
  entity_recall: number | null
  entity_f1: number | null
  relationship_accuracy: number | null
  timeline_ordering_accuracy: number | null
  avg_processing_ms: number | null
  evidence_retrieval_pct: number | null
  report_traceability_pct: number | null
  details: MetricDetails
  created_at: string
}

export type Job = {
  id: string
  case_id?: string
  evidence_id: string
  filename: string
  status: string
  attempts: number
  started_at: string | null
  completed_at: string | null
  error_code: string | null
  error_message: string | null
  parser_name: string | null
  parser_version?: string | null
  evidence_category?: string | null
  schema_status?: string | null
  ocr_status?: string | null
}

export type HealthReady = {
  status: string
  service?: string
  version?: string
  environment?: string
  components?: Record<string, string>
}

export type CanonicalFieldSpec = {
  canonical_name: string
  category: string
  entity_type: string | null
  expected_types: string[]
  aliases: string[]
  context_categories: string[]
  description: string
  is_event_property: boolean
}

export type FieldDefinitionRecord = {
  id: string
  case_id: string
  evidence_id: string
  schema_id: string
  field_name: string
  field_path: string
  normalized_field_name: string
  position: number
  source_kind: string
  inferred_type: string
  sample_values: unknown[]
  missing_count: number
  non_null_count: number
  unique_count: number
  detected_timestamp_format: string | null
  is_potential_identifier: boolean
  is_timestamp_candidate: boolean
  is_unknown_parameter: boolean
  stats_json: Record<string, unknown>
  created_at: string
}

export type MatchedTemplateSummary = {
  id: string
  name: string
  description: string
  evidence_category: string | null
  is_global: boolean
  match_score: number
}

export type EvidenceSchemaRecord = {
  id: string
  case_id: string
  evidence_id: string
  evidence_filename: string
  file_extension: string
  schema_fingerprint: string
  evidence_category: string | null
  source_format: string
  detected_encoding: string | null
  record_count: number
  field_count: number
  mapped_field_count: number
  unmapped_field_count: number
  ambiguous_field_count: number
  status: string
  timestamp_formats: string[]
  sample_records: Record<string, unknown>[]
  schema_summary: Record<string, unknown>
  discovered_at: string
  updated_at: string
  fields?: FieldDefinitionRecord[]
  matched_templates?: MatchedTemplateSummary[]
}

export type EntityFacetSubcategory = {
  key: string
  label: string
  count: number
}

export type EntityFacetCategory = {
  key: string
  label: string
  count: number
  subcategories: EntityFacetSubcategory[]
}

export type EntityFacetEvidenceFile = {
  id: string
  filename: string
  count: number
}

export type EntityFacetOption = {
  key: string
  label: string
  count: number
}

export type EntityFacetsResponse = {
  categories: EntityFacetCategory[]
  evidence_files: EntityFacetEvidenceFile[]
  datasets: EntityFacetOption[]
  validation_statuses: EntityFacetOption[]
  mapping_statuses: EntityFacetOption[]
  extraction_methods: EntityFacetOption[]
  counts: {
    entities: number
    attributes: number
    total: number
  }
}

export type EntityExplorerItem = {
  id: string
  record_kind: 'ENTITY' | 'ATTRIBUTE'
  primary_category: string
  primary_category_label: string
  subcategory: string
  entity_type: string
  value: string
  canonical_value: string
  display_value: string
  numeric_value: number | null
  entity_id: string | null
  evidence_id: string | null
  evidence_ids: string[]
  evidence_filename: string | null
  evidence_filenames: string[]
  evidence_count: number
  dataset: string | null
  datasets: string[]
  validation_status: string
  mapping_status: string
  mapping_statuses: string[]
  extraction_method: string | null
  extraction_methods: string[]
  occurrence_count: number
  relationship_count: number
  is_connected: boolean
  is_suspicious: boolean
  first_seen_at: string | null
  last_seen_at: string | null
  source_field_path: string | null
  is_unknown_field: boolean
  chunk_id: string | null
  risk_score?: number
  risk_level?: string
}

export type EntityExplorerMeta = {
  page: number
  page_size: number
  total: number
  total_pages: number
  counts: {
    entities: number
    attributes: number
    total: number
  }
}

export type EntityExplorerFilters = {
  categories?: string[]
  subcategories?: string[]
  record_kind?: 'ALL' | 'ENTITY' | 'ATTRIBUTE'
  evidence_ids?: string[]
  datasets?: string[]
  date_from?: string
  date_to?: string
  validation_statuses?: string[]
  mapping_statuses?: string[]
  extraction_methods?: string[]
  min_occurrences?: number
  max_occurrences?: number
  connectivity?: 'ALL' | 'CONNECTED' | 'ISOLATED'
  match_mode?: 'PARTIAL' | 'EXACT'
  search?: string
  num_min?: number
  num_max?: number
  suspicious?: 'ALL' | 'SUSPICIOUS' | 'UNFLAGGED'
  sort_by?: 'occurrences' | 'value' | 'type' | 'category' | 'evidence_count' | 'relationships' | 'first_seen' | 'last_seen' | 'risk_score'
  sort_dir?: 'asc' | 'desc'
  page?: number
  page_size?: number
}

export type FieldMappingCandidate = {
  canonical_field: string
  entity_type_code?: string | null
  confidence?: number
  score?: number
  reason?: string
  reasons?: string[]
}

export type FieldMappingRecord = {
  id: string
  case_id: string
  evidence_id: string
  schema_id: string
  field_definition_id: string
  source_field_name: string
  source_field_path: string
  suggested_canonical_field: string | null
  canonical_field: string | null
  entity_type_code: string | null
  status: string
  confidence: number
  match_method: string | null
  is_ambiguous: boolean
  requires_confirmation: boolean
  is_unknown: boolean
  preserve_as_raw_attribute: boolean
  ambiguity_reason: string | null
  candidate_mappings: FieldMappingCandidate[]
  match_reasons: string[]
  is_locked: boolean
  template_id: string | null
  reviewed_by: string | null
  reviewed_at: string | null
  notes: string | null
  inferred_type: string | null
  sample_values: unknown[]
  missing_count: number
  non_null_count: number
  unique_count: number
  source_kind: string | null
  is_potential_identifier: boolean
  is_timestamp_candidate: boolean
  is_unknown_parameter: boolean
  created_at: string
  updated_at: string
}

export type FieldMappingSummary = {
  total: number
  approved: number
  overridden: number
  suggested: number
  pending_review: number
  rejected: number
  unmapped: number
  ambiguous: number
}

export type FieldMappingsMeta = {
  total: number
  summary: FieldMappingSummary
  schema_id: string
  schema_status: string
  schema_fingerprint: string
  evidence_category: string | null
  applied_count?: number
  template_id?: string
}

export type MappingTemplateRecord = {
  id: string
  case_id: string | null
  is_global: boolean
  name: string
  description: string
  evidence_category: string | null
  schema_fingerprint: string | null
  source_format: string | null
  mappings_json: Record<string, unknown>
  field_count: number
  created_by: string | null
  is_active: boolean
  usage_count: number
  created_at: string
  updated_at: string
}
