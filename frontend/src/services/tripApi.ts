import type {
  CancelOut,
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
  cancel: 8_000,
} as const

/**
 * 后端全部公开接口（提交 / 轮询 / 会话 / 取消 / 健康检查 + 公开配置）。页面不直接拼 URL，也不接触任何模型/检索密钥。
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

  cancelThread(threadId: string, signal?: AbortSignal): Promise<CancelOut> {
    return requestJson<CancelOut>(`/threads/${encodeURIComponent(threadId)}/cancel`, {
      method: 'POST',
      signal,
      timeoutMs: REQUEST_TIMEOUTS.cancel,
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
