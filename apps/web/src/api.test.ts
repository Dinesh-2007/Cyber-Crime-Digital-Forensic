import { describe, expect, it } from 'vitest'
import { ApiError, shouldRetry } from './api'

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
