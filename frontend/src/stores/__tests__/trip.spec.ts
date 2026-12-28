import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { JobView, ThreadView, TripResult } from '@/types/api'
import { ApiError } from '@/services/http'
import { tripApi } from '@/services/tripApi'
import { clearStoredSession, readRecentTrips, readStoredSession } from '@/services/storage'
import { createTripStore, type TripStore } from '../trip'

vi.mock('@/services/tripApi', () => ({
  tripApi: {
    submitMessage: vi.fn(),
    getJob: vi.fn(),
    getThread: vi.fn(),
    checkHealth: vi.fn(),
    cancelThread: vi.fn(),
    submitEdit: vi.fn(),
    getEditOptions: vi.fn(),
  },
}))

const api = vi.mocked(tripApi)
const NOW_SECONDS = Math.floor(new Date('2026-12-21T12:00:00+08:00').getTime() / 1000)

function makeResult(reply = '排好了，按这个顺序走。'): TripResult {
  return {
    reply,
    constraints: {
      city: '深圳',
      days: 2,
      start_date: '2026-12-26',
      budget_total: 3000,
      party: 'friends',
      pace: 'normal',
    },
    itinerary: { days: [] },
  } as unknown as TripResult
}

function makeJob(overrides: Partial<JobView> = {}): JobView {
  return {
    job_id: 'job-1',
    thread_id: 'trip-1',
    status: 'running',
    stage: 'kb_match',
    created_at: NOW_SECONDS,
    started_at: NOW_SECONDS,
    ...overrides,
  }
}

const accepted = { job_id: 'job-1', thread_id: 'trip-1', status: 'pending' }
let store: TripStore

async function flush(ms = 0): Promise<void> {
  await vi.advanceTimersByTimeAsync(ms)
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-12-21T12:00:00+08:00'))
  vi.resetAllMocks()
  clearStoredSession()
  localStorage.clear()
  api.checkHealth.mockResolvedValue({ status: 'ok' })
  api.cancelThread.mockResolvedValue({ ok: true, cancelled: 0, cancelling: 0 })
  store = createTripStore()
})

afterEach(() => {
  store.stopBackground()
  vi.useRealTimers()
  clearStoredSession()
  localStorage.clear()
})

