import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import {
  Activity, ArrowRight, ArrowUpRight, BriefcaseBusiness, CheckCircle2, Clock3,
  Database, FilePlus2, Info, RefreshCw, Search, ShieldAlert, ShieldCheck, Sparkles, UploadCloud, UsersRound,
} from 'lucide-react'
import { z } from 'zod'
import { zodResolver } from '@hookform/resolvers/zod'
import { useForm } from 'react-hook-form'
import { ApiError, api } from '../api'
import { qk } from '../query-keys'
import { formatDate } from '../lib/format'
import { CaseBreakdownChart, SystemReadinessPanel } from '../components/DashboardCharts'
import { SplitPane } from '../components/SplitPane'
import {
  Card, EmptyBlock, ErrorBlock, LoadingBlock, Metric, PageTitle, SectionHeading, StatusPill,
} from '../components/common'

export function DashboardPage() {
  const dashboard = useQuery({ queryKey: qk.dashboard, queryFn: api.dashboard })
  const casesQuery = useQuery({
    queryKey: qk.cases({ page: 1, page_size: 20 }),
    queryFn: () => api.cases({ page: 1, page_size: 20 }),
  })
  const health = useQuery({
    queryKey: qk.health,
    queryFn: api.healthReady,
    retry: 1,
    refetchInterval: 30_000,
    staleTime: 10_000,
  })

  if (dashboard.isLoading) return <LoadingBlock label="Loading investigation overview…" />
  if (dashboard.isError) return <ErrorBlock error={dashboard.error} retry={() => void dashboard.refetch()} />
  if (!dashboard.data) return <LoadingBlock label="Loading investigation overview…" />

  const data = dashboard.data
  const chartCases = casesQuery.data ?? data.recent_cases
  const firstCase = data.recent_cases[0]

  return (
    <>
      <PageTitle
        eyebrow="INVESTIGATION OVERVIEW"
        title="Dashboard"
        subtitle="Live operational view across authorized cases, deterministic extraction, and evidence processing."
        action={
          <>
            {firstCase && (
              <Link className="button button-secondary" to={`/cases/${firstCase.id}`}>
                Open active case <ArrowUpRight size={15} />
              </Link>
            )}
            <Link className="button button-primary" to="/cases/new">
              <FilePlus2 size={16} /> New case
            </Link>
          </>
        }
      />

      <div className="inline-alert info">
        <Info size={16} />
        <span>
          <strong>Honest limitations:</strong> Extraction is deterministic and case-scoped. Findings are investigative leads requiring human review — not conclusions of guilt. No generative AI or cross-case correlation is active.
        </span>
      </div>

      <div className="metric-grid metric-grid-six">
        <Metric label="Active cases" value={data.active_cases} icon={<BriefcaseBusiness size={17} />} />
        <Metric label="Evidence files" value={data.total_evidence} icon={<Database size={17} />} />
        <Metric
          label="Processed files"
          value={data.processed_evidence}
          note={data.total_evidence ? `${Math.round((data.processed_evidence / data.total_evidence) * 100)}% complete` : 'No files yet'}
          icon={<CheckCircle2 size={17} />}
        />
        <Metric label="Entities extracted" value={data.entities_extracted} icon={<UsersRound size={17} />} />
        <Metric label="Open high severity" value={data.open_high_severity_findings} icon={<ShieldAlert size={17} />} />
        <Metric label="Relationships" value={data.total_relationships} note={`${data.timeline_events} timeline events`} icon={<Activity size={17} />} />
      </div>

      <div className="dashboard-grid dashboard-charts-row">
        <Card>
          <SectionHeading
            title="Case evidence & entity breakdown"
            subtitle="Live totals per case from /api/v1/cases"
            action={<Link className="text-action" to="/cases">Investigations <ArrowRight size={14} /></Link>}
          />
          <CaseBreakdownChart cases={chartCases} />
        </Card>
        <Card>
          <SectionHeading title="System readiness" subtitle="Live backend & pipeline state" />
          <SystemReadinessPanel
            dashboard={data}
            health={health.data}
            healthLoading={health.isLoading}
            healthError={health.isError}
          />
        </Card>
      </div>

      <div className="dashboard-grid">
        <Card className="table-card">
          <SectionHeading
            title="Recent investigations"
            action={<Link className="text-action" to="/cases">All cases <ArrowRight size={14} /></Link>}
          />
          {data.recent_cases.length === 0 ? (
            <EmptyBlock
              title="No investigations yet"
              description="Create a case to start collecting and reviewing evidence."
              action={<Link to="/cases/new" className="button button-primary">Create case</Link>}
            />
          ) : (
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Case</th>
                    <th>Type</th>
                    <th>Status</th>
                    <th>Risk</th>
                    <th>Evidence</th>
                    <th>Entities</th>
                    <th>Updated</th>
                  </tr>
                </thead>
                <tbody>
                  {data.recent_cases.map((item) => (
                    <tr key={item.id}>
                      <td>
                        <Link className="case-row-link" to={`/cases/${item.id}`}>
                          <b>{item.case_number}</b>
                          <span>{item.title}</span>
                        </Link>
                      </td>
                      <td>{item.incident_type}</td>
                      <td><StatusPill value={item.status} /></td>
                      <td>
                        <span className={`risk-pill risk-${(item.risk_level || 'LOW').toLowerCase()}`}>
                          {item.risk_score ?? 0} · {item.risk_level || 'LOW'}
                        </span>
                      </td>
                      <td className="mono">{item.evidence_count}</td>
                      <td className="mono">{item.entity_count}</td>
                      <td>{formatDate(item.updated_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>

        <Card className="activity-card">
          <SectionHeading
            title="Processing activity"
            action={<Link className="text-action" to={firstCase ? `/cases/${firstCase.id}/processing` : '/cases'}>Monitor <ArrowRight size={14} /></Link>}
          />
          {data.recent_activity.length === 0 ? (
            <EmptyBlock title="No recent processing" description="Evidence processing updates will appear here." />
          ) : (
            <div className="activity-list">
              {data.recent_activity.map((item) => (
                <Link className="activity-row" key={item.job_id} to={`/cases/${item.case_id}/processing`}>
                  <span className={`activity-icon activity-${item.status.toLowerCase()}`}>
                    <Activity size={15} />
                  </span>
                  <span className="activity-copy">
                    <b>{item.filename}</b>
                    <small>{item.status.toLowerCase()} · {item.completed_at ? formatDate(item.completed_at, true) : 'waiting for worker'}</small>
                  </span>
                  <ArrowRight size={14} />
                </Link>
              ))}
            </div>
          )}
          <div className="dashboard-note">
            <Clock3 size={15} /> Processing times exclude queue wait.
          </div>
        </Card>
      </div>
    </>
  )
}

export function CaseListPage() {
  const [params, setParams] = useSearchParams()
  const search = params.get('search') || ''
  const status = params.get('status') || ''
  const priority = params.get('priority') || ''
  const [text, setText] = useState(search)
  const query = useQuery({
    queryKey: qk.cases({ search, status, priority }),
    queryFn: () => api.cases({ search, status, priority, page: 1, page_size: 100 }),
  })

  return (
    <>
      <PageTitle
        eyebrow="CASE MANAGEMENT"
        title="Investigations"
        subtitle="Manage casework and open the evidence workspace."
        action={<Link className="button button-primary" to="/cases/new"><FilePlus2 size={16} /> New case</Link>}
      />
      <Card className="table-card">
        <div className="table-toolbar">
          <div className="table-toolbar-title">
            <b>All cases</b>
            <span>{query.data?.length ?? '—'} investigations</span>
          </div>
          <div className="filters-row">
            <form
              className="search-field"
              onSubmit={(event) => {
                event.preventDefault()
                setParams((previous) => {
                  if (text) previous.set('search', text)
                  else previous.delete('search')
                  return previous
                })
              }}
            >
              <Search size={16} />
              <input
                aria-label="Search investigations"
                placeholder="Search cases…"
                value={text}
                onChange={(event) => setText(event.target.value)}
              />
            </form>
            <select
              aria-label="Filter by status"
              value={status}
              onChange={(event) => {
                setParams((previous) => {
                  if (event.target.value) previous.set('status', event.target.value)
                  else previous.delete('status')
                  return previous
                })
              }}
            >
              <option value="">All statuses</option>
              <option value="OPEN">Open</option>
              <option value="PROCESSING">Processing</option>
              <option value="REVIEW">In review</option>
              <option value="CLOSED">Closed</option>
            </select>
            <select
              aria-label="Filter by priority"
              value={priority}
              onChange={(event) => {
                setParams((previous) => {
                  if (event.target.value) previous.set('priority', event.target.value)
                  else previous.delete('priority')
                  return previous
                })
              }}
            >
              <option value="">All priorities</option>
              <option value="CRITICAL">Critical</option>
              <option value="HIGH">High</option>
              <option value="MEDIUM">Medium</option>
              <option value="LOW">Low</option>
            </select>
          </div>
        </div>
        {query.isLoading ? (
          <LoadingBlock />
        ) : query.isError ? (
          <ErrorBlock error={query.error} retry={() => void query.refetch()} />
        ) : !query.data?.length ? (
          <EmptyBlock
            title="No investigations found"
            description={search ? 'Try a different search, or create a new case.' : 'Create a case to start an investigation.'}
            action={<Link to="/cases/new" className="button button-primary">Create case</Link>}
          />
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Case number</th>
                  <th>Title</th>
                  <th>Type</th>
                  <th>Status</th>
                  <th>Priority</th>
                  <th>Risk</th>
                  <th>Evidence</th>
                  <th>Entities</th>
                  <th>Findings</th>
                  <th>Updated</th>
                  <th>Investigator</th>
                </tr>
              </thead>
              <tbody>
                {query.data.map((item) => (
                  <tr key={item.id}>
                    <td><Link to={`/cases/${item.id}`} className="case-number-link mono">{item.case_number}</Link></td>
                    <td><Link className="table-primary-link" to={`/cases/${item.id}`}>{item.title}</Link></td>
                    <td>{item.incident_type}</td>
                    <td><StatusPill value={item.status} /></td>
                    <td><span className={`priority-text priority-${item.priority.toLowerCase()}`}>{item.priority}</span></td>
                    <td>
                      <span className={`risk-pill risk-${(item.risk_level || 'LOW').toLowerCase()}`}>
                        {item.risk_score ?? 0} · {item.risk_level || 'LOW'}
                      </span>
                    </td>
                    <td className="mono">{item.evidence_count}</td>
                    <td className="mono">{item.entity_count}</td>
                    <td className="mono">{item.finding_count}</td>
                    <td>{formatDate(item.updated_at)}</td>
                    <td>{item.investigator}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  )
}

const createSchema = z.object({
  title: z.string().trim().min(3, 'Enter a case title.').max(240),
  incident_type: z.string().trim().min(2, 'Enter an incident type.'),
  priority: z.enum(['LOW', 'MEDIUM', 'HIGH', 'CRITICAL']),
  description: z.string().max(12000),
  occurred_at: z.string(),
})
type CreateValues = z.infer<typeof createSchema>

export function CreateCasePage() {
  const navigate = useNavigate()
  const client = useQueryClient()
  const [serverError, setServerError] = useState('')
  const { register, handleSubmit, formState: { errors } } = useForm<CreateValues>({
    resolver: zodResolver(createSchema),
    defaultValues: { title: '', incident_type: 'Financial Fraud', priority: 'MEDIUM', description: '', occurred_at: '' },
  })
  const mutation = useMutation({
    mutationFn: api.createCase,
    onSuccess: (created) => {
      client.invalidateQueries({ queryKey: ['cases'] })
      client.invalidateQueries({ queryKey: qk.dashboard })
      navigate(`/cases/${created.id}`)
    },
    onError: (error) => setServerError(error instanceof ApiError ? error.message : 'The case could not be created.'),
  })
  const onSubmit = handleSubmit((values) => {
    setServerError('')
    const { occurred_at, ...rest } = values
    mutation.mutate({ ...rest, occurred_at: occurred_at ? new Date(occurred_at).toISOString() : null })
  })

  return (
    <>
      <PageTitle
        eyebrow="CASE MANAGEMENT"
        title="Create new case"
        subtitle="Add the core investigation details. Evidence can be uploaded after the case is created."
      />
      <Card className="form-card">
        <div className="form-steps">
          <span className="step active"><i>1</i> Case details</span>
          <span className="step-divider" />
          <span className="step"><i>2</i> Add evidence</span>
          <span className="step-divider" />
          <span className="step"><i>3</i> Review findings</span>
        </div>
        {serverError && <div className="inline-alert danger" role="alert">{serverError}</div>}
        <form className="case-form" onSubmit={onSubmit} noValidate>
          <label className="field-wide">
            Case title <b>*</b>
            <input placeholder="e.g. Online shopping payment fraud" {...register('title')} aria-invalid={Boolean(errors.title)} />
            {errors.title && <small className="field-error">{errors.title.message}</small>}
          </label>
          <label>
            Incident type <b>*</b>
            <select {...register('incident_type')}>
              <option>Financial Fraud</option>
              <option>Phishing</option>
              <option>Account Takeover</option>
              <option>Data Breach</option>
              <option>Identity Theft</option>
              <option>Other</option>
            </select>
            {errors.incident_type && <small className="field-error">{errors.incident_type.message}</small>}
          </label>
          <label>
            Priority
            <select {...register('priority')}>
              <option value="LOW">Low</option>
              <option value="MEDIUM">Medium</option>
              <option value="HIGH">High</option>
              <option value="CRITICAL">Critical</option>
            </select>
          </label>
          <label>
            Incident date and time
            <input type="datetime-local" {...register('occurred_at')} />
          </label>
          <label>
            Assigned investigator
            <input value="Signed-in investigator" readOnly />
          </label>
          <label className="field-wide">
            Description
            <textarea rows={4} placeholder="Add a brief incident summary…" {...register('description')} />
          </label>
          <div className="form-footer field-wide">
            <Link className="button button-secondary" to="/cases">Cancel</Link>
            <button className="button button-primary" type="submit" disabled={mutation.isPending}>
              {mutation.isPending ? 'Creating case…' : 'Create case'} <ArrowRight size={15} />
            </button>
          </div>
        </form>
      </Card>
    </>
  )
}

export function CaseOverviewPage() {
  const { caseId = '' } = useParams()
  const navigate = useNavigate()
  const client = useQueryClient()
  const summary = useQuery({
    queryKey: qk.caseSummary(caseId),
    queryFn: () => api.caseSummary(caseId),
    enabled: Boolean(caseId),
  })
  const jobsQuery = useQuery({
    queryKey: qk.jobs(caseId),
    queryFn: () => api.jobs(caseId),
    enabled: Boolean(caseId),
  })
  const riskQuery = useQuery({
    queryKey: qk.caseRisk(caseId),
    queryFn: () => api.getCaseRisk(caseId),
    enabled: Boolean(caseId),
  })
  const recalcRisk = useMutation({
    mutationFn: () => api.recalculateCaseRisk(caseId, true),
    onSuccess: (updated) => {
      client.setQueryData(qk.caseRisk(caseId), updated)
      client.invalidateQueries({ queryKey: qk.case(caseId) })
      client.invalidateQueries({ queryKey: qk.caseSummary(caseId) })
      client.invalidateQueries({ queryKey: ['cases'] })
    },
  })

  if (summary.isLoading) return <LoadingBlock label="Loading case workspace…" />
  if (summary.isError) return <ErrorBlock error={summary.error} retry={() => void summary.refetch()} />
  if (!summary.data) return <LoadingBlock label="Loading case workspace…" />

  const data = summary.data
  const current = data.case
  const counts = data.counts
  const incomplete = data.recent_evidence.some((item) => item.status === 'FAILED' || item.status === 'PARTIAL')
  const pct = counts.evidence_count ? Math.round((counts.processed_evidence_count / counts.evidence_count) * 100) : 0

  const pipelineSteps = [
    {
      label: 'Evidence ingested',
      detail: `${counts.processed_evidence_count} of ${counts.evidence_count} files processed`,
      done: counts.evidence_count > 0 && counts.processed_evidence_count === counts.evidence_count,
    },
    {
      label: 'Entities normalized',
      detail: `${counts.entity_count} canonical identifiers extracted`,
      done: counts.entity_count > 0,
    },
    {
      label: 'Relationships correlated',
      detail: `${counts.relationship_count} exact co-occurrence links`,
      done: counts.relationship_count > 0,
    },
    {
      label: 'Timeline reconstructed',
      detail: `${counts.event_count} timestamped source records`,
      done: counts.event_count > 0,
    },
    {
      label: 'Findings flagged',
      detail: `${counts.finding_count} open investigative leads`,
      done: counts.finding_count > 0,
    },
  ]

  const leftPane = (
    <div className="overview-pane-stack">
      {incomplete && (
        <div className="inline-alert warning">
          <ShieldAlert size={17} /> Some evidence could not be fully processed. Results may be incomplete.{' '}
          <Link to={`/cases/${caseId}/processing`}>Review processing</Link>
        </div>
      )}

      <Card>
        <SectionHeading title="Case summary" />
        <div className="case-summary-copy">{current.description || 'No case description has been added yet.'}</div>
        <div className="summary-facts">
          <div><small>Case ID</small><b className="mono">{current.case_number}</b></div>
          <div><small>Incident type</small><b>{current.incident_type}</b></div>
          <div><small>Incident date</small><b>{formatDate(current.occurred_at)}</b></div>
          <div><small>Last updated</small><b>{formatDate(current.updated_at, true)}</b></div>
        </div>
        <div className="case-quick-actions">
          <button type="button" className="quick-action" onClick={() => navigate(`/cases/${caseId}/evidence/upload`)}>
            <span className="quick-icon blue"><UploadCloud size={17} /></span>
            <b>Upload evidence</b>
            <small>Add source files</small>
          </button>
          <button type="button" className="quick-action" onClick={() => navigate(`/cases/${caseId}/graph`)}>
            <span className="quick-icon purple"><Activity size={17} /></span>
            <b>Relationship graph</b>
            <small>Inspect supported links</small>
          </button>
          <button type="button" className="quick-action" onClick={() => navigate(`/cases/${caseId}/timeline`)}>
            <span className="quick-icon green"><Clock3 size={17} /></span>
            <b>Timeline</b>
            <small>Review source events</small>
          </button>
        </div>
      </Card>

      <Card>
        <SectionHeading
          title="Risk score & threat breakdown"
          subtitle="Deterministic 0–100 risk assessment from VirusTotal detections, findings, and cross-evidence pivots"
          action={
            <button
              type="button"
              className="button button-secondary button-sm"
              disabled={recalcRisk.isPending}
              onClick={() => recalcRisk.mutate()}
            >
              <RefreshCw size={13} className={recalcRisk.isPending ? 'spin' : ''} />
              {recalcRisk.isPending ? 'Recalculating…' : 'Recalculate Risk (AI + Rules)'}
            </button>
          }
        />
        {riskQuery.isLoading ? (
          <LoadingBlock label="Computing risk breakdown…" />
        ) : riskQuery.isError ? (
          <ErrorBlock error={riskQuery.error} retry={() => void riskQuery.refetch()} />
        ) : riskQuery.data ? (
          <div className="risk-breakdown-panel">
            <div className="risk-meter-row">
              <div className="risk-score-hero">
                <b className="mono">{riskQuery.data.risk_score}</b>
                <span>/ 100</span>
              </div>
              <div className="risk-meter-track-wrap">
                <div className="risk-meter-labels">
                  <span className={`risk-pill risk-${(riskQuery.data.risk_level || 'LOW').toLowerCase()}`}>
                    {riskQuery.data.risk_level || 'LOW'}
                  </span>
                  <small className="muted">
                    VT: {riskQuery.data.virustotal_summary?.malicious_files ?? 0} malicious ·{' '}
                    {riskQuery.data.virustotal_summary?.suspicious_files ?? 0} suspicious ·{' '}
                    {riskQuery.data.virustotal_summary?.checked ?? 0} checked
                  </small>
                </div>
                <div className="risk-meter-track">
                  <span
                    className={`risk-meter-fill risk-${(riskQuery.data.risk_level || 'LOW').toLowerCase()}`}
                    style={{ width: `${Math.min(100, Math.max(2, riskQuery.data.risk_score))}%` }}
                  />
                </div>
              </div>
            </div>

            {riskQuery.data.factors?.length > 0 && (
              <div className="risk-factors-list">
                {riskQuery.data.factors.slice(0, 6).map((factor, idx) => (
                  <div className="risk-factor-row" key={`${factor.code || idx}`}>
                    <span>
                      <b>{factor.label || factor.code}</b>
                      {factor.detail && <small>{factor.detail}</small>}
                    </span>
                    {typeof factor.points === 'number' && (
                      <span className="mono-chip">+{factor.points}</span>
                    )}
                  </div>
                ))}
              </div>
            )}

            {riskQuery.data.top_risk_entities?.length > 0 && (
              <div className="risk-top-entities">
                <small className="muted">High-risk entities</small>
                <div className="entity-chip-list">
                  {riskQuery.data.top_risk_entities.slice(0, 5).map((ent) => (
                    <Link key={ent.entity_id} className="entity-chip" to={`/cases/${caseId}/entities/${ent.entity_id}`}>
                      <span>{ent.canonical_value}</span>
                      <span className={`risk-badge-mini risk-${(ent.risk_level || 'LOW').toLowerCase()}`}>
                        {ent.risk_score}
                      </span>
                    </Link>
                  ))}
                </div>
              </div>
            )}

            {riskQuery.data.ai_advisory && (
              <div className="ai-advisory-box">
                <div className="ai-advisory-head">
                  <span><Sparkles size={14} /> Gemini AI Advisory</span>
                  <StatusPill value={riskQuery.data.ai_advisory.status} />
                </div>
                {riskQuery.data.ai_advisory.status === 'COMPLETED' ? (
                  <>
                    {riskQuery.data.ai_advisory.summary && <p className="small">{riskQuery.data.ai_advisory.summary}</p>}
                    {riskQuery.data.ai_advisory.recommended_checks?.length ? (
                      <ul className="ai-advisory-list">
                        {riskQuery.data.ai_advisory.recommended_checks.slice(0, 3).map((chk, idx) => (
                          <li key={idx}>{chk}</li>
                        ))}
                      </ul>
                    ) : null}
                  </>
                ) : (
                  <small className="muted">
                    {riskQuery.data.ai_advisory.message ||
                      riskQuery.data.ai_advisory.error ||
                      'Advisory unavailable — deterministic risk score remains active.'}
                  </small>
                )}
              </div>
            )}
          </div>
        ) : null}
      </Card>

      <Card>
        <SectionHeading
          title="Evidence pipeline"
          action={<Link className="text-action" to={`/cases/${caseId}/evidence`}>Evidence vault <ArrowRight size={14} /></Link>}
        />
        {counts.evidence_count ? (
          <>
            <div className="progress-label">
              <b>{counts.processed_evidence_count} of {counts.evidence_count} files processed</b>
              <span className="mono">{pct}%</span>
            </div>
            <div className="progress-track"><span style={{ width: `${pct}%` }} /></div>
            <div className="recent-evidence-list">
              {data.recent_evidence.map((item) => (
                <Link key={item.id} to={`/cases/${caseId}/evidence/${item.id}`} className="recent-evidence-row">
                  <span className="file-type-mark">{item.original_filename.split('.').pop()?.toUpperCase().slice(0, 4)}</span>
                  <span>
                    <b>{item.original_filename}</b>
                    <small>{formatDate(item.uploaded_at, true)}</small>
                  </span>
                  <StatusPill value={item.status} />
                </Link>
              ))}
            </div>
          </>
        ) : (
          <EmptyBlock
            title="Evidence not added"
            description="Upload evidence to start extraction and correlation."
            action={<Link className="button button-primary" to={`/cases/${caseId}/evidence/upload`}>Upload evidence</Link>}
          />
        )}
      </Card>

      <div className="overview-grid">
        <Card>
          <SectionHeading
            title="Recent findings"
            action={<Link className="text-action" to={`/cases/${caseId}/patterns`}>View all <ArrowRight size={14} /></Link>}
          />
          {data.recent_findings.length ? (
            <div className="finding-list compact">
              {data.recent_findings.map((item) => (
                <Link key={item.id} to={`/cases/${caseId}/patterns`} className="finding-row">
                  <span className={`severity-mark severity-${item.severity.toLowerCase()}`}>
                    <ShieldAlert size={16} />
                  </span>
                  <span>
                    <b>{item.title}</b>
                    <small>{item.rule_id} · {item.status.toLowerCase()}</small>
                  </span>
                  <ArrowRight size={14} />
                </Link>
              ))}
            </div>
          ) : (
            <EmptyBlock title="No findings yet" description="Deterministic findings appear when their supporting evidence is present." />
          )}
        </Card>

        <Card>
          <SectionHeading
            title="Investigation timeline"
            action={<Link className="text-action" to={`/cases/${caseId}/timeline`}>Full timeline <ArrowRight size={14} /></Link>}
          />
          {data.recent_events.length ? (
            <div className="mini-timeline">
              {data.recent_events.map((item) => (
                <div className="mini-timeline-row" key={item.id}>
                  <i />
                  <span>
                    <b>{item.title}</b>
                    <small>{formatDate(item.event_time, true)} · {item.source_reference}</small>
                  </span>
                </div>
              ))}
            </div>
          ) : (
            <EmptyBlock title="No timestamped events" description="Events will appear when supported timestamps are found in evidence." />
          )}
        </Card>
      </div>
    </div>
  )

  const rightPane = (
    <div className="overview-pane-stack">
      <Card>
        <SectionHeading title="Investigation state" subtitle="Derived from live case records" />
        <ul className="state-checklist">
          {pipelineSteps.map((step) => (
            <li key={step.label} className={step.done ? 'done' : 'pending'}>
              <span className="state-dot">
                {step.done ? <CheckCircle2 size={15} /> : <Clock3 size={15} />}
              </span>
              <div>
                <b>{step.label}</b>
                <small>{step.detail}</small>
              </div>
            </li>
          ))}
        </ul>
      </Card>

      <Card>
        <SectionHeading title="Evidence limitations" />
        <ul className="limitations-list">
          <li>
            <b>Co-occurrence is not identity.</b> Edges represent exact identifiers appearing in the same parsed source record.
          </li>
          <li>
            <b>Findings are leads only.</b> Deterministic rules flag patterns for human review and never establish guilt.
          </li>
          <li>
            <b>Case-isolated scope.</b> No cross-case correlation or external URL fetching is performed.
          </li>
        </ul>
      </Card>

      <Card>
        <SectionHeading
          title="Recent jobs"
          action={<Link className="text-action" to={`/cases/${caseId}/processing`}>All jobs <ArrowRight size={14} /></Link>}
        />
        {jobsQuery.data?.length ? (
          <div className="activity-list">
            {jobsQuery.data.slice(0, 5).map((job) => (
              <div key={job.id} className="activity-row">
                <span className={`activity-icon activity-${job.status.toLowerCase()}`}><ShieldCheck size={14} /></span>
                <span className="activity-copy">
                  <b>{job.filename}</b>
                  <small>{job.parser_name || 'pending'} · attempt {job.attempts}</small>
                </span>
                <StatusPill value={job.status} />
              </div>
            ))}
          </div>
        ) : (
          <p className="muted small">No processing jobs recorded yet.</p>
        )}
      </Card>
    </div>
  )

  return <SplitPane left={leftPane} right={rightPane} initialLeftPct={66} />
}
