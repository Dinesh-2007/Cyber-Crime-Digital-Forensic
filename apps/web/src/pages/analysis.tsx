import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import cytoscape, { type Core } from 'cytoscape'
import {
  AlertTriangle, ArrowRight, CalendarDays, Check, ChevronDown, CircleHelp, Clock3,
  Crosshair, Download, Filter, Focus, GitBranch, ImageDown, List, Minus, Plus,
  RotateCcw, Search, ShieldAlert, X,
} from 'lucide-react'
import { api } from '../api'
import { qk } from '../query-keys'
import { useTheme } from '../lib/theme-context'
import {
  ENTITY_TYPES, entityColor, entityLabel, formatDate, hasMissingTimezoneWarning,
} from '../lib/format'
import type { Entity, Finding, TimelineEvent } from '../types'
import { SplitPane } from '../components/SplitPane'
import {
  Card, EmptyBlock, ErrorBlock, HighlightedSourceSnippet, LoadingBlock, Metric,
  PageTitle, SectionHeading, SourceLink, StatusPill,
} from '../components/common'

type ViewMode = 'normalized' | 'raw'
type GraphLayoutName = 'cose' | 'breadthfirst' | 'circle' | 'grid'

export function EntityPage() {
  const { caseId = '' } = useParams()
  const [type, setType] = useState('ALL')
  const [search, setSearch] = useState('')
  const [viewMode, setViewMode] = useState<ViewMode>('normalized')
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const query = useQuery({
    queryKey: qk.entities(caseId, { type, search }),
    queryFn: () => api.entities(caseId, { entity_type: type, search, page: 1, page_size: 100 }),
  })

  const entitiesList = query.data ?? []
  const activeEntity: Entity | undefined =
    entitiesList.find((item) => item.id === selectedId) ?? entitiesList[0]

  const occurrences = useQuery({
    queryKey: activeEntity ? qk.occurrences(caseId, activeEntity.id) : ['occurrences', caseId, 'none'],
    queryFn: () => api.occurrences(caseId, activeEntity!.id),
    enabled: Boolean(activeEntity),
  })

  const leftPanel = (
    <Card className="table-card">
      <div className="entity-tabs" role="tablist" aria-label="Entity type">
        {ENTITY_TYPES.map((item) => (
          <button
            key={item}
            type="button"
            role="tab"
            aria-selected={type === item}
            className={type === item ? 'selected' : ''}
            onClick={() => setType(item)}
          >
            {item === 'ALL' ? 'All entities' : entityLabel(item)}
          </button>
        ))}
      </div>

      <div className="table-toolbar">
        <div className="table-toolbar-title">
          <b>{entitiesList.length} entities</b>
          <span>Exact normalization · click row to inspect offsets</span>
        </div>
        <div className="filters-row">
          <div className="segmented-control" role="group" aria-label="Entity display mode">
            <button
              type="button"
              className={viewMode === 'normalized' ? 'active' : ''}
              onClick={() => setViewMode('normalized')}
            >
              Normalized
            </button>
            <button
              type="button"
              className={viewMode === 'raw' ? 'active' : ''}
              onClick={() => setViewMode('raw')}
            >
              Raw + Display
            </button>
          </div>
          <label className="search-field">
            <Search size={16} />
            <input
              aria-label="Search entities"
              placeholder="Search entities…"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </label>
        </div>
      </div>

      {query.isLoading ? (
        <LoadingBlock />
      ) : query.isError ? (
        <ErrorBlock error={query.error} retry={() => void query.refetch()} />
      ) : !entitiesList.length ? (
        <EmptyBlock
          title="No entities found"
          description={search ? 'Try a different search term.' : 'Entities appear after evidence files are processed.'}
        />
      ) : (
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>{viewMode === 'raw' ? 'Display / Raw value' : 'Normalized value'}</th>
                <th>Type</th>
                <th>Occurrences</th>
                <th>Files</th>
                <th>Links</th>
                <th>First seen</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {entitiesList.map((entity) => {
                const isSelected = activeEntity?.id === entity.id
                return (
                  <tr
                    key={entity.id}
                    className={isSelected ? 'row-selected' : ''}
                    onClick={() => setSelectedId(entity.id)}
                  >
                    <td>
                      <Link
                        className="entity-value-link"
                        to={`/cases/${caseId}/entities/${entity.id}`}
                        onClick={(event) => event.stopPropagation()}
                      >
                        {viewMode === 'raw' ? entity.display_value : entity.canonical_value}
                      </Link>
                      {viewMode === 'raw' && entity.display_value !== entity.canonical_value && (
                        <small className="entity-subvalue mono">→ {entity.canonical_value}</small>
                      )}
                    </td>
                    <td>
                      <span className={`entity-type-label type-${entity.entity_type.toLowerCase()}`}>
                        <i />
                        {entityLabel(entity.entity_type)}
                      </span>
                    </td>
                    <td className="mono">{entity.occurrence_count}</td>
                    <td className="mono">{entity.evidence_count}</td>
                    <td className="mono">{entity.relationship_count}</td>
                    <td>{formatDate(entity.first_seen_at, true)}</td>
                    <td>
                      <Link
                        className="icon-button table-icon"
                        aria-label={`Open ${entity.canonical_value}`}
                        to={`/cases/${caseId}/entities/${entity.id}`}
                        onClick={(event) => event.stopPropagation()}
                      >
                        <ArrowRight size={15} />
                      </Link>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  )

  const rightInspector = (
    <Card className="entity-inspector-card">
      <SectionHeading
        title="Entity provenance inspector"
        subtitle="Raw value, normalized value, and exact character-offset highlights"
      />
      {!activeEntity ? (
        <p className="muted small">Select an entity row to inspect source occurrences and character offsets.</p>
      ) : (
        <div className="entity-inspector-body">
          <div className="inspector-badge-row">
            <span className={`entity-type-label type-${activeEntity.entity_type.toLowerCase()}`}>
              <i />
              {entityLabel(activeEntity.entity_type)}
            </span>
            <span className="mono-chip">{activeEntity.normalization_version || 'v1'}</span>
          </div>

          <div className="inspector-field">
            <small>Normalized value</small>
            <b className="mono break-all">{activeEntity.canonical_value}</b>
          </div>
          <div className="inspector-field">
            <small>Display value</small>
            <span className="mono break-all">{activeEntity.display_value}</span>
          </div>

          <div className="inspector-mini-grid">
            <div><small>Occurrences</small><b>{activeEntity.occurrence_count}</b></div>
            <div><small>Evidence files</small><b>{activeEntity.evidence_count}</b></div>
            <div><small>Relationships</small><b>{activeEntity.relationship_count}</b></div>
          </div>

          <div className="inspector-occurrences">
            <h4>Source snippet & exact offsets</h4>
            {occurrences.isLoading ? (
              <LoadingBlock label="Loading occurrences…" />
            ) : occurrences.isError ? (
              <ErrorBlock error={occurrences.error} />
            ) : !occurrences.data?.length ? (
              <p className="muted small">No source occurrences available.</p>
            ) : (
              occurrences.data.slice(0, 6).map((occ) => (
                <article className="occurrence-card" key={occ.id}>
                  <div className="occurrence-top">
                    <span className="mono-chip" title="Extracted raw string">Raw: {occ.raw_value}</span>
                    <span className="source-pointer">{occ.source_reference}</span>
                    <SourceLink caseId={caseId} evidenceId={occ.evidence_id} chunkId={occ.chunk_id}>
                      {occ.evidence_filename}
                    </SourceLink>
                  </div>
                  <HighlightedSourceSnippet text={occ.source_text} charStart={occ.char_start} charEnd={occ.char_end} />
                  <small>
                    Offsets {occ.char_start ?? '—'}–{occ.char_end ?? '—'} · {occ.extraction_method} ({occ.extraction_rule})
                  </small>
                </article>
              ))
            )}
          </div>

          <Link className="button button-secondary button-full" to={`/cases/${caseId}/entities/${activeEntity.id}`}>
            Open full entity detail <ArrowRight size={14} />
          </Link>
        </div>
      )}
    </Card>
  )

  return (
    <>
      <PageTitle
        eyebrow="CASE ANALYSIS"
        title="Extracted entities"
        subtitle="Normalized identifiers with raw values and every occurrence highlighted at exact source offsets."
        action={
          <Link className="button button-secondary" to={`/cases/${caseId}/graph`}>
            <GitBranch size={15} /> View in graph
          </Link>
        }
      />
      <SplitPane left={leftPanel} right={rightInspector} initialLeftPct={60} />
    </>
  )
}

export function EntityDetailPage() {
  const { caseId = '', entityId = '' } = useParams()
  const entity = useQuery({ queryKey: qk.entity(caseId, entityId), queryFn: () => api.entity(caseId, entityId) })
  const occurrences = useQuery({ queryKey: qk.occurrences(caseId, entityId), queryFn: () => api.occurrences(caseId, entityId) })
  const relationships = useQuery({
    queryKey: ['entity-relationships', caseId, entityId],
    queryFn: async () => {
      const result = await api.relationships(caseId, { page: 1, page_size: 100 })
      return result.filter((item) => item.source === entityId || item.target === entityId)
    },
  })

  if (entity.isLoading) return <LoadingBlock label="Loading entity detail…" />
  if (entity.isError) return <ErrorBlock error={entity.error} retry={() => void entity.refetch()} />
  if (!entity.data) return <LoadingBlock label="Loading entity detail…" />

  const item = entity.data
  return (
    <>
      <div className="breadcrumb-mini">
        <Link to={`/cases/${caseId}/entities`}>Entities</Link>
        <span>/</span>
        {item.entity_type}
      </div>
      <PageTitle
        eyebrow="ENTITY DETAIL"
        title={item.canonical_value}
        subtitle={`Canonical ${entityLabel(item.entity_type).toLowerCase()} · ${item.normalization_version || 'normalization v1'}`}
      />
      <div className="metric-grid metric-grid-three">
        <div className="metric-card">
          <div className="metric-head">Entity type</div>
          <strong className="metric-string">{entityLabel(item.entity_type)}</strong>
        </div>
        <div className="metric-card">
          <div className="metric-head">Occurrences</div>
          <strong>{item.occurrence_count}</strong>
        </div>
        <div className="metric-card">
          <div className="metric-head">Evidence files</div>
          <strong>{item.evidence_count}</strong>
        </div>
      </div>

      <div className="analysis-two-column">
        <Card className="table-card">
          <SectionHeading title="Source occurrences" subtitle="Exact character offsets highlighted in source chunks" />
          {occurrences.isLoading ? (
            <LoadingBlock />
          ) : occurrences.isError ? (
            <ErrorBlock error={occurrences.error} />
          ) : !occurrences.data?.length ? (
            <EmptyBlock title="No source occurrences" description="Occurrence records are not available for this entity." />
          ) : (
            <div className="occurrence-list">
              {occurrences.data.map((source) => (
                <article className="occurrence-card" key={source.id}>
                  <div className="occurrence-top">
                    <span className="mono-chip">Raw: {source.raw_value}</span>
                    <span className="mono-chip">Normalized: {source.normalized_value}</span>
                    <span className="source-pointer">{source.source_reference}</span>
                    <SourceLink caseId={caseId} evidenceId={source.evidence_id} chunkId={source.chunk_id}>
                      {source.evidence_filename}
                    </SourceLink>
                  </div>
                  <HighlightedSourceSnippet
                    text={source.source_text}
                    charStart={source.char_start}
                    charEnd={source.char_end}
                  />
                  <small>
                    Characters {source.char_start ?? '—'}–{source.char_end ?? '—'} · {source.extraction_method} · {source.extraction_rule}
                  </small>
                </article>
              ))}
            </div>
          )}
        </Card>

        <div className="stacked-cards">
          <Card>
            <SectionHeading title="Related entities" />
            {relationships.isLoading ? (
              <LoadingBlock />
            ) : relationships.isError ? (
              <ErrorBlock error={relationships.error} />
            ) : !relationships.data?.length ? (
              <EmptyBlock title="No relationships" description="This entity has no supported co-occurrence edges." />
            ) : (
              <div className="related-entity-list">
                {relationships.data.map((relation) => {
                  const other =
                    relation.source === entityId
                      ? { id: relation.target, value: relation.target_entity, type: relation.target_type }
                      : { id: relation.source, value: relation.source_entity, type: relation.source_type }
                  return (
                    <div key={relation.id} className="related-entity-row">
                      <Link to={`/cases/${caseId}/entities/${other.id}`}>
                        <span className={`entity-dot dot-${other.type.toLowerCase()}`} />
                        {other.value}
                      </Link>
                      <span>{relation.link_type}</span>
                    </div>
                  )
                })}
              </div>
            )}
          </Card>

          <Card>
            <SectionHeading title="Entity appearances" />
            <p className="muted small">
              Timeline events retain their own source timestamps. This identifier appears in {item.evidence_count} evidence files.
            </p>
            <Link className="button button-secondary button-full" to={`/cases/${caseId}/timeline`}>
              Open timeline <ArrowRight size={14} />
            </Link>
          </Card>
        </div>
      </div>
    </>
  )
}

function buildCytoscapeStyles(dark: boolean): cytoscape.StylesheetStyle[] {
  return [
    {
      selector: 'node',
      style: {
        'background-color': 'data(fillColor)',
        'border-width': 2,
        'border-color': 'data(borderColor)',
        label: 'data(label)',
        color: dark ? '#e2e8f0' : '#10233f',
        'font-size': 10,
        'font-weight': 600,
        'text-wrap': 'ellipsis',
        'text-max-width': '130px',
        width: 34,
        height: 34,
        'text-valign': 'bottom',
        'text-margin-y': 7,
        'overlay-opacity': 0,
        'min-zoomed-font-size': 7,
      },
    },
    { selector: 'node[entityType = "EMAIL"]', style: { shape: 'round-rectangle' } },
    { selector: 'node[entityType = "PHONE"]', style: { shape: 'ellipse' } },
    { selector: 'node[entityType *= "IP"]', style: { shape: 'diamond' } },
    { selector: 'node[entityType = "URL"]', style: { shape: 'hexagon' } },
    { selector: 'node[entityType = "TRANSACTION_ID"]', style: { shape: 'round-rectangle' } },
    {
      selector: 'edge',
      style: {
        width: 1.8,
        'line-color': dark ? '#64748b' : '#8fa7c2',
        'target-arrow-color': dark ? '#64748b' : '#8fa7c2',
        'target-arrow-shape': 'triangle',
        'curve-style': 'bezier',
        label: '',
        'font-size': 7.5,
        color: dark ? '#94a3b8' : '#5f7189',
        'text-background-color': dark ? '#161b24' : '#ffffff',
        'text-background-opacity': 0.9,
        'text-background-padding': '2px',
      },
    },
    {
      selector: 'edge[linkType = "INFERRED"]',
      style: { 'line-style': 'dashed', 'line-color': '#f59e0b', 'target-arrow-color': '#f59e0b' },
    },
    { selector: '.dimmed', style: { opacity: 0.14, 'text-opacity': 0.12 } },
    {
      selector: 'edge.hovered, edge:selected',
      style: {
        label: 'data(label)',
      },
    },
    {
      selector: ':selected',
      style: {
        'border-width': 3.5,
        'border-color': dark ? '#38bdf8' : '#0b4fb3',
        'line-color': '#14b8a6',
        'target-arrow-color': '#14b8a6',
      },
    },
  ]
}

export function GraphPage() {
  const { caseId = '' } = useParams()
  const { theme } = useTheme()
  const isDark = theme === 'dark'
  const container = useRef<HTMLDivElement>(null)
  const graphRef = useRef<Core | null>(null)
  const [types, setTypes] = useState<string[]>([])
  const [linkType, setLinkType] = useState('ALL')
  const [layoutName, setLayoutName] = useState<GraphLayoutName>('cose')
  const [search, setSearch] = useState('')
  const [selectedNode, setSelectedNode] = useState<string | null>(null)
  const [selectedEdge, setSelectedEdge] = useState<string | null>(null)
  const [accessibleList, setAccessibleList] = useState(false)

  const filters = useMemo(
    () => ({ entity_types: types.length ? types.join(',') : undefined, link_type: linkType }),
    [types, linkType],
  )
  const query = useQuery({ queryKey: qk.graph(caseId, filters), queryFn: () => api.graph(caseId, filters) })
  const occurrences = useQuery({
    queryKey: selectedNode ? qk.occurrences(caseId, selectedNode) : ['occurrences', caseId, 'none'],
    queryFn: () => api.occurrences(caseId, selectedNode!),
    enabled: Boolean(selectedNode),
  })
  const graph = query.data

  const runLayout = (cy: Core, name: GraphLayoutName) => {
    const opts =
      name === 'cose'
        ? {
            name: 'cose',
            animate: false,
            nodeRepulsion: () => 14000,
            idealEdgeLength: () => 145,
            padding: 40,
            componentSpacing: 80,
          }
        : name === 'breadthfirst'
          ? { name: 'breadthfirst', animate: false, directed: true, spacingFactor: 1.25, padding: 32 }
          : { name, animate: false, padding: 32 }
    cy.layout(opts as cytoscape.LayoutOptions).run()
  }

  useEffect(() => {
    if (!container.current || !graph) return
    graphRef.current?.destroy()
    const elements = [
      ...graph.nodes.map((node) => {
        const border = entityColor(node.entity_type)
        return {
          data: {
            id: node.id,
            label: node.canonical_value,
            entityType: node.entity_type,
            occurrenceCount: node.occurrence_count,
            evidenceCount: node.evidence_count,
            borderColor: border,
            fillColor: isDark ? '#1e293b' : '#f8fafc',
          },
        }
      }),
      ...graph.edges.map((edge) => ({
        data: {
          id: edge.id,
          source: edge.source,
          target: edge.target,
          linkType: edge.link_type,
          label: edge.relationship_type.replaceAll('_', ' ').toLowerCase(),
          supportCount: edge.support_count,
        },
      })),
    ]
    const cy = cytoscape({
      container: container.current,
      elements,
      minZoom: 0.25,
      maxZoom: 2.5,
      style: buildCytoscapeStyles(isDark),
    })
    runLayout(cy, layoutName)
    cy.on('tap', 'node', (event) => {
      setSelectedNode(event.target.id())
      setSelectedEdge(null)
    })
    cy.on('tap', 'edge', (event) => {
      setSelectedEdge(event.target.id())
      setSelectedNode(null)
    })
    cy.on('mouseover', 'edge', (event) => {
      event.target.addClass('hovered')
    })
    cy.on('mouseout', 'edge', (event) => {
      event.target.removeClass('hovered')
    })
    cy.on('tap', (event) => {
      if (event.target === cy) {
        setSelectedNode(null)
        setSelectedEdge(null)
      }
    })
    graphRef.current = cy
    return () => {
      cy.destroy()
      graphRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [graph])

  useEffect(() => {
    const cy = graphRef.current
    if (!cy) return
    cy.batch(() => {
      cy.nodes().forEach((node) => {
        node.data('fillColor', isDark ? '#1e293b' : '#f8fafc')
      })
    })
    cy.style(buildCytoscapeStyles(isDark))
  }, [isDark])

  useEffect(() => {
    const cy = graphRef.current
    if (!cy) return
    runLayout(cy, layoutName)
  }, [layoutName])

  useEffect(() => {
    const cy = graphRef.current
    if (!cy) return
    const term = search.trim().toLowerCase()
    cy.nodes().forEach((node) => {
      const matches = !term || String(node.data('label')).toLowerCase().includes(term)
      node.toggleClass('dimmed', !matches)
    })
  }, [search, graph])

  const selectedRelationship = graph?.edges.find((edge) => edge.id === selectedEdge)
  const selectedEntity = graph?.nodes.find((node) => node.id === selectedNode)
  const toggleType = (item: string) =>
    setTypes((current) => (current.includes(item) ? current.filter((type) => type !== item) : [...current, item]))

  const exportPng = () => {
    const cy = graphRef.current
    if (!cy) return
    const href = cy.png({ full: true, scale: 2, bg: isDark ? '#131924' : '#ffffff' })
    const anchor = document.createElement('a')
    anchor.href = href
    anchor.download = `cybertrace-graph-${caseId.slice(0, 8)}.png`
    anchor.click()
  }

  const exportJson = () => {
    if (!graph) return
    const payload = {
      case_id: caseId,
      layout: layoutName,
      stats: graph.stats,
      nodes: graph.nodes,
      edges: graph.edges,
    }
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `cybertrace-graph-${caseId.slice(0, 8)}.json`
    anchor.click()
    URL.revokeObjectURL(url)
  }

  const focusSelected = () => {
    const cy = graphRef.current
    if (!cy) return
    const id = selectedNode || selectedEdge
    if (!id) {
      cy.fit(undefined, 32)
      return
    }
    const ele = cy.getElementById(id)
    if (ele.nonempty()) {
      cy.fit(ele, 80)
      ele.select()
    }
  }

  return (
    <>
      <div className="graph-case-header">
        <div>
          <div className="case-eyebrow">RELATIONSHIP ANALYSIS</div>
          <h1>Evidence correlation graph</h1>
          <p>Exact CO_OCCURS_IN_RECORD edges only when distinct identifiers co-occur in the same parsed source chunk.</p>
        </div>
        <div className="graph-header-stats">
          <span><b>{graph?.stats.node_count ?? '—'}</b> Entities</span>
          <span><b>{graph?.stats.edge_count ?? '—'}</b> Supported links</span>
        </div>
      </div>

      <div className="graph-workspace-3col">
        <aside className="graph-filters">
          <div className="filter-heading"><Filter size={16} /><b>Graph filters</b></div>
          <label className="search-field graph-search">
            <Search size={15} />
            <input
              placeholder="Highlight entity…"
              aria-label="Find an entity in graph"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </label>
          <div className="filter-section">
            <b>Entity type</b>
            {ENTITY_TYPES.filter((type) => type !== 'ALL').map((type) => (
              <label className="check-row" key={type}>
                <input
                  type="checkbox"
                  checked={!types.length || types.includes(type)}
                  onChange={() => {
                    if (!types.length) setTypes(ENTITY_TYPES.filter((value) => value !== 'ALL' && value !== type))
                    else toggleType(type)
                  }}
                />
                <span className="entity-dot" style={{ backgroundColor: entityColor(type) }} />
                {entityLabel(type)}
              </label>
            ))}
            {types.length > 0 && (
              <button type="button" className="text-action reset-filter" onClick={() => setTypes([])}>
                Reset type filters
              </button>
            )}
          </div>
          <div className="filter-section">
            <b>Relationship confidence</b>
            {['ALL', 'EXACT', 'INFERRED'].map((item) => (
              <label className="radio-row" key={item}>
                <input type="radio" name="linkType" checked={linkType === item} onChange={() => setLinkType(item)} />
                {item === 'ALL' ? 'All relationships' : item === 'EXACT' ? 'Exact only' : 'Inferred only'}
              </label>
            ))}
            <small className="muted">Inferred edges are disabled per project policy.</small>
          </div>
          <div className="graph-legend">
            <b>Legend</b>
            <span><i className="legend-node exact" /> Verified entity</span>
            <span><i className="legend-line" /> Exact CO_OCCURS_IN_RECORD</span>
            <span><i className="legend-line inferred" /> Inferred (disabled)</span>
          </div>
        </aside>

        <Card className="graph-canvas-card">
          <div className="graph-toolbar">
            <div className="graph-toolbar-left">
              <span className="graph-toolbar-title"><GitBranch size={16} /> Graph</span>
              <select
                aria-label="Graph layout"
                className="graph-layout-select"
                value={layoutName}
                onChange={(event) => setLayoutName(event.target.value as GraphLayoutName)}
              >
                <option value="cose">Force-directed (cose)</option>
                <option value="breadthfirst">Hierarchical (breadthfirst)</option>
                <option value="circle">Circular (circle)</option>
                <option value="grid">Grid (grid)</option>
              </select>
            </div>
            <div className="graph-toolbar-actions">
              <button
                type="button"
                className="icon-button"
                aria-label="Zoom in"
                title="Zoom in"
                onClick={() => {
                  const cy = graphRef.current
                  if (cy) cy.zoom({ level: cy.zoom() + 0.15, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } })
                }}
              >
                <Plus size={14} />
              </button>
              <button
                type="button"
                className="icon-button"
                aria-label="Zoom out"
                title="Zoom out"
                onClick={() => {
                  const cy = graphRef.current
                  if (cy) cy.zoom({ level: Math.max(0.25, cy.zoom() - 0.15), renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } })
                }}
              >
                <Minus size={14} />
              </button>
              <button
                type="button"
                className="icon-button"
                aria-label="Fit graph to view"
                title="Fit to screen"
                onClick={() => graphRef.current?.fit(undefined, 32)}
              >
                <Focus size={14} />
              </button>
              <button
                type="button"
                className="icon-button"
                aria-label="Focus selected element"
                title="Focus selection"
                onClick={focusSelected}
              >
                <Crosshair size={14} />
              </button>
              <button
                type="button"
                className="icon-button"
                aria-label="Export graph as PNG"
                title="Export PNG"
                disabled={!graph?.nodes.length || accessibleList}
                onClick={exportPng}
              >
                <ImageDown size={14} />
              </button>
              <button
                type="button"
                className="icon-button"
                aria-label="Export graph as JSON"
                title="Export JSON"
                disabled={!graph?.nodes.length}
                onClick={exportJson}
              >
                <Download size={14} />
              </button>
              <button
                type="button"
                className={`icon-button ${accessibleList ? 'selected' : ''}`}
                aria-label="Toggle accessible relationship table"
                aria-pressed={accessibleList}
                title="Accessible table view"
                onClick={() => setAccessibleList(!accessibleList)}
              >
                <List size={15} />
              </button>
            </div>
          </div>

          {query.isLoading ? (
            <LoadingBlock />
          ) : query.isError ? (
            <ErrorBlock error={query.error} retry={() => void query.refetch()} />
          ) : !graph?.nodes.length ? (
            <EmptyBlock
              title="No entities available"
              description="Process evidence files to build the relationship graph."
              action={<Link to={`/cases/${caseId}/evidence/upload`} className="button button-primary">Upload evidence</Link>}
            />
          ) : (
            <>
              <div
                className={`cytoscape-canvas ${accessibleList ? 'canvas-hidden' : ''}`}
                ref={container}
                role="img"
                aria-label="Interactive evidence relationship graph. Select a node or edge to inspect source details."
              />
              {accessibleList && (
                <div className="accessible-graph-list">
                  <h3>Supported relationship table ({graph.edges.length})</h3>
                  {graph.edges.length ? (
                    <div className="table-scroll">
                      <table>
                        <thead>
                          <tr>
                            <th>Source</th>
                            <th>Relationship</th>
                            <th>Target</th>
                            <th>Link type</th>
                            <th>Supports</th>
                          </tr>
                        </thead>
                        <tbody>
                          {graph.edges.map((edge) => (
                            <tr
                              key={edge.id}
                              className={selectedEdge === edge.id ? 'row-selected' : ''}
                              onClick={() => {
                                setSelectedEdge(edge.id)
                                setSelectedNode(null)
                              }}
                            >
                              <td className="mono">{edge.source_entity}</td>
                              <td><code>{edge.relationship_type}</code></td>
                              <td className="mono">{edge.target_entity}</td>
                              <td><StatusPill value={edge.link_type} /></td>
                              <td className="mono">{edge.support_count}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <p className="muted small">No supported relationship edges exist yet. Entities still appear in the graph.</p>
                  )}
                </div>
              )}
            </>
          )}

          <div className="graph-canvas-footer">
            <span>Solid edges are exact same-record co-occurrences. Co-occurrence is not proof of identity.</span>
            <span>{graph?.stats.exact_count ?? 0} exact links</span>
          </div>
        </Card>

        <Card className="graph-side-inspector">
          <div className="inspector-header-bar">
            <div>
              <b>Graph inspector</b>
              <small>Node, edge, and chunk provenance</small>
            </div>
            {(selectedEntity || selectedRelationship) && (
              <button
                type="button"
                className="icon-button"
                aria-label="Clear graph selection"
                onClick={() => {
                  setSelectedNode(null)
                  setSelectedEdge(null)
                }}
              >
                <X size={15} />
              </button>
            )}
          </div>

          {!selectedEntity && !selectedRelationship && (
            <div className="inspector-empty-box">
              <p className="muted small">
                Select a node to inspect its normalized value and source occurrences, or select an edge to inspect the exact{' '}
                <code>CO_OCCURS_IN_RECORD</code> chunk citations.
              </p>
            </div>
          )}

          {selectedEntity && (
            <div className="inspector-body">
              <div className="inspector-eyebrow">ENTITY DETAILS</div>
              <h3 className="mono break-all">{selectedEntity.canonical_value}</h3>
              <span className={`entity-type-label type-${selectedEntity.entity_type.toLowerCase()}`}>
                <i />
                {entityLabel(selectedEntity.entity_type)}
              </span>
              <div className="inspector-stats">
                <span><b>{selectedEntity.occurrence_count}</b> occurrences</span>
                <span><b>{selectedEntity.evidence_count}</b> files</span>
              </div>
              <h4>Source occurrences</h4>
              {occurrences.isLoading ? (
                <LoadingBlock />
              ) : occurrences.data?.length ? (
                occurrences.data.slice(0, 6).map((source) => (
                  <div className="inspector-source" key={source.id}>
                    <SourceLink caseId={caseId} evidenceId={source.evidence_id} chunkId={source.chunk_id}>
                      {source.evidence_filename} · {source.source_reference}
                    </SourceLink>
                    <small>Raw: {source.raw_value} (chars {source.char_start ?? '—'}–{source.char_end ?? '—'})</small>
                  </div>
                ))
              ) : (
                <small className="muted">No occurrences found.</small>
              )}
              <Link className="button button-secondary button-full" to={`/cases/${caseId}/entities/${selectedEntity.id}`}>
                Open entity detail
              </Link>
            </div>
          )}

          {selectedRelationship && (
            <div className="inspector-body">
              <div className="inspector-eyebrow">RELATIONSHIP SUPPORT</div>
              <h3 className="mono break-all">
                {selectedRelationship.source_entity} ↔ {selectedRelationship.target_entity}
              </h3>
              <div className="inspector-badge-row">
                <StatusPill value={selectedRelationship.link_type} />
                <span className="mono-chip">{selectedRelationship.relationship_type}</span>
              </div>
              <p className="muted small">{selectedRelationship.explanation}</p>
              <div className="metadata-row"><span>Rule</span><code>{selectedRelationship.rule_id}</code></div>
              <div className="metadata-row"><span>Support records</span><b>{selectedRelationship.support_count}</b></div>
              <h4>Supporting chunk evidence</h4>
              {selectedRelationship.supports.map((support) => (
                <div className="inspector-source" key={support.id}>
                  <SourceLink caseId={caseId} evidenceId={support.evidence_id} chunkId={support.chunk_id}>
                    {support.filename} · {support.source_reference}
                  </SourceLink>
                  <small>{support.reason}</small>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </>
  )
}

export function TimelinePage() {
  const { caseId = '' } = useParams()
  const [search, setSearch] = useState('')
  const [evidence, setEvidence] = useState('')
  const [precisionFilter, setPrecisionFilter] = useState<'ALL' | 'EXACT' | 'WARNINGS'>('ALL')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')

  const filters = useMemo(
    () => ({
      search,
      evidence_id: evidence,
      date_from: dateFrom ? new Date(dateFrom).toISOString() : undefined,
      date_to: dateTo ? new Date(dateTo).toISOString() : undefined,
    }),
    [search, evidence, dateFrom, dateTo],
  )
  const query = useQuery({ queryKey: qk.events(caseId, filters), queryFn: () => api.events(caseId, filters) })
  const evidenceQuery = useQuery({
    queryKey: qk.evidence(caseId),
    queryFn: () => api.evidence(caseId, { page: 1, page_size: 100 }),
  })

  const filteredEvents = useMemo(() => {
    const items = query.data ?? []
    if (precisionFilter === 'EXACT') {
      return items.filter((e) => !hasMissingTimezoneWarning(e.timestamp_source, e.timestamp_precision))
    }
    if (precisionFilter === 'WARNINGS') {
      return items.filter((e) => hasMissingTimezoneWarning(e.timestamp_source, e.timestamp_precision))
    }
    return items
  }, [query.data, precisionFilter])

  const grouped = useMemo(() => {
    const groups = new Map<string, TimelineEvent[]>()
    filteredEvents.forEach((item) => {
      const day = new Date(item.event_time).toLocaleDateString(undefined, {
        year: 'numeric',
        month: 'long',
        day: 'numeric',
      })
      groups.set(day, [...(groups.get(day) || []), item])
    })
    return [...groups.entries()]
  }, [filteredEvents])

  const allEvents = query.data ?? []
  const warningCount = allEvents.filter((e) => hasMissingTimezoneWarning(e.timestamp_source, e.timestamp_precision)).length
  const sourceCount = new Set(allEvents.map((e) => e.evidence_id)).size

  const leftTimeline = (
    <div>
      <Card className="timeline-filter-card">
        <div className="timeline-filters">
          <label className="search-field">
            <Search size={15} />
            <input
              aria-label="Search timeline events"
              placeholder="Search event text…"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </label>
          <label className="filter-control">
            <CalendarDays size={15} />
            <span>From</span>
            <input type="date" aria-label="From date" value={dateFrom} onChange={(event) => setDateFrom(event.target.value)} />
          </label>
          <label className="filter-control">
            <CalendarDays size={15} />
            <span>To</span>
            <input type="date" aria-label="To date" value={dateTo} onChange={(event) => setDateTo(event.target.value)} />
          </label>
          <label className="filter-control">
            <Filter size={15} />
            <span>Evidence</span>
            <select aria-label="Filter by evidence" value={evidence} onChange={(event) => setEvidence(event.target.value)}>
              <option value="">All evidence</option>
              {evidenceQuery.data?.map((item) => (
                <option key={item.id} value={item.id}>{item.original_filename}</option>
              ))}
            </select>
          </label>
          <label className="filter-control">
            <span>Precision</span>
            <select
              aria-label="Filter by timestamp precision"
              value={precisionFilter}
              onChange={(event) => setPrecisionFilter(event.target.value as 'ALL' | 'EXACT' | 'WARNINGS')}
            >
              <option value="ALL">All timestamps</option>
              <option value="EXACT">Exact with timezone</option>
              <option value="WARNINGS">Timezone / date-only warnings</option>
            </select>
          </label>
          <button
            type="button"
            className="button button-quiet button-sm"
            onClick={() => {
              setSearch('')
              setEvidence('')
              setPrecisionFilter('ALL')
              setDateFrom('')
              setDateTo('')
            }}
          >
            <X size={14} /> Clear
          </button>
        </div>
      </Card>

      <div className="timeline-summary">
        <span><Clock3 size={15} /> {filteredEvents.length} timestamped source records</span>
        <span>Normalized to UTC and displayed in local timezone</span>
      </div>

      {query.isLoading ? (
        <LoadingBlock />
      ) : query.isError ? (
        <ErrorBlock error={query.error} retry={() => void query.refetch()} />
      ) : !filteredEvents.length ? (
        <Card>
          <EmptyBlock
            title="No timestamped events found"
            description="The timeline uses timestamps extracted from uploaded evidence and does not invent missing times."
            action={<Link className="button button-primary" to={`/cases/${caseId}/evidence/upload`}>Add evidence</Link>}
          />
        </Card>
      ) : (
        <div className="timeline-groups">
          {grouped.map(([day, events]) => (
            <section className="timeline-day" key={day}>
              <div className="timeline-day-label">
                <CalendarDays size={15} />
                {day}
                <span>{events.length} events</span>
              </div>
              <div className="timeline-track">
                {events.map((event) => {
                  const tzWarning = hasMissingTimezoneWarning(event.timestamp_source, event.timestamp_precision)
                  return (
                    <article className={`timeline-event ${event.timestamp_precision.toLowerCase()}`} key={event.id}>
                      <div className="timeline-marker"><Clock3 size={14} /></div>
                      <div className="timeline-event-card">
                        <div className="timeline-event-top">
                          <time>
                            {new Date(event.event_time).toLocaleTimeString(undefined, {
                              hour: '2-digit',
                              minute: '2-digit',
                              timeZoneName: 'short',
                            })}
                          </time>
                          <span className={`precision-badge precision-${event.timestamp_precision.toLowerCase()}`}>
                            {event.timestamp_precision.replaceAll('_', ' ')}
                          </span>
                          {tzWarning && (
                            <span className="tz-warning-badge">
                              <AlertTriangle size={11} /> Timezone / precision warning
                            </span>
                          )}
                          <SourceLink caseId={caseId} evidenceId={event.evidence_id} chunkId={event.chunk_id}>
                            {event.evidence_filename} · {event.source_reference}
                          </SourceLink>
                        </div>
                        <h3>{event.title}</h3>
                        <p>{event.description}</p>
                        <small className="mono muted">Original timestamp: {event.timestamp_source || '—'}</small>
                        {event.entities.length > 0 && (
                          <div className="entity-chip-list">
                            {event.entities.map((entity, index) => (
                              <Link key={`${entity.id}-${index}`} to={`/cases/${caseId}/entities/${entity.id}`} className="entity-chip">
                                <i className={`dot-${entity.entity_type.toLowerCase()}`} />
                                {entity.canonical_value}
                              </Link>
                            ))}
                          </div>
                        )}
                      </div>
                    </article>
                  )
                })}
              </div>
            </section>
          ))}
        </div>
      )}
    </div>
  )

  const rightIntegrity = (
    <div className="stacked-cards">
      <Card>
        <SectionHeading title="Timestamp integrity" subtitle="Observed values are preserved" />
        <div className="integrity-stats">
          <div className="integrity-row warning">
            <span><AlertTriangle size={14} /> Precision / TZ warnings</span>
            <b className="mono">{warningCount}</b>
          </div>
          <div className="integrity-row">
            <span>Exact timestamps</span>
            <b className="mono">{allEvents.length - warningCount}</b>
          </div>
          <div className="integrity-row">
            <span>Evidence sources</span>
            <b className="mono">{sourceCount}</b>
          </div>
        </div>
        <p className="muted small">
          Events are ordered by normalized UTC timestamp. Unparsed or date-only timestamps retain warnings and are never guessed.
        </p>
      </Card>
      <Card>
        <SectionHeading title="Evidence files" />
        {evidenceQuery.data?.length ? (
          <div className="recent-evidence-list">
            {evidenceQuery.data.slice(0, 6).map((item) => (
              <Link key={item.id} to={`/cases/${caseId}/evidence/${item.id}`} className="recent-evidence-row">
                <span className="file-type-mark">{item.file_extension.slice(1).toUpperCase()}</span>
                <span>
                  <b>{item.original_filename}</b>
                  <small>{item.event_count} timestamped events</small>
                </span>
                <StatusPill value={item.status} />
              </Link>
            ))}
          </div>
        ) : (
          <p className="muted small">No evidence files uploaded.</p>
        )}
      </Card>
    </div>
  )

  return (
    <>
      <PageTitle
        eyebrow="CASE ANALYSIS"
        title="Investigation timeline"
        subtitle="Events sorted by normalized UTC time with original timestamps, timezone warnings, and source links."
      />
      <div className="metric-grid metric-grid-four">
        <Metric label="Events in view" value={filteredEvents.length} />
        <Metric label="Total events" value={allEvents.length} />
        <Metric label="TZ / precision warnings" value={warningCount} />
        <Metric label="Evidence sources" value={sourceCount} />
      </div>
      <SplitPane left={leftTimeline} right={rightIntegrity} initialLeftPct={70} />
    </>
  )
}

export function FindingsPage() {
  const { caseId = '' } = useParams()
  const client = useQueryClient()
  const [search, setSearch] = useState('')
  const [severity, setSeverity] = useState('')
  const [status, setStatus] = useState('')
  const [selected, setSelected] = useState<string | null>(null)

  const query = useQuery({
    queryKey: qk.findings(caseId, { severity, status }),
    queryFn: () => api.findings(caseId, { severity, status, page: 1, page_size: 100 }),
  })
  const review = useMutation({
    mutationFn: ({ id, state }: { id: string; state: string }) => api.reviewFinding(caseId, id, state),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ['findings', caseId] })
      client.invalidateQueries({ queryKey: qk.caseSummary(caseId) })
      client.invalidateQueries({ queryKey: qk.case(caseId) })
      client.invalidateQueries({ queryKey: qk.dashboard })
    },
  })

  const allFindings = useMemo(() => query.data ?? [], [query.data])
  const visibleFindings = useMemo(() => {
    const needle = search.trim().toLowerCase()
    if (!needle) return allFindings
    return allFindings.filter((item) =>
      `${item.title} ${item.explanation} ${item.rule_id}`.toLowerCase().includes(needle),
    )
  }, [allFindings, search])

  const openCount = allFindings.filter((f) => f.status === 'NEW' || f.status === 'OPEN').length
  const reviewedCount = allFindings.filter((f) => f.status === 'REVIEWED' || f.status === 'CONFIRMED').length
  const highCount = allFindings.filter((f) => ['HIGH', 'CRITICAL'].includes(f.severity)).length

  const leftList = (
    <Card className="table-card">
      <div className="table-toolbar">
        <div className="table-toolbar-title">
          <b>{visibleFindings.length} findings</b>
          <span>Deterministic rule leads with source citations</span>
        </div>
        <div className="filters-row">
          <label className="search-field">
            <Search size={15} />
            <input
              aria-label="Search findings"
              placeholder="Search rule or explanation…"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </label>
          <label>
            <span className="visually-hidden">Filter severity</span>
            <select aria-label="Filter severity" value={severity} onChange={(event) => setSeverity(event.target.value)}>
              <option value="">All severities</option>
              <option value="CRITICAL">Critical</option>
              <option value="HIGH">High</option>
              <option value="MEDIUM">Medium</option>
              <option value="LOW">Low</option>
            </select>
          </label>
          <label>
            <span className="visually-hidden">Filter review state</span>
            <select aria-label="Filter review status" value={status} onChange={(event) => setStatus(event.target.value)}>
              <option value="">All statuses</option>
              <option value="NEW">New</option>
              <option value="OPEN">Open</option>
              <option value="CONFIRMED">Confirmed</option>
              <option value="REVIEWED">Reviewed</option>
              <option value="DISMISSED">Dismissed</option>
            </select>
          </label>
        </div>
      </div>

      {query.isLoading ? (
        <LoadingBlock />
      ) : query.isError ? (
        <ErrorBlock error={query.error} retry={() => void query.refetch()} />
      ) : !visibleFindings.length ? (
        <EmptyBlock
          title="No configured patterns detected"
          description="Deterministic rules flag findings only when repeated source identifiers, co-occurrences, or explicit trigger phrases are present."
        />
      ) : (
        <div className="finding-cards">
          {visibleFindings.map((finding: Finding) => {
            const expanded = selected === finding.id || visibleFindings.length <= 3
            return (
              <article className={`finding-card ${expanded ? 'finding-expanded' : ''}`} key={finding.id}>
                <button
                  type="button"
                  className="finding-card-main"
                  onClick={() => setSelected(selected === finding.id ? null : finding.id)}
                  aria-expanded={expanded}
                >
                  <span className={`severity-icon severity-${finding.severity.toLowerCase()}`}>
                    <ShieldAlert size={20} />
                  </span>
                  <span className="finding-main-copy">
                    <span className="finding-title-line">
                      <b>{finding.title}</b>
                      <StatusPill value={finding.severity} />
                      <StatusPill value={finding.status} />
                    </span>
                    <small>
                      {finding.rule_id} · {finding.finding_type} · {finding.supports.length} source record{finding.supports.length === 1 ? '' : 's'}
                      {finding.score != null ? ` · priority score ${finding.score}` : ''}
                    </small>
                    <span>{finding.explanation}</span>
                  </span>
                  <ChevronDown size={17} className={expanded ? 'rotate-180' : ''} />
                </button>
                {expanded && (
                  <div className="finding-detail">
                    <div>
                      <b>Rule explanation</b>
                      <p>{finding.explanation}</p>
                      <code>{finding.rule_id}</code>
                    </div>
                    {finding.entities.length > 0 && (
                      <div>
                        <b>Affected entities</b>
                        <div className="entity-chip-list">
                          {finding.entities.map((entity) => (
                            <Link key={entity.id} className="entity-chip" to={`/cases/${caseId}/entities/${entity.id}`}>
                              {entity.canonical_value}
                            </Link>
                          ))}
                        </div>
                      </div>
                    )}
                    <div>
                      <b>Supporting evidence citations</b>
                      {finding.supports.map((source) => (
                        <div className="finding-support-row" key={source.id}>
                          <SourceLink caseId={caseId} evidenceId={source.evidence_id} chunkId={source.chunk_id}>
                            {source.filename} · {source.source_reference}
                          </SourceLink>
                          <small>{source.reason}</small>
                        </div>
                      ))}
                    </div>
                    <div className="finding-actions">
                      {finding.status !== 'CONFIRMED' && (
                        <button
                          type="button"
                          className="button button-secondary button-sm"
                          disabled={review.isPending}
                          onClick={() => review.mutate({ id: finding.id, state: 'CONFIRMED' })}
                        >
                          <Check size={14} /> Confirm
                        </button>
                      )}
                      {finding.status !== 'DISMISSED' && (
                        <button
                          type="button"
                          className="button button-quiet button-sm"
                          disabled={review.isPending}
                          onClick={() => review.mutate({ id: finding.id, state: 'DISMISSED' })}
                        >
                          <X size={14} /> Dismiss
                        </button>
                      )}
                      {finding.status !== 'OPEN' && (
                        <button
                          type="button"
                          className="button button-quiet button-sm"
                          disabled={review.isPending}
                          onClick={() => review.mutate({ id: finding.id, state: 'OPEN' })}
                        >
                          <RotateCcw size={13} /> Mark Open
                        </button>
                      )}
                    </div>
                  </div>
                )}
              </article>
            )
          })}
        </div>
      )}
      {review.isError && (
        <div className="inline-alert danger">
          {review.error instanceof Error ? review.error.message : 'Finding state could not be updated.'}
        </div>
      )}
    </Card>
  )

  const rightPolicy = (
    <div className="stacked-cards">
      <Card>
        <SectionHeading title="Review policy" />
        <div className="policy-copy">
          <p>
            Findings are deterministic investigative leads. Marking a finding reviewed records investigator judgment; it does not establish criminal responsibility.
          </p>
          <p>
            Priority scores indicate triage order only and are never probabilities of guilt.
          </p>
          <p>
            Every finding retains its triggering rule ID and persisted evidence chunk citations.
          </p>
        </div>
      </Card>
    </div>
  )

  return (
    <>
      <PageTitle
        eyebrow="CASE ANALYSIS"
        title="Suspicious patterns"
        subtitle="Deterministic rules flag review leads only when their trigger data is present."
      />
      <div className="inline-alert info">
        <CircleHelp size={16} /> Findings are investigative leads. They do not establish criminal responsibility; review every source before drawing conclusions.
      </div>
      <div className="metric-grid metric-grid-four">
        <Metric label="Total findings" value={allFindings.length} />
        <Metric label="New / Open" value={openCount} />
        <Metric label="Reviewed / Confirmed" value={reviewedCount} />
        <Metric label="High / Critical" value={highCount} />
      </div>
      <SplitPane left={leftList} right={rightPolicy} initialLeftPct={72} />
    </>
  )
}