describe('trip store', () => {
  it('accepts a message, polls progress, and stores the finished trip', async () => {
    api.submitMessage.mockResolvedValueOnce(accepted)
    api.getJob
      .mockResolvedValueOnce(makeJob({ status: 'running', stage: 'kb_match' }))
      .mockResolvedValueOnce(
        makeJob({ status: 'done', stage: 'compose', result: makeResult() }),
      )

    store.draft.value = '12月26日去深圳玩两天，和朋友一起，预算3000'
    await store.send()
    await flush()

    expect(store.phase.value).toBe('running')
    expect(store.threadId.value).toMatch(/^trip-/)
    expect(store.jobId.value).toBe('job-1')
    expect(store.messages.value).toHaveLength(1)
    expect(store.messages.value[0]).toMatchObject({
      role: 'user',
      text: '12月26日去深圳玩两天，和朋友一起，预算3000',
    })
    expect(store.progressLog.value).toContain('匹配城市的特色玩法')
    expect(api.submitMessage).toHaveBeenCalledTimes(1)
    expect(api.submitMessage.mock.calls[0]?.[1]).toMatchObject({
      message: '12月26日去深圳玩两天，和朋友一起，预算3000',
      client_msg_id: expect.stringMatching(/^msg-/),
    })

    await flush(1000)

    expect(store.phase.value).toBe('done')
    expect(store.result.value?.reply).toBe('排好了，按这个顺序走。')
    expect(store.draft.value).toBe('')
    expect(store.pendingSubmission.value).toBeNull()
    expect(api.getJob).toHaveBeenCalledTimes(2)

    const session = readStoredSession()
    expect(session).toMatchObject({
      threadId: store.threadId.value,
      jobId: 'job-1',
      messages: [{ role: 'user', text: '12月26日去深圳玩两天，和朋友一起，预算3000' }],
    })
    expect(readRecentTrips()[0]).toMatchObject({
      threadId: store.threadId.value,
      city: '深圳',
      days: 2,
      title: '深圳 · 2天行程',
    })
  })

  it('combines quick answers and free text, then continues the same thread', async () => {
    api.submitMessage
      .mockResolvedValueOnce(accepted)
      .mockResolvedValueOnce({ job_id: 'job-2', thread_id: 'trip-1', status: 'pending' })
    api.getJob
      .mockResolvedValueOnce(
        makeJob({
          status: 'waiting_clarify',
          stage: 'parse',
          clarify: {
            round: 1,
            max_rounds: 2,
            questions: [
              { field: 'budget_total', text: '总预算大概多少？' },
              { field: 'days', text: '想玩几天？' },
              { field: 'city', text: '想去哪个城市？' },
            ],
          },
        }),
      )
      .mockResolvedValueOnce(
        makeJob({ job_id: 'job-2', status: 'done', stage: 'compose', result: makeResult() }),
      )

    store.draft.value = '想出去玩'
    await store.send()
    await flush()

    expect(store.phase.value).toBe('waiting_clarify')
    expect(store.clarify.value?.questions).toHaveLength(3)
    const firstThread = store.threadId.value
    const firstClientMessageId = api.submitMessage.mock.calls[0]?.[1].client_msg_id

    store.toggleClarifyAnswer('budget_total', '总预算 1000 到 3000 元')
    store.toggleClarifyAnswer('days', '玩 2 天')
    store.toggleClarifyAnswer('days', '玩 3 天')
    store.draft.value = '希望别太赶'
    await store.send()
    await flush()

    expect(api.submitMessage).toHaveBeenCalledTimes(2)
    expect(api.submitMessage.mock.calls[1]?.[0]).toBe(firstThread)
    expect(api.submitMessage.mock.calls[1]?.[1].client_msg_id).not.toBe(firstClientMessageId)
    expect(api.submitMessage.mock.calls[1]?.[1].message).toBe(
      '总预算 1000 到 3000 元；玩 3 天；希望别太赶',
    )
    expect(store.phase.value).toBe('done')
    expect(store.threadId.value).toBe(firstThread)
    expect(store.jobId.value).toBe('job-2')
    expect(store.messages.value.filter((item) => item.role === 'user')).toHaveLength(2)
  })

  it('retries a failed submission with the exact same client_msg_id and thread', async () => {
    api.submitMessage
      .mockRejectedValueOnce(
        new ApiError('连不上后端服务，请确认服务已启动后再试。', { kind: 'network' }),
      )
      .mockResolvedValueOnce(accepted)
    api.getJob.mockResolvedValueOnce(
      makeJob({ status: 'done', stage: 'compose', result: makeResult() }),
    )

    store.draft.value = '去杭州玩三天，慢一点'
    await store.send()

    expect(store.phase.value).toBe('error')
    expect(store.error.value).toMatchObject({
      kind: 'submission',
      message: '连不上后端服务，请确认服务已启动后再试。',
    })
    expect(store.busy.value).toBe(false)
    expect(store.hasRecoverablePoll.value).toBe(false)
    expect(store.draft.value).toBe('去杭州玩三天，慢一点')
    expect(store.pendingSubmission.value?.clientMsgId).toMatch(/^msg-/)
    expect(store.messages.value).toHaveLength(1)
    const pending = store.pendingSubmission.value

    await store.retryPendingSubmission()
    await flush()

    expect(api.submitMessage).toHaveBeenCalledTimes(2)
    expect(api.submitMessage.mock.calls[1]).toEqual(api.submitMessage.mock.calls[0])
    expect(api.submitMessage.mock.calls[1]?.[0]).toBe(pending?.threadId)
    expect(store.phase.value).toBe('done')
    expect(store.messages.value).toHaveLength(1)
    expect(store.pendingSubmission.value).toBeNull()
  })

  it('fails a job without keeping the dead thread, but keeps the input and error for a new try', async () => {
    api.submitMessage
      .mockResolvedValueOnce(accepted)
      .mockImplementationOnce(async (threadId) => ({
        job_id: 'job-2',
        thread_id: threadId,
        status: 'pending',
      }))
    api.getJob
      .mockResolvedValueOnce(
        makeJob({
          status: 'failed',
          error: { code: 'llm_error', message: '这次没能排出来，稍后再试。' },
        }),
      )
      .mockResolvedValueOnce(
        makeJob({
          job_id: 'job-2',
          thread_id: 'trip-new',
          status: 'done',
          result: makeResult(),
        }),
      )

    store.draft.value = '去成都吃三天'
    await store.send()
    await flush()

    expect(store.phase.value).toBe('error')
    expect(store.error.value?.message).toBe('这次没能排出来，稍后再试。')
    expect(store.threadId.value).toBeNull()
    expect(store.jobId.value).toBeNull()
    expect(store.pendingSubmission.value).toBeNull()
    expect(store.draft.value).toBe('去成都吃三天')
    expect(store.messages.value.map((item) => item.text)).toContain('去成都吃三天')
    expect(readStoredSession()).toBeNull()
    expect(store.canSend.value).toBe(true)

    await store.send()
    await flush()

    expect(api.submitMessage).toHaveBeenCalledTimes(2)
    const firstThread = api.submitMessage.mock.calls[0]?.[0]
    const secondThread = api.submitMessage.mock.calls[1]?.[0]
    expect(secondThread).not.toBe(firstThread)
    expect(secondThread).toMatch(/^trip-/)
    expect(store.threadId.value).toBe(secondThread)
    expect(store.phase.value).toBe('done')
  })

  it('keeps the same thread after a recoverable failure so the next reply continues with context', async () => {
    let seq = 0
    api.submitMessage.mockImplementation(async (threadId) => {
      seq += 1
      return { job_id: `job-${seq}`, thread_id: threadId, status: 'pending' }
    })
    api.getJob
      .mockResolvedValueOnce(
        makeJob({
          status: 'failed',
          stage: 'error',
          error: {
            code: 'missing_after_clarify',
            message: '还缺少出发日期，暂时没法排行程，补充后再发起一次吧。',
          },
        }),
      )
      .mockResolvedValueOnce(
        makeJob({ job_id: 'job-2', status: 'done', stage: 'compose', result: makeResult() }),
      )

    store.draft.value = '深圳'
    await store.send()
    await flush()

    const firstThread = store.threadId.value
    expect(firstThread).toMatch(/^trip-/)
    expect(store.phase.value).toBe('error')
    expect(store.error.value?.kind).toBe('failed')
    // 可继续的失败（missing_after_clarify 等）：不清 threadId、不清本地会话、不换会话
    expect(store.threadId.value).toBe(firstThread)
    expect(store.jobId.value).toBeNull()
    expect(store.messages.value).toHaveLength(1)
    expect(readStoredSession()).toMatchObject({ threadId: firstThread, jobId: null })
    expect(store.draft.value).toBe('深圳')
    expect(store.canSend.value).toBe(true)

    store.draft.value = '12月12日'
    await store.send()
    await flush()

    expect(api.submitMessage).toHaveBeenCalledTimes(2)
    expect(api.submitMessage.mock.calls[1]?.[0]).toBe(firstThread)
    expect(store.phase.value).toBe('done')
    expect(store.threadId.value).toBe(firstThread)
    expect(
      store.messages.value.filter((item) => item.role === 'user').map((item) => item.text),
    ).toEqual(['深圳', '12月12日'])
  })

  it('keeps the thread after a Tencent quota failure so a retry continues with context', async () => {
    let seq = 0
    api.submitMessage.mockImplementation(async (threadId) => {
      seq += 1
      return { job_id: `job-${seq}`, thread_id: threadId, status: 'pending' }
    })
    api.getJob
      .mockResolvedValueOnce(
        makeJob({
          status: 'failed',
          stage: 'poi_verify',
          error: {
            code: 'poi_verify_quota',
            message: '腾讯地图地点核实今天的额度用完了，现在没法确认景点位置；等额度恢复（明天）再试一次吧。',
          },
        }),
      )
      .mockResolvedValueOnce(
        makeJob({ job_id: 'job-2', status: 'done', stage: 'compose', result: makeResult() }),
      )

    store.draft.value = '12月26日去深圳玩两天，预算3000，一个人'
    await store.send()
    await flush()

    const firstThread = store.threadId.value
    expect(store.phase.value).toBe('error')
    expect(store.threadId.value).toBe(firstThread)
    expect(store.canSend.value).toBe(true)

    store.draft.value = '再试一次'
    await store.send()
    await flush()

    expect(api.submitMessage).toHaveBeenCalledTimes(2)
    expect(api.submitMessage.mock.calls[1]?.[0]).toBe(firstThread)
    expect(store.phase.value).toBe('done')
  })

  it('pauses after repeated poll failures and resumes the original job without resubmitting', async () => {
    const offline = new ApiError('连不上后端服务，请确认服务已启动后再试。', { kind: 'network' })
    api.submitMessage.mockResolvedValueOnce(accepted)
    api.getJob
      .mockRejectedValueOnce(offline)
      .mockRejectedValueOnce(offline)
      .mockRejectedValueOnce(offline)
      .mockRejectedValueOnce(offline)
      .mockResolvedValueOnce(
        makeJob({ status: 'done', stage: 'compose', result: makeResult() }),
      )

    store.draft.value = '周末去厦门'
    await store.send()
    await flush()
    await flush(1000)
    await flush(2000)
    await flush(3000)

    expect(store.phase.value).toBe('error')
    expect(store.error.value?.kind).toBe('poll')
    expect(store.hasRecoverablePoll.value).toBe(true)
    expect(store.jobId.value).toBe('job-1')
    expect(store.threadId.value).toMatch(/^trip-/)
    expect(store.pendingSubmission.value).toBeNull()
    expect(store.canSend.value).toBe(false)
    expect(api.submitMessage).toHaveBeenCalledTimes(1)

    store.recoverPolling()
    await flush()

    expect(api.submitMessage).toHaveBeenCalledTimes(1)
    expect(api.getJob).toHaveBeenCalledTimes(5)
    expect(api.getJob.mock.calls[4]?.[0]).toBe('job-1')
    expect(store.phase.value).toBe('done')
    expect(store.error.value).toBeNull()
  })

  it('absorbs a 409 busy response by restoring the message and polling the original job', async () => {
    api.submitMessage.mockRejectedValueOnce(
      new ApiError('上一条还在处理，请稍候。', {
        kind: 'http',
        status: 409,
        code: 'thread_busy',
      }),
    )
    const busyThread: ThreadView = {
      thread_id: 'trip-busy',
      created_at: NOW_SECONDS,
      updated_at: NOW_SECONDS,
      jobs: [],
      latest: makeJob({
        job_id: 'job-old',
        thread_id: 'trip-busy',
        status: 'running',
        stage: 'research',
      }),
    }
    api.getThread.mockResolvedValueOnce(busyThread)
    api.getJob.mockResolvedValueOnce(
      makeJob({
        job_id: 'job-old',
        thread_id: 'trip-busy',
        status: 'done',
        stage: 'compose',
        result: makeResult(),
      }),
    )

    store.threadId.value = 'trip-busy'
    store.draft.value = '换一批，再排一版'
    await store.send()
    await flush()

    expect(api.getThread).toHaveBeenCalledWith('trip-busy', expect.any(AbortSignal))
    expect(api.getJob).toHaveBeenCalledWith('job-old', expect.any(AbortSignal))
    expect(api.submitMessage).toHaveBeenCalledTimes(1)
    expect(store.phase.value).toBe('done')
    expect(store.threadId.value).toBe('trip-busy')
    expect(store.jobId.value).toBe('job-old')
    expect(store.draft.value).toBe('换一批，再排一版')
    expect(store.messages.value.some((item) => item.role === 'user')).toBe(false)
    expect(store.result.value?.reply).toBe('排好了，按这个顺序走。')
  })

  it('restores a completed thread from storage through the thread endpoint', async () => {
    localStorage.setItem(
      'tripick:session:v1',
      JSON.stringify({
        threadId: 'trip-restored',
        jobId: 'job-9',
        messages: [{ id: 'm1', role: 'user', text: '帮我排厦门三天' }],
      }),
    )
    api.getThread.mockResolvedValueOnce({
      thread_id: 'trip-restored',
      created_at: NOW_SECONDS,
      updated_at: NOW_SECONDS,
      jobs: [],
      latest: makeJob({
        job_id: 'job-9',
        thread_id: 'trip-restored',
        status: 'done',
        result: makeResult('恢复好了'),
      }),
    })

    await store.initialize()

    expect(store.initializing.value).toBe(false)
    expect(store.phase.value).toBe('done')
    expect(store.threadId.value).toBe('trip-restored')
    expect(store.result.value?.reply).toBe('恢复好了')
    expect(store.messages.value[0]?.text).toBe('帮我排厦门三天')
    expect(api.getJob).not.toHaveBeenCalled()
    store.stopBackground()
  })

  it('clears a missing restored thread and falls back to a fresh conversation', async () => {
    localStorage.setItem(
      'tripick:session:v1',
      JSON.stringify({ threadId: 'trip-gone', jobId: null, messages: [] }),
    )
    api.getThread.mockRejectedValueOnce(
      new ApiError('没有找到这段行程。', { kind: 'http', status: 404, code: 'not_found' }),
    )

    await store.initialize()

    expect(store.initializing.value).toBe(false)
    expect(store.phase.value).toBe('idle')
    expect(store.threadId.value).not.toBe('trip-gone')
    expect(store.threadId.value).toMatch(/^trip-/)
    expect(store.result.value).toBeNull()
    expect(readStoredSession()).toBeNull()
    store.stopBackground()
  })
})

