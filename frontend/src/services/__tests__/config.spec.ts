import { beforeEach, describe, expect, it, vi } from 'vitest'

import { requestJson } from '@/services/http'
import { getRuntimeMapKey, loadPublicConfig, resetPublicConfigForTests } from '../config'

vi.mock('@/services/http', () => ({ requestJson: vi.fn() }))

const mockRequest = vi.mocked(requestJson)

describe('运行期公开配置', () => {
  beforeEach(() => {
    vi.resetAllMocks()
    resetPublicConfigForTests()
  })

  it('loads the map key once and caches it (single flight)', async () => {
    mockRequest.mockResolvedValue({ map_key: '  js-key-123  ' })
    const [a, b] = await Promise.all([loadPublicConfig(), loadPublicConfig()])
    expect(a.map_key).toBe('js-key-123')
    expect(b.map_key).toBe('js-key-123')
    expect(mockRequest).toHaveBeenCalledTimes(1)
    expect(mockRequest).toHaveBeenCalledWith('/config', expect.objectContaining({ timeoutMs: 5000 }))
    expect(getRuntimeMapKey()).toBe('js-key-123')

    await loadPublicConfig()
    expect(mockRequest).toHaveBeenCalledTimes(1)
  })

  it('falls back to an empty key when the config request fails and allows a retry', async () => {
    mockRequest.mockRejectedValueOnce(new Error('network down'))
    expect(await loadPublicConfig()).toEqual({ map_key: '' })
    expect(getRuntimeMapKey()).toBe('')
    expect(mockRequest).toHaveBeenCalledTimes(1)

    mockRequest.mockResolvedValueOnce({ map_key: 'late-key' })
    expect(await loadPublicConfig()).toEqual({ map_key: 'late-key' })
    expect(getRuntimeMapKey()).toBe('late-key')
  })

  it('ignores malformed config payloads', async () => {
    mockRequest.mockResolvedValueOnce({ map_key: 123 } as unknown as { map_key: string })
    expect(await loadPublicConfig()).toEqual({ map_key: '' })
  })
})
