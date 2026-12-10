import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import {
  AlertTriangle, ArrowDownToLine, ArrowLeft, ArrowRight, Check, Copy, ExternalLink,
  File, FileJson, FileText, Image as ImageIcon, Layers, RefreshCw, Search, ShieldAlert,
  ShieldCheck, SlidersHorizontal, Sparkles, UploadCloud, X,
} from 'lucide-react'
import { ApiError, api, downloadEvidence, downloadExtractedJson, fetchEvidencePreviewBlobUrl } from '../api'
import { qk } from '../query-keys'
import {
  evidenceCategoryLabel, formatBytes, formatDate, maskHash, MAX_FILES_PER_UPLOAD,
  SUPPORTED_EVIDENCE_EXTENSIONS, SUPPORTED_IMAGE_EXTENSIONS,
  validateEvidenceCandidate, validateImageEvidenceCandidate,
} from '../lib/format'
import type { EvidenceRecord, ExtractedJsonResponse, Job } from '../types'
import { SplitPane } from '../components/SplitPane'
import {
  Card, EmptyBlock, ErrorBlock, LoadingBlock, Metric, PageTitle, SectionHeading, StatusPill,
} from '../components/common'

function formatVtBadge(item: Pick<EvidenceRecord, 'vt_status' | 'vt_malicious_count' | 'vt_suspicious_count' | 'vt_harmless_count' | 'vt_undetected_count'>) {
  const status = (item.vt_status || 'NOT_CHECKED').toUpperCase()
  const total =
    (item.vt_malicious_count ?? 0) +
    (item.vt_suspicious_count ?? 0) +
    (item.vt_harmless_count ?? 0) +
    (item.vt_undetected_count ?? 0)
  if (status === 'MALICIOUS') {
    return { label: `MALICIOUS (${item.vt_malicious_count ?? 0}${total ? `/${total}` : ''})`, tone: 'malicious' }
  }
  if (status === 'SUSPICIOUS') {
    return { label: `SUSPICIOUS (${item.vt_suspicious_count ?? 0}${total ? `/${total}` : ''})`, tone: 'suspicious' }
  }
  if (status === 'CLEAN') return { label: 'CLEAN', tone: 'clean' }
  if (status === 'NOT_FOUND_IN_VT') return { label: 'NOT FOUND', tone: 'neutral' }
  if (status === 'SCAN_QUEUED') return { label: 'SCAN QUEUED', tone: 'neutral' }
  if (status === 'NOT_CHECKED') return { label: 'UNCHECKED', tone: 'neutral' }
  return { label: status.replaceAll('_', ' '), tone: 'neutral' }
}

function useEvidenceSelection(
  validator: (file: { name: string; size: number }) => { ok: true; extension: string } | { ok: false; reason: string },
) {
  const [selected, setSelected] = useState<File[]>([])
  const [validation, setValidation] = useState<string[]>([])

  const addFiles = (files: FileList | File[], onAdded?: () => void) => {
    const next: File[] = []
    const warnings: string[] = []
    Array.from(files).forEach((file) => {
      const check = validator(file)
      if (!check.ok) {
        warnings.push(check.reason)
        return
      }
      if (
        selected.some((item) => item.name === file.name && item.size === file.size) ||
        next.some((item) => item.name === file.name && item.size === file.size)
      ) {
        return
      }
      next.push(file)
    })
    if (files.length + selected.length > MAX_FILES_PER_UPLOAD) {
      warnings.push(`No more than ${MAX_FILES_PER_UPLOAD} files can be uploaded in one request.`)
    }
    setSelected((previous) => [...previous, ...next].slice(0, MAX_FILES_PER_UPLOAD))
    setValidation(warnings)
    onAdded?.()
  }

  return { selected, setSelected, validation, setValidation, addFiles }
}

