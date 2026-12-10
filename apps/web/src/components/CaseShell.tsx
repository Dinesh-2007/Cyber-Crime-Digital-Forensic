import { useQuery } from '@tanstack/react-query'
import { Link, useLocation, useParams } from 'react-router-dom'
import {
  Activity, ArrowLeft, Bot, Clock3, Database, FileSearch, FileText,
  GitBranch, Layers, ListChecks, ShieldAlert, UploadCloud, UsersRound,
} from 'lucide-react'
import { api } from '../api'
import { qk } from '../query-keys'
import { formatDate } from '../lib/format'
import { StatusPill } from './common'

const caseTabs = [
  { label: 'Overview', suffix: '', icon: FileSearch, exact: true },
  { label: 'Evidence Vault', suffix: '/evidence', icon: Database },
  { label: 'Schema & Mapping', suffix: '/schemas', icon: Layers },
  { label: 'Processing', suffix: '/processing', icon: Activity },
  { label: 'Entities', suffix: '/entities', icon: UsersRound },
  { label: 'Relationship Graph', suffix: '/graph', icon: GitBranch },
  { label: 'Timeline', suffix: '/timeline', icon: Clock3 },
  { label: 'Findings', suffix: '/patterns', icon: ShieldAlert },
  { label: 'Reports', suffix: '/reports', icon: FileText },
  { label: 'Evaluation', suffix: '/evaluation', icon: ListChecks },
  { label: 'Copilot', suffix: '/copilot', icon: Bot },
]

export function CaseShell({ children }: { children: React.ReactNode }) {
  const { caseId = '' } = useParams()
  const location = useLocation()
  const caseQuery = useQuery({
    queryKey: qk.case(caseId),
    queryFn: () => api.case(caseId),
    enabled: Boolean(caseId),
  })

  const current = caseQuery.data
  const base = `/cases/${caseId}`

  return (
    <div className="case-workspace-shell">
      <div className="case-sticky-header">
        <div className="case-sticky-top">
          <div className="case-sticky-left">
            <Link to="/cases" className="case-back-link">
              <ArrowLeft size={13} /> Investigations
            </Link>
            {current && (
              <>
                <div className="case-eyebrow-badges">
                  <span className="case-number-tag">{current.case_number}</span>
                  <StatusPill value={current.status} />
                  <span className={`priority-pill priority-${current.priority.toLowerCase()}`}>{current.priority}</span>
                  <span className="synthetic-tag">{current.incident_type}</span>
                </div>
                <h2 className="case-shell-title">{current.title}</h2>
                <div className="case-meta-line">
                  <span>Investigator: {current.investigator}</span>
                  <span>·</span>
                  <span>Created {formatDate(current.created_at)}</span>
                  <span>·</span>
                  <span>Updated {formatDate(current.updated_at, true)}</span>
                </div>
              </>
            )}
          </div>

          {current && (
            <div className="case-sticky-right">
              <div className="case-kpi-strip" aria-label="Case counts">
                <div><b>{current.evidence_count}</b><span>Evidence</span></div>
                <div><b>{current.entity_count}</b><span>Entities</span></div>
                <div><b>{current.relationship_count ?? 0}</b><span>Links</span></div>
                <div><b>{current.event_count ?? 0}</b><span>Events</span></div>
                <div><b>{current.finding_count}</b><span>Findings</span></div>
                <div className="case-kpi-risk">
                  <b>{current.risk_score ?? 0}</b>
                  <span className={`risk-badge-mini risk-${(current.risk_level || 'LOW').toLowerCase()}`}>
                    Risk · {current.risk_level || 'LOW'}
                  </span>
                </div>
              </div>
              <div className="case-header-buttons">
                <Link className="button button-secondary button-sm" to={`${base}/reports`}>
                  <FileText size={14} /> Reports
                </Link>
                <Link className="button button-primary button-sm" to={`${base}/evidence/upload`}>
                  <UploadCloud size={14} /> Upload
                </Link>
              </div>
            </div>
          )}
        </div>

        <nav className="case-tabs" aria-label="Case workspace tabs">
          {caseTabs.map((tab) => {
            const to = `${base}${tab.suffix}`
            const active = tab.exact
              ? location.pathname === base
              : location.pathname === to || location.pathname.startsWith(`${to}/`)
            const Icon = tab.icon
            return (
              <Link
                key={tab.label}
                to={to}
                aria-current={active ? 'page' : undefined}
                className={`case-tab ${active ? 'active' : ''}`}
              >
                <Icon size={14} />
                <span>{tab.label}</span>
              </Link>
            )
          })}
        </nav>
      </div>

      <div className="case-shell-body">{children}</div>
    </div>
  )
}
