import { Link } from 'react-router-dom'
import { Activity, CheckCircle2, Server } from 'lucide-react'
import type { CaseRecord, DashboardRecord, HealthReady } from '../types'

export function CaseBreakdownChart({ cases }: { cases: CaseRecord[] }) {
  const rows = cases.slice(0, 6)
  if (!rows.length) {
    return (
      <div className="chart-empty">
        <p className="muted small">Create or seed cases to see live evidence and entity breakdowns.</p>
      </div>
    )
  }

  const maxVal = Math.max(
    1,
    ...rows.map((item) => Math.max(item.evidence_count, item.entity_count, item.finding_count)),
  )

  return (
    <div className="breakdown-chart" role="img" aria-label="Case evidence and entity breakdown chart">
      <div className="chart-legend">
        <span><i className="legend-swatch swatch-entities" /> Entities</span>
        <span><i className="legend-swatch swatch-evidence" /> Evidence files</span>
        <span><i className="legend-swatch swatch-findings" /> Findings</span>
      </div>
      <div className="chart-rows">
        {rows.map((item) => {
          const entityPct = Math.round((item.entity_count / maxVal) * 100)
          const evidencePct = Math.round((item.evidence_count / maxVal) * 100)
          const findingPct = Math.round((item.finding_count / maxVal) * 100)
          return (
            <Link key={item.id} to={`/cases/${item.id}`} className="chart-row">
              <div className="chart-row-label">
                <b className="mono">{item.case_number}</b>
                <span>{item.title}</span>
              </div>
              <div className="chart-bars">
                <div className="chart-bar-track">
                  <div className="chart-bar bar-entities" style={{ width: `${Math.max(entityPct, item.entity_count ? 4 : 0)}%` }} />
                </div>
                <div className="chart-bar-track">
                  <div className="chart-bar bar-evidence" style={{ width: `${Math.max(evidencePct, item.evidence_count ? 4 : 0)}%` }} />
                </div>
                <div className="chart-bar-track">
                  <div className="chart-bar bar-findings" style={{ width: `${Math.max(findingPct, item.finding_count ? 4 : 0)}%` }} />
                </div>
              </div>
              <div className="chart-row-values mono">
                <span>{item.entity_count}E</span>
                <span>{item.evidence_count}F</span>
                <span>{item.finding_count}L</span>
              </div>
            </Link>
          )
        })}
      </div>
    </div>
  )
}

export function SystemReadinessPanel({
  dashboard,
  health,
  healthLoading,
  healthError,
}: {
  dashboard: DashboardRecord
  health?: HealthReady
  healthLoading: boolean
  healthError: boolean
}) {
  const total = dashboard.total_evidence
  const processed = dashboard.processed_evidence
  const pending = Math.max(0, total - processed)
  const pct = total > 0 ? Math.round((processed / total) * 100) : 0

  return (
    <div className="readiness-panel">
      <div className={`readiness-banner ${healthError ? 'offline' : health?.status === 'ready' ? 'ready' : 'checking'}`}>
        <Server size={16} />
        <div>
          <b>FastAPI backend · {healthError ? 'unreachable' : healthLoading ? 'checking…' : health?.status ?? 'ready'}</b>
          <small>Polled via /api/v1/health/ready</small>
        </div>
        <span className={`readiness-dot ${healthError ? 'offline' : health?.status === 'ready' ? 'ready' : 'checking'}`} />
      </div>

      <div className="readiness-progress">
        <div className="progress-label">
          <b>Pipeline completion</b>
          <span className="mono">{processed} / {total} ({pct}%)</span>
        </div>
        <div className="progress-track">
          <span style={{ width: `${pct}%` }} />
        </div>
        <div className="readiness-substats">
          <span><CheckCircle2 size={13} /> {processed} processed</span>
          <span><Activity size={13} /> {pending} queued / failed</span>
        </div>
      </div>

      <div className="readiness-guarantees">
        <div><b>Case isolation</b><span>Cross-case correlation disabled</span></div>
        <div><b>Deterministic AI-free</b><span>Rule & regex extraction only</span></div>
        <div><b>Provenance chain</b><span>Chunk offsets & SHA-256 stored</span></div>
      </div>
    </div>
  )
}