function InlineDropUploader({
  caseId,
  onUploaded,
}: {
  caseId: string
  onUploaded?: () => void
}) {
  const inputRef = useRef<HTMLInputElement>(null)
  const client = useQueryClient()
  const { selected, setSelected, validation, setValidation, addFiles } = useEvidenceSelection(validateEvidenceCandidate)
  const [dragging, setDragging] = useState(false)
  const [selectedTemplateId, setSelectedTemplateId] = useState('')
  const [result, setResult] = useState<{
    accepted: { evidence: EvidenceRecord; job_id: string }[]
    rejected: { filename: string; message: string }[]
  } | null>(null)

  const limitsQuery = useQuery({
    queryKey: qk.uploadLimits(caseId),
    queryFn: () => api.uploadLimits(caseId),
    enabled: Boolean(caseId),
  })

  const templatesQuery = useQuery({
    queryKey: qk.mappingTemplates(caseId),
    queryFn: () => api.mappingTemplates(caseId),
    enabled: Boolean(caseId),
  })

  const acceptedIds = result?.accepted.map((item) => item.evidence.id) ?? []
  const trackedAcceptedQuery = useQuery({
    queryKey: ['upload-accepted-tracked', caseId, acceptedIds],
    enabled: acceptedIds.length > 0,
    queryFn: () => Promise.all(acceptedIds.map((id) => api.getEvidence(caseId, id))),
    refetchInterval: (q) => (q.state.data?.some((item) => ['QUEUED', 'PROCESSING'].includes(item.status)) ? 2000 : false),
  })

  const upload = useMutation({
    mutationFn: () => api.upload(caseId, selected, selectedTemplateId || undefined),
    onSuccess: (response) => {
      setResult(response)
      setSelected([])
      client.invalidateQueries({ queryKey: ['evidence', caseId] })
      client.invalidateQueries({ queryKey: qk.schemas(caseId) })
      client.invalidateQueries({ queryKey: qk.case(caseId) })
      client.invalidateQueries({ queryKey: qk.caseSummary(caseId) })
      client.invalidateQueries({ queryKey: qk.dashboard })
      client.invalidateQueries({ queryKey: qk.jobs(caseId) })
      onUploaded?.()
    },
    onError: (error) => {
      setValidation([
        error instanceof ApiError
          ? `${error.message}${error.requestId ? ` (Request ID: ${error.requestId})` : ''}`
          : 'Upload could not be completed.',
      ])
    },
  })

  const liveAccepted = trackedAcceptedQuery.data ?? result?.accepted.map((item) => item.evidence) ?? []
  const limits = limitsQuery.data

  return (
    <div className="vault-uploader">
      {result && (
        <div className="inline-alert success">
          <Check size={16} />
          <span>
            {result.accepted.length} file{result.accepted.length === 1 ? '' : 's'} accepted for processing
            {result.rejected.length ? `; ${result.rejected.length} rejected.` : '.'}
          </span>
          <Link to={`/cases/${caseId}/processing`}>Open processing monitor</Link>
        </div>
      )}

      {liveAccepted.length > 0 && (
        <Card className="selected-files">
          <SectionHeading
            title="Detected category, encoding & schema status"
            subtitle="Live intake classification for recently uploaded evidence"
          />
          {liveAccepted.map((ev) => (
            <div className="selected-file-row" key={ev.id}>
              <span className="file-type-mark"><FileText size={15} /></span>
              <span className="selected-file-main">
                <b>{ev.original_filename}</b>
                <small>
                  Category: {evidenceCategoryLabel(ev.evidence_category)} · Encoding: {ev.detected_encoding || 'detecting…'}
                  {ev.ocr_status ? ` · OCR: ${ev.ocr_status}` : ''}
                </small>
              </span>
              {ev.schema_status && <StatusPill value={ev.schema_status} />}
              <StatusPill value={ev.status} />
              {ev.schema_id && (
                <Link className="button button-secondary button-sm" to={`/cases/${caseId}/evidence/${ev.id}/schema`}>
                  <Layers size={13} /> Schema &amp; mapping
                </Link>
              )}
              <Link className="text-action" to={`/cases/${caseId}/evidence/${ev.id}`}>Open</Link>
            </div>
          ))}
        </Card>
      )}

      <div
        className={`dropzone ${dragging ? 'dropzone-active' : ''}`}
        onDragEnter={(event) => {
          event.preventDefault()
          setDragging(true)
        }}
        onDragOver={(event) => event.preventDefault()}
        onDragLeave={(event) => {
          if (event.currentTarget === event.target) setDragging(false)
        }}
        onDrop={(event) => {
          event.preventDefault()
          setDragging(false)
          addFiles(event.dataTransfer.files, () => setResult(null))
        }}
      >
        <div className="dropzone-icon"><UploadCloud size={26} /></div>
        <h2>Drag evidence files here</h2>
        <p>or choose files from your device</p>
        <button className="button button-secondary" type="button" onClick={() => inputRef.current?.click()}>
          Browse files
        </button>
        <input
          ref={inputRef}
          type="file"
          aria-label="Evidence file input"
          className="visually-hidden"
          multiple
          accept={SUPPORTED_EVIDENCE_EXTENSIONS.join(',')}
          onChange={(event) => {
            if (event.target.files) addFiles(event.target.files, () => setResult(null))
            event.target.value = ''
          }}
        />
        <small>
          Supports TXT, LOG, CSV, JSON, XML, XLSX, PDF, EML, and OCR PNG/JPG · Up to 40 MiB each · {limits?.max_files_per_request ?? MAX_FILES_PER_UPLOAD} files per upload
          {limits?.ocr_engine ? ` · Local OCR: ${limits.ocr_engine} (${limits.ocr_available ? 'ready' : 'unavailable'})` : ''}
        </small>
      </div>

      {(templatesQuery.data?.length ?? 0) > 0 && (
        <div className="upload-template-bar">
          <label className="filter-control">
            <Layers size={14} />
            <span>Mapping template (optional)</span>
            <select
              aria-label="Pre-apply mapping template"
              value={selectedTemplateId}
              onChange={(e) => setSelectedTemplateId(e.target.value)}
            >
              <option value="">Auto-discover &amp; suggest</option>
              {templatesQuery.data!.map((tpl) => (
                <option key={tpl.id} value={tpl.id}>
                  {tpl.name} ({tpl.field_count} fields)
                </option>
              ))}
            </select>
          </label>
        </div>
      )}

      {!!validation.length && (
        <div className="inline-alert danger validation-list" role="alert">
          <div>
            {validation.map((item) => (
              <div key={item}>{item}</div>
            ))}
          </div>
          <button
            type="button"
            className="icon-button"
            aria-label="Dismiss validation messages"
            onClick={() => setValidation([])}
          >
            <X size={15} />
          </button>
        </div>
      )}

      {selected.length > 0 && (
        <Card className="selected-files">
          <SectionHeading
            title={`Ready to upload (${selected.length})`}
            action={<button type="button" className="text-action" onClick={() => setSelected([])}>Remove all</button>}
          />
          {selected.map((file) => {
            const ext = file.name.split('.').pop()?.toUpperCase() || ''
            const isOcrImage = ['PNG', 'JPG', 'JPEG'].includes(ext)
            return (
              <div className="selected-file-row" key={`${file.name}-${file.size}`}>
                <span className="file-type-mark">{isOcrImage ? <ImageIcon size={15} /> : <FileText size={15} />}</span>
                <span className="selected-file-main">
                  <b>{file.name}</b>
                  <small>
                    {formatBytes(file.size)} · {ext}
                    {isOcrImage ? ' · Local OCR extraction' : ''}
                  </small>
                </span>
                <span className="file-ready"><ShieldCheck size={15} /> Ready</span>
                <button
                  type="button"
                  className="icon-button"
                  aria-label={`Remove ${file.name}`}
                  onClick={() => setSelected((items) => items.filter((item) => item !== file))}
                >
                  <X size={16} />
                </button>
              </div>
            )
          })}
          <div className="upload-actions">
            <span>Files are stored privately, hashed with SHA-256, and profiled for schema discovery.</span>
            <button
              type="button"
              className="button button-primary"
              onClick={() => upload.mutate()}
              disabled={upload.isPending}
            >
              {upload.isPending ? 'Uploading…' : 'Upload and process'} <ArrowRight size={15} />
            </button>
          </div>
        </Card>
      )}

      {result?.rejected.map((item, index) => (
        <div className="inline-alert danger" role="alert" key={`${item.filename}-${index}`}>
          {item.filename}: {item.message}
        </div>
      ))}
    </div>
  )
}

