import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  AlertTriangle, ArrowDownToLine, ArrowRight, FileCheck2, FilePlus2, FileText, Info,
  Moon, RefreshCw, ShieldCheck, Sun,
} from 'lucide-react'
import { ApiError, api, downloadReportPdf } from '../api'
import { qk } from '../query-keys'
import { formatDate } from '../lib/format'
import { useTheme } from '../lib/theme-context'
import type { EvaluationRecord, MetricDetails, ReportRecord } from '../types'
import {
  Card, EmptyBlock, ErrorBlock, LoadingBlock, PageTitle, SectionHeading, SourceLink, StatusPill,
} from '../components/common'

function reportPdfFilename(report: ReportRecord) {
  const slug = report.title.replace(/[^a-z0-9._-]+/gi, '-').replace(/^-+|-+$/g, '') || 'investigation-report'
  return `${slug}-v${report.version}.pdf`
}

function useReportPdfDownload(caseId: string) {
  const [downloadError, setDownloadError] = useState('')
  const [downloadingId, setDownloadingId] = useState<string | null>(null)
  const downloadPdf = async (report: ReportRecord) => {
    setDownloadError('')
    setDownloadingId(report.id)
    try {
      await downloadReportPdf(caseId, report.id, reportPdfFilename(report))
    } catch (err) {
      setDownloadError(err instanceof ApiError ? err.message : 'The PDF report could not be downloaded.')
    } finally {
      setDownloadingId(null)
    }
  }
  return { downloadError, downloadingId, downloadPdf }
}

export function ReportsPage() {
  const { caseId = '' } = useParams()
  const navigate = useNavigate()
  const client = useQueryClient()
  const query = useQuery({ queryKey: qk.reports(caseId), queryFn: () => api.reports(caseId) })
  const generate = useMutation({
    mutationFn: () => api.createReport(caseId),
    onSuccess: (report) => {
      client.invalidateQueries({ queryKey: qk.reports(caseId) })
      client.invalidateQueries({ queryKey: qk.evaluations(caseId) })
      navigate(`/cases/${caseId}/reports/${report.id}`)
    },
  })
  const { downloadError, downloadingId, downloadPdf } = useReportPdfDownload(caseId)

  return (
    <>
      <PageTitle
        eyebrow="CASE OUTPUTS"
        title="Investigation reports"
        subtitle="Versioned snapshots contain stored evidence, supported relationships, timeline events, findings, and source references."
        action={
          <>
            <Link className="button button-secondary" to={`/cases/${caseId}/evaluation`}>
              Evaluation metrics
            </Link>
            <button
              type="button"
              className="button button-primary"
              onClick={() => generate.mutate()}
              disabled={generate.isPending}
            >
              <FilePlus2 size={16} />
              {generate.isPending ? 'Generating…' : 'Generate report'}
            </button>
          </>
        }
      />
      {(generate.isError || downloadError) && (
        <div className="inline-alert danger">
          {downloadError || (generate.error instanceof ApiError ? generate.error.message : 'The report could not be generated.')}
        </div>
      )}
      <Card className="table-card">
        <SectionHeading title="Saved report versions" />
        {query.isLoading ? (
          <LoadingBlock />
        ) : query.isError ? (
          <ErrorBlock error={query.error} retry={() => void query.refetch()} />
        ) : !query.data?.length ? (
          <EmptyBlock
            title="No report generated"
            description="Generate a report preview from the case records currently stored in CyberTrace AI."
            action={
              <button
                type="button"
                className="button button-primary"
                onClick={() => generate.mutate()}
                disabled={generate.isPending}
              >
                <FilePlus2 size={15} /> Generate first report
              </button>
            }
          />
        ) : (
          <div className="report-list">
            {query.data.map((report) => (
              <article className="report-list-row" key={report.id}>
                <span className="report-file-icon"><FileText size={21} /></span>
                <div className="report-list-copy">
                  <b>{report.title}</b>
                  <small>
                    Version {report.version} · Generated {formatDate(report.generated_at, true)} · {report.generated_by}
                  </small>
                  <p>{report.summary}</p>
                </div>
                <StatusPill value={report.status} />
                <button
                  type="button"
                  className="button button-secondary button-sm"
                  onClick={() => void downloadPdf(report)}
                  disabled={downloadingId === report.id}
                >
                  <ArrowDownToLine size={14} /> {downloadingId === report.id ? 'PDF…' : 'PDF'}
                </button>
                <Link className="button button-secondary button-sm" to={`/cases/${caseId}/reports/${report.id}`}>
                  Open report <ArrowRight size={14} />
                </Link>
              </article>
            ))}
          </div>
        )}
      </Card>
      <Card className="report-note">
        <ShieldCheck size={18} />
        <div>
          <b>Provenance is preserved</b>
          <p>Analytical findings in a report are included only when they resolve to persisted evidence support records. Downloads export as PDF.</p>
        </div>
      </Card>
    </>
  )
}

