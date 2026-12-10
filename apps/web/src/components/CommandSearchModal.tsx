import { useEffect, useMemo, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import {
  Activity, ArrowRight, Database, FileClock, FileText, FolderKanban,
  GitBranch, Layers, LayoutDashboard, ListChecks, Search, Settings, ShieldAlert,
  UsersRound, X,
} from 'lucide-react'
import { api } from '../api'
import { entityColor, entityLabel } from '../lib/format'
import type { CaseRecord } from '../types'

export function CommandSearchModal({
  open,
  onClose,
  activeCaseId,
  cases,
}: {
  open: boolean
  onClose: () => void
  activeCaseId: string
  cases: CaseRecord[]
}) {
  const navigate = useNavigate()
  const inputRef = useRef<HTMLInputElement>(null)
  const [queryText, setQueryText] = useState('')
  const trimmed = queryText.trim()

  useEffect(() => {
    if (open) {
      const timer = window.setTimeout(() => inputRef.current?.focus(), 20)
      return () => window.clearTimeout(timer)
    }
    setQueryText('')
  }, [open])

  useEffect(() => {
    if (!open) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        onClose()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [open, onClose])

  const globalQuery = useQuery({
    queryKey: ['global-search', trimmed],
    queryFn: () => api.globalSearch(trimmed),
    enabled: open && trimmed.length >= 1,
  })

  const entitySearch = useQuery({
    queryKey: ['cmd-entities', activeCaseId, trimmed],
    queryFn: () => api.entities(activeCaseId, { search: trimmed, page: 1, page_size: 8 }),
    enabled: open && Boolean(activeCaseId) && trimmed.length >= 1,
  })

  const matchedCases = useMemo(() => {
    if (!trimmed) return cases.slice(0, 5)
    if (globalQuery.data?.matching_cases?.length) {
      return globalQuery.data.matching_cases
    }
    return cases
      .filter((c) => `${c.case_number} ${c.title} ${c.incident_type}`.toLowerCase().includes(trimmed.toLowerCase()))
      .slice(0, 6)
  }, [cases, globalQuery.data, trimmed])

  const navItems = useMemo(() => {
    const base = [
      { label: 'Dashboard', section: 'Workspace', to: '/dashboard', icon: LayoutDashboard },
      { label: 'Investigations', section: 'Workspace', to: '/cases', icon: FolderKanban },
      { label: 'New case', section: 'Workspace', to: '/cases/new', icon: FolderKanban },
      { label: 'Settings', section: 'Workspace', to: '/settings', icon: Settings },
    ]
    if (activeCaseId) {
      base.push(
        { label: 'Case overview', section: 'Active case', to: `/cases/${activeCaseId}`, icon: FolderKanban },
        { label: 'Evidence vault', section: 'Active case', to: `/cases/${activeCaseId}/evidence`, icon: Database },
        { label: 'Schema & mapping', section: 'Active case', to: `/cases/${activeCaseId}/schemas`, icon: Layers },
        { label: 'Processing jobs', section: 'Active case', to: `/cases/${activeCaseId}/processing`, icon: Activity },
        { label: 'Entities explorer', section: 'Active case', to: `/cases/${activeCaseId}/entities`, icon: UsersRound },
        { label: 'Relationship graph', section: 'Active case', to: `/cases/${activeCaseId}/graph`, icon: GitBranch },
        { label: 'Timeline', section: 'Active case', to: `/cases/${activeCaseId}/timeline`, icon: FileClock },
        { label: 'Suspicious patterns', section: 'Active case', to: `/cases/${activeCaseId}/patterns`, icon: ShieldAlert },
        { label: 'Reports', section: 'Active case', to: `/cases/${activeCaseId}/reports`, icon: FileText },
        { label: 'Evaluation', section: 'Active case', to: `/cases/${activeCaseId}/evaluation`, icon: ListChecks },
      )
    }
    if (!trimmed) return base
    const needle = trimmed.toLowerCase()
    return base.filter((item) => `${item.label} ${item.section}`.toLowerCase().includes(needle))
  }, [activeCaseId, trimmed])

  if (!open) return null

  const go = (to: string) => {
    onClose()
    navigate(to)
  }

  const evidenceHits = globalQuery.data?.results ?? []

  return (
    <div className="cmd-backdrop" role="dialog" aria-modal="true" aria-label="Global command search" onClick={onClose}>
      <div className="cmd-dialog" onClick={(event) => event.stopPropagation()}>
        <div className="cmd-input-row">
          <Search size={17} />
          <input
            ref={inputRef}
            aria-label="Command search"
            placeholder="Search cases, entities, evidence text, or jump to a page…"
            value={queryText}
            onChange={(event) => setQueryText(event.target.value)}
          />
          <kbd className="kbd-chip">ESC</kbd>
          <button type="button" className="icon-button" aria-label="Close search" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <div className="cmd-results">
          {matchedCases.length > 0 && (
            <div className="cmd-group">
              <div className="cmd-group-title">Investigations</div>
              {matchedCases.map((item) => (
                <button key={item.id} type="button" className="cmd-item" onClick={() => go(`/cases/${item.id}`)}>
                  <FolderKanban size={15} />
                  <span className="cmd-item-main">
                    <b>{item.title}</b>
                    <small>{item.case_number} · {item.incident_type} · {item.status}</small>
                  </span>
                  <ArrowRight size={14} className="cmd-arrow" />
                </button>
              ))}
            </div>
          )}

          {activeCaseId && trimmed.length > 0 && (
            <div className="cmd-group">
              <div className="cmd-group-title">
                Active case entities {entitySearch.isFetching ? '· searching…' : ''}
              </div>
              {entitySearch.data?.length ? (
                entitySearch.data.map((entity) => (
                  <button
                    key={entity.id}
                    type="button"
                    className="cmd-item"
                    onClick={() => go(`/cases/${activeCaseId}/entities/${entity.id}`)}
                  >
                    <span className="entity-dot" style={{ backgroundColor: entityColor(entity.entity_type) }} />
                    <span className="cmd-item-main">
                      <b className="mono">{entity.canonical_value}</b>
                      <small>{entityLabel(entity.entity_type)} · {entity.occurrence_count} occurrences</small>
                    </span>
                    <ArrowRight size={14} className="cmd-arrow" />
                  </button>
                ))
              ) : !entitySearch.isFetching ? (
                <div className="cmd-empty-note">No matching entities in active case.</div>
              ) : null}
            </div>
          )}

          {trimmed.length >= 1 && (
            <div className="cmd-group">
              <div className="cmd-group-title">
                Evidence & record matches (/api/v1/search) {globalQuery.isFetching ? '· searching…' : ''}
              </div>
              {evidenceHits.length ? (
                evidenceHits.slice(0, 8).map((hit) => {
                  const targetCaseId = hit.case_id || activeCaseId
                  return (
                    <button
                      key={`${hit.evidence_id}-${hit.chunk_id}`}
                      type="button"
                      className="cmd-item"
                      onClick={() => go(`/cases/${targetCaseId}/evidence/${hit.evidence_id}#${hit.chunk_id}`)}
                    >
                      <Database size={15} />
                      <span className="cmd-item-main">
                        <b>
                          {hit.case_number ? `${hit.case_number} · ` : ''}
                          {hit.evidence_filename} · {hit.source_reference}
                        </b>
                        <small className="cmd-snippet">{hit.text.slice(0, 120)}</small>
                        {hit.matched_unknown_fields && Object.keys(hit.matched_unknown_fields).length > 0 && (
                          <small className="cmd-unknown-hit mono">
                            Unknown fields: {Object.entries(hit.matched_unknown_fields).slice(0, 3).map(([k, v]) => `${k}=${String(v)}`).join(' · ')}
                          </small>
                        )}
                      </span>
                      <ArrowRight size={14} className="cmd-arrow" />
                    </button>
                  )
                })
              ) : !globalQuery.isFetching ? (
                <div className="cmd-empty-note">No matching evidence records.</div>
              ) : null}
            </div>
          )}

          {navItems.length > 0 && (
            <div className="cmd-group">
              <div className="cmd-group-title">Quick navigation</div>
              {navItems.map((item) => {
                const Icon = item.icon
                return (
                  <button key={item.to} type="button" className="cmd-item" onClick={() => go(item.to)}>
                    <Icon size={15} />
                    <span className="cmd-item-main">
                      <b>{item.label}</b>
                    </span>
                    <span className="cmd-shortcut">{item.section}</span>
                  </button>
                )
              })}
            </div>
          )}

          {trimmed && !matchedCases.length && !navItems.length && !entitySearch.data?.length && !evidenceHits.length && (
            <div className="cmd-empty-state">No matches found for “{trimmed}”.</div>
          )}
        </div>

        <div className="cmd-footer">
          <span>Literal search · No cross-case correlation edges</span>
          <span>Press Esc to close</span>
        </div>
      </div>
    </div>
  )
}