function ImageAiDropUploader({
  caseId,
  onUploaded,
}: {
  caseId: string
  onUploaded?: () => void
}) {
  const inputRef = useRef<HTMLInputElement>(null)
  const client = useQueryClient()
  const { selected, setSelected, validation, setValidation, addFiles } = useEvidenceSelection(validateImageEvidenceCandidate)
  const [dragging, setDragging] = useState(false)
  const [trackedIds, setTrackedIds] = useState<string[]>([])
  const [rejected, setRejected] = useState<{ filename: string; message: string }[]>([])
  const [previewData, setPreviewData] = useState<Record<string, ExtractedJsonResponse>>({})
  const [openPreviewId, setOpenPreviewId] = useState<string | null>(null)

  const trackedQuery = useQuery({
    queryKey: ['image-ai-tracked', caseId, trackedIds],
    enabled: trackedIds.length > 0,
    queryFn: async () => {
      const items = await Promise.all(trackedIds.map((id) => api.getEvidence(caseId, id)))
      return items
    },
    refetchInterval: (q) => (q.state.data?.some((item) => ['QUEUED', 'PROCESSING'].includes(item.status)) ? 2500 : false),
  })

  useEffect(() => {
    if (!trackedQuery.data?.length) return
    const done = trackedQuery.data.some((item) => ['PROCESSED', 'PARTIAL', 'FAILED'].includes(item.status))
    if (done) {
      client.invalidateQueries({ queryKey: ['evidence', caseId] })
      client.invalidateQueries({ queryKey: qk.schemas(caseId) })
      client.invalidateQueries({ queryKey: qk.case(caseId) })
      client.invalidateQueries({ queryKey: qk.caseSummary(caseId) })
      client.invalidateQueries({ queryKey: qk.dashboard })
      client.invalidateQueries({ queryKey: qk.jobs(caseId) })
    }
  }, [trackedQuery.data, caseId, client])

  const upload = useMutation({
    mutationFn: () => api.uploadImages(caseId, selected),
    onSuccess: (response) => {
      const newIds = response.accepted.map((item) => item.evidence.id)
      setTrackedIds((previous) => [...newIds, ...previous.filter((id) => !newIds.includes(id))])
      setRejected(response.rejected)
      setSelected([])
      client.invalidateQueries({ queryKey: ['evidence', caseId] })
      client.invalidateQueries({ queryKey: qk.case(caseId) })
      client.invalidateQueries({ queryKey: qk.jobs(caseId) })
      onUploaded?.()
    },
    onError: (error) => {
      setValidation([
        error instanceof ApiError
          ? `${error.message}${error.requestId ? ` (Request ID: ${error.requestId})` : ''}`
          : 'Image upload could not be completed.',
      ])
    },
  })

  const retry = useMutation({
    mutationFn: (evidenceId: string) => api.retryEvidence(caseId, evidenceId),
    onSuccess: () => {
      void trackedQuery.refetch()
      client.invalidateQueries({ queryKey: ['evidence', caseId] })
      client.invalidateQueries({ queryKey: qk.jobs(caseId) })
    },
  })

  const toggleJsonPreview = async (evidenceId: string) => {
    if (openPreviewId === evidenceId) {
      setOpenPreviewId(null)
      return
    }
    if (!previewData[evidenceId]) {
      const jsonResp = await api.evidenceExtractedJson(caseId, evidenceId)
      setPreviewData((previous) => ({ ...previous, [evidenceId]: jsonResp }))
    }
    setOpenPreviewId(evidenceId)
  }

  return (
    <div className="vault-uploader">
      <div
        className={`dropzone image-dropzone ${dragging ? 'dropzone-active' : ''}`}
        onDragEnter={(event) => {
          event.preventDefault()
          setDragging(true)
        }}
        onDragOver={(event) => event.preventDefault()}
        onDragLeave={(event) => {
          if (event.currentTarget === event.target) setDragging(false)
        }}
        onDrop={(event) => {
          event.preventDefault()
          setDragging(false)
          addFiles(event.dataTransfer.files, () => setRejected([]))
        }}
      >
        <div className="dropzone-icon"><Sparkles size={25} /></div>
        <h2>Drag image evidence here</h2>
        <p>AI extracts important text, identifiers, and timestamps and converts each image into a JSON file</p>
        <button className="button button-secondary" type="button" onClick={() => inputRef.current?.click()}>
          <ImageIcon size={15} /> Browse images
        </button>
        <input
          ref={inputRef}
          type="file"
          aria-label="Image AI JSON file input"
          className="visually-hidden"
          multiple
          accept={`image/*,${SUPPORTED_IMAGE_EXTENSIONS.join(',')}`}
          onChange={(event) => {
            if (event.target.files) addFiles(event.target.files, () => setRejected([]))
            event.target.value = ''
          }}
        />
        <small>Supports PNG, JPG, JPEG, WEBP, GIF, BMP, TIFF, AVIF, ICO, SVG, and other image types · Up to 40 MiB each</small>
      </div>

      {!!validation.length && (
        <div className="inline-alert danger validation-list" role="alert">
          <div>
            {validation.map((item) => (
              <div key={item}>{item}</div>
            ))}
          </div>
          <button
            type="button"
            className="icon-button"
            aria-label="Dismiss image validation messages"
            onClick={() => setValidation([])}
          >
            <X size={15} />
          </button>
        </div>
      )}

      {selected.length > 0 && (
        <Card className="selected-files">
          <SectionHeading
            title={`Images queued for AI → JSON (${selected.length})`}
            action={<button type="button" className="text-action" onClick={() => setSelected([])}>Remove all</button>}
          />
          {selected.map((file) => (
            <div className="selected-file-row" key={`${file.name}-${file.size}`}>
              <span className="file-type-mark"><ImageIcon size={15} /></span>
              <span className="selected-file-main">
                <b>{file.name}</b>
                <small>{formatBytes(file.size)} · {file.name.split('.').pop()?.toUpperCase()} → AI JSON</small>
              </span>
              <span className="file-ready"><ShieldCheck size={15} /> Ready</span>
              <button
                type="button"
                className="icon-button"
                aria-label={`Remove ${file.name}`}
                onClick={() => setSelected((items) => items.filter((item) => item !== file))}
              >
                <X size={16} />
              </button>
            </div>
          ))}
          <div className="upload-actions">
            <span>Original image is hashed with SHA-256 and converted into a structured JSON evidence file.</span>
            <button
              type="button"
              className="button button-primary"
              onClick={() => upload.mutate()}
              disabled={upload.isPending}
            >
              {upload.isPending ? 'Uploading images…' : 'Extract text & convert to JSON'} <ArrowRight size={15} />
            </button>
          </div>
        </Card>
      )}

      {rejected.map((item, index) => (
        <div className="inline-alert danger" role="alert" key={`${item.filename}-${index}`}>
          {item.filename}: {item.message}
        </div>
      ))}

      {(trackedQuery.data?.length ?? 0) > 0 && (
        <Card className="selected-files ai-conversion-list">
          <SectionHeading
            title="AI image to JSON conversions"
            subtitle="Extracted JSON files are ingested into case entities, timeline, graph, and search."
            action={<Link to={`/cases/${caseId}/processing`} className="text-action">Processing monitor</Link>}
          />
          {trackedQuery.data!.map((item) => {
            const jsonFilename = item.extracted_json_filename || `${item.original_filename}.extracted.json`
            const isPreviewOpen = openPreviewId === item.id
            return (
              <div className="ai-conversion-item" key={item.id}>
                <div className="selected-file-row">
                  <span className="file-type-mark"><FileJson size={15} /></span>
                  <span className="selected-file-main">
                    <b>{item.original_filename}</b>
                    <small>
                      {item.has_extracted_json ? `Converted to ${jsonFilename}` : 'Running AI vision extraction…'}
                      {item.evidence_category ? ` · ${evidenceCategoryLabel(item.evidence_category)}` : ''}
                      {item.failure_message ? ` · ${item.failure_message}` : ''}
                    </small>
                  </span>
                  <StatusPill value={item.status} />
                  {item.has_extracted_json && (
                    <>
                      <button
                        type="button"
                        className="button button-secondary button-sm"
                        onClick={() => void toggleJsonPreview(item.id)}
                      >
                        <FileJson size={14} /> {isPreviewOpen ? 'Hide JSON' : 'Preview JSON'}
                      </button>
                      <button
                        type="button"
                        className="button button-primary button-sm"
                        onClick={() => void downloadExtractedJson(caseId, item.id, jsonFilename)}
                      >
                        <ArrowDownToLine size={14} /> Download JSON
                      </button>
                    </>
                  )}
                  {item.status === 'FAILED' && (
                    <button
                      type="button"
                      className="button button-secondary button-sm"
                      onClick={() => retry.mutate(item.id)}
                      disabled={retry.isPending}
                    >
                      <RefreshCw size={14} /> Retry
                    </button>
                  )}
                  <Link className="text-action" to={`/cases/${caseId}/evidence/${item.id}`}>Open</Link>
                </div>
                {isPreviewOpen && previewData[item.id] && (
                  <pre className="json-preview-pre">{JSON.stringify(previewData[item.id].content, null, 2)}</pre>
                )}
              </div>
            )
          })}
        </Card>
      )}
    </div>
  )
}

