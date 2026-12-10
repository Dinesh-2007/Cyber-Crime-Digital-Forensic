import { describe, expect, it } from 'vitest'
import { api, ApiError, shouldRetry } from './api'
import { qk } from './query-keys'

describe('API retry policy', () => {
  it('does not retry permanent client errors', () => {
    const error = new ApiError(413, { code: 'PAYLOAD_TOO_LARGE', message: 'Too large', retryable: false })
    expect(shouldRetry(0, error)).toBe(false)
  })

  it('retries transient server errors only a bounded number of times', () => {
    const error = new ApiError(503, { code: 'UNAVAILABLE', message: 'Retry', retryable: true })
    expect(shouldRetry(0, error)).toBe(true)
    expect(shouldRetry(1, error)).toBe(true)
    expect(shouldRetry(2, error)).toBe(false)
  })
})

describe('Phase 1 API client & query keys', () => {
  it('exposes Phase 1 schema, mapping, template, entity-type, alias, and 5W1H event endpoints', () => {
    for (const method of [
      'uploadLimits',
      'evidencePreview',
      'reprocessEvidence',
      'remapEvidence',
      'canonicalFields',
      'schemas',
      'evidenceSchema',
      'evidenceMappings',
      'updateMappings',
      'mappingTemplates',
      'createMappingTemplate',
      'applyTemplateToEvidence',
      'entityTypes',
      'createEntityType',
      'entityFacets',
      'entityExplorer',
      'getCaseRisk',
      'recalculateCaseRisk',
      'checkEvidenceVirusTotal',
      'identityAliases',
      'createIdentityAlias',
      'verifyIdentityAlias',
      'investigationEvents',
    ] as const) {
      expect(typeof api[method]).toBe('function')
    }
  })

  it('builds deterministic Phase 1 query keys', () => {
    expect(qk.schemas('c1', { page: 1 })).toEqual(['schemas', 'c1', { page: 1 }])
    expect(qk.evidenceSchema('c1', 'e1')).toEqual(['evidence-schema', 'c1', 'e1'])
    expect(qk.evidenceMappings('c1', 'e1', { status: 'PENDING_REVIEW' })).toEqual([
      'evidence-mappings',
      'c1',
      'e1',
      { status: 'PENDING_REVIEW' },
    ])
    expect(qk.mappingTemplates('c1')).toEqual(['mapping-templates', 'c1', undefined])
    expect(qk.entityFacets('c1', 'ENTITY')).toEqual(['entity-facets', 'c1', 'ENTITY'])
    expect(qk.entityExplorer('c1', { categories: ['IDENTITY'] })).toEqual([
      'entity-explorer',
      'c1',
      { categories: ['IDENTITY'] },
    ])
    expect(qk.caseRisk('c1')).toEqual(['case-risk', 'c1'])
    expect(qk.investigationEvents('c1', { classification: 'OBSERVED' })).toEqual([
      'investigation-events',
      'c1',
      { classification: 'OBSERVED' },
    ])
  })
})
