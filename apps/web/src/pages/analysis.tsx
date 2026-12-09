import { useEffect, useMemo, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import cytoscape, { type Core } from 'cytoscape'
import { ArrowRight, CalendarDays, Check, ChevronDown, CircleHelp, Clock3,
  Filter, GitBranch, List, Search, ShieldAlert, X } from 'lucide-react'
import { api } from '../api'
import { qk } from '../query-keys'
import type { Finding, TimelineEvent } from '../types'
import { Card, EmptyBlock, ErrorBlock, formatDate, LoadingBlock, PageTitle, SectionHeading,
  SourceLink, StatusPill } from '../components/common'

const entityTypes = ['ALL', 'EMAIL', 'PHONE', 'IPV4', 'IPV6', 'URL', 'TRANSACTION_ID']
const entityLabel = (value: string) => value === 'TRANSACTION_ID' ? 'Transaction ID' : value === 'IPV4' || value === 'IPV6' ? 'IP address' : value[0] + value.slice(1).toLowerCase()

export function EntityPage() {
  const { caseId = '' } = useParams()
  const [type, setType] = useState('ALL')
  const [search, setSearch] = useState('')
  const query = useQuery({ queryKey: qk.entities(caseId, { type, search }), queryFn: () => api.entities(caseId, { entity_type: type, search, page: 1, page_size: 100 }) })
  return <>
    <PageTitle eyebrow="CASE ANALYSIS" title="Extracted entities" subtitle="Normalized identifiers with every occurrence linked back to its source." />
    <Card className="table-card"><div className="entity-tabs" role="tablist" aria-label="Entity type">{entityTypes.map((item) => <button key={item} role="tab" aria-selected={type === item} className={type === item ? 'selected' : ''} onClick={() => setType(item)}>{item === 'ALL' ? 'All entities' : entityLabel(item)}</button>)}</div>
      <div className="table-toolbar"><div className="table-toolbar-title"><b>{query.data?.length ?? '—'} entities</b><span>Exact normalization, no inferred identity merging</span></div><label className="search-field"><Search size={16} /><input aria-label="Search entities" placeholder="Search entities…" value={search} onChange={(event) => setSearch(event.target.value)} /></label></div>
      {query.isLoading ? <LoadingBlock /> : query.isError ? <ErrorBlock error={query.error} retry={() => void query.refetch()} /> : !query.data?.length ? <EmptyBlock title="No entities found" description={search ? 'Try a different search term.' : 'Entities appear after evidence files are processed.'} /> :
        <div className="table-scroll"><table><thead><tr><th>Entity value</th><th>Type</th><th>Occurrences</th><th>Evidence files</th><th>Relationships</th><th>First seen</th><th>Last seen</th><th /></tr></thead><tbody>{query.data.map((entity) => <tr key={entity.id}><td><Link className="entity-value-link" to={`/cases/${caseId}/entities/${entity.id}`}>{entity.canonical_value}</Link></td><td><span className={`entity-type-label type-${entity.entity_type.toLowerCase()}`}><i />{entityLabel(entity.entity_type)}</span></td><td>{entity.occurrence_count}</td><td>{entity.evidence_count}</td><td>{entity.relationship_count}</td><td>{formatDate(entity.first_seen_at, true)}</td><td>{formatDate(entity.last_seen_at, true)}</td><td><Link className="icon-button table-icon" aria-label={`Open ${entity.canonical_value}`} to={`/cases/${caseId}/entities/${entity.id}`}><ArrowRight size={15} /></Link></td></tr>)}</tbody></table></div>}
    </Card>
  </>
}

export function EntityDetailPage() {
  const { caseId = '', entityId = '' } = useParams()
  const entity = useQuery({ queryKey: qk.entity(caseId, entityId), queryFn: () => api.entity(caseId, entityId) })
  const occurrences = useQuery({ queryKey: qk.occurrences(caseId, entityId), queryFn: () => api.occurrences(caseId, entityId) })
  const relationships = useQuery({ queryKey: ['entity-relationships', caseId, entityId], queryFn: async () => {
    const result = await api.relationships(caseId, { page: 1, page_size: 100 })
    return result.filter((item) => item.source === entityId || item.target === entityId)
  } })
  if (entity.isLoading) return <LoadingBlock label="Loading entity detail…" />
  if (entity.isError) return <ErrorBlock error={entity.error} retry={() => void entity.refetch()} />
  if (!entity.data) return <LoadingBlock label="Loading entity detail…" />
  const item = entity.data
  return <>
    <div className="breadcrumb-mini"><Link to={`/cases/${caseId}/entities`}>Entities</Link><span>/</span>{item.entity_type}</div>
    <PageTitle eyebrow="ENTITY DETAIL" title={item.canonical_value} subtitle={`Canonical ${entityLabel(item.entity_type).toLowerCase()} · ${item.normalization_version || 'normalization v1'}`} />
    <div className="metric-grid metric-grid-three"><div className="metric-card"><div className="metric-head">Entity type</div><strong className="metric-string">{entityLabel(item.entity_type)}</strong></div><div className="metric-card"><div className="metric-head">Occurrences</div><strong>{item.occurrence_count}</strong></div><div className="metric-card"><div className="metric-head">Evidence files</div><strong>{item.evidence_count}</strong></div></div>
    <div className="analysis-two-column"><Card className="table-card"><SectionHeading title="Source occurrences" />{occurrences.isLoading ? <LoadingBlock /> : occurrences.isError ? <ErrorBlock error={occurrences.error} /> : !occurrences.data?.length ? <EmptyBlock title="No source occurrences" description="Occurrence records are not available for this entity." /> : <div className="occurrence-list">{occurrences.data.map((source) => <article className="occurrence-card" key={source.id}><div className="occurrence-top"><span className="mono-chip">{source.raw_value}</span><span className="source-pointer">{source.source_reference}</span><SourceLink caseId={caseId} evidenceId={source.evidence_id}>{source.evidence_filename}</SourceLink></div><pre>{source.source_text}</pre><small>Characters {source.char_start ?? '—'}–{source.char_end ?? '—'} · {source.extraction_rule}</small></article>)}</div>}</Card>
      <div className="stacked-cards"><Card><SectionHeading title="Related entities" />{relationships.isLoading ? <LoadingBlock /> : relationships.isError ? <ErrorBlock error={relationships.error} /> : !relationships.data?.length ? <EmptyBlock title="No relationships" description="This entity has no supported co-occurrence edges." /> : <div className="related-entity-list">{relationships.data.map((relation) => { const other = relation.source === entityId ? { id: relation.target, value: relation.target_entity, type: relation.target_type } : { id: relation.source, value: relation.source_entity, type: relation.source_type }; return <div key={relation.id} className="related-entity-row"><Link to={`/cases/${caseId}/entities/${other.id}`}><span className={`entity-dot dot-${other.type.toLowerCase()}`} />{other.value}</Link><span>{relation.link_type}</span></div> })}</div>}</Card><Card><SectionHeading title="Entity appearances" /><p className="muted small">Timeline events retain their own source timestamps. This identifier appears in {item.evidence_count} evidence files.</p><Link className="button button-secondary button-full" to={`/cases/${caseId}/timeline`}>Open timeline <ArrowRight size={14} /></Link></Card></div></div>
  </>
}

export function GraphPage() {
  const { caseId = '' } = useParams()
  const container = useRef<HTMLDivElement>(null)
  const graphRef = useRef<Core | null>(null)
  const [types, setTypes] = useState<string[]>([])
  const [linkType, setLinkType] = useState('ALL')
  const [search, setSearch] = useState('')
  const [selectedNode, setSelectedNode] = useState<string | null>(null)
  const [selectedEdge, setSelectedEdge] = useState<string | null>(null)
  const [accessibleList, setAccessibleList] = useState(false)
  const filters = useMemo(() => ({ entity_types: types.length ? types.join(',') : undefined, link_type: linkType }), [types, linkType])
  const query = useQuery({ queryKey: qk.graph(caseId, filters), queryFn: () => api.graph(caseId, filters) })
  const occurrences = useQuery({ queryKey: selectedNode ? qk.occurrences(caseId, selectedNode) : ['occurrences', caseId, 'none'],
    queryFn: () => api.occurrences(caseId, selectedNode!), enabled: Boolean(selectedNode) })
  const graph = query.data
  useEffect(() => {
    if (!container.current || !graph) return
    graphRef.current?.destroy()
    const elements = [
      ...graph.nodes.map((node) => ({ data: { id: node.id, label: node.canonical_value, entityType: node.entity_type,
        occurrenceCount: node.occurrence_count, evidenceCount: node.evidence_count } })),
      ...graph.edges.map((edge) => ({ data: { id: edge.id, source: edge.source, target: edge.target,
        linkType: edge.link_type, label: edge.relationship_type.replaceAll('_', ' ').toLowerCase(), supportCount: edge.support_count } })),
    ]
    const cy = cytoscape({ container: container.current, elements, minZoom: 0.25, maxZoom: 2.5,
      layout: { name: 'cose', animate: false, nodeRepulsion: () => 4800, idealEdgeLength: () => 150, padding: 30 },
      style: [
        { selector: 'node', style: { 'background-color': '#eaf3ff', 'border-width': 2, 'border-color': '#1769e0',
          label: 'data(label)', color: '#10233f', 'font-size': 11, 'font-weight': 600, 'text-wrap': 'wrap',
          'text-max-width': 120, width: 40, height: 40, 'text-valign': 'bottom', 'text-margin-y': 8,
          'overlay-opacity': 0, 'min-zoomed-font-size': 8 } },
        { selector: 'node[entityType = "EMAIL"]', style: { 'background-color': '#eaf3ff', 'border-color': '#1769e0', shape: 'round-rectangle' } },
        { selector: 'node[entityType = "PHONE"]', style: { 'background-color': '#e9f8f1', 'border-color': '#16835a', shape: 'ellipse' } },
        { selector: 'node[entityType *= "IP"]', style: { 'background-color': '#f2edff', 'border-color': '#7450c8', shape: 'diamond' } },
        { selector: 'node[entityType = "URL"]', style: { 'background-color': '#fff5dd', 'border-color': '#b97800', shape: 'hexagon' } },
        { selector: 'node[entityType = "TRANSACTION_ID"]', style: { 'background-color': '#fff0e4', 'border-color': '#cb6d17', shape: 'round-rectangle' } },
        { selector: 'edge', style: { width: 2, 'line-color': '#8fa7c2', 'target-arrow-color': '#8fa7c2', 'target-arrow-shape': 'triangle', 'curve-style': 'bezier', label: 'data(label)', 'font-size': 8, color: '#5f7189', 'text-background-color': '#fff', 'text-background-opacity': 0.9, 'text-background-padding': 2 } },
        { selector: 'edge[linkType = "INFERRED"]', style: { 'line-style': 'dashed', 'line-color': '#b97800', 'target-arrow-color': '#b97800' } },
        { selector: '.dimmed', style: { opacity: 0.14, 'text-opacity': 0.12 } },
        { selector: ':selected', style: { 'border-width': 4, 'border-color': '#0b4fb3', 'line-color': '#1769e0', 'target-arrow-color': '#1769e0' } },
      ] as cytoscape.StylesheetStyle[],
    })
    cy.on('tap', 'node', (event) => { setSelectedNode(event.target.id()); setSelectedEdge(null) })
    cy.on('tap', 'edge', (event) => { setSelectedEdge(event.target.id()); setSelectedNode(null) })
    cy.on('tap', (event) => { if (event.target === cy) { setSelectedNode(null); setSelectedEdge(null) } })
    graphRef.current = cy
    return () => { cy.destroy(); graphRef.current = null }
  }, [graph])
  useEffect(() => {
    const cy = graphRef.current
    if (!cy) return
    const term = search.trim().toLowerCase()
    cy.nodes().forEach((node) => { const matches = !term || String(node.data('label')).toLowerCase().includes(term); node.toggleClass('dimmed', !matches) })
  }, [search, graph])
  const selectedRelationship = graph?.edges.find((edge) => edge.id === selectedEdge)
  const selectedEntity = graph?.nodes.find((node) => node.id === selectedNode)
  const toggleType = (item: string) => setTypes((current) => current.includes(item) ? current.filter((type) => type !== item) : [...current, item])
  return <>
    <div className="graph-case-header"><div><div className="case-eyebrow">RELATIONSHIP ANALYSIS</div><h1>Evidence correlation graph</h1><p>Entity links are created only when identifiers co-occur in a parsed source record.</p></div><div className="graph-header-stats"><span><b>{graph?.stats.node_count ?? '—'}</b> Entities</span><span><b>{graph?.stats.edge_count ?? '—'}</b> Supported links</span></div></div>
    <div className="graph-workspace"><aside className="graph-filters"><div className="filter-heading"><Filter size={16} /><b>Graph filters</b></div><label className="search-field graph-search"><Search size={15} /><input placeholder="Find an entity…" aria-label="Find an entity in graph" value={search} onChange={(event) => setSearch(event.target.value)} /></label><div className="filter-section"><b>Entity type</b>{entityTypes.filter((type) => type !== 'ALL').map((type) => <label className="check-row" key={type}><input type="checkbox" checked={!types.length || types.includes(type)} onChange={() => { if (!types.length) setTypes(entityTypes.filter((value) => value !== 'ALL' && value !== type)); else toggleType(type) }} /><span className={`entity-dot dot-${type.toLowerCase()}`} />{entityLabel(type)}</label>)}{types.length > 0 && <button className="text-action reset-filter" onClick={() => setTypes([])}>Reset type filters</button>}</div><div className="filter-section"><b>Relationship confidence</b>{['ALL', 'EXACT', 'INFERRED'].map((item) => <label className="radio-row" key={item}><input type="radio" name="linkType" checked={linkType === item} onChange={() => setLinkType(item)} />{item === 'ALL' ? 'All relationships' : item === 'EXACT' ? 'Exact only' : 'Inferred only'}</label>)}<small className="muted">Inferred relationships are not currently generated.</small></div><div className="graph-legend"><b>Legend</b><span><i className="legend-node exact" /> Verified entity</span><span><i className="legend-node suspicious" /> Investigative lead</span><span><i className="legend-line" /> Exact supported link</span><span><i className="legend-line inferred" /> Inferred</span></div></aside>
      <Card className="graph-canvas-card"><div className="graph-toolbar"><span className="graph-toolbar-title"><GitBranch size={16} /> Relationship graph</span><div><button className="icon-button" aria-label="Zoom in" onClick={() => { const cy = graphRef.current; if (cy) cy.zoom({ level: cy.zoom() + 0.15, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } }) }}>+</button><button className="icon-button" aria-label="Zoom out" onClick={() => { const cy = graphRef.current; if (cy) cy.zoom({ level: cy.zoom() - 0.15, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } }) }}>−</button><button className="icon-button" aria-label="Fit graph to view" onClick={() => graphRef.current?.fit(undefined, 32)}>Fit</button><button className={`icon-button ${accessibleList ? 'selected' : ''}`} aria-label="Toggle accessible relationship list" aria-pressed={accessibleList} onClick={() => setAccessibleList(!accessibleList)}><List size={16} /></button></div></div>
        {query.isLoading ? <LoadingBlock /> : query.isError ? <ErrorBlock error={query.error} retry={() => void query.refetch()} /> : !graph?.nodes.length ? <EmptyBlock title="No entities available" description="Process evidence files to build the relationship graph." action={<Link to={`/cases/${caseId}/evidence/upload`} className="button button-primary">Upload evidence</Link>} /> : <><div className={`cytoscape-canvas ${accessibleList ? 'canvas-hidden' : ''}`} ref={container} role="img" aria-label="Interactive evidence relationship graph. Select a node or edge to inspect source details." />{accessibleList && <div className="accessible-graph-list"><h3>Supported relationship list</h3>{graph.edges.length ? graph.edges.map((edge) => <button key={edge.id} className="accessible-edge-row" onClick={() => { setSelectedEdge(edge.id); setSelectedNode(null) }}><span><b>{edge.source_entity}</b> connected to <b>{edge.target_entity}</b></span><StatusPill value={edge.link_type} /><small>{edge.support_count} source records</small></button>) : <p>No supported relationship edges exist yet. Entities still appear in the graph.</p>}</div>}{selectedEntity && <aside className="graph-inspector"><button className="inspector-close" aria-label="Close entity details" onClick={() => setSelectedNode(null)}><X size={16} /></button><div className="inspector-eyebrow">ENTITY DETAILS</div><h3>{selectedEntity.canonical_value}</h3><span className={`entity-type-label type-${selectedEntity.entity_type.toLowerCase()}`}><i />{entityLabel(selectedEntity.entity_type)}</span><div className="inspector-stats"><span><b>{selectedEntity.occurrence_count}</b> occurrences</span><span><b>{selectedEntity.evidence_count}</b> evidence files</span></div><h4>Source occurrences</h4>{occurrences.isLoading ? <LoadingBlock /> : occurrences.data?.length ? occurrences.data.slice(0, 8).map((source) => <div className="inspector-source" key={source.id}><SourceLink caseId={caseId} evidenceId={source.evidence_id}>{source.evidence_filename} · {source.source_reference}</SourceLink><small>Raw: {source.raw_value}</small></div>) : <small>No occurrences found.</small>}<Link className="button button-secondary button-full" to={`/cases/${caseId}/entities/${selectedEntity.id}`}>Open entity detail</Link></aside>}{selectedRelationship && <aside className="graph-inspector"><button className="inspector-close" aria-label="Close relationship details" onClick={() => setSelectedEdge(null)}><X size={16} /></button><div className="inspector-eyebrow">RELATIONSHIP SUPPORT</div><h3>{selectedRelationship.source_entity} ↔ {selectedRelationship.target_entity}</h3><StatusPill value={selectedRelationship.link_type} /><p>{selectedRelationship.explanation}</p><div className="metadata-row"><span>Rule</span><code>{selectedRelationship.rule_id}</code></div><div className="metadata-row"><span>Support records</span><b>{selectedRelationship.support_count}</b></div><h4>Supporting evidence</h4>{selectedRelationship.supports.map((support) => <div className="inspector-source" key={support.id}><SourceLink caseId={caseId} evidenceId={support.evidence_id}>{support.filename} · {support.source_reference}</SourceLink><small>{support.reason}</small></div>)}</aside>}</>}
        <div className="graph-canvas-footer"><span>Solid edges are exact same-record co-occurrences. No source is inferred from visual proximity.</span><span>{graph?.stats.exact_count ?? 0} exact links</span></div>
      </Card></div>
  </>
}