export function ReportViewerPage() {
  const { caseId = '', reportId = '' } = useParams()
  const query = useQuery({ queryKey: qk.report(caseId, reportId), queryFn: () => api.report(caseId, reportId) })
  const { downloadError, downloadingId, downloadPdf } = useReportPdfDownload(caseId)
  if (query.isLoading) return <LoadingBlock label="Opening report snapshot…" />
  if (query.isError) return <ErrorBlock error={query.error} retry={() => void query.refetch()} />
  if (!query.data) return <LoadingBlock label="Opening report snapshot…" />
  const report = query.data
  const payload = report.payload

  return (
    <>
      <div className="report-viewer-header">
        <div>
          <div className="breadcrumb-mini">
            <Link to={`/cases/${caseId}/reports`}>Reports</Link>
            <span>/</span>
            Version {report.version}
          </div>
          <PageTitle
            eyebrow="REPORT PREVIEW"
            title={report.title}
            subtitle={`Generated ${formatDate(report.generated_at, true)} · ${report.generated_by}`}
          />
        </div>
        <button
          type="button"
          className="button button-secondary"
          onClick={() => void downloadPdf(report)}
          disabled={downloadingId === report.id}
        >
          <ArrowDownToLine size={15} /> {downloadingId === report.id ? 'Downloading PDF…' : 'Download PDF'}
        </button>
      </div>
      {downloadError && <div className="inline-alert danger">{downloadError}</div>}

      <div className="report-document">
        <div className="report-document-cover">
          <span className="report-cover-mark"><FileCheck2 size={26} /></span>
          <div className="report-cover-brand">CYBERTRACE <b>AI</b></div>
          <h2>Investigation Report</h2>
          <p>{payload.case?.case_number} · {payload.case?.title}</p>
          <div className="report-cover-meta">
            <span>Version {report.version}</span>
            <span>Generated {formatDate(report.generated_at)}</span>
            <span>Status {payload.case?.status}</span>
          </div>
        </div>
        <div className="report-document-body">
          <div className="report-summary-banner">
            <b>Snapshot summary</b>
            <p>{report.summary}</p>
            <small>All figures and records below reflect the saved report version. Review source references before relying on a statement.</small>
          </div>
          <ReportSection title="1. Case information">
            <div className="report-facts">
              <div><small>Case number</small><b>{payload.case?.case_number}</b></div>
              <div><small>Title</small><b>{payload.case?.title}</b></div>
              <div><small>Incident type</small><b>{payload.case?.incident_type}</b></div>
              <div><small>Priority and status</small><b>{payload.case?.priority} · {payload.case?.status}</b></div>
              <div><small>Incident time</small><b>{formatDate(payload.case?.occurred_at, true)}</b></div>
            </div>
            <p>{payload.case?.description || 'No description was stored for this case.'}</p>
          </ReportSection>
          <ReportSection title="2. Evidence inventory">
            <div className="table-scroll">
              <table>
                <thead>
                  <tr><th>File</th><th>Status</th><th>Size</th><th>SHA-256</th><th>Processing</th><th>Source</th></tr>
                </thead>
                <tbody>
                  {payload.evidence_inventory.map((item) => (
                    <tr key={item.evidence_id}>
                      <td>{item.filename}</td>
                      <td><StatusPill value={item.status} /></td>
                      <td>{(item.byte_size / 1024).toFixed(1)} KB</td>
                      <td><code>{item.sha256.slice(0, 16)}…</code></td>
                      <td>{item.processing_ms == null ? '—' : `${item.processing_ms} ms`}</td>
                      <td><SourceLink caseId={caseId} evidenceId={item.evidence_id}>View source</SourceLink></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </ReportSection>
          <ReportSection title="3. Processing summary">
            <div className="report-facts">
              <div><small>Total files</small><b>{payload.processing_summary?.total_files}</b></div>
              <div><small>Processed</small><b>{payload.processing_summary?.processed_files}</b></div>
              <div><small>Failed</small><b>{payload.processing_summary?.failed_files}</b></div>
              <div><small>Processing attempts</small><b>{payload.processing_summary?.total_job_attempts}</b></div>
            </div>
          </ReportSection>
          <ReportSection title="4. Key entities">
            {payload.key_entities?.length ? (
              <div className="table-scroll">
                <table>
                  <thead>
                    <tr><th>Entity</th><th>Type</th><th>Occurrences</th><th>Source references</th></tr>
                  </thead>
                  <tbody>
                    {payload.key_entities.map((entity) => (
                      <tr key={entity.entity_id}>
                        <td><Link to={`/cases/${caseId}/entities/${entity.entity_id}`}>{entity.canonical_value}</Link></td>
                        <td>{entity.entity_type}</td>
                        <td>{entity.occurrence_count}</td>
                        <td>
                          <div className="report-citation-list">
                            {entity.evidence_references.slice(0, 4).map((ref, index) => (
                              <SourceLink key={`${ref.evidence_id}-${ref.chunk_id}-${index}`} caseId={caseId} evidenceId={ref.evidence_id} chunkId={ref.chunk_id}>
                                {ref.filename} · {ref.source_reference}
                              </SourceLink>
                            ))}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p>No entities were extracted.</p>
            )}
          </ReportSection>
          <ReportSection title="5. Exact correlations">
            {payload.exact_correlations?.length ? (
              <div className="report-correlation-list">
                {payload.exact_correlations.map((edge) => (
                  <article key={edge.id}>
                    <div><b>{edge.source_entity}</b><span>↔</span><b>{edge.target_entity}</b><StatusPill value="EXACT" /></div>
                    <p>{edge.explanation}</p>
                    <div className="report-citation-list">
                      {edge.supports.map((source) => (
                        <SourceLink key={source.id} caseId={caseId} evidenceId={source.evidence_id} chunkId={source.chunk_id}>
                          {source.filename} · {source.source_reference}
                        </SourceLink>
                      ))}
                    </div>
                  </article>
                ))}
              </div>
            ) : (
              <p>No exact same-record co-occurrences were established.</p>
            )}
          </ReportSection>
          <ReportSection title="6. Inferred correlations">
            {payload.inferred_correlations?.length ? (
              <p>{payload.inferred_correlations.length} inferred correlations are recorded and each is individually labeled.</p>
            ) : (
              <p>No inferred correlations are currently generated by this ruleset.</p>
            )}
          </ReportSection>
          <ReportSection title="7. Timeline">
            {payload.timeline?.length ? (
              <div className="report-timeline-list">
                {payload.timeline.map((event) => (
                  <article key={event.event_id}>
                    <time>{formatDate(event.event_time, true)}</time>
                    <div>
                      <b>{event.title}</b>
                      <p>{event.description}</p>
                      <SourceLink caseId={caseId} evidenceId={event.evidence_id}>
                        {event.evidence_filename} · {event.source_reference}
                      </SourceLink>
                      <small>{event.timestamp_precision} · original timestamp: {event.timestamp_source}</small>
                    </div>
                  </article>
                ))}
              </div>
            ) : (
              <p>No timestamped events were found.</p>
            )}
          </ReportSection>
          <ReportSection title="8. Suspicious findings">
            {payload.findings?.length ? (
              <div className="report-finding-list">
                {payload.findings.map((finding) => (
                  <article key={finding.id}>
                    <div className="finding-title-line">
                      <b>{finding.title}</b>
                      <StatusPill value={finding.severity} />
                      <span>{finding.rule_id}</span>
                    </div>
                    <p>{finding.explanation}</p>
                    <div className="report-citation-list">
                      {finding.supports.map((source) => (
                        <SourceLink key={source.id} caseId={caseId} evidenceId={source.evidence_id} chunkId={source.chunk_id}>
                          {source.filename} · {source.source_reference}
                        </SourceLink>
                      ))}
                    </div>
                  </article>
                ))}
              </div>
            ) : (
              <p>No configured rules produced a finding.</p>
            )}
          </ReportSection>
          <ReportSection title="9. Methodology and limitations">
            <ul className="report-method-list">
              {payload.methodology_and_limitations?.map((item: string) => <li key={item}>{item}</li>)}
            </ul>
          </ReportSection>
          <ReportSection title="10. Source reference appendix">
            <div className="report-source-list">
              {payload.source_reference_appendix?.map((source) => (
                <div key={source.evidence_id}>
                  <SourceLink caseId={caseId} evidenceId={source.evidence_id}>{source.filename}</SourceLink>
                  <code>{source.sha256}</code>
                </div>
              ))}
            </div>
          </ReportSection>
          <ReportSection title="11. Evaluation metrics">
            {payload.evaluation ? (
              <pre className="json-preview">{JSON.stringify(payload.evaluation, null, 2)}</pre>
            ) : (
              <p>No ground-truth evaluation was available when this report was generated.</p>
            )}
          </ReportSection>
          {payload.risk_assessment && (
            <ReportSection title="12. Risk score & VirusTotal malware summary">
              <div className="report-facts">
                <div>
                  <small>Case risk score</small>
                  <b>{payload.risk_assessment.risk_score} / 100 ({payload.risk_assessment.risk_level})</b>
                </div>
                <div>
                  <small>VT malicious files</small>
                  <b>{payload.risk_assessment.virustotal_summary?.malicious_files ?? 0}</b>
                </div>
                <div>
                  <small>VT suspicious files</small>
                  <b>{payload.risk_assessment.virustotal_summary?.suspicious_files ?? 0}</b>
                </div>
                <div>
                  <small>VT checked files</small>
                  <b>{payload.risk_assessment.virustotal_summary?.checked ?? 0}</b>
                </div>
              </div>
              {payload.risk_assessment.factors?.length > 0 && (
                <ul className="report-method-list">
                  {payload.risk_assessment.factors.map((f, idx) => (
                    <li key={idx}>
                      <b>{f.label || f.code}</b>
                      {typeof f.points === 'number' ? ` (+${f.points})` : ''}
                      {f.detail ? ` — ${f.detail}` : ''}
                    </li>
                  ))}
                </ul>
              )}
            </ReportSection>
          )}
        </div>
      </div>
    </>
  )
}

function ReportSection({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="report-section">
      <h3>{title}</h3>
      <div>{children}</div>
    </section>
  )
}

export type MetricDefinition = {
  key: keyof EvaluationRecord
  parameterGroup: string
  label: string
  percent: boolean
  isPct?: boolean
  numerator: string[] | null
  denominator: string[] | null
  description: string
}

const metricDefinitions: MetricDefinition[] = [
  {
    key: 'entity_precision',
    parameterGroup: '1. Entity Extraction Quality',
    label: 'Entity precision',
    percent: true,
    numerator: ['entities', 'true_positives'],
    denominator: ['entities', 'precision_denominator'],
    description: 'Correct predicted entities / all predicted entities.',
  },
  {
    key: 'entity_recall',
    parameterGroup: '1. Entity Extraction Quality',
    label: 'Entity recall',
    percent: true,
    numerator: ['entities', 'true_positives'],
    denominator: ['entities', 'recall_denominator'],
    description: 'Correct predicted entities / all expected entities.',
  },
  {
    key: 'entity_f1',
    parameterGroup: '1. Entity Extraction Quality',
    label: 'Entity F1 score',
    percent: true,
    numerator: null,
    denominator: null,
    description: 'Harmonic mean of entity precision and recall.',
  },
  {
    key: 'relationship_accuracy',
    parameterGroup: '2. Relationship Accuracy',
    label: 'Relationship identification accuracy',
    percent: true,
    numerator: ['relationships', 'correct_expected'],
    denominator: ['relationships', 'expected_denominator'],
    description: 'Correct expected edges / all expected ground-truth edges.',
  },
  {
    key: 'timeline_ordering_accuracy',
    parameterGroup: '3. Timeline Ordering',
    label: 'Timeline ordering accuracy',
    percent: true,
    numerator: ['timeline', 'correct_pairs'],
    denominator: ['timeline', 'comparable_pairs'],
    description: 'Correctly ordered comparable event pairs / all comparable pairs; ties are ignored.',
  },
  {
    key: 'avg_processing_ms',
    parameterGroup: '4. Processing Speed',
    label: 'Average processing time / file',
    percent: false,
    numerator: ['processing', 'total_processing_ms'],
    denominator: ['processing', 'processed_files'],
    description: 'Mean parser time per completed evidence file; queue wait is excluded.',
  },
  {
    key: 'evidence_retrieval_pct',
    parameterGroup: '5. Evidence Retrieval',
    label: 'Evidence retrieval %',
    percent: false,
    isPct: true,
    numerator: ['retrieval', 'relevant_retrieved'],
    denominator: ['retrieval', 'relevant_total'],
    description: 'Relevant evidence files returned by literal search / all relevant evidence files.',
  },
  {
    key: 'report_traceability_pct',
    parameterGroup: '6. Report Traceability',
    label: 'Report traceability %',
    percent: false,
    isPct: true,
    numerator: ['report_traceability', 'traceable_findings'],
    denominator: ['report_traceability', 'report_findings'],
    description: 'Report findings with a valid persisted evidence reference / report findings.',
  },
]

function valueAt(object: MetricDetails, path: string[] | null): number | null {
  if (!path) return null
  let current: unknown = object
  for (const key of path) {
    if (typeof current !== 'object' || current === null || !(key in current)) return null
    current = (current as Record<string, unknown>)[key]
  }
  return typeof current === 'number' ? current : null
}

function EvaluationMetric({ run, definition }: { run: EvaluationRecord; definition: MetricDefinition }) {
  const value = run[definition.key as keyof EvaluationRecord] as number | null
  const numerator = valueAt(run.details, definition.numerator)
  const denominator = valueAt(run.details, definition.denominator)
  const rendered =
    value == null
      ? 'N/A'
      : definition.percent
        ? `${(value * 100).toFixed(1)}%`
        : definition.isPct
          ? `${value.toFixed(1)}%`
          : `${value.toFixed(1)} ms`
  const counts =
    numerator == null || denominator == null
      ? definition.key === 'entity_f1' && run.details.entities
        ? `TP ${run.details.entities.true_positives} · FP ${run.details.entities.false_positives} · FN ${run.details.entities.false_negatives}`
        : 'Denominator unavailable'
      : `${numerator} / ${denominator}`

  return (
    <div className="eval-metric-card">
      <div className="eval-group-tag">{definition.parameterGroup}</div>
      <div className="eval-metric-head">
        <span>{definition.label}</span>
        <button
          type="button"
          className="help-icon"
          title={definition.description}
          aria-label={`${definition.label}: ${definition.description}`}
        >
          <Info size={14} />
        </button>
      </div>
      <strong>{rendered}</strong>
      <small>{counts}</small>
      <p>{definition.description}</p>
    </div>
  )
}

export function EvaluationPage() {
  const { caseId = '' } = useParams()
  const client = useQueryClient()
  const query = useQuery({ queryKey: qk.evaluations(caseId), queryFn: () => api.evaluations(caseId) })
  const run = useMutation({
    mutationFn: () => api.runEvaluation(caseId),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: qk.evaluations(caseId) })
      client.invalidateQueries({ queryKey: qk.reports(caseId) })
    },
  })

  const runs = query.data ?? []
  const latest = runs[0]
  const unmatchedEvents = latest?.details.timeline?.unmatched_ground_truth_events ?? []

  return (
    <>
      <PageTitle
        eyebrow="QUALITY MEASUREMENT"
        title="Evaluation dashboard"
        subtitle="All 6 efficiency parameters are computed against a separate, versioned ground-truth dataset; absent denominators remain N/A."
        action={
          <button
            type="button"
            className="button button-primary"
            onClick={() => run.mutate()}
            disabled={run.isPending}
          >
            <RefreshCw size={15} />
            {run.isPending ? 'Evaluating…' : 'Run evaluation'}
          </button>
        }
      />

      {run.isError && (
        <div className="inline-alert danger" role="alert">
          {run.error instanceof ApiError ? run.error.message : 'Evaluation could not be completed.'}
          {run.error instanceof ApiError &&
            run.error.code === 'GROUND_TRUTH_NOT_FOUND' &&
            ' Add a matching dataset under data/ground_truth before running evaluation.'}
        </div>
      )}

      {query.isLoading ? (
        <LoadingBlock />
      ) : query.isError ? (
        <ErrorBlock error={query.error} retry={() => void query.refetch()} />
      ) : !latest ? (
        <Card>
          <EmptyBlock
            title="No evaluation has been run"
            description="Load a separate ground-truth dataset, then run evaluation. No sample percentages are shown here."
            action={
              <button
                type="button"
                className="button button-primary"
                onClick={() => run.mutate()}
                disabled={run.isPending}
              >
                <RefreshCw size={15} /> Run evaluation
              </button>
            }
          />
        </Card>
      ) : (
        <>
          <div className="evaluation-meta">
            <span><ShieldCheck size={15} /> Ground-truth version <b>{latest.ground_truth_version}</b></span>
            <span>Computed {formatDate(latest.created_at, true)}</span>
          </div>

          <div className="evaluation-grid">
            {metricDefinitions.map((definition) => (
              <EvaluationMetric key={definition.key} run={latest} definition={definition} />
            ))}
          </div>

          {unmatchedEvents.length > 0 && (
            <div className="inline-alert warning">
              <AlertTriangle size={16} />
              <span>
                <strong>Unmatched ground-truth timeline events ({unmatchedEvents.length}):</strong>{' '}
                {unmatchedEvents.join(', ')}
              </span>
            </div>
          )}

          <Card className="method-card">
            <SectionHeading title="Metric methodology & honest limitations" />
            <div className="method-grid">
              {Object.entries(latest.details.methodology || {}).map(([key, value]) => (
                <div key={key}>
                  <b>{key.replaceAll('_', ' ')}</b>
                  <p>{String(value)}</p>
                </div>
              ))}
            </div>
            <p className="muted small">
              Ground truth is isolated under data/ground_truth and never read by parsing, graph, search, findings, or report generation. Absent denominators remain N/A rather than fabricated.
            </p>
          </Card>

          <Card className="table-card">
            <SectionHeading title="Evaluation history" />
            {runs.map((item) => (
              <div className="evaluation-history-row" key={item.id}>
                <div>
                  <b>{item.ground_truth_version}</b>
                  <small>{formatDate(item.created_at, true)} · {item.id.slice(0, 12)}</small>
                </div>
                <span>Entity F1: {item.entity_f1 == null ? 'N/A' : `${(item.entity_f1 * 100).toFixed(1)}%`}</span>
                <span>Rel accuracy: {item.relationship_accuracy == null ? 'N/A' : `${(item.relationship_accuracy * 100).toFixed(1)}%`}</span>
                <span>Timeline: {item.timeline_ordering_accuracy == null ? 'N/A' : `${(item.timeline_ordering_accuracy * 100).toFixed(1)}%`}</span>
                <span>Traceability: {item.report_traceability_pct == null ? 'N/A' : `${item.report_traceability_pct.toFixed(1)}%`}</span>
                <StatusPill value="COMPLETED" />
              </div>
            ))}
          </Card>
        </>
      )}
    </>
  )
}

export function SettingsPage() {
  const { theme, setTheme } = useTheme()
  const signOut = () => {
    window.localStorage.removeItem('cybertrace.access-token')
    window.location.assign('/login')
  }
  const user = window.localStorage.getItem('cybertrace.access-token') ? 'Investigator session' : 'Signed out'

  return (
    <>
      <PageTitle
        eyebrow="PREFERENCES"
        title="Settings"
        subtitle="Manage appearance, local session, and workspace safety boundaries."
      />
      <div className="settings-grid">
        <Card>
          <SectionHeading title="Appearance" subtitle="Persisted in browser localStorage" />
          <div className="theme-option-grid">
            <button
              type="button"
              className={`theme-choice-card ${theme === 'light' ? 'active' : ''}`}
              onClick={() => setTheme('light')}
            >
              <Sun size={18} />
              <div>
                <b>Light mode</b>
                <small>High-contrast daylight investigation surface</small>
              </div>
            </button>
            <button
              type="button"
              className={`theme-choice-card ${theme === 'dark' ? 'active' : ''}`}
              onClick={() => setTheme('dark')}
            >
              <Moon size={18} />
              <div>
                <b>Dark mode</b>
                <small>Low-glare slate theme for extended analysis</small>
              </div>
            </button>
          </div>
        </Card>

        <Card>
          <SectionHeading title="Account session" />
          <div className="settings-account">
            <span className="avatar avatar-large">IN</span>
            <div>
              <b>Investigator</b>
              <small>{user}</small>
            </div>
          </div>
          <p className="muted">
            This demo uses a single environment-configured investigator account. Sessions expire after eight hours.
          </p>
          <button type="button" className="button button-secondary" onClick={signOut}>
            Sign out
          </button>
        </Card>

        <Card>
          <SectionHeading title="Evidence handling & guarantees" />
          <div className="settings-facts">
            <div><ShieldCheck size={16} /><span>Uploads are stored outside the public web directory under generated names.</span></div>
            <div><ShieldCheck size={16} /><span>Evidence is never executed, and discovered URLs are never fetched.</span></div>
            <div><ShieldCheck size={16} /><span>SHA-256 is calculated when a file is accepted.</span></div>
            <div><Info size={16} /><span>No generative AI or cross-case correlation is active.</span></div>
          </div>
        </Card>
      </div>
    </>
  )
}
