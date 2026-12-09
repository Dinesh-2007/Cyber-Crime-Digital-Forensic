import { useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { ArrowDownToLine, ArrowLeft, ArrowRight, Check, File, FileText, RefreshCw,
  Search, ShieldCheck, UploadCloud, X } from 'lucide-react'
import { ApiError, api, downloadEvidence } from '../api'
import { qk } from '../query-keys'
import type { EvidenceRecord, Job } from '../types'
import { Card, EmptyBlock, ErrorBlock, formatBytes, formatDate, LoadingBlock, PageTitle,
  SectionHeading, StatusPill } from '../components/common'

const SUPPORTED = ['.txt', '.log', '.csv', '.json', '.xlsx', '.pdf', '.eml']

export function EvidencePage() {
  const { caseId = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const initialSearch = params.get('search') || ''
  const [search, setSearch] = useState(initialSearch)
  const status = params.get('status') || ''
  const query = useQuery({ queryKey: qk.evidence(caseId, { search: initialSearch, status }),
    queryFn: () => api.evidence(caseId, { search: initialSearch, status, page: 1, page_size: 100 }) })
  const client = useQueryClient()
  const retry = useMutation({ mutationFn: (evidenceId: string) => api.retryEvidence(caseId, evidenceId),
    onSuccess: () => { client.invalidateQueries({ queryKey: ['evidence', caseId] }); client.invalidateQueries({ queryKey: qk.jobs(caseId) }) } })
  const apply = (event: React.FormEvent) => { event.preventDefault(); setParams((previous) => { if (search) previous.set('search', search); else previous.delete('search'); return previous }) }
  const isLoading = query.isLoading
  return <>
    <PageTitle eyebrow="CASE EVIDENCE" title="Evidence repository" subtitle="Review uploaded source files, processing status, and integrity metadata." action={<Link className="button button-primary" to={`/cases/${caseId}/evidence/upload`}><UploadCloud size={16} /> Upload evidence</Link>} />
    <Card className="table-card"><div className="table-toolbar"><div className="table-toolbar-title"><b>Evidence files</b><span>{query.data?.length ?? '—'} files</span></div><div className="filters-row"><form className="search-field" onSubmit={apply}><Search size={16} /><input aria-label="Search evidence" placeholder="Search evidence…" value={search} onChange={(event) => setSearch(event.target.value)} /></form><select aria-label="Filter evidence status" value={status} onChange={(event) => setParams((previous) => { if (event.target.value) previous.set('status', event.target.value); else previous.delete('status'); return previous })}><option value="">All statuses</option><option value="QUEUED">Queued</option><option value="PROCESSING">Processing</option><option value="PROCESSED">Processed</option><option value="PARTIAL">Partial</option><option value="FAILED">Failed</option></select></div></div>
      {isLoading ? <LoadingBlock /> : query.isError ? <ErrorBlock error={query.error} retry={() => void query.refetch()} /> : !query.data?.length ? <EmptyBlock title="No evidence in this case" description="Add source files to begin deterministic extraction and correlation." action={<Link to={`/cases/${caseId}/evidence/upload`} className="button button-primary">Upload evidence</Link>} /> :
        <div className="table-scroll"><table><thead><tr><th>File name</th><th>Type</th><th>Size</th><th>SHA-256</th><th>Status</th><th>Entities</th><th>Events</th><th>Processing</th><th>Uploaded</th><th>Actions</th></tr></thead><tbody>{query.data.map((item) => <tr key={item.id}>
          <td><Link className="file-name-cell" to={`/cases/${caseId}/evidence/${item.id}`}><span className="file-type-mark"><FileText size={15} /></span><b>{item.original_filename}</b></Link>{item.duplicate_hash_warning && <small className="warning-text">Same hash already exists in this case</small>}</td>
          <td><span className="type-badge">{item.file_extension.toUpperCase().slice(1)}</span></td><td>{formatBytes(item.byte_size)}</td><td><code title={item.sha256}>{item.sha256.slice(0, 12)}…</code></td><td><StatusPill value={item.status} /></td><td>{item.entity_count}</td><td>{item.event_count}</td><td>{item.processing_ms == null ? '—' : `${item.processing_ms} ms`}</td><td>{formatDate(item.uploaded_at, true)}</td>
          <td className="action-cell"><Link className="icon-button table-icon" aria-label={`View ${item.original_filename}`} to={`/cases/${caseId}/evidence/${item.id}`}><File size={15} /></Link>{item.status === 'FAILED' && <button className="icon-button table-icon" aria-label={`Retry ${item.original_filename}`} disabled={retry.isPending} onClick={() => retry.mutate(item.id)}><RefreshCw size={15} /></button>}</td>
        </tr>)}</tbody></table></div>}
      {retry.isError && <div className="inline-alert danger">{retry.error instanceof Error ? retry.error.message : 'Retry could not be queued.'}</div>}
    </Card>
  </>
}

export function UploadPage() {
  const { caseId = '' } = useParams()
  const inputRef = useRef<HTMLInputElement>(null)
  const client = useQueryClient()
  const [selected, setSelected] = useState<File[]>([])
  const [dragging, setDragging] = useState(false)
  const [result, setResult] = useState<{ accepted: { evidence: EvidenceRecord; job_id: string }[]; rejected: { filename: string; message: string }[] } | null>(null)
  const [validation, setValidation] = useState<string[]>([])
  const addFiles = (files: FileList | File[]) => {
    const next: File[] = []
    const warnings: string[] = []
    Array.from(files).forEach((file) => {
      const extension = `.${file.name.split('.').pop()?.toLowerCase() || ''}`
      if (!SUPPORTED.includes(extension)) { warnings.push(`${file.name}: unsupported file type.`); return }
      if (file.size > 40 * 1024 * 1024) { warnings.push(`${file.name}: larger than the 40 MiB per-file limit.`); return }
      if (selected.some((item) => item.name === file.name && item.size === file.size) || next.some((item) => item.name === file.name && item.size === file.size)) return
      next.push(file)
    })
    setSelected((previous) => [...previous, ...next].slice(0, 10))
    if (files.length + selected.length > 10) warnings.push('No more than 10 files can be uploaded in one request.')
    setValidation(warnings)
    setResult(null)
  }
  const upload = useMutation({ mutationFn: () => api.upload(caseId, selected), onSuccess: (response) => {
    setResult(response); setSelected([]); client.invalidateQueries({ queryKey: ['evidence', caseId] });
    client.invalidateQueries({ queryKey: qk.case(caseId) }); client.invalidateQueries({ queryKey: qk.caseSummary(caseId) });
    client.invalidateQueries({ queryKey: qk.dashboard }); client.invalidateQueries({ queryKey: qk.jobs(caseId) })
  }, onError: (error) => setValidation([error instanceof ApiError ? `${error.message}${error.requestId ? ` Request ID: ${error.requestId}` : ''}` : 'Upload could not be completed.']) })
  return <>
    <PageTitle eyebrow="CASE EVIDENCE" title="Upload evidence" subtitle="Add supported source files. Each file is validated and processed independently." action={<Link to={`/cases/${caseId}/evidence`} className="button button-secondary"><ArrowLeft size={15} /> Evidence repository</Link>} />
    {result && <div className="inline-alert success"><Check size={16} /> {result.accepted.length} file{result.accepted.length === 1 ? '' : 's'} accepted for processing{result.rejected.length ? `; ${result.rejected.length} rejected.` : '.'}<Link to={`/cases/${caseId}/processing`}>Open processing monitor</Link></div>}
    <div className="upload-layout"><div className="upload-main">
      <Card><div className={`dropzone ${dragging ? 'dropzone-active' : ''}`} onDragEnter={(event) => { event.preventDefault(); setDragging(true) }} onDragOver={(event) => event.preventDefault()} onDragLeave={(event) => { if (event.currentTarget === event.target) setDragging(false) }} onDrop={(event) => { event.preventDefault(); setDragging(false); addFiles(event.dataTransfer.files) }}>
        <div className="dropzone-icon"><UploadCloud size={28} /></div><h2>Drag evidence files here</h2><p>or choose files from your device</p><button className="button button-secondary" type="button" onClick={() => inputRef.current?.click()}>Browse files</button><input ref={inputRef} type="file" className="visually-hidden" multiple accept={SUPPORTED.join(',')} onChange={(event) => { if (event.target.files) addFiles(event.target.files); event.target.value = '' }} />
        <small>Supports TXT, LOG, CSV, JSON, XLSX, PDF, and EML · Up to 40 MiB each · 10 files per upload</small>
      </div></Card>
      {!!validation.length && <div className="inline-alert warning validation-list"><div>{validation.map((item) => <div key={item}>{item}</div>)}</div><button className="icon-button" aria-label="Dismiss validation messages" onClick={() => setValidation([])}><X size={15} /></button></div>}
      {selected.length > 0 && <Card className="selected-files"><SectionHeading title={`Ready to upload (${selected.length})`} action={<button className="text-action" onClick={() => setSelected([])}>Remove all</button>} />{selected.map((file) => <div className="selected-file-row" key={`${file.name}-${file.size}`}><span className="file-type-mark"><FileText size={15} /></span><span className="selected-file-main"><b>{file.name}</b><small>{formatBytes(file.size)} · {file.name.split('.').pop()?.toUpperCase()}</small></span><span className="file-ready"><ShieldCheck size={15} /> Ready</span><button className="icon-button" aria-label={`Remove ${file.name}`} onClick={() => setSelected((items) => items.filter((item) => item !== file))}><X size={16} /></button></div>)}<div className="upload-actions"><span>Files are stored privately and hashed with SHA-256.</span><button className="button button-primary" onClick={() => upload.mutate()} disabled={upload.isPending}>{upload.isPending ? 'Uploading…' : 'Upload and process'} <ArrowRight size={15} /></button></div></Card>}
      {result?.rejected.map((item) => <div className="inline-alert danger" key={item.filename}>{item.filename}: {item.message}</div>)}
    </div><aside className="upload-aside"><Card><h3>Processing workflow</h3><div className="workflow-steps"><div><i>1</i><span><b>Validate & store</b><small>Type, size, SHA-256 and private storage</small></span></div><div><i>2</i><span><b>Extract entities</b><small>Email, phone, IP, URL and transaction IDs</small></span></div><div><i>3</i><span><b>Build evidence links</b><small>Occurrences retain source locations</small></span></div><div><i>4</i><span><b>Review results</b><small>Graph, timeline, findings and report</small></span></div></div></Card><Card className="security-callout"><ShieldCheck size={19} /><div><b>Evidence safety</b><p>Uploaded files are never executed. URLs found inside evidence are not visited.</p></div></Card></aside></div>
  </>
}

export function EvidenceViewerPage() {
  const { caseId = '', evidenceId = '' } = useParams()
  const query = useQuery({ queryKey: qk.evidenceContent(caseId, evidenceId), queryFn: () => api.evidenceContent(caseId, evidenceId) })
  if (query.isLoading) return <LoadingBlock label="Opening source evidence…" />
  if (query.isError) return <ErrorBlock error={query.error} retry={() => void query.refetch()} />
  if (!query.data) return <LoadingBlock label="Opening source evidence…" />
  const { evidence, chunks } = query.data
  return <>
    <div className="viewer-header"><div><div className="breadcrumb-mini"><Link to={`/cases/${caseId}`}>Case workspace</Link><span>/</span><Link to={`/cases/${caseId}/evidence`}>Evidence</Link><span>/</span>{evidence.original_filename}</div><PageTitle title={evidence.original_filename} subtitle={`${evidence.file_extension.toUpperCase().slice(1)} · ${formatBytes(evidence.byte_size)} · Uploaded ${formatDate(evidence.uploaded_at, true)}`} /></div><div className="viewer-actions"><StatusPill value={evidence.status} /><button className="button button-secondary" onClick={() => void downloadEvidence(caseId, evidenceId, evidence.original_filename)}><ArrowDownToLine size={15} /> Download original</button></div></div>
    {evidence.parser_warning && <div className="inline-alert warning">{evidence.parser_warning}</div>}
    <div className="viewer-grid"><div className="viewer-document"><Card><SectionHeading title="Source preview" action={<span className="source-integrity"><ShieldCheck size={15} /> SHA-256 verified at upload</span>} />{chunks.length ? <div className="source-chunks">{chunks.map((chunk) => <article className="source-chunk" id={chunk.id} key={chunk.id}><div className="source-chunk-head"><span>{chunk.source_reference}</span><span>{chunk.chunk_type}</span></div><pre>{chunk.text}</pre></article>)}</div> : <EmptyBlock title="No text preview available" description="This file may contain no extractable text. The original remains available for download." />}</Card></div>
      <aside className="viewer-inspector"><Card><h3>Evidence metadata</h3><dl className="metadata-list"><div><dt>Evidence ID</dt><dd className="mono">{evidence.id.slice(0, 12)}…</dd></div><div><dt>File size</dt><dd>{formatBytes(evidence.byte_size)}</dd></div><div><dt>SHA-256</dt><dd className="mono hash-value">{evidence.sha256}</dd></div><div><dt>Processing time</dt><dd>{evidence.processing_ms == null ? '—' : `${evidence.processing_ms} ms`}</dd></div><div><dt>Extracted entities</dt><dd>{evidence.entity_count}</dd></div><div><dt>Timestamped records</dt><dd>{evidence.event_count}</dd></div></dl></Card><EvidenceEntities caseId={caseId} evidenceId={evidenceId} /><Card><h3>Source pointers</h3><p className="muted small">Every extracted value links to its parsed line, row, page, message, or JSON field.</p></Card></aside></div>
  </>
}

function EvidenceEntities({ caseId, evidenceId }: { caseId: string; evidenceId: string }) {
  const query = useQuery({ queryKey: ['evidence-entities', caseId, evidenceId], queryFn: async () => {
    const result = await api.entities(caseId, { page: 1, page_size: 100 })
    const occurrences = await Promise.all(result.map(async (entity) => ({ entity, occurrences: (await api.occurrences(caseId, entity.id)).filter((item) => item.evidence_id === evidenceId) })))
    return occurrences.filter((item) => item.occurrences.length)
  } })
  return <Card><SectionHeading title="Extracted entities" />{query.isLoading ? <LoadingBlock /> : query.isError ? <ErrorBlock error={query.error} /> : !query.data?.length ? <p className="muted small">No entity occurrences were found in this file.</p> : <div className="entity-chip-list">{query.data.map(({ entity, occurrences }) => <Link key={entity.id} to={`/cases/${caseId}/entities/${entity.id}`} className="entity-result"><span className={`entity-dot dot-${entity.entity_type.toLowerCase()}`} /><span>{entity.canonical_value}<small>{entity.entity_type} · {occurrences.length} occurrence{occurrences.length === 1 ? '' : 's'}</small></span><ArrowRight size={13} /></Link>)}</div>}</Card>
}

export function ProcessingPage() {
  const { caseId = '' } = useParams()
  const client = useQueryClient()
  const jobs = useQuery({ queryKey: qk.jobs(caseId), queryFn: () => api.jobs(caseId), refetchInterval: (query) => query.state.data?.some((item) => ['QUEUED', 'PROCESSING'].includes(item.status)) ? 2500 : false })
  const retry = useMutation({ mutationFn: (evidenceId: string) => api.retryEvidence(caseId, evidenceId), onSuccess: () => {
    client.invalidateQueries({ queryKey: qk.jobs(caseId) }); client.invalidateQueries({ queryKey: ['evidence', caseId] })
  } })
  return <>
    <PageTitle eyebrow="CASE EVIDENCE" title="Evidence processing" subtitle="View independent parser jobs, attempts, and safe retry actions." action={<button className="button button-secondary" onClick={() => void jobs.refetch()}><RefreshCw size={15} /> Refresh</button>} />
    <Card className="table-card"><SectionHeading title="Processing jobs" />{jobs.isLoading ? <LoadingBlock /> : jobs.isError ? <ErrorBlock error={jobs.error} retry={() => void jobs.refetch()} /> : !jobs.data?.length ? <EmptyBlock title="No processing jobs" description="Upload evidence to create an independent processing job." /> : <div className="table-scroll"><table><thead><tr><th>Evidence file</th><th>Job ID</th><th>Parser</th><th>Status</th><th>Attempt</th><th>Started</th><th>Completed</th><th>Details</th><th>Action</th></tr></thead><tbody>{jobs.data.map((job: Job) => <tr key={job.id}><td><Link className="table-primary-link" to={`/cases/${caseId}/evidence/${job.evidence_id}`}>{job.filename}</Link></td><td><code>{job.id.slice(0, 10)}</code></td><td>{job.parser_name || '—'}</td><td><StatusPill value={job.status} /></td><td>{job.attempts}</td><td>{formatDate(job.started_at, true)}</td><td>{formatDate(job.completed_at, true)}</td><td>{job.error_message || '—'}</td><td>{job.status === 'FAILED' && <button className="button button-secondary button-sm" onClick={() => retry.mutate(job.evidence_id)} disabled={retry.isPending}><RefreshCw size={13} /> Retry</button>}</td></tr>)}</tbody></table></div>}</Card>
    {retry.isError && <div className="inline-alert danger">{retry.error instanceof Error ? retry.error.message : 'Retry could not be queued.'}</div>}
  </>
}
