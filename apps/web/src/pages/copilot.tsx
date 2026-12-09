import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { ArrowUpRight, Bot, CircleHelp, Search, ShieldCheck, Sparkles } from 'lucide-react'
import { api } from '../api'
import type { SearchResult } from '../types'
import { Card, EmptyBlock, ErrorBlock, LoadingBlock, PageTitle, SourceLink } from '../components/common'

type CopilotAnswer = { question: string; term: string; results: SearchResult[] }

function identifierFromQuestion(question: string) {
  const patterns = [
    /\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b/i,
    /https?:\/\/[^\s"'<>]+/i,
    /\b(?:\d{1,3}\.){3}\d{1,3}\b/,
    /\b(?=[A-Z0-9_-]*\d)[A-Z]{2,10}[-_]?[A-Z0-9_-]{2,}\b/i,
    /\+?\d[\d ().-]{7,}\d/,
  ]
  const match = patterns.map((pattern) => question.match(pattern)).find(Boolean)
  return match?.[0].replace(/[),.;!?]+$/, '').trim() || ''
}

export function CopilotPage() {
  const { caseId = '' } = useParams()
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState<CopilotAnswer | null>(null)
  const [guidance, setGuidance] = useState('')
  const identifiers = useQuery({ queryKey: ['copilot-identifiers', caseId],
    queryFn: () => api.entities(caseId, { entity_type: 'TRANSACTION_ID', page: 1, page_size: 5 }) })
  const search = useMutation({ mutationFn: async ({ prompt, term }: { prompt: string; term: string }) => ({
    question: prompt, term, results: await api.search(caseId, term),
  }), onSuccess: (result) => { setAnswer(result); setGuidance('') } })

  const submit = (event: React.FormEvent) => {
    event.preventDefault()
    const prompt = question.trim()
    if (!prompt) return
    if (/\b(who|guilty|definitely|committed|responsible|prove)\b/i.test(prompt)) {
      search.reset()
      setAnswer(null)
      setGuidance('The evidence cannot establish who committed a crime. Review the source records and findings with an investigator.')
      return
    }
    const term = identifierFromQuestion(prompt)
    if (!term) {
      search.reset()
      setAnswer(null)
      setGuidance('Ask about a specific email, phone number, IP address, URL, or transaction identifier so I can search the case records.')
      return
    }
    search.mutate({ prompt, term })
  }

  const suggested = identifiers.data?.[0]?.canonical_value
  const uniqueEvidence = new Set(answer?.results.map((item) => item.evidence_id)).size

  return <>
    <PageTitle eyebrow="EVIDENCE ASSISTANT" title="AI Copilot" subtitle="Ask a case question using a specific identifier. Answers cite matching source records and avoid unsupported conclusions." />
    <div className="copilot-layout">
      <section className="copilot-main">
        <Card className="copilot-intro"><span className="copilot-avatar"><Bot size={22} /></span><div><b>Evidence-based case search</b><p>This assistant searches stored evidence for exact identifiers. It does not determine guilt or infer facts that the sources do not establish.</p></div><span className="copilot-grounded"><ShieldCheck size={14} /> Source-cited</span></Card>
        {suggested && <div className="copilot-suggestions"><span>Try a question</span><button onClick={() => { const prompt = `Which evidence files mention ${suggested}?`; setQuestion(prompt); setGuidance('') }}>{`Which evidence files mention ${suggested}?`} <ArrowUpRight size={14} /></button></div>}
        <Card className="copilot-chat-card">
          {!answer && !search.isPending && !search.isError && !guidance && <EmptyBlock title="Ask about this case" description="For example: Which evidence files contain TXN1001? The answer will link to the matching source records." />}
          {guidance && <div className="copilot-guidance"><CircleHelp size={17} /><p>{guidance}</p></div>}
          {search.isPending && <LoadingBlock label="Searching case evidence…" />}
          {search.isError && <ErrorBlock error={search.error} retry={() => { const term = identifierFromQuestion(question); if (term) search.mutate({ prompt: question, term }) }} />}
          {answer && <div className="copilot-answer"><div className="copilot-question"><span><Sparkles size={15} /></span><p>{answer.question}</p></div><div className="copilot-response"><div className="copilot-response-mark"><Bot size={18} /></div><div className="copilot-response-body">{answer.results.length ? <><p>Found <b>{answer.results.length} matching source record{answer.results.length === 1 ? '' : 's'}</b> across <b>{uniqueEvidence} evidence file{uniqueEvidence === 1 ? '' : 's'}</b> for <code>{answer.term}</code>.</p><div className="copilot-citations">{answer.results.map((item) => <article className="copilot-citation" key={`${item.evidence_id}-${item.chunk_id}`}><div><Search size={14} /><SourceLink caseId={caseId} evidenceId={item.evidence_id} chunkId={item.chunk_id}>{item.evidence_filename} · {item.source_reference}</SourceLink></div><pre>{item.text}</pre></article>)}</div></> : <p>No uploaded source record contains <code>{answer.term}</code>. This search does not imply that the identifier is absent from unprocessed or unavailable evidence.</p>}</div></div></div>}
          <form className="copilot-question-form" onSubmit={submit}><input aria-label="Ask about this case" placeholder="Ask about an email, IP address, URL, phone, or transaction…" value={question} onChange={(event) => setQuestion(event.target.value)} /><button className="button button-primary" type="submit" disabled={search.isPending}><Search size={16} /> Search evidence</button></form>
          <small className="copilot-disclaimer">Answers use literal evidence search. Always open and review the cited source.</small>
        </Card>
      </section>
      <aside className="copilot-sidebar"><Card><h3>What this copilot can do</h3><ul><li>Find files containing an exact identifier.</li><li>Show source pointers and matching text.</li><li>Keep conclusions within the available evidence.</li></ul></Card><Card className="copilot-safety"><ShieldCheck size={18} /><div><b>Evidence stays in the case</b><p>Questions search only this investigation's uploaded records.</p><Link to={`/cases/${caseId}/evidence`}>Browse case evidence</Link></div></Card></aside>
    </div>
  </>
}