export function TimelinePage() {
  const { caseId = '' } = useParams()
  const [search, setSearch] = useState('')
  const [evidence, setEvidence] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')
  const filters = useMemo(() => ({ search, evidence_id: evidence, date_from: dateFrom ? new Date(dateFrom).toISOString() : undefined,
    date_to: dateTo ? new Date(dateTo).toISOString() : undefined }), [search, evidence, dateFrom, dateTo])
  const query = useQuery({ queryKey: qk.events(caseId, filters), queryFn: () => api.events(caseId, filters) })
  const evidenceQuery = useQuery({ queryKey: qk.evidence(caseId), queryFn: () => api.evidence(caseId, { page: 1, page_size: 100 }) })
  const grouped = useMemo(() => {
    const groups = new Map<string, TimelineEvent[]>()
    query.data?.forEach((item) => { const day = new Date(item.event_time).toLocaleDateString(undefined, { year: 'numeric', month: 'long', day: 'numeric' }); groups.set(day, [...(groups.get(day) || []), item]) })
    return [...groups.entries()]
  }, [query.data])
  return <>
    <PageTitle eyebrow="CASE ANALYSIS" title="Investigation timeline" subtitle="Events sorted by normalized UTC time with the original timestamp and source location preserved." />
    <Card className="timeline-filter-card"><div className="timeline-filters"><label className="search-field"><Search size={15} /><input aria-label="Search timeline events" placeholder="Search event text…" value={search} onChange={(event) => setSearch(event.target.value)} /></label><label className="filter-control"><CalendarDays size={15} /><span>From</span><input type="date" aria-label="From date" value={dateFrom} onChange={(event) => setDateFrom(event.target.value)} /></label><label className="filter-control"><CalendarDays size={15} /><span>To</span><input type="date" aria-label="To date" value={dateTo} onChange={(event) => setDateTo(event.target.value)} /></label><label className="filter-control"><Filter size={15} /><span>Evidence</span><select aria-label="Filter by evidence" value={evidence} onChange={(event) => setEvidence(event.target.value)}><option value="">All evidence</option>{evidenceQuery.data?.map((item) => <option key={item.id} value={item.id}>{item.original_filename}</option>)}</select></label><button className="button button-quiet button-sm" onClick={() => { setSearch(''); setEvidence(''); setDateFrom(''); setDateTo('') }}><X size={14} /> Clear</button></div></Card>
    <div className="timeline-summary"><span><Clock3 size={15} /> {query.data?.length ?? '—'} timestamped source records</span><span>Times display in your local timezone</span></div>
    {query.isLoading ? <LoadingBlock /> : query.isError ? <ErrorBlock error={query.error} retry={() => void query.refetch()} /> : !query.data?.length ? <Card><EmptyBlock title="No timestamped events found" description="The timeline uses timestamps extracted from uploaded evidence and does not invent missing times." action={<Link className="button button-primary" to={`/cases/${caseId}/evidence/upload`}>Add evidence</Link>} /></Card> : <div className="timeline-groups">{grouped.map(([day, events]) => <section className="timeline-day" key={day}><div className="timeline-day-label"><CalendarDays size={15} />{day}<span>{events.length} events</span></div><div className="timeline-track">{events.map((event) => <article className={`timeline-event ${event.timestamp_precision.toLowerCase()}`} key={event.id}><div className="timeline-marker"><Clock3 size={14} /></div><div className="timeline-event-card"><div className="timeline-event-top"><time>{new Date(event.event_time).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', timeZoneName: 'short' })}</time><span className={`precision-badge precision-${event.timestamp_precision.toLowerCase()}`}>{event.timestamp_precision.replaceAll('_', ' ')}</span><SourceLink caseId={caseId} evidenceId={event.evidence_id}>{event.evidence_filename} · {event.source_reference}</SourceLink></div><h3>{event.title}</h3><p>{event.description}</p>{event.entities.length > 0 && <div className="entity-chip-list">{event.entities.map((entity) => <Link key={entity.id} to={`/cases/${caseId}/entities/${entity.id}`} className="entity-chip"><i className={`dot-${entity.entity_type.toLowerCase()}`} />{entity.canonical_value}</Link>)}</div>}</div></article>)}</div></section>)}</div>}
  </>
}

export function FindingsPage() {
  const { caseId = '' } = useParams()
  const client = useQueryClient()
  const [severity, setSeverity] = useState('')
  const [status, setStatus] = useState('')
  const [selected, setSelected] = useState<string | null>(null)
  const query = useQuery({ queryKey: qk.findings(caseId, { severity, status }), queryFn: () => api.findings(caseId, { severity, status, page: 1, page_size: 100 }) })
  const review = useMutation({ mutationFn: ({ id, state }: { id: string; state: string }) => api.reviewFinding(caseId, id, state), onSuccess: () => {
    client.invalidateQueries({ queryKey: ['findings', caseId] }); client.invalidateQueries({ queryKey: qk.caseSummary(caseId) }); client.invalidateQueries({ queryKey: qk.dashboard })
  } })
  return <>
    <PageTitle eyebrow="CASE ANALYSIS" title="Suspicious patterns" subtitle="Deterministic rules flag review leads only when their trigger data is present." />
    <div className="inline-alert info"><CircleHelp size={16} /> Findings are investigative leads. They do not establish criminal responsibility; review every source before drawing conclusions.</div>
    <Card className="table-card"><div className="table-toolbar"><div className="table-toolbar-title"><b>{query.data?.length ?? '—'} findings</b><span>Each finding includes its triggering rule and source records</span></div><div className="filters-row"><label><span className="visually-hidden">Filter severity</span><select value={severity} onChange={(event) => setSeverity(event.target.value)}><option value="">All severities</option><option>CRITICAL</option><option>HIGH</option><option>MEDIUM</option><option>LOW</option></select></label><label><span className="visually-hidden">Filter review state</span><select value={status} onChange={(event) => setStatus(event.target.value)}><option value="">All review states</option><option value="NEW">New</option><option value="REVIEWED">Reviewed</option><option value="DISMISSED">Dismissed</option></select></label></div></div>
      {query.isLoading ? <LoadingBlock /> : query.isError ? <ErrorBlock error={query.error} retry={() => void query.refetch()} /> : !query.data?.length ? <EmptyBlock title="No configured patterns detected" description="The deterministic rules require repeated source identifiers, co-occurrence records, or explicit failed-login wording." /> : <div className="finding-cards">{query.data.map((finding: Finding) => <article className={`finding-card ${selected === finding.id ? 'finding-expanded' : ''}`} key={finding.id}><button className="finding-card-main" onClick={() => setSelected(selected === finding.id ? null : finding.id)} aria-expanded={selected === finding.id}><span className={`severity-icon severity-${finding.severity.toLowerCase()}`}><ShieldAlert size={20} /></span><span className="finding-main-copy"><span className="finding-title-line"><b>{finding.title}</b><StatusPill value={finding.status} /></span><small>{finding.rule_id} · {finding.severity} severity · {finding.supports.length} source records</small><span>{finding.explanation}</span></span><ChevronDown size={17} className={selected === finding.id ? 'rotate-180' : ''} /></button>
        {selected === finding.id && <div className="finding-detail"><div><b>Rule explanation</b><p>{finding.explanation}</p><code>{finding.rule_id}</code></div>{finding.entities.length > 0 && <div><b>Affected entities</b><div className="entity-chip-list">{finding.entities.map((entity) => <Link key={entity.id} className="entity-chip" to={`/cases/${caseId}/entities/${entity.id}`}>{entity.canonical_value}</Link>)}</div></div>}<div><b>Supporting evidence</b>{finding.supports.map((source) => <div className="finding-support-row" key={source.id}><SourceLink caseId={caseId} evidenceId={source.evidence_id}>{source.filename} · {source.source_reference}</SourceLink><small>{source.reason}</small></div>)}</div><div className="finding-actions">{finding.status !== 'REVIEWED' && <button className="button button-secondary button-sm" onClick={() => review.mutate({ id: finding.id, state: 'REVIEWED' })}><Check size={14} /> Mark reviewed</button>}{finding.status !== 'DISMISSED' && <button className="button button-quiet button-sm" onClick={() => review.mutate({ id: finding.id, state: 'DISMISSED' })}>Dismiss finding</button>}</div></div>}</article>)}</div>}
      {review.isError && <div className="inline-alert danger">{review.error instanceof Error ? review.error.message : 'Finding state could not be updated.'}</div>}
    </Card>
  </>
}