describe('取消接口（P4）', () => {
  it('restarting while a job is active asks the backend to cancel the old thread first', async () => {
    api.submitMessage.mockResolvedValueOnce(accepted)
    store.draft.value = '去杭州两天'
    await store.send()
    const oldThread = store.threadId.value
    expect(oldThread).toMatch(/^trip-/)
    expect(api.cancelThread).not.toHaveBeenCalled()

    store.restart()

    expect(api.cancelThread).toHaveBeenCalledTimes(1)
    expect(api.cancelThread).toHaveBeenCalledWith(oldThread)
    expect(store.threadId.value).not.toBe(oldThread)
    expect(store.jobId.value).toBeNull()
    expect(store.phase.value).toBe('idle')
  })

  it('a failed cancel request does not block the local reset', async () => {
    api.submitMessage.mockResolvedValueOnce(accepted)
    api.cancelThread.mockRejectedValueOnce(new ApiError('服务暂时开小差了', { kind: 'http', status: 500 }))
    store.draft.value = '去杭州两天'
    await store.send()
    const oldThread = store.threadId.value

    expect(() => store.restart()).not.toThrow()
    await flush()
    expect(store.threadId.value).not.toBe(oldThread)
    expect(store.phase.value).toBe('idle')
  })

  it('idle restart does not call cancel', () => {
    store.restart()
    expect(api.cancelThread).not.toHaveBeenCalled()
  })

  it('treats a cancelled job as a quiet stop instead of an error and lets the user send again', async () => {
    api.submitMessage.mockResolvedValueOnce(accepted)
    api.getJob.mockResolvedValueOnce(makeJob({ status: 'cancelled', stage: 'cancelled', error: { code: 'cancelled', message: '已取消这次生成，重新开始吧。' } }))

    store.draft.value = '去杭州两天'
    await store.send()
    await flush()

    expect(store.phase.value).toBe('idle')
    expect(store.error.value).toBeNull()
    expect(store.jobId.value).toBeNull()
    expect(store.result.value).toBeNull()
    expect(store.canSend.value).toBe(true)
    expect(api.getJob).toHaveBeenCalledTimes(1)
  })
})