export function EvidencePage() {
  const { caseId = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const initialSearch = params.get('search') || ''
  const [search, setSearch] = useState(initialSearch)
  const [quickUploadMode, setQuickUploadMode] = useState<'file' | 'image' | null>(null)
  const [copiedId, setCopiedId] = useState<string | null>(null)
  const status = params.get('status') || ''
  const category = params.get('category') || ''

  const query = useQuery({
    queryKey: qk.evidence(caseId, { search: initialSearch, status, evidence_category: category }),
    queryFn: () =>
      api.evidence(caseId, {
        search: initialSearch,
        status,
        evidence_category: category || undefined,
        page: 1,
        page_size: 100,
      }),
    refetchInterval: (q) => (q.state.data?.some((item) => ['QUEUED', 'PROCESSING'].includes(item.status)) ? 2500 : false),
  })
  const client = useQueryClient()
  const retry = useMutation({
    mutationFn: (evidenceId: string) => api.retryEvidence(caseId, evidenceId),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ['evidence', caseId] })
      client.invalidateQueries({ queryKey: qk.jobs(caseId) })
    },
  })

  const reprocess = useMutation({
    mutationFn: (evidenceId: string) => api.reprocessEvidence(caseId, evidenceId, { preserve_confirmed_mappings: true }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ['evidence', caseId] })
      client.invalidateQueries({ queryKey: qk.jobs(caseId) })
      client.invalidateQueries({ queryKey: qk.schemas(caseId) })
    },
  })

  const checkVt = useMutation({
    mutationFn: (evidenceId: string) => api.checkEvidenceVirusTotal(caseId, evidenceId, false),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ['evidence', caseId] })
      client.invalidateQueries({ queryKey: qk.caseRisk(caseId) })
      client.invalidateQueries({ queryKey: qk.case(caseId) })
      client.invalidateQueries({ queryKey: ['findings', caseId] })
    },
  })

  const apply = (event: React.FormEvent) => {
    event.preventDefault()
    setParams((previous) => {
      if (search) previous.set('search', search)
      else previous.delete('search')
      return previous
    })
  }

  const copyHash = async (item: EvidenceRecord) => {
    try {
      await navigator.clipboard.writeText(item.sha256)
      setCopiedId(item.id)
      window.setTimeout(() => setCopiedId((cur) => (cur === item.id ? null : cur)), 1500)
    } catch {
      // Clipboard unavailable in insecure contexts
    }
  }

  const allItems = query.data ?? []
  const processedCount = allItems.filter((item) => ['PROCESSED', 'PARTIAL'].includes(item.status)).length
  const inFlightCount = allItems.filter((item) => ['QUEUED', 'PROCESSING'].includes(item.status)).length
  const warningCount = allItems.filter((item) => Boolean(item.parser_warning || item.failure_message)).length

  return (
    <>
      <PageTitle
        eyebrow="CASE EVIDENCE"
        title="Evidence repository"
        subtitle="Original files are stored privately with SHA-256 integrity records, detected categories, schema discovery, and live job status."
        action={
          <>
            <Link className="button button-secondary" to={`/cases/${caseId}/schemas`}>
              <Layers size={15} /> Schema &amp; mapping
            </Link>
            <button
              type="button"
              className="button button-secondary"
              onClick={() => setQuickUploadMode((value) => (value === 'file' ? null : 'file'))}
            >
              <UploadCloud size={15} /> {quickUploadMode === 'file' ? 'Hide dropzone' : 'Quick upload'}
            </button>
            <button
              type="button"
              className="button button-secondary"
              onClick={() => setQuickUploadMode((value) => (value === 'image' ? null : 'image'))}
            >
              <Sparkles size={15} /> {quickUploadMode === 'image' ? 'Hide image AI' : 'Image upload (AI)'}
            </button>
            <Link className="button button-primary" to={`/cases/${caseId}/evidence/upload`}>
              <UploadCloud size={16} /> Upload evidence
            </Link>
          </>
        }
      />

      {quickUploadMode && (
        <div className="vault-dropzone-wrap">
          <div className="upload-switcher" role="tablist" aria-label="Evidence upload mode">
            <button
              type="button"
              role="tab"
              aria-selected={quickUploadMode === 'file'}
              className={`upload-switcher-tab ${quickUploadMode === 'file' ? 'active' : ''}`}
              onClick={() => setQuickUploadMode('file')}
            >
              <FileText size={14} /> Document, XML, OCR &amp; log files
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={quickUploadMode === 'image'}
              className={`upload-switcher-tab ${quickUploadMode === 'image' ? 'active' : ''}`}
              onClick={() => setQuickUploadMode('image')}
            >
              <Sparkles size={14} /> Image files (AI → JSON)
            </button>
          </div>
          {quickUploadMode === 'file' ? <InlineDropUploader caseId={caseId} /> : <ImageAiDropUploader caseId={caseId} />}
        </div>
      )}

      <div className="metric-grid metric-grid-four">
        <Metric label="Total files" value={allItems.length} />
        <Metric label="Processed" value={processedCount} />
        <Metric label="Queued / processing" value={inFlightCount} />
        <Metric label="Warnings / failures" value={warningCount} />
      </div>

      <Card className="table-card">
        <div className="table-toolbar">
          <div className="table-toolbar-title">
            <b>Evidence files</b>
            <span>{allItems.length} files</span>
          </div>
          <div className="filters-row">
            <form className="search-field" onSubmit={apply}>
              <Search size={16} />
              <input
                aria-label="Search evidence"
                placeholder="Search filename or SHA-256…"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </form>
            <select
              aria-label="Filter evidence category"
              value={category}
              onChange={(event) => {
                setParams((previous) => {
                  if (event.target.value) previous.set('category', event.target.value)
                  else previous.delete('category')
                  return previous
                })
              }}
            >
              <option value="">All categories</option>
              <option value="STRUCTURED_COMMUNICATION">Structured Communication</option>
              <option value="CDR">CDR</option>
              <option value="GPS_RECORD">GPS Record</option>
              <option value="NETWORK_AUTH_LOG">Network / Auth Log</option>
              <option value="FINANCIAL_RECORD">Financial Record</option>
              <option value="IMAGE_OCR">Image OCR</option>
              <option value="GENERIC_STRUCTURED">Generic Structured</option>
              <option value="GENERIC_LOG">Generic Log</option>
              <option value="GENERIC_DOCUMENT">Generic Document</option>
            </select>
            <select
              aria-label="Filter evidence status"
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
              <option value="QUEUED">Queued</option>
              <option value="PROCESSING">Processing</option>
              <option value="PROCESSED">Processed</option>
              <option value="PARTIAL">Partial</option>
              <option value="FAILED">Failed</option>
            </select>
          </div>
        </div>

        {query.isLoading ? (
          <LoadingBlock />
        ) : query.isError ? (
          <ErrorBlock error={query.error} retry={() => void query.refetch()} />
        ) : !allItems.length ? (
          <EmptyBlock
            title="No evidence in this case"
            description="Add source files to begin deterministic extraction, schema discovery, and correlation."
            action={<Link to={`/cases/${caseId}/evidence/upload`} className="button button-primary">Upload evidence</Link>}
          />
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>File name</th>
                  <th>Type &amp; category</th>
                  <th>Encoding &amp; schema</th>
                  <th>Size</th>
                  <th>SHA-256</th>
                  <th>File risk</th>
                  <th>VT status</th>
                  <th>Status</th>
                  <th>Entities</th>
                  <th>Events</th>
                  <th>Uploaded</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {allItems.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <Link className="file-name-cell" to={`/cases/${caseId}/evidence/${item.id}`}>
                        <span className="file-type-mark"><FileText size={15} /></span>
                        <b>{item.original_filename}</b>
                      </Link>
                      {item.duplicate_hash_warning && (
                        <small className="warning-text">Same SHA-256 hash already exists in this case</small>
                      )}
                      {item.parser_warning && (
                        <small className="warning-text"><AlertTriangle size={11} /> {item.parser_warning}</small>
                      )}
                      {item.failure_message && (
                        <small className="error-inline-text">{item.failure_message}</small>
                      )}
                    </td>
                    <td>
                      <div className="evidence-type-stack">
                        <div>
                          <span className="type-badge">{item.file_extension.toUpperCase().slice(1)}</span>
                          {item.source_type === 'IMAGE_AI' && <span className="ai-badge">AI → JSON</span>}
                          {item.source_type === 'IMAGE_OCR' && <span className="ai-badge">OCR</span>}
                        </div>
                        {item.evidence_category && (
                          <small className="muted">{evidenceCategoryLabel(item.evidence_category)}</small>
                        )}
                      </div>
                    </td>
                    <td>
                      <div className="evidence-type-stack">
                        <span className="mono-chip">{item.detected_encoding || 'utf-8'}</span>
                        {item.schema_id ? (
                          <Link className="source-link" to={`/cases/${caseId}/evidence/${item.id}/schema`}>
                            {item.field_count ?? 0} fields
                            {(item.ambiguous_field_count ?? 0) > 0 ? ` (${item.ambiguous_field_count} ambig)` : ''}
                          </Link>
                        ) : (
                          <small className="muted">{item.schema_status || '—'}</small>
                        )}
                      </div>
                    </td>
                    <td>{formatBytes(item.byte_size)}</td>
                    <td>
                      <div className="hash-cell">
                        <code title={item.sha256}>{maskHash(item.sha256, 12)}</code>
                        <button
                          type="button"
                          className="icon-button table-icon"
                          aria-label={`Copy SHA-256 for ${item.original_filename}`}
                          onClick={() => void copyHash(item)}
                        >
                          {copiedId === item.id ? <Check size={13} /> : <Copy size={13} />}
                        </button>
                      </div>
                    </td>
                    <td>
                      <span className={`risk-pill risk-${(item.risk_level || 'LOW').toLowerCase()}`}>
                        {item.risk_score ?? 0} · {item.risk_level || 'LOW'}
                      </span>
                    </td>
                    <td>
                      {(() => {
                        const vt = formatVtBadge(item)
                        return <span className={`vt-badge vt-${vt.tone}`}>{vt.label}</span>
                      })()}
                    </td>
                    <td><StatusPill value={item.status} /></td>
                    <td className="mono">{item.entity_count}</td>
                    <td className="mono">{item.investigation_event_count ?? item.event_count}</td>
                    <td>{formatDate(item.uploaded_at, true)}</td>
                    <td className="action-cell">
                      <button
                        type="button"
                        className="icon-button table-icon"
                        aria-label={`Check VirusTotal for ${item.original_filename}`}
                        title="Check VirusTotal"
                        disabled={checkVt.isPending}
                        onClick={() => checkVt.mutate(item.id)}
                      >
                        <ShieldAlert size={15} />
                      </button>
                      <Link
                        className="icon-button table-icon"
                        aria-label={`View ${item.original_filename}`}
                        title="Open evidence viewer"
                        to={`/cases/${caseId}/evidence/${item.id}`}
                      >
                        <File size={15} />
                      </Link>
                      {item.schema_id && (
                        <Link
                          className="icon-button table-icon"
                          aria-label={`Schema mapping for ${item.original_filename}`}
                          title="Schema discovery & field mapping"
                          to={`/cases/${caseId}/evidence/${item.id}/schema`}
                        >
                          <Layers size={15} />
                        </Link>
                      )}
                      {item.has_extracted_json && (
                        <button
                          type="button"
                          className="icon-button table-icon"
                          aria-label={`Download extracted JSON for ${item.original_filename}`}
                          title="Download extracted JSON"
                          onClick={() =>
                            void downloadExtractedJson(
                              caseId,
                              item.id,
                              item.extracted_json_filename || `${item.original_filename}.extracted.json`,
                            )
                          }
                        >
                          <FileJson size={15} />
                        </button>
                      )}
                      {item.status === 'FAILED' ? (
                        <button
                          type="button"
                          className="icon-button table-icon"
                          aria-label={`Retry ${item.original_filename}`}
                          title="Retry failed job"
                          disabled={retry.isPending}
                          onClick={() => retry.mutate(item.id)}
                        >
                          <RefreshCw size={15} />
                        </button>
                      ) : item.status !== 'PROCESSING' && (
                        <button
                          type="button"
                          className="icon-button table-icon"
                          aria-label={`Reprocess ${item.original_filename}`}
                          title="Idempotent reprocess (preserves confirmed mappings)"
                          disabled={reprocess.isPending}
                          onClick={() => reprocess.mutate(item.id)}
                        >
                          <RefreshCw size={15} />
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {(retry.isError || reprocess.isError) && (
          <div className="inline-alert danger">
            {((retry.error || reprocess.error) instanceof Error
              ? (retry.error || reprocess.error)!.message
              : 'Action could not be queued.')}
          </div>
        )}
      </Card>
    </>
  )
}

export function UploadPage() {
  const { caseId = '' } = useParams()
  return (
    <>
      <PageTitle
        eyebrow="CASE EVIDENCE"
        title="Upload evidence"
        subtitle="Add supported source files. Each file is validated, hashed, profiled for schema discovery, and processed independently."
        action={
          <Link to={`/cases/${caseId}/evidence`} className="button button-secondary">
            <ArrowLeft size={15} /> Evidence repository
          </Link>
        }
      />
      <div className="upload-layout">
        <div className="upload-main">
          <Card>
            <SectionHeading
              title="Document, structured, XML, OCR & log evidence"
              subtitle="Deterministic parsing & schema discovery for TXT, LOG, CSV, JSON, XML, XLSX, PDF, EML, and OCR PNG/JPG files."
            />
            <InlineDropUploader caseId={caseId} />
          </Card>
          <Card>
            <SectionHeading
              title="Image evidence (AI text → JSON)"
              subtitle="Accepts all image formats, extracts important text and identifiers with AI vision, and converts each image into a JSON file."
            />
            <ImageAiDropUploader caseId={caseId} />
          </Card>
        </div>
        <aside className="upload-aside">
          <Card>
            <h3>Processing workflow</h3>
            <div className="workflow-steps">
              <div><i>1</i><span><b>Validate &amp; store</b><small>Allowlisted format, encoding detection, SHA-256 and private storage</small></span></div>
              <div><i>2</i><span><b>Schema discovery</b><small>Profiles columns, nested JSON paths, XML attributes, and unknown fields</small></span></div>
              <div><i>3</i><span><b>AI image → JSON / Local OCR</b><small>Vision AI or local PaddleOCR/RapidOCR extracts text into structured records</small></span></div>
              <div><i>4</i><span><b>Dynamic mapping &amp; extraction</b><small>Maps canonical fields, flags ambiguities for review, and builds 5W1H events</small></span></div>
              <div><i>5</i><span><b>Review results</b><small>Schema workspace, entity explorer, graph, timeline, and traceable report</small></span></div>
            </div>
          </Card>
          <Card className="security-callout">
            <ShieldCheck size={19} />
            <div>
              <b>Evidence safety</b>
              <p>Uploaded files are never executed. Disallowed executables or scripts are rejected, and URLs in evidence are never visited.</p>
            </div>
          </Card>
        </aside>
      </div>
    </>
  )
}

export function EvidenceViewerPage() {
  const { caseId = '', evidenceId = '' } = useParams()
  const location = useLocation()
  const client = useQueryClient()
  const targetChunkId = location.hash.replace(/^#/, '')
  const [imagePreviewUrl, setImagePreviewUrl] = useState<string | null>(null)
  const query = useQuery({
    queryKey: qk.evidenceContent(caseId, evidenceId),
    queryFn: () => api.evidenceContent(caseId, evidenceId),
  })
  const extractedJsonQuery = useQuery({
    queryKey: ['evidence-extracted-json', caseId, evidenceId],
    enabled: Boolean(query.data?.evidence.has_extracted_json),
    queryFn: () => api.evidenceExtractedJson(caseId, evidenceId),
  })

  const reprocessMutation = useMutation({
    mutationFn: () => api.reprocessEvidence(caseId, evidenceId, { preserve_confirmed_mappings: true }),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: qk.evidenceContent(caseId, evidenceId) })
      client.invalidateQueries({ queryKey: ['evidence', caseId] })
      client.invalidateQueries({ queryKey: qk.jobs(caseId) })
    },
  })

  const vtCheckMutation = useMutation({
    mutationFn: (submitIfMissing: boolean) => api.checkEvidenceVirusTotal(caseId, evidenceId, submitIfMissing),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: qk.evidenceContent(caseId, evidenceId) })
      client.invalidateQueries({ queryKey: ['evidence', caseId] })
      client.invalidateQueries({ queryKey: qk.caseRisk(caseId) })
      client.invalidateQueries({ queryKey: qk.case(caseId) })
      client.invalidateQueries({ queryKey: ['findings', caseId] })
    },
  })

  useEffect(() => {
    const ev = query.data?.evidence
    if (!ev || !['IMAGE_AI', 'IMAGE_OCR'].includes(ev.source_type || '')) return
    const safeRasterMimes = new Set(['image/png', 'image/jpeg', 'image/webp', 'image/gif', 'image/bmp', 'image/avif', 'image/x-icon'])
    if (!safeRasterMimes.has(ev.detected_mime_type)) return
    let active = true
    let createdUrl: string | null = null
    void fetchEvidencePreviewBlobUrl(caseId, evidenceId, ev.detected_mime_type)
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
  }, [caseId, evidenceId, query.data?.evidence])

  useEffect(() => {
    if (!targetChunkId || !query.data) return
    const el = document.getElementById(targetChunkId)
    if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }, [targetChunkId, query.data])

  if (query.isLoading) return <LoadingBlock label="Opening source evidence…" />
  if (query.isError) return <ErrorBlock error={query.error} retry={() => void query.refetch()} />
  if (!query.data) return <LoadingBlock label="Opening source evidence…" />

  const { evidence, chunks } = query.data

  const leftDoc = (
    <div className="viewer-left-stack">
      {imagePreviewUrl && (
        <Card className="viewer-doc-card">
          <SectionHeading
            title="Source image"
            subtitle="Original uploaded image preserved privately under SHA-256 verification"
          />
          <div className="image-preview-frame">
            <img src={imagePreviewUrl} alt={evidence.original_filename} />
          </div>
        </Card>
      )}
      {extractedJsonQuery.data && (
        <Card className="viewer-doc-card">
          <SectionHeading
            title="AI-extracted JSON"
            subtitle={extractedJsonQuery.data.filename}
            action={
              <button
                type="button"
                className="button button-secondary button-sm"
                onClick={() => void downloadExtractedJson(caseId, evidenceId, extractedJsonQuery.data!.filename)}
              >
                <ArrowDownToLine size={14} /> Download JSON
              </button>
            }
          />
          <pre className="json-preview-pre">{JSON.stringify(extractedJsonQuery.data.content, null, 2)}</pre>
        </Card>
      )}
      <Card className="viewer-doc-card">
        <SectionHeading
          title="Source chunks"
          subtitle={`${chunks.length} parsed record${chunks.length === 1 ? '' : 's'}`}
          action={<span className="source-integrity"><ShieldCheck size={15} /> SHA-256 verified at upload</span>}
        />
        {chunks.length ? (
          <div className="source-chunks">
            {chunks.map((chunk) => (
              <article
                className={`source-chunk ${targetChunkId === chunk.id ? 'source-chunk-highlighted' : ''}`}
                id={chunk.id}
                key={chunk.id}
              >
                <div className="source-chunk-head">
                  <span>{chunk.source_reference}</span>
                  <span>{chunk.chunk_type}</span>
                </div>
                <pre>{chunk.text}</pre>
                {chunk.raw_record && Object.keys(chunk.raw_record).length > 0 && (
                  <details className="raw-record-details">
                    <summary>Raw record &amp; unmapped attributes ({Object.keys(chunk.raw_record).length} keys)</summary>
                    <pre>{JSON.stringify(chunk.raw_record, null, 2)}</pre>
                  </details>
                )}
              </article>
            ))}
          </div>
        ) : (
          <EmptyBlock
            title="No text preview available"
            description="This file may contain no extractable text. The original remains available for download."
          />
        )}
      </Card>
    </div>
  )

  const vtInfo = formatVtBadge(evidence)

  const rightInspector = (
    <aside className="viewer-inspector">
      <Card>
        <SectionHeading
          title="File risk & VirusTotal"
          action={
            <span className={`risk-pill risk-${(evidence.risk_level || 'LOW').toLowerCase()}`}>
              {evidence.risk_score ?? 0} · {evidence.risk_level || 'LOW'}
            </span>
          }
        />
        <div className="vt-inspector-panel">
          <div className="vt-status-row">
            <span className={`vt-badge vt-${vtInfo.tone}`}>{vtInfo.label}</span>
            {evidence.vt_report?.vt_link && (
              <a
                className="source-link"
                href={evidence.vt_report.vt_link}
                target="_blank"
                rel="noreferrer"
              >
                VirusTotal report <ExternalLink size={12} />
              </a>
            )}
          </div>
          <div className="inspector-mini-grid">
            <div><small>Malicious</small><b>{evidence.vt_malicious_count ?? 0}</b></div>
            <div><small>Suspicious</small><b>{evidence.vt_suspicious_count ?? 0}</b></div>
            <div><small>Harmless</small><b>{evidence.vt_harmless_count ?? 0}</b></div>
          </div>
          {evidence.vt_report?.flagging_engines && evidence.vt_report.flagging_engines.length > 0 && (
            <div className="field-micro-badges">
              {evidence.vt_report.flagging_engines.slice(0, 8).map((eng) => (
                <span key={eng.engine} className="micro-badge suspicious-badge">
                  {eng.engine}: {eng.result}
                </span>
              ))}
            </div>
          )}
          {evidence.risk_factors && evidence.risk_factors.length > 0 && (
            <div className="risk-factors-list">
              {evidence.risk_factors.slice(0, 4).map((rf, idx) => (
                <div className="risk-factor-row" key={`${rf.code || idx}`}>
                  <span><b>{rf.label || rf.code}</b></span>
                  {typeof rf.points === 'number' && <span className="mono-chip">+{rf.points}</span>}
                </div>
              ))}
            </div>
          )}
          <div className="vt-action-buttons">
            <button
              type="button"
              className="button button-secondary button-sm"
              disabled={vtCheckMutation.isPending}
              onClick={() => vtCheckMutation.mutate(false)}
            >
              <ShieldAlert size={13} /> Check VirusTotal
            </button>
            <button
              type="button"
              className="button button-secondary button-sm"
              disabled={vtCheckMutation.isPending}
              onClick={() => vtCheckMutation.mutate(true)}
            >
              <UploadCloud size={13} /> Upload &amp; Scan VT
            </button>
          </div>
          {vtCheckMutation.isError && (
            <small className="error-inline-text">
              {vtCheckMutation.error instanceof Error ? vtCheckMutation.error.message : 'VirusTotal check failed.'}
            </small>
          )}
        </div>
      </Card>
      <Card>
        <h3>Evidence metadata</h3>
        <dl className="metadata-list">
          <div><dt>Evidence ID</dt><dd className="mono">{evidence.id.slice(0, 12)}…</dd></div>
          <div><dt>Category</dt><dd>{evidenceCategoryLabel(evidence.evidence_category)}</dd></div>
          <div><dt>Detected encoding</dt><dd className="mono">{evidence.detected_encoding || '—'}</dd></div>
          <div><dt>Schema status</dt><dd>{evidence.schema_status || '—'} ({evidence.field_count ?? 0} fields)</dd></div>
          {evidence.ocr_status && <div><dt>OCR status</dt><dd>{evidence.ocr_status}</dd></div>}
          <div><dt>File size</dt><dd>{formatBytes(evidence.byte_size)}</dd></div>
          <div><dt>MIME type</dt><dd className="mono">{evidence.detected_mime_type}</dd></div>
          <div><dt>SHA-256</dt><dd className="mono hash-value">{evidence.sha256}</dd></div>
          <div><dt>Processing time</dt><dd>{evidence.processing_ms == null ? '—' : `${evidence.processing_ms} ms`}</dd></div>
          <div><dt>Extracted entities</dt><dd>{evidence.entity_count}</dd></div>
          <div><dt>Investigation events</dt><dd>{evidence.investigation_event_count ?? evidence.event_count}</dd></div>
        </dl>
      </Card>
      <EvidenceEntities caseId={caseId} evidenceId={evidenceId} />
      <Card>
        <h3>Source pointers</h3>
        <p className="muted small">Every extracted value links to its parsed line, row, page, message, XML tag, or JSON field.</p>
      </Card>
    </aside>
  )

  return (
    <>
      <div className="viewer-header">
        <div>
          <div className="breadcrumb-mini">
            <Link to={`/cases/${caseId}`}>Case workspace</Link>
            <span>/</span>
            <Link to={`/cases/${caseId}/evidence`}>Evidence</Link>
            <span>/</span>
            {evidence.original_filename}
          </div>
          <PageTitle
            title={evidence.original_filename}
            subtitle={`${evidence.file_extension.toUpperCase().slice(1)} · ${evidenceCategoryLabel(evidence.evidence_category)} · ${formatBytes(evidence.byte_size)} · Uploaded ${formatDate(evidence.uploaded_at, true)}`}
          />
        </div>
        <div className="viewer-actions">
          <StatusPill value={evidence.status} />
          {evidence.schema_id && (
            <Link className="button button-secondary" to={`/cases/${caseId}/evidence/${evidenceId}/schema`}>
              <Layers size={15} /> Schema &amp; Mapping
            </Link>
          )}
          <button
            type="button"
            className="button button-secondary"
            disabled={reprocessMutation.isPending || evidence.status === 'PROCESSING'}
            onClick={() => reprocessMutation.mutate()}
          >
            <RefreshCw size={15} /> {reprocessMutation.isPending ? 'Queuing…' : 'Reprocess'}
          </button>
          {evidence.has_extracted_json && (
            <button
              type="button"
              className="button button-primary"
              onClick={() =>
                void downloadExtractedJson(
                  caseId,
                  evidenceId,
                  evidence.extracted_json_filename || `${evidence.original_filename}.extracted.json`,
                )
              }
            >
              <FileJson size={15} /> Download JSON
            </button>
          )}
          <button
            type="button"
            className="button button-secondary"
            onClick={() => void downloadEvidence(caseId, evidenceId, evidence.original_filename)}
          >
            <ArrowDownToLine size={15} /> Download original
          </button>
        </div>
      </div>

      {evidence.parser_warning && <div className="inline-alert warning">{evidence.parser_warning}</div>}
      <SplitPane left={leftDoc} right={rightInspector} initialLeftPct={68} />
    </>
  )
}

