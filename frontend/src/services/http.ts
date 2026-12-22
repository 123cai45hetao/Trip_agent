const rawBase = (import.meta.env.VITE_API_BASE ?? '').trim().replace(/\/+$/, '')

/**
 * 可填后端根地址（http://127.0.0.1:8000）或带 /api 的地址；
 * 留空时走同源 `/api`，开发/预览环境由 Vite 代理到后端。
 */
export const API_ROOT = rawBase
  ? rawBase.endsWith('/api')
    ? rawBase
    : `${rawBase}/api`
  : '/api'

/** 根路径接口（如 /healthz）使用的基址；`/api` 只属于业务接口的前缀。 */
const ROOT_BASE = rawBase.replace(/\/api$/, '')

export type ApiErrorKind = 'network' | 'timeout' | 'http' | 'bad_response'

export class ApiError extends Error {
  readonly kind: ApiErrorKind
  readonly status?: number
  readonly code?: string

  constructor(
    message: string,
    options: { kind: ApiErrorKind; status?: number; code?: string; cause?: unknown },
  ) {
    super(message, options.cause === undefined ? undefined : { cause: options.cause })
    this.name = 'ApiError'
    this.kind = options.kind
    this.status = options.status
    this.code = options.code
  }
}

export class RequestAbortedError extends Error {
  constructor() {
    super('Request aborted')
    this.name = 'RequestAbortedError'
  }
}

export function isAbortLike(error: unknown): boolean {
  return (
    error instanceof RequestAbortedError ||
    (error instanceof DOMException && error.name === 'AbortError') ||
    (error instanceof Error && error.name === 'AbortError')
  )
}

export function isNetworkLike(error: unknown): boolean {
  return error instanceof ApiError && (error.kind === 'network' || error.kind === 'timeout')
}

const STATUS_MESSAGES: Record<number, string> = {
  400: '这条消息格式好像不太对，改一下再试试。',
  404: '没有找到这段行程。',
  405: '当前请求方式不被支持，请刷新页面后再试。',
  409: '上一条还在处理，请稍候。',
  415: '请求格式不被支持，请刷新页面后再试。',
  422: '请求格式不太对，请检查后重试。',
  429: '操作太频繁了，请稍等一下再试。',
  500: '服务暂时开小差了，请稍后重试。',
  502: '服务暂时开小差了，请稍后重试。',
  503: '服务暂时开小差了，请稍后重试。',
  504: '服务响应有点慢，请稍后重试。',
}

function defaultMessageForStatus(status: number): string {
  return STATUS_MESSAGES[status] ?? (status >= 500 ? '服务暂时开小差了，请稍后重试。' : '请求没有成功，请稍后重试。')
}

function safeServerMessage(payload: unknown): { message?: string; code?: string } {
  if (!payload || typeof payload !== 'object') return {}
  const detail = (payload as { detail?: unknown; error?: unknown }).detail ?? (payload as { error?: unknown }).error
  if (typeof detail === 'string') {
    // FastAPI 自动生成的英文短语不直接展示；业务层给的中文说明原样使用。
    return /[\u4e00-\u9fff]/.test(detail) ? { message: detail.slice(0, 300) } : {}
  }
  if (detail && typeof detail === 'object') {
    const record = detail as { message?: unknown; code?: unknown }
    const result: { message?: string; code?: string } = {}
    if (typeof record.message === 'string' && record.message.trim()) result.message = record.message.trim().slice(0, 300)
    if (typeof record.code === 'string' && record.code.trim()) result.code = record.code.trim().slice(0, 80)
    return result
  }
  return {}
}

interface RequestOptions {
  method?: 'GET' | 'POST'
  body?: unknown
  signal?: AbortSignal
  timeoutMs?: number
  rootRelative?: boolean
}

/** 统一请求入口：处理超时、取消、非 2xx 的 `detail` 结构，并把异常翻译成对用户友好的话。 */
export async function requestJson<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const controller = new AbortController()
  let timedOut = false
  const timeoutMs = options.timeoutMs ?? 12_000
  const timeout = setTimeout(() => {
    timedOut = true
    controller.abort()
  }, timeoutMs)
  const externalSignal = options.signal
  const onExternalAbort = () => controller.abort()
  if (externalSignal) {
    if (externalSignal.aborted) controller.abort()
    else externalSignal.addEventListener('abort', onExternalAbort, { once: true })
  }

  try {
    const headers: Record<string, string> = { Accept: 'application/json' }
    if (options.body !== undefined) headers['Content-Type'] = 'application/json'
    const url = options.rootRelative ? `${ROOT_BASE}${path}` : `${API_ROOT}${path}`
    const response = await fetch(url, {
      method: options.method ?? 'GET',
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: controller.signal,
    })

    let payload: unknown = undefined
    const text = await response.text()
    if (text) {
      try {
        payload = JSON.parse(text)
      } catch {
        if (response.ok) {
          throw new ApiError('服务返回的数据看不懂，请稍后重试。', { kind: 'bad_response', status: response.status })
        }
      }
    }

    if (!response.ok) {
      const { message, code } = safeServerMessage(payload)
      throw new ApiError(message ?? defaultMessageForStatus(response.status), {
        kind: 'http',
        status: response.status,
        code,
      })
    }
    if (!text) return undefined as T
    return payload as T
  } catch (error) {
    if (error instanceof ApiError) throw error
    if (timedOut) {
      throw new ApiError('请求超时了，请稍后重试。', { kind: 'timeout', cause: error })
    }
    if (options.signal?.aborted) {
      throw new RequestAbortedError()
    }
    if (isAbortLike(error)) {
      throw new RequestAbortedError()
    }
    throw new ApiError('连不上后端服务，请确认服务已启动后再试。', { kind: 'network', cause: error })
  } finally {
    clearTimeout(timeout)
    externalSignal?.removeEventListener('abort', onExternalAbort)
  }
}
