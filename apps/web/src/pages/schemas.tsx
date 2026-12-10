import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  AlertTriangle, ArrowDownToLine, ArrowLeft, BookmarkPlus, Check, CheckCircle2,
  Copy, Eye, FileCode2, FileSpreadsheet, Layers, Lock, RefreshCw, RotateCcw,
  Search, ShieldCheck, SlidersHorizontal, Sparkles, Tag, X,
} from 'lucide-react'
import { ApiError, api, downloadEvidence, fetchEvidencePreviewBlobUrl } from '../api'
import { qk } from '../query-keys'
import { evidenceCategoryLabel, formatBytes, formatDate, maskHash } from '../lib/format'
import type {
  FieldDefinitionRecord,
  FieldMappingRecord,
  MappingTemplateRecord,
} from '../types'
import {
  Card, EmptyBlock, ErrorBlock, LoadingBlock, Metric, PageTitle, SectionHeading, StatusPill,
} from '../components/common'

type WorkspaceTab = 'mappings' | 'unknown' | 'preview' | 'templates'
type MappingFilter = 'ALL' | 'PENDING_REVIEW' | 'AMBIGUOUS' | 'SUGGESTED' | 'CONFIRMED' | 'UNMAPPED' | 'REJECTED'

function confidenceTone(confidence: number): 'high' | 'medium' | 'low' {
  if (confidence >= 0.85) return 'high'
  if (confidence >= 0.65) return 'medium'
  return 'low'
}