function EvidenceEntities({ caseId, evidenceId }: { caseId: string; evidenceId: string }) {
  const query = useQuery({
    queryKey: ['evidence-entities', caseId, evidenceId],
    queryFn: async () => {
      const result = await api.entities(caseId, { page: 1, page_size: 100 })
      const occurrences = await Promise.all(
        result.map(async (entity) => ({
          entity,
          occurrences: (await api.occurrences(caseId, entity.id)).filter((item) => item.evidence_id === evidenceId),
        })),
      )
      return occurrences.filter((item) => item.occurrences.length)
    },
  })

  return (
    <Card>
      <SectionHeading title="Extracted entities" />
      {query.isLoading ? (
        <LoadingBlock />
      ) : query.isError ? (
        <ErrorBlock error={query.error} />
      ) : !query.data?.length ? (
        <p className="muted small">No entity occurrences were found in this file.</p>
      ) : (
        <div className="entity-chip-list">
          {query.data.map(({ entity, occurrences }) => (
            <Link key={entity.id} to={`/cases/${caseId}/entities/${entity.id}`} className="entity-result">
              <span className={`entity-dot dot-${entity.entity_type.toLowerCase()}`} />
              <span>
                {entity.canonical_value}
                <small>{entity.entity_type} · {occurrences.length} occurrence{occurrences.length === 1 ? '' : 's'}</small>
              </span>
              <ArrowRight size={13} />
            </Link>
          ))}
        </div>
      )}
    </Card>
  )
}

