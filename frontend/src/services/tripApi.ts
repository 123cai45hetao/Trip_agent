import type {
  HealthOut,
  JobAccepted,
  JobView,
  MessagePayload,
  ThreadView,
} from '@/types/api'
import { requestJson } from './http'

const REQUEST_TIMEOUTS = {
  submit: 15_000,
  poll: 12_000,
  thread: 12_000,
  health: 5_000,
} as const

/**
 * 后端全部公开接口（仅此 4 个）。页面不直接拼 URL，也不接触任何模型/检索密钥。
 */
export const tripApi = {
  submitMessage(threadId: string, payload: MessagePayload, signal?: AbortSignal): Promise<JobAccepted> {
    return requestJson<JobAccepted>(`/threads/${encodeURIComponent(threadId)}/messages`, {
      method: 'POST',
      body: payload,
      signal,
      timeoutMs: REQUEST_TIMEOUTS.submit,
    })
  },

  getJob(jobId: string, signal?: AbortSignal): Promise<JobView> {
    return requestJson<JobView>(`/jobs/${encodeURIComponent(jobId)}`, {
      signal,
      timeoutMs: REQUEST_TIMEOUTS.poll,
    })
  },

  getThread(threadId: string, signal?: AbortSignal): Promise<ThreadView> {
    return requestJson<ThreadView>(`/threads/${encodeURIComponent(threadId)}`, {
      signal,
      timeoutMs: REQUEST_TIMEOUTS.thread,
    })
  },

  checkHealth(signal?: AbortSignal): Promise<HealthOut> {
    return requestJson<HealthOut>('/healthz', {
      signal,
      timeoutMs: REQUEST_TIMEOUTS.health,
      rootRelative: true,
    })
  },
}
