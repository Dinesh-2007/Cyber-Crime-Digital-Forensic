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
}

export type EvidenceRecord = {
  id: string
  case_id: string
  original_filename: string
  file_extension: string
  detected_mime_type: string
  byte_size: number
  sha256: string
  status: string
  uploaded_at: string
  processing_ms: number | null
  failure_code: string | null
  failure_message: string | null
  parser_warning: string | null
  entity_count: number
  event_count: number
  duplicate_hash_warning?: boolean
}

export type Entity = {
  id: string
  entity_type: string
  canonical_value: string
  display_value: string
  occurrence_count: number
  evidence_count: number
  relationship_count: number
  first_seen_at: string | null
  last_seen_at: string | null
  normalization_version?: string
}

export type Support = {
  id: string
  evidence_id: string
  filename: string
  chunk_id: string | null
  source_reference: string
  reason: string
}

export type OccurrenceRecord = {
  id: string
  entity_id: string
  evidence_id: string
  evidence_filename: string
  chunk_id: string
  raw_value: string
  normalized_value: string
  extraction_method: string
  extraction_rule: string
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
  evidence_id: string
  filename: string
  status: string
  attempts: number
  started_at: string | null
  completed_at: string | null
  error_code: string | null
  error_message: string | null
  parser_name: string | null
}

export type HealthReady = {
  status: string
  service?: string
  version?: string
  environment?: string
  components?: Record<string, string>
}