export function ProcessingPage() {
  const { caseId = '' } = useParams()
  const client = useQueryClient()
  const [notice, setNotice] = useState<{ tone: 'success' | 'danger' | 'info'; message: string } | null>(null)

  const jobs = useQuery({
    queryKey: qk.jobs(caseId),
    queryFn: () => api.jobs(caseId),
    refetchInterval: (query) => (query.state.data?.some((item) => ['QUEUED', 'PROCESSING'].includes(item.status)) ? 2500 : false),
  })

  const invalidateAll = () => {
    client.invalidateQueries({ queryKey: qk.jobs(caseId) })
    client.invalidateQueries({ queryKey: ['evidence', caseId] })
    client.invalidateQueries({ queryKey: qk.schemas(caseId) })
    client.invalidateQueries({ queryKey: ['entities', caseId] })
    client.invalidateQueries({ queryKey: qk.case(caseId) })
    client.invalidateQueries({ queryKey: qk.caseSummary(caseId) })
  }

  const retry = useMutation({
    mutationFn: (evidenceId: string) => api.retryEvidence(caseId, evidenceId),
    onSuccess: () => {
      invalidateAll()
      setNotice({ tone: 'info', message: 'Retry job queued.' })
    },
    onError: (err) => {
      setNotice({ tone: 'danger', message: err instanceof Error ? err.message : 'Retry could not be queued.' })
    },
  })

  const reprocess = useMutation({
    mutationFn: (evidenceId: string) => api.reprocessEvidence(caseId, evidenceId, { preserve_confirmed_mappings: true }),
    onSuccess: () => {
      invalidateAll()
      setNotice({ tone: 'info', message: 'Idempotent reprocess queued (confirmed mappings preserved).' })
    },
    onError: (err) => {
      setNotice({ tone: 'danger', message: err instanceof Error ? err.message : 'Reprocess could not be queued.' })
    },
  })

  const remap = useMutation({
    mutationFn: (evidenceId: string) => api.remapEvidence(caseId, evidenceId),
    onSuccess: (res) => {
      invalidateAll()
      setNotice({
        tone: 'success',
        message: `Remapped ${res.evidence.original_filename}: ${res.entity_count} entities, ${res.investigation_event_count} events.`,
      })
    },
    onError: (err) => {
      setNotice({ tone: 'danger', message: err instanceof Error ? err.message : 'Remap failed.' })
    },
  })

  return (
    <>
      <PageTitle
        eyebrow="CASE EVIDENCE"
        title="Evidence processing"
        subtitle="View independent parser jobs, schema discovery & OCR status, and idempotent reprocess or remap actions."
        action={
          <>
            <Link className="button button-secondary" to={`/cases/${caseId}/schemas`}>
              <Layers size={15} /> Schema &amp; mapping
            </Link>
            <button type="button" className="button button-secondary" onClick={() => void jobs.refetch()}>
              <RefreshCw size={15} /> Refresh
            </button>
          </>
        }
      />

      {notice && (
        <div className={`inline-alert ${notice.tone}`} role="status">
          <span>{notice.message}</span>
          <button type="button" className="icon-button" aria-label="Dismiss status message" onClick={() => setNotice(null)}>
            <X size={14} />
          </button>
        </div>
      )}

      <Card className="table-card">
        <SectionHeading title="Processing jobs & schema status" />
        {jobs.isLoading ? (
          <LoadingBlock />
        ) : jobs.isError ? (
          <ErrorBlock error={jobs.error} retry={() => void jobs.refetch()} />
        ) : !jobs.data?.length ? (
          <EmptyBlock title="No processing jobs" description="Upload evidence to create an independent processing job." />
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Evidence file</th>
                  <th>Category</th>
                  <th>Parser / Attempt</th>
                  <th>Job status</th>
                  <th>Schema / Mapping</th>
                  <th>OCR</th>
                  <th>Completed</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {jobs.data.map((job: Job) => (
                  <tr key={job.id}>
                    <td>
                      <Link className="table-primary-link" to={`/cases/${caseId}/evidence/${job.evidence_id}`}>
                        {job.filename}
                      </Link>
                      <div><code className="muted">{job.id.slice(0, 10)}</code></div>
                      {job.error_message && <small className="error-inline-text">{job.error_message}</small>}
                    </td>
                    <td>
                      {job.evidence_category ? (
                        <span className="type-badge">{evidenceCategoryLabel(job.evidence_category)}</span>
                      ) : '—'}
                    </td>
                    <td>
                      <span>{job.parser_name || '—'}</span>
                      <div><small className="muted mono">Attempt {job.attempts}</small></div>
                    </td>
                    <td><StatusPill value={job.status} /></td>
                    <td>
                      {job.schema_status ? (
                        <Link className="source-link" to={`/cases/${caseId}/evidence/${job.evidence_id}/schema`}>
                          <StatusPill value={job.schema_status} />
                        </Link>
                      ) : '—'}
                    </td>
                    <td>{job.ocr_status ? <StatusPill value={job.ocr_status} /> : '—'}</td>
                    <td>{formatDate(job.completed_at, true)}</td>
                    <td>
                      <div className="action-cell">
                        <Link
                          className="button button-secondary button-sm"
                          to={`/cases/${caseId}/evidence/${job.evidence_id}/schema`}
                          title="Inspect schema & field mappings"
                        >
                          <Layers size={13} /> Schema
                        </Link>
                        {job.status === 'FAILED' ? (
                          <button
                            type="button"
                            className="button button-secondary button-sm"
                            onClick={() => retry.mutate(job.evidence_id)}
                            disabled={retry.isPending}
                          >
                            <RefreshCw size={13} /> Retry
                          </button>
                        ) : job.status !== 'PROCESSING' && (
                          <>
                            <button
                              type="button"
                              className="button button-secondary button-sm"
                              onClick={() => remap.mutate(job.evidence_id)}
                              disabled={remap.isPending}
                              title="Re-extract entities & events using confirmed mappings"
                            >
                              <SlidersHorizontal size={13} /> Remap
                            </button>
                            <button
                              type="button"
                              className="button button-quiet button-sm"
                              onClick={() => reprocess.mutate(job.evidence_id)}
                              disabled={reprocess.isPending}
                              title="Idempotent reprocess (preserves confirmed mappings)"
                            >
                              <RefreshCw size={13} /> Reprocess
                            </button>
                          </>
                        )}
                      </div>
                    </td>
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