describe('P6 清单式编辑（editTrip）', () => {
  async function enterDoneState(result: TripResult = makeResult()) {
    api.submitMessage.mockResolvedValueOnce(accepted)
    api.getJob.mockResolvedValueOnce(makeJob({ status: 'done', stage: 'compose', result }))
    store.draft.value = '去深圳两天'
    await store.send()
    await flush()
    expect(store.phase.value).toBe('done')
  }

  it('提交编辑并轮询到 done 后替换结果，保留当前查看的天（viewEpoch 不变）', async () => {
    await enterDoneState()
    const epoch = store.viewEpoch.value
    const thread = store.threadId.value
    api.submitEdit.mockResolvedValueOnce({ job_id: 'edit-1', thread_id: thread!, status: 'pending' })
    api.getJob.mockResolvedValueOnce(
      makeJob({ job_id: 'edit-1', status: 'done', stage: 'edit', result: makeResult('') }),
    )

    const pending = store.editTrip({ op: 'lock', poi_id: 'A' })
    expect(store.editing.value).toBe(true)
    expect(store.canSend.value).toBe(false)
    await pending
    await flush()

    expect(store.editing.value).toBe(false)
    expect(store.canSend.value).toBe(true)
    // 清单编辑是安静更新：后端清空 reply，store 照样接受新结果（不当作失败）
    expect(store.result.value?.reply).toBe('')
    expect(store.editError.value).toBeNull()
    expect(store.viewEpoch.value).toBe(epoch)
    expect(api.submitEdit).toHaveBeenCalledWith(
      thread,
      expect.objectContaining({ op: 'lock', poi_id: 'A', client_msg_id: expect.stringMatching(/^edit-/) }),
      expect.anything(),
    )
    expect(store.jobId.value).toBe('edit-1')
  })

  it('编辑 job 失败时保留旧结果，只给中文提示（不进入 error 页、不丢 thread）', async () => {
    await enterDoneState()
    const oldResult = store.result.value
    const thread = store.threadId.value
    api.submitEdit.mockResolvedValueOnce({ job_id: 'edit-2', thread_id: thread!, status: 'pending' })
    api.getJob.mockResolvedValueOnce(
      makeJob({
        job_id: 'edit-2',
        status: 'failed',
        stage: 'edit',
        error: { code: 'edit_locked', message: '这个地点已锁定，先解锁再删除。' },
      }),
    )

    await store.editTrip({ op: 'remove', poi_id: 'A' })
    await flush()

    expect(store.result.value).toBe(oldResult)
    expect(store.editError.value).toBe('这个地点已锁定，先解锁再删除。')
    expect(store.phase.value).toBe('done')
    expect(store.error.value).toBeNull()
    expect(store.threadId.value).toBe(thread)
    expect(store.editing.value).toBe(false)
  })

  it('编辑请求 409/网络错误时保留旧结果并给出可读提示', async () => {
    await enterDoneState()
    const oldResult = store.result.value
    api.submitEdit.mockRejectedValueOnce(new ApiError('上一条还在处理，请稍候。', { kind: 'http', status: 409 }))

    await store.editTrip({ op: 'lock', poi_id: 'A' })
    expect(store.editError.value).toBe('上一条还在处理，请稍候。')
    expect(store.result.value).toBe(oldResult)
    expect(store.editing.value).toBe(false)

    api.submitEdit.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await store.editTrip({ op: 'lock', poi_id: 'A' })
    expect(store.editError.value).toBe('调整没成功，请稍后再试。')
    expect(store.result.value).toBe(oldResult)
  })

  it('编辑中再次点击不重复提交；取消的编辑任务按取消提示处理', async () => {
    await enterDoneState()
    const oldResult = store.result.value
    const thread = store.threadId.value
    api.submitEdit.mockResolvedValueOnce({ job_id: 'edit-3', thread_id: thread!, status: 'pending' })
    api.getJob
      .mockResolvedValueOnce(makeJob({ job_id: 'edit-3', status: 'running', stage: 'edit' }))
      .mockResolvedValueOnce(
        makeJob({
          job_id: 'edit-3',
          status: 'cancelled',
          stage: 'cancelled',
          error: { code: 'cancelled', message: '已取消这次生成，重新开始吧。' },
        }),
      )

    const pending = store.editTrip({ op: 'optimize_day', day: 1 })
    await flush()
    expect(store.editing.value).toBe(true)
    await store.editTrip({ op: 'lock', poi_id: 'A' })   // 编辑中：直接忽略
    expect(api.submitEdit).toHaveBeenCalledTimes(1)

    await flush(350)
    await pending

    expect(store.editing.value).toBe(false)
    expect(store.editError.value).toBe('这次调整被取消了，原行程没动。')
    expect(store.result.value).toBe(oldResult)
    expect(store.phase.value).toBe('done')
  })

  it('拉取候选失败时设置 editError 并返回 null，成功返回候选', async () => {
    await enterDoneState()
    api.getEditOptions.mockResolvedValueOnce({
      locks: [],
      candidates: [{ poi_id: 'F', name: 'F点', category: '公园', desc: '顺路可逛' }],
    })
    const ok = await store.fetchEditOptions()
    expect(ok?.candidates).toHaveLength(1)
    expect(store.editError.value).toBeNull()

    api.getEditOptions.mockRejectedValueOnce(new ApiError('候选没拿到', { kind: 'http', status: 500 }))
    const failed = await store.fetchEditOptions()
    expect(failed).toBeNull()
    expect(store.editError.value).toBe('候选没拿到')

    store.notifyEditError('已锁定，先解锁再删除。')
    expect(store.editError.value).toBe('已锁定，先解锁再删除。')
    store.clearEditError()
    expect(store.editError.value).toBeNull()
  })

  it('send() 会清掉上次编辑提示并重新计数 viewEpoch', async () => {
    await enterDoneState()
    store.notifyEditError('旧提示')
    const epoch = store.viewEpoch.value
    api.submitMessage.mockResolvedValueOnce({ job_id: 'job-2', thread_id: store.threadId.value!, status: 'pending' })
    api.getJob.mockResolvedValueOnce(
      makeJob({ job_id: 'job-2', status: 'done', stage: 'compose', result: makeResult('换了一批。') }),
    )

    store.draft.value = '换一批'
    await store.send()
    await flush()

    expect(store.editError.value).toBeNull()
    expect(store.viewEpoch.value).toBe(epoch + 1)
    expect(store.result.value?.reply).toBe('换了一批。')
  })
})
