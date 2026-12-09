import type { ReactNode } from 'react'
import { AlertCircle, ArrowUpRight, FileSearch, LoaderCircle } from 'lucide-react'
import { Link } from 'react-router-dom'
import { ApiError } from '../api'

export function PageTitle({ eyebrow, title, subtitle, action }: { eyebrow?: string; title: string; subtitle?: string; action?: ReactNode }) {
  return <div className="page-title-row"><div>{eyebrow && <div className="eyebrow">{eyebrow}</div>}<h1>{title}</h1>{subtitle && <p>{subtitle}</p>}</div>{action && <div className="page-title-actions">{action}</div>}</div>
}

export function StatusPill({ value }: { value: string }) {
  return <span className={`status-pill status-${value.toLowerCase().replaceAll('_', '-')}`}>{value.replaceAll('_', ' ')}</span>
}

export function LoadingBlock({ label = 'Loading investigation data…' }: { label?: string }) {
  return <div className="loading-block" role="status"><LoaderCircle size={18} className="spin" />{label}</div>
}

export function ErrorBlock({ error, retry }: { error: unknown; retry?: () => void }) {
  const message = error instanceof Error ? error.message : 'The request could not be completed.'
  const requestId = error instanceof ApiError ? error.requestId : undefined
  return <div className="error-block" role="alert"><AlertCircle size={19} /><div><strong>We couldn’t load this view.</strong><p>{message}</p>{requestId && <small>Request ID: {requestId}</small>}</div>{retry && <button className="button button-secondary button-sm" onClick={retry}>Retry</button>}</div>
}

export function EmptyBlock({ title, description, action }: { title: string; description: string; action?: ReactNode }) {
  return <div className="empty-block"><span className="empty-icon"><FileSearch size={22} /></span><h3>{title}</h3><p>{description}</p>{action}</div>
}

export function Card({ children, className = '' }: { children: ReactNode; className?: string }) {
  return <section className={`card ${className}`}>{children}</section>
}

export function SourceLink({ caseId, evidenceId, children }: { caseId: string; evidenceId: string; children: ReactNode }) {
  return <Link className="source-link" to={`/cases/${caseId}/evidence/${evidenceId}`}>{children}<ArrowUpRight size={13} /></Link>
}

export function formatDate(value?: string | null, withTime = false) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.valueOf())) return value
  return new Intl.DateTimeFormat(undefined, withTime
    ? { month: 'short', day: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit' }
    : { month: 'short', day: 'numeric', year: 'numeric' }).format(date)
}

export function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / 1024 ** 2).toFixed(1)} MB`
}

export function Metric({ label, value, note, icon }: { label: string; value: string | number; note?: string; icon?: ReactNode }) {
  return <div className="metric-card"><div className="metric-head"><span>{label}</span>{icon && <span className="metric-icon">{icon}</span>}</div><strong>{value}</strong>{note && <small>{note}</small>}</div>
}

export function SectionHeading({ title, action }: { title: string; action?: ReactNode }) {
  return <div className="section-heading"><h2>{title}</h2>{action}</div>
}