export function SchemasPage() {
  const { caseId = '', evidenceId: routeEvidenceId } = useParams()
  const navigate = useNavigate()
  const client = useQueryClient()

  const [selectedEvidenceId, setSelectedEvidenceId] = useState(routeEvidenceId || '')
  const [activeTab, setActiveTab] = useState<WorkspaceTab>('mappings')
  const [statusFilter, setStatusFilter] = useState<MappingFilter>('ALL')
  const [fieldSearch, setFieldSearch] = useState('')
  const [editingMappingId, setEditingMappingId] = useState<string | null>(null)
  const [overrideCanonical, setOverrideCanonical] = useState('')
  const [overrideEntityType, setOverrideEntityType] = useState('')
  const [overrideNotes, setOverrideNotes] = useState('')
  const [actionNotice, setActionNotice] = useState<{ tone: 'success' | 'danger' | 'info'; message: string } | null>(null)
  const [copiedFingerprint, setCopiedFingerprint] = useState(false)

  // Template state
  const [templateName, setTemplateName] = useState('')
  const [templateDesc, setTemplateDesc] = useState('')
  const [templateGlobal, setTemplateGlobal] = useState(false)
  const [overwriteLocked, setOverwriteLocked] = useState(false)

  // Preview state for image evidence
  const [imagePreviewUrl, setImagePreviewUrl] = useState<string | null>(null)

  useEffect(() => {
    if (routeEvidenceId) {
      setSelectedEvidenceId(routeEvidenceId)
    }
  }, [routeEvidenceId])

  const schemasQuery = useQuery({
    queryKey: qk.schemas(caseId),
    queryFn: () => api.schemas(caseId, { page: 1, page_size: 100 }),
    enabled: Boolean(caseId),
  })

  const schemasList = useMemo(() => schemasQuery.data ?? [], [schemasQuery.data])
  const activeEvidenceId = selectedEvidenceId || schemasList[0]?.evidence_id || ''

  const schemaDetailQuery = useQuery({
    queryKey: qk.evidenceSchema(caseId, activeEvidenceId),
    queryFn: () => api.evidenceSchema(caseId, activeEvidenceId),
    enabled: Boolean(caseId && activeEvidenceId),
  })

  const mappingsQuery = useQuery({
    queryKey: qk.evidenceMappings(caseId, activeEvidenceId),
    queryFn: () => api.evidenceMappings(caseId, activeEvidenceId),
    enabled: Boolean(caseId && activeEvidenceId),
  })

  const canonicalFieldsQuery = useQuery({
    queryKey: qk.canonicalFields,
    queryFn: api.canonicalFields,
  })

  const entityTypesQuery = useQuery({
    queryKey: qk.entityTypes({ case_id: caseId }),
    queryFn: () => api.entityTypes({ case_id: caseId }),
    enabled: Boolean(caseId),
  })

  const templatesQuery = useQuery({
    queryKey: qk.mappingTemplates(caseId),
    queryFn: () => api.mappingTemplates(caseId),
    enabled: Boolean(caseId),
  })

  const previewQuery = useQuery({
    queryKey: qk.evidencePreview(caseId, activeEvidenceId),
    queryFn: () => api.evidencePreview(caseId, activeEvidenceId),
    enabled: Boolean(caseId && activeEvidenceId && activeTab === 'preview'),
  })

  const contentQuery = useQuery({
    queryKey: qk.evidenceContent(caseId, activeEvidenceId),
    queryFn: () => api.evidenceContent(caseId, activeEvidenceId),
    enabled: Boolean(caseId && activeEvidenceId && activeTab === 'preview'),
  })

  useEffect(() => {
    const preview = previewQuery.data
    if (!preview || preview.preview_type !== 'image' || !activeEvidenceId) {
      setImagePreviewUrl(null)
      return
    }
    let active = true
    let createdUrl: string | null = null
    void fetchEvidencePreviewBlobUrl(caseId, activeEvidenceId, preview.mime_type)
      .then((url) => {
        if (!active) {
          URL.revokeObjectURL(url)
          return
        }
        createdUrl = url
        setImagePreviewUrl(url)
      })
      .catch(() => {
        if (active) setImagePreviewUrl(null)
      })
    return () => {
      active = false
      if (createdUrl) URL.revokeObjectURL(createdUrl)
    }
  }, [caseId, activeEvidenceId, previewQuery.data])

  const invalidateMappingQueries = () => {
    client.invalidateQueries({ queryKey: qk.schemas(caseId) })
    client.invalidateQueries({ queryKey: qk.evidenceSchema(caseId, activeEvidenceId) })
    client.invalidateQueries({ queryKey: ['evidence-mappings', caseId, activeEvidenceId] })
    client.invalidateQueries({ queryKey: ['evidence', caseId] })
    client.invalidateQueries({ queryKey: qk.evidenceContent(caseId, activeEvidenceId) })
    client.invalidateQueries({ queryKey: ['entities', caseId] })
    client.invalidateQueries({ queryKey: ['graph', caseId] })
    client.invalidateQueries({ queryKey: ['events', caseId] })
    client.invalidateQueries({ queryKey: ['investigation-events', caseId] })
    client.invalidateQueries({ queryKey: qk.case(caseId) })
    client.invalidateQueries({ queryKey: qk.caseSummary(caseId) })
  }

  const updateMappingsMutation = useMutation({
    mutationFn: (payload: Parameters<typeof api.updateMappings>[2]) =>
      api.updateMappings(caseId, activeEvidenceId, payload),
    onSuccess: (_resp, vars) => {
      setEditingMappingId(null)
      setOverrideNotes('')
      invalidateMappingQueries()
      const count = vars.mappings?.length ?? 1
      setActionNotice({
        tone: 'success',
        message: `Updated ${count} field mapping${count === 1 ? '' : 's'}${vars.remap !== false ? ' and re-extracted entities & events.' : '.'}`,
      })
    },
    onError: (err) => {
      setActionNotice({
        tone: 'danger',
        message: err instanceof ApiError ? err.message : 'Failed to update field mapping.',
      })
    },
  })

  const remapMutation = useMutation({
    mutationFn: () => api.remapEvidence(caseId, activeEvidenceId),
    onSuccess: (res) => {
      invalidateMappingQueries()
      setActionNotice({
        tone: 'success',
        message: `Remapped ${res.evidence.original_filename}: ${res.entity_count} entities, ${res.investigation_event_count} events.`,
      })
    },
    onError: (err) => {
      setActionNotice({
        tone: 'danger',
        message: err instanceof ApiError ? err.message : 'Failed to remap evidence.',
      })
    },
  })

  const reprocessMutation = useMutation({
    mutationFn: () => api.reprocessEvidence(caseId, activeEvidenceId, { preserve_confirmed_mappings: true }),
    onSuccess: () => {
      invalidateMappingQueries()
      client.invalidateQueries({ queryKey: qk.jobs(caseId) })
      setActionNotice({
        tone: 'info',
        message: 'Queued idempotent reprocessing job (confirmed mappings preserved).',
      })
    },
    onError: (err) => {
      setActionNotice({
        tone: 'danger',
        message: err instanceof ApiError ? err.message : 'Could not queue reprocess job.',
      })
    },
  })

  const createTemplateMutation = useMutation({
    mutationFn: () =>
      api.createMappingTemplate(caseId, {
        name: templateName.trim(),
        description: templateDesc.trim(),
        is_global: templateGlobal,
        source_evidence_id: activeEvidenceId,
      }),
    onSuccess: (tpl) => {
      setTemplateName('')
      setTemplateDesc('')
      setTemplateGlobal(false)
      client.invalidateQueries({ queryKey: qk.mappingTemplates(caseId) })
      client.invalidateQueries({ queryKey: qk.evidenceSchema(caseId, activeEvidenceId) })
      setActionNotice({
        tone: 'success',
        message: `Saved reusable mapping template "${tpl.name}" (${tpl.field_count} fields).`,
      })
    },
    onError: (err) => {
      setActionNotice({
        tone: 'danger',
        message: err instanceof ApiError ? err.message : 'Could not save mapping template.',
      })
    },
  })

  const applyTemplateMutation = useMutation({
    mutationFn: (templateId: string) =>
      api.applyTemplateToEvidence(caseId, activeEvidenceId, {
        template_id: templateId,
        overwrite_locked: overwriteLocked,
        remap: true,
      }),
    onSuccess: (res) => {
      invalidateMappingQueries()
      client.invalidateQueries({ queryKey: qk.mappingTemplates(caseId) })
      setActionNotice({
        tone: 'success',
        message: `Applied mapping template (${res.meta?.applied_count ?? 0} field(s) updated and remapped).`,
      })
    },
    onError: (err) => {
      setActionNotice({
        tone: 'danger',
        message: err instanceof ApiError ? err.message : 'Could not apply mapping template.',
      })
    },
  })

  const schema = schemaDetailQuery.data
  const mappings = useMemo(() => mappingsQuery.data?.data ?? [], [mappingsQuery.data])
  const summary = mappingsQuery.data?.meta?.summary
  const fieldDefsMap = useMemo(() => {
    const map = new Map<string, FieldDefinitionRecord>()
    schema?.fields?.forEach((f) => map.set(f.id, f))
    return map
  }, [schema?.fields])

  const filteredMappings = useMemo(() => {
    const needle = fieldSearch.trim().toLowerCase()
    return mappings.filter((m) => {
      if (statusFilter === 'AMBIGUOUS' && !m.is_ambiguous) return false
      if (statusFilter === 'CONFIRMED' && !['APPROVED', 'CONFIRMED', 'OVERRIDDEN'].includes(m.status)) return false
      if (
        statusFilter !== 'ALL' &&
        statusFilter !== 'AMBIGUOUS' &&
        statusFilter !== 'CONFIRMED' &&
        m.status !== statusFilter
      ) {
        return false
      }
      if (!needle) return true
      return `${m.source_field_name} ${m.source_field_path} ${m.suggested_canonical_field || ''} ${m.canonical_field || ''} ${m.entity_type_code || ''}`
        .toLowerCase()
        .includes(needle)
    })
  }, [mappings, statusFilter, fieldSearch])

  const unknownMappings = useMemo(
    () => mappings.filter((m) => m.is_unknown || m.preserve_as_raw_attribute || ['UNMAPPED', 'REJECTED'].includes(m.status)),
    [mappings],
  )

  const highConfidencePending = useMemo(
    () =>
      mappings.filter(
        (m) =>
          !m.is_ambiguous &&
          !m.is_locked &&
          m.status === 'SUGGESTED' &&
          Boolean(m.suggested_canonical_field) &&
          m.confidence >= 0.85,
      ),
    [mappings],
  )

  const startEditing = (m: FieldMappingRecord) => {
    setEditingMappingId(m.id)
    setOverrideCanonical(m.canonical_field || m.suggested_canonical_field || '')
    setOverrideEntityType(m.entity_type_code || '')
    setOverrideNotes(m.notes || '')
  }

  const submitOverride = (m: FieldMappingRecord) => {
    const canon = overrideCanonical.trim().toUpperCase()
    if (!canon) return
    updateMappingsMutation.mutate({
      mappings: [
        {
          mapping_id: m.id,
          action: 'OVERRIDE',
          canonical_field: canon,
          entity_type_code: overrideEntityType || null,
          notes: overrideNotes.trim() || null,
        },
      ],
      remap: true,
    })
  }

  const copyFingerprint = async (fp: string) => {
    try {
      await navigator.clipboard.writeText(fp)
      setCopiedFingerprint(true)
      window.setTimeout(() => setCopiedFingerprint(false), 1500)
    } catch {
      // Clipboard unavailable
    }
  }

  const canonicalOptions = canonicalFieldsQuery.data ?? []
  const entityTypeOptions = entityTypesQuery.data?.data ?? []
  const templatesList = templatesQuery.data ?? []

  return (
    <>
      <PageTitle
        eyebrow="SCHEMA DISCOVERY & FIELD MAPPING"
        title="Evidence schema & dynamic mapping"
        subtitle="Inspect discovered columns, nested JSON paths, XML attributes, confidence scores, and ambiguity warnings before confirming mappings."
        action={
          <>
            <Link className="button button-secondary" to={`/cases/${caseId}/evidence`}>
              <ArrowLeft size={15} /> Evidence vault
            </Link>
            {activeEvidenceId && (
              <>
                <button
                  type="button"
                  className="button button-secondary"
                  disabled={reprocessMutation.isPending}
                  onClick={() => reprocessMutation.mutate()}
                >
                  <RefreshCw size={14} /> {reprocessMutation.isPending ? 'Queuing…' : 'Reprocess'}
                </button>
                <button
                  type="button"
                  className="button button-primary"
                  disabled={remapMutation.isPending}
                  onClick={() => remapMutation.mutate()}
                >
                  <SlidersHorizontal size={14} /> {remapMutation.isPending ? 'Remapping…' : 'Remap & re-extract'}
                </button>
              </>
            )}
          </>
        }
      />

      {actionNotice && (
        <div className={`inline-alert ${actionNotice.tone}`} role="status">
          <span>{actionNotice.message}</span>
          <button
            type="button"
            className="icon-button"
            aria-label="Dismiss notification"
            onClick={() => setActionNotice(null)}
          >
            <X size={14} />
          </button>
        </div>
      )}

      {schemasQuery.isLoading ? (
        <LoadingBlock label="Loading discovered schemas…" />
      ) : schemasQuery.isError ? (
        <ErrorBlock error={schemasQuery.error} retry={() => void schemasQuery.refetch()} />
      ) : !schemasList.length ? (
        <Card>
          <EmptyBlock
            title="No schemas discovered yet"
            description="Upload CSV, XLSX, JSON, XML, or structured log evidence to inspect discovered fields and confirm mappings."
            action={<Link className="button button-primary" to={`/cases/${caseId}/evidence/upload`}>Upload evidence</Link>}
          />
        </Card>
      ) : (
        <>
          <Card className="schema-selector-bar">
            <div className="schema-selector-left">
              <label className="schema-select-label">
                <span>Discovered evidence schema ({schemasList.length})</span>
                <select
                  aria-label="Select evidence schema"
                  value={activeEvidenceId}
                  onChange={(e) => {
                    const nextEv = e.target.value
                    setSelectedEvidenceId(nextEv)
                    setEditingMappingId(null)
                    if (routeEvidenceId) {
                      navigate(`/cases/${caseId}/evidence/${nextEv}/schema`)
                    }
                  }}
                >
                  {schemasList.map((item) => (
                    <option key={item.id} value={item.evidence_id}>
                      {item.evidence_filename || item.evidence_id.slice(0, 8)} · {item.source_format} ({item.field_count} fields, {item.ambiguous_field_count} ambiguous)
                    </option>
                  ))}
                </select>
              </label>
            </div>
            {schema && (
              <div className="schema-meta-pills">
                <span className="type-badge">{evidenceCategoryLabel(schema.evidence_category)}</span>
                <span className="mono-chip">{schema.source_format}</span>
                {schema.detected_encoding && <span className="mono-chip">{schema.detected_encoding}</span>}
                <StatusPill value={schema.status} />
                <button
                  type="button"
                  className="mono-chip copy-chip"
                  title={`Schema fingerprint: ${schema.schema_fingerprint}`}
                  onClick={() => void copyFingerprint(schema.schema_fingerprint)}
                >
                  {copiedFingerprint ? <Check size={12} /> : <Copy size={12} />}
                  FP: {maskHash(schema.schema_fingerprint, 10)}
                </button>
                <Link className="text-action" to={`/cases/${caseId}/evidence/${schema.evidence_id}`}>
                  Open viewer
                </Link>
              </div>
            )}
          </Card>

          {schema && (
            <>
              <div className="metric-grid metric-grid-five">
                <Metric label="Discovered fields" value={schema.field_count} note={`${schema.record_count} record(s)`} />
                <Metric label="Mapped fields" value={schema.mapped_field_count} note={`${summary?.approved ?? 0} approved · ${summary?.overridden ?? 0} overridden`} />
                <Metric label="Ambiguous (review)" value={schema.ambiguous_field_count} note="Never auto-approved" />
                <Metric label="Unknown / unmapped" value={schema.unmapped_field_count} note="Preserved as raw attributes" />
                <Metric label="Timestamp formats" value={schema.timestamp_formats.length} note={schema.timestamp_formats[0] || 'None detected'} />
              </div>

              {schema.matched_templates && schema.matched_templates.length > 0 && (
                <div className="inline-alert info">
                  <Sparkles size={16} />
                  <span>
                    <strong>Matching reusable template:</strong> {schema.matched_templates[0].name} (
                    {Math.round(schema.matched_templates[0].match_score * 100)}% schema overlap)
                  </span>
                  <button
                    type="button"
                    className="button button-secondary button-sm"
                    disabled={applyTemplateMutation.isPending}
                    onClick={() => applyTemplateMutation.mutate(schema.matched_templates![0].id)}
                  >
                    Apply template
                  </button>
                </div>
              )}

              <div className="schema-workspace-tabs" role="tablist" aria-label="Schema workspace views">
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === 'mappings'}
                  className={activeTab === 'mappings' ? 'active' : ''}
                  onClick={() => setActiveTab('mappings')}
                >
                  <Layers size={14} /> Field Mappings ({mappings.length})
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === 'unknown'}
                  className={activeTab === 'unknown' ? 'active' : ''}
                  onClick={() => setActiveTab('unknown')}
                >
                  <Tag size={14} /> Unknown Fields ({unknownMappings.length})
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === 'preview'}
                  className={activeTab === 'preview' ? 'active' : ''}
                  onClick={() => setActiveTab('preview')}
                >
                  <Eye size={14} /> Original Evidence Preview
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={activeTab === 'templates'}
                  className={activeTab === 'templates' ? 'active' : ''}
                  onClick={() => setActiveTab('templates')}
                >
                  <BookmarkPlus size={14} /> Mapping Templates ({templatesList.length})
                </button>
              </div>
            </>
          )}

          {activeTab === 'mappings' && (
            <Card className="table-card">
              <div className="table-toolbar">
                <div className="table-toolbar-title">
                  <b>Field definitions &amp; mapping suggestions</b>
                  <span>{filteredMappings.length} of {mappings.length} fields</span>
                </div>
                <div className="filters-row">
                  <label className="search-field">
                    <Search size={15} />
                    <input
                      aria-label="Search schema fields"
                      placeholder="Filter field or canonical target…"
                      value={fieldSearch}
                      onChange={(e) => setFieldSearch(e.target.value)}
                    />
                  </label>
                  <select
                    aria-label="Filter mapping status"
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value as MappingFilter)}
                  >
                    <option value="ALL">All fields ({mappings.length})</option>
                    <option value="AMBIGUOUS">Ambiguous only ({summary?.ambiguous ?? 0})</option>
                    <option value="PENDING_REVIEW">Pending review ({summary?.pending_review ?? 0})</option>
                    <option value="SUGGESTED">Suggested ({summary?.suggested ?? 0})</option>
                    <option value="CONFIRMED">Confirmed / Approved ({(summary?.approved ?? 0) + (summary?.overridden ?? 0)})</option>
                    <option value="UNMAPPED">Unmapped / Unknown ({summary?.unmapped ?? 0})</option>
                    <option value="REJECTED">Rejected ({summary?.rejected ?? 0})</option>
                  </select>
                  {highConfidencePending.length > 0 && (
                    <button
                      type="button"
                      className="button button-secondary button-sm"
                      disabled={updateMappingsMutation.isPending}
                      onClick={() =>
                        updateMappingsMutation.mutate({
                          mappings: highConfidencePending.map((m) => ({
                            mapping_id: m.id,
                            action: 'APPROVE',
                          })),
                          remap: true,
                        })
                      }
                    >
                      <CheckCircle2 size={14} /> Approve {highConfidencePending.length} high-confidence
                    </button>
                  )}
                </div>
              </div>

              {mappingsQuery.isLoading ? (
                <LoadingBlock label="Loading field mappings…" />
              ) : mappingsQuery.isError ? (
                <ErrorBlock error={mappingsQuery.error} retry={() => void mappingsQuery.refetch()} />
              ) : !filteredMappings.length ? (
                <EmptyBlock
                  title="No matching fields"
                  description="Adjust your search or status filter to inspect other discovered fields."
                />
              ) : (
                <div className="table-scroll">
                  <table className="schema-mapping-table">
                    <thead>
                      <tr>
                        <th>Source field &amp; path</th>
                        <th>Type &amp; profile</th>
                        <th>Sample values</th>
                        <th>Canonical mapping &amp; confidence</th>
                        <th>Status</th>
                        <th>Investigator actions</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredMappings.map((m) => {
                        const fieldDef = fieldDefsMap.get(m.field_definition_id)
                        const isEditing = editingMappingId === m.id
                        const confPct = Math.round((m.confidence || 0) * 100)
                        const tone = confidenceTone(m.confidence || 0)
                        return (
                          <tr key={m.id} className={m.is_ambiguous ? 'row-ambiguous' : ''}>
                            <td className="schema-cell-wrap">
                              <div className="field-name-stack">
                                <b className="mono">{m.source_field_name}</b>
                                {m.source_field_path !== m.source_field_name && (
                                  <small className="mono muted">{m.source_field_path}</small>
                                )}
                                <div className="field-micro-badges">
                                  {m.source_kind && <span className="micro-badge">{m.source_kind}</span>}
                                  {m.is_potential_identifier && <span className="micro-badge id-badge">Identifier</span>}
                                  {m.is_timestamp_candidate && <span className="micro-badge ts-badge">Timestamp</span>}
                                  {m.is_locked && (
                                    <span className="micro-badge locked-badge" title="Locked against template/reprocess overwrite">
                                      <Lock size={10} /> Locked
                                    </span>
                                  )}
                                </div>
                              </div>
                            </td>
                            <td className="schema-cell-wrap">
                              <div className="field-profile-stack">
                                <span className="mono-chip">{m.inferred_type || fieldDef?.inferred_type || 'string'}</span>
                                <small className="muted">
                                  Unique: <b className="mono">{m.unique_count}</b> · Missing: <b className="mono">{m.missing_count}</b>
                                </small>
                                {fieldDef?.detected_timestamp_format && (
                                  <small className="mono muted">Fmt: {fieldDef.detected_timestamp_format}</small>
                                )}
                              </div>
                            </td>
                            <td className="schema-cell-wrap">
                              <div className="sample-values-list">
                                {(m.sample_values || []).slice(0, 5).map((val, idx) => (
                                  <code key={idx} className="sample-chip" title={String(val)}>
                                    {String(val).slice(0, 36)}
                                  </code>
                                ))}
                                {(!m.sample_values || m.sample_values.length === 0) && (
                                  <span className="muted small">No non-null samples</span>
                                )}
                              </div>
                            </td>
                            <td className="schema-cell-wrap">
                              {!isEditing ? (
                                <div className="mapping-target-stack">
                                  <div className="mapping-target-line">
                                    {m.canonical_field ? (
                                      <b className="mono canonical-target">{m.canonical_field}</b>
                                    ) : m.suggested_canonical_field ? (
                                      <span className="mono muted">Suggested: {m.suggested_canonical_field}</span>
                                    ) : (
                                      <span className="muted">Unmapped (raw attribute)</span>
                                    )}
                                    {m.entity_type_code && (
                                      <span className="type-badge">{m.entity_type_code}</span>
                                    )}
                                    {m.confidence > 0 && (
                                      <span className={`confidence-badge confidence-${tone}`}>
                                        {confPct}%
                                      </span>
                                    )}
                                  </div>
                                  {m.match_method && (
                                    <small className="muted">
                                      Method: {m.match_method}
                                      {m.match_reasons?.length ? ` · ${m.match_reasons.join(', ')}` : ''}
                                    </small>
                                  )}
                                  {m.is_ambiguous && (
                                    <div className="ambiguity-box">
                                      <AlertTriangle size={13} />
                                      <div>
                                        <b>Ambiguous — confirmation required</b>
                                        {m.ambiguity_reason && <small>{m.ambiguity_reason}</small>}
                                        {m.candidate_mappings?.length > 0 && (
                                          <div className="candidate-chips">
                                            {m.candidate_mappings.map((cand) => (
                                              <button
                                                key={cand.canonical_field}
                                                type="button"
                                                className="candidate-chip-btn"
                                                disabled={updateMappingsMutation.isPending}
                                                onClick={() =>
                                                  updateMappingsMutation.mutate({
                                                    mappings: [
                                                      {
                                                        mapping_id: m.id,
                                                        action: 'OVERRIDE',
                                                        canonical_field: cand.canonical_field,
                                                        entity_type_code: cand.entity_type_code || null,
                                                      },
                                                    ],
                                                    remap: true,
                                                  })
                                                }
                                              >
                                                {cand.canonical_field}
                                                {typeof cand.confidence === 'number'
                                                  ? ` (${Math.round(cand.confidence * 100)}%)`
                                                  : typeof cand.score === 'number'
                                                    ? ` (${Math.round(cand.score * 100)}%)`
                                                    : ''}
                                              </button>
                                            ))}
                                          </div>
                                        )}
                                      </div>
                                    </div>
                                  )}
                                  {m.notes && <small className="muted">Note: {m.notes}</small>}
                                </div>
                              ) : (
                                <div className="mapping-override-editor">
                                  <label>
                                    <small>Canonical field</small>
                                    <input
                                      list="canonical-fields-datalist"
                                      aria-label={`Canonical field for ${m.source_field_name}`}
                                      value={overrideCanonical}
                                      onChange={(e) => {
                                        const val = e.target.value
                                        setOverrideCanonical(val)
                                        const found = canonicalOptions.find((c) => c.canonical_name === val.toUpperCase())
                                        if (found?.entity_type) setOverrideEntityType(found.entity_type)
                                      }}
                                      placeholder="e.g. SOURCE_IP, CALLER, TRANSACTION_ID"
                                    />
                                  </label>
                                  <label>
                                    <small>Entity type (optional)</small>
                                    <select
                                      aria-label={`Entity type for ${m.source_field_name}`}
                                      value={overrideEntityType}
                                      onChange={(e) => setOverrideEntityType(e.target.value)}
                                    >
                                      <option value="">Auto / Event property</option>
                                      {entityTypeOptions.map((et) => (
                                        <option key={et.code} value={et.code}>
                                          {et.code} ({et.category})
                                        </option>
                                      ))}
                                    </select>
                                  </label>
                                  <label>
                                    <small>Reviewer note</small>
                                    <input
                                      value={overrideNotes}
                                      onChange={(e) => setOverrideNotes(e.target.value)}
                                      placeholder="Optional justification…"
                                    />
                                  </label>
                                  <div className="override-editor-actions">
                                    <button
                                      type="button"
                                      className="button button-primary button-sm"
                                      disabled={!overrideCanonical.trim() || updateMappingsMutation.isPending}
                                      onClick={() => submitOverride(m)}
                                    >
                                      <Check size={13} /> Save override
                                    </button>
                                    <button
                                      type="button"
                                      className="button button-quiet button-sm"
                                      onClick={() => setEditingMappingId(null)}
                                    >
                                      Cancel
                                    </button>
                                  </div>
                                </div>
                              )}
                            </td>
                            <td>
                              <StatusPill value={m.status} />
                            </td>
                            <td>
                              <div className="action-cell">
                                {(m.suggested_canonical_field || m.canonical_field) &&
                                  !['APPROVED', 'CONFIRMED'].includes(m.status) && (
                                    <button
                                      type="button"
                                      className="button button-secondary button-sm"
                                      title="Approve suggested mapping"
                                      disabled={updateMappingsMutation.isPending}
                                      onClick={() =>
                                        updateMappingsMutation.mutate({
                                          mappings: [
                                            {
                                              mapping_id: m.id,
                                              action: 'APPROVE',
                                              canonical_field: m.canonical_field || m.suggested_canonical_field,
                                            },
                                          ],
                                          remap: true,
                                        })
                                      }
                                    >
                                      <Check size={13} /> Approve
                                    </button>
                                  )}
                                <button
                                  type="button"
                                  className="button button-secondary button-sm"
                                  title="Override canonical field"
                                  onClick={() => (isEditing ? setEditingMappingId(null) : startEditing(m))}
                                >
                                  Override
                                </button>
                                {m.status !== 'REJECTED' && (
                                  <button
                                    type="button"
                                    className="button button-quiet button-sm"
                                    title="Reject mapping and preserve as raw attribute"
                                    disabled={updateMappingsMutation.isPending}
                                    onClick={() =>
                                      updateMappingsMutation.mutate({
                                        mappings: [{ mapping_id: m.id, action: 'REJECT' }],
                                        remap: true,
                                      })
                                    }
                                  >
                                    Reject
                                  </button>
                                )}
                                {m.is_locked && (
                                  <button
                                    type="button"
                                    className="icon-button table-icon"
                                    title="Reset mapping decision"
                                    aria-label={`Reset ${m.source_field_name}`}
                                    disabled={updateMappingsMutation.isPending}
                                    onClick={() =>
                                      updateMappingsMutation.mutate({
                                        mappings: [{ mapping_id: m.id, action: 'RESET' }],
                                        remap: true,
                                      })
                                    }
                                  >
                                    <RotateCcw size={13} />
                                  </button>
                                )}
                              </div>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                  <datalist id="canonical-fields-datalist">
                    {canonicalOptions.map((c) => (
                      <option key={c.canonical_name} value={c.canonical_name}>
                        {c.category} — {c.description}
                      </option>
                    ))}
                  </datalist>
                </div>
              )}
            </Card>
          )}

          {activeTab === 'unknown' && (
            <Card className="table-card">
              <div className="table-toolbar">
                <div className="table-toolbar-title">
                  <b>Unknown &amp; unmapped field inspection</b>
                  <span>Preserved verbatim in chunk raw records, EntityAttribute, and InvestigationEvent unknown_fields</span>
                </div>
              </div>
              {!unknownMappings.length ? (
                <EmptyBlock
                  title="No unknown or unmapped fields"
                  description="All discovered fields in this evidence file have canonical field assignments."
                />
              ) : (
                <div className="table-scroll">
                  <table>
                    <thead>
                      <tr>
                        <th>Field name</th>
                        <th>Path</th>
                        <th>Inferred type</th>
                        <th>Unique / Missing</th>
                        <th>Sample values</th>
                        <th>Preservation status</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {unknownMappings.map((m) => (
                        <tr key={m.id}>
                          <td className="mono"><b>{m.source_field_name}</b></td>
                          <td className="mono muted">{m.source_field_path}</td>
                          <td><span className="mono-chip">{m.inferred_type || 'string'}</span></td>
                          <td className="mono">{m.unique_count} / {m.missing_count}</td>
                          <td className="schema-cell-wrap">
                            <div className="sample-values-list">
                              {(m.sample_values || []).slice(0, 5).map((val, idx) => (
                                <code key={idx} className="sample-chip">{String(val).slice(0, 36)}</code>
                              ))}
                            </div>
                          </td>
                          <td>
                            <span className="status-pill status-exact">Searchable raw attribute</span>
                          </td>
                          <td>
                            <button
                              type="button"
                              className="button button-secondary button-sm"
                              onClick={() => {
                                setActiveTab('mappings')
                                startEditing(m)
                              }}
                            >
                              Map field
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          )}

          {activeTab === 'preview' && schema && (
            <div className="schema-preview-stack">
              <Card>
                <SectionHeading
                  title="Original evidence preview"
                  subtitle="Original uploaded evidence is never mutated during schema discovery or field remapping."
                  action={
                    <button
                      type="button"
                      className="button button-secondary button-sm"
                      onClick={() => void downloadEvidence(caseId, schema.evidence_id, schema.evidence_filename)}
                    >
                      <ArrowDownToLine size={14} /> Download original
                    </button>
                  }
                />
                {previewQuery.isLoading ? (
                  <LoadingBlock label="Loading original evidence preview…" />
                ) : previewQuery.isError ? (
                  <ErrorBlock error={previewQuery.error} retry={() => void previewQuery.refetch()} />
                ) : previewQuery.data ? (
                  <div className="preview-container">
                    <div className="preview-meta-row">
                      <span><ShieldCheck size={14} /> File: <b>{previewQuery.data.original_filename}</b></span>
                      <span>Size: {formatBytes(previewQuery.data.byte_size)}</span>
                      {previewQuery.data.encoding && <span>Encoding: <code>{previewQuery.data.encoding}</code></span>}
                      {previewQuery.data.truncated && <span className="type-badge">Preview truncated</span>}
                    </div>
                    {previewQuery.data.preview_type === 'image' && imagePreviewUrl && (
                      <div className="image-preview-frame">
                        <img src={imagePreviewUrl} alt={previewQuery.data.original_filename} />
                      </div>
                    )}
                    {previewQuery.data.preview_type === 'table' && previewQuery.data.headers && (
                      <div className="table-scroll">
                        <table>
                          <thead>
                            <tr>
                              {previewQuery.data.headers.map((h, i) => (
                                <th key={`${h}-${i}`}>{h}</th>
                              ))}
                            </tr>
                          </thead>
                          <tbody>
                            {(previewQuery.data.rows ?? []).slice(0, 20).map((row, rIdx) => (
                              <tr key={rIdx}>
                                {row.map((cell, cIdx) => (
                                  <td key={cIdx} className="mono">{cell ?? '—'}</td>
                                ))}
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                    {(previewQuery.data.preview_type === 'text' || previewQuery.data.preview_type === 'pdf') && (
                      <pre className="json-preview-pre">{previewQuery.data.text_preview || 'No text preview available.'}</pre>
                    )}
                  </div>
                ) : null}
              </Card>

              {schema.sample_records?.length > 0 && (
                <Card>
                  <SectionHeading
                    title="Discovered sample records"
                    subtitle={`Up to ${schema.sample_records.length} normalized source record(s) from schema discovery`}
                  />
                  <pre className="json-preview-pre">{JSON.stringify(schema.sample_records, null, 2)}</pre>
                </Card>
              )}

              {contentQuery.data && contentQuery.data.chunks.length > 0 && (
                <Card className="viewer-doc-card">
                  <SectionHeading
                    title="Parsed source chunks & raw records"
                    subtitle={`${contentQuery.data.chunks.length} chunk(s) persisted in EvidenceChunk`}
                  />
                  <div className="source-chunks">
                    {contentQuery.data.chunks.slice(0, 10).map((chunk) => (
                      <article className="source-chunk" key={chunk.id}>
                        <div className="source-chunk-head">
                          <span>{chunk.source_reference}</span>
                          <span>{chunk.chunk_type}</span>
                        </div>
                        <pre>{chunk.text}</pre>
                      </article>
                    ))}
                  </div>
                </Card>
              )}
            </div>
          )}

          {activeTab === 'templates' && (
            <div className="analysis-two-column">
              <Card className="table-card">
                <div className="table-toolbar">
                  <div className="table-toolbar-title">
                    <b>Reusable mapping templates</b>
                    <span>Apply confirmed column mappings to similar exports</span>
                  </div>
                  <label className="check-row">
                    <input
                      type="checkbox"
                      checked={overwriteLocked}
                      onChange={(e) => setOverwriteLocked(e.target.checked)}
                    />
                    Overwrite locked mappings
                  </label>
                </div>
                {templatesQuery.isLoading ? (
                  <LoadingBlock label="Loading mapping templates…" />
                ) : !templatesList.length ? (
                  <EmptyBlock
                    title="No mapping templates yet"
                    description="Confirm field mappings on an evidence file, then save them as a reusable template."
                  />
                ) : (
                  <div className="table-scroll">
                    <table>
                      <thead>
                        <tr>
                          <th>Template</th>
                          <th>Category</th>
                          <th>Fields</th>
                          <th>Scope</th>
                          <th>Uses</th>
                          <th>Action</th>
                        </tr>
                      </thead>
                      <tbody>
                        {templatesList.map((tpl: MappingTemplateRecord) => (
                          <tr key={tpl.id}>
                            <td>
                              <b>{tpl.name}</b>
                              {tpl.description && <small className="entity-subvalue">{tpl.description}</small>}
                            </td>
                            <td><span className="type-badge">{evidenceCategoryLabel(tpl.evidence_category)}</span></td>
                            <td className="mono">{tpl.field_count}</td>
                            <td>{tpl.is_global ? 'Global' : 'Case'}</td>
                            <td className="mono">{tpl.usage_count}</td>
                            <td>
                              <button
                                type="button"
                                className="button button-secondary button-sm"
                                disabled={!activeEvidenceId || applyTemplateMutation.isPending}
                                onClick={() => applyTemplateMutation.mutate(tpl.id)}
                              >
                                <FileCode2 size={13} /> Apply
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Card>

              <Card>
                <SectionHeading
                  title="Save current mapping as template"
                  subtitle="Snapshots mapped & confirmed fields from the active evidence schema."
                />
                <form
                  className="template-create-form"
                  onSubmit={(e) => {
                    e.preventDefault()
                    if (!templateName.trim() || !activeEvidenceId) return
                    createTemplateMutation.mutate()
                  }}
                >
                  <label>
                    Template name <b>*</b>
                    <input
                      required
                      minLength={2}
                      placeholder="e.g. PaySim Transfer Export"
                      value={templateName}
                      onChange={(e) => setTemplateName(e.target.value)}
                    />
                  </label>
                  <label>
                    Description
                    <textarea
                      rows={3}
                      placeholder="Describe source format and expected columns…"
                      value={templateDesc}
                      onChange={(e) => setTemplateDesc(e.target.value)}
                    />
                  </label>
                  <label className="check-row">
                    <input
                      type="checkbox"
                      checked={templateGlobal}
                      onChange={(e) => setTemplateGlobal(e.target.checked)}
                    />
                    Make available globally across cases
                  </label>
                  <button
                    type="submit"
                    className="button button-primary button-full"
                    disabled={!templateName.trim() || !activeEvidenceId || createTemplateMutation.isPending}
                  >
                    <FileSpreadsheet size={15} />
                    {createTemplateMutation.isPending ? 'Saving template…' : 'Save mapping template'}
                  </button>
                </form>
              </Card>
            </div>
          )}

          {schemasList.length > 1 && (
            <Card className="table-card schema-case-overview-card">
              <div className="table-toolbar">
                <div className="table-toolbar-title">
                  <b>All discovered schemas in this case</b>
                  <span>{schemasList.length} files profiled</span>
                </div>
              </div>
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr>
                      <th>Evidence file</th>
                      <th>Category</th>
                      <th>Format / Encoding</th>
                      <th>Fields</th>
                      <th>Mapped</th>
                      <th>Ambiguous</th>
                      <th>Unknown</th>
                      <th>Status</th>
                      <th>Discovered</th>
                    </tr>
                  </thead>
                  <tbody>
                    {schemasList.map((s) => (
                      <tr
                        key={s.id}
                        className={s.evidence_id === activeEvidenceId ? 'row-selected' : ''}
                        onClick={() => {
                          setSelectedEvidenceId(s.evidence_id)
                          if (routeEvidenceId) navigate(`/cases/${caseId}/evidence/${s.evidence_id}/schema`)
                        }}
                      >
                        <td><b>{s.evidence_filename}</b></td>
                        <td><span className="type-badge">{evidenceCategoryLabel(s.evidence_category)}</span></td>
                        <td className="mono">{s.source_format} · {s.detected_encoding || 'utf-8'}</td>
                        <td className="mono">{s.field_count}</td>
                        <td className="mono">{s.mapped_field_count}</td>
                        <td className="mono">{s.ambiguous_field_count}</td>
                        <td className="mono">{s.unmapped_field_count}</td>
                        <td><StatusPill value={s.status} /></td>
                        <td>{formatDate(s.discovered_at, true)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}
        </>
      )}
    </>
  )
}
