import { computed, ref } from 'vue'

import { buildClarifyMessage } from '@/domain/clarifyOptions'
import { buildTripTitle, uniqueStrings } from '@/domain/format'
import { appendStage, elapsedSeconds, MAX_WAIT_MS, nextActionLabel, stageDoneLabel } from '@/domain/progress'
import { ApiError, isAbortLike, isNetworkLike } from '@/services/http'
import { tripApi } from '@/services/tripApi'
import {
  clearStoredSession,
  forgetRecentTrip,
  readRecentTrips,
  readStoredSession,
  rememberRecentTrip,
  writeStoredSession,
} from '@/services/storage'
import type {
  ClarifyPayload,
  EditOptions,
  EditPayload,
  JobAccepted,
  JobView,
  ThreadView,
  TripResult,
} from '@/types/api'
import type {
  ChatMessage,
  HealthState,
  JobPhase,
  RecentTrip,
  UiError,
} from '@/types/ui'
import { createId } from '@/utils/id'

const BUSY_STATUSES = new Set(['pending', 'running', 'queued'])
// 这些失败是流程内明确返回的“可继续”状态：后端同 thread 再发会从 parse 接着用旧约束；
// 前端必须保留 threadId / 本地会话，否则用户再补一句就会丢前文（#5）。
const RECOVERABLE_FAILURE_CODES = new Set([
  'missing_after_clarify',
  'parse_failed',
  'search_failed',
  'no_evidence',
  'extract_failed',
  'no_candidates',
  'no_verified_candidates',
  'poi_verify_quota',
  'poi_verify_unavailable',
  'no_pool',
  'select_failed',
])
const MAX_POLL_FAILURES = 3
const POLL_INTERVAL_MS = 1000
// 清单编辑不调模型，正常 1–3 秒；给地图折线重算留余量
const EDIT_POLL_MS = 350
const EDIT_WAIT_MS = 90_000

interface PendingSubmission {
  threadId: string
  clientMsgId: string
  message: string
  optimisticId: string
  clearDraft: boolean
  isClarify: boolean
}

type ApplyResult = 'waiting' | 'terminal'

function readableError(error: unknown, fallback: string): string {
  if (error instanceof ApiError) return error.message
  return fallback
}

function isInvalidThreadError(error: unknown): boolean {
  if (!(error instanceof ApiError) || error.kind !== 'http') return false
  return error.status === 404 || error.status === 422 || error.code === 'thread_not_found' || error.code === 'invalid_thread_id'
}

/** 服务端时间只用来估算“已经开始多久”，夹在 0..240s，避免本机/服务器时钟差让进度条倒着走。 */
function estimateStartedAt(view: Pick<JobView, 'created_at'>): number {
  const stamp = Number(view.created_at)
  if (!Number.isFinite(stamp) || stamp <= 0) return Date.now()
  const now = Date.now()
  return Math.min(now, Math.max(stamp * 1000, now - MAX_WAIT_MS))
}

export function createTripStore() {
  const phase = ref<JobPhase>('idle')
  const initializing = ref(false)
  const restoreError = ref<string | null>(null)
  const homeNotice = ref<string | null>(null)
  const threadId = ref<string | null>(null)
  const jobId = ref<string | null>(null)
  const stage = ref<string | null>(null)
  const progressLog = ref<string[]>([])
  const result = ref<TripResult | null>(null)
  const clarify = ref<ClarifyPayload | null>(null)
  const messages = ref<ChatMessage[]>([])
  const error = ref<UiError | null>(null)
  const draft = ref('')
  const selectedClarifyAnswers = ref<Record<string, string>>({})
  const recentTrips = ref<RecentTrip[]>(readRecentTrips())
  const health = ref<HealthState>('checking')
  const startedAtMs = ref<number | null>(null)
  const nowMs = ref(Date.now())
  const pendingSubmission = ref<PendingSubmission | null>(null)
  const busyNotice = ref<string | null>(null)
  const pollNotice = ref<string | null>(null)
  const lastJobId = ref<string | null>(null)
  const lastSubmittedText = ref<string | null>(null)
  const editing = ref(false)
  const editError = ref<string | null>(null)
  // 每次「非编辑」的新结果（首次生成/反馈重选）自增，结果页据此回到第 1 天；编辑不动当前天
  const viewEpoch = ref(0)

  let generation = 0
  let pollController: AbortController | null = null
  let restoreController: AbortController | null = null
  let pollTimer: ReturnType<typeof setTimeout> | null = null
  let pollResolve: (() => void) | null = null
  let ticker: ReturnType<typeof setInterval> | null = null
  let restoreTarget: string | null = null
  let healthController: AbortController | null = null
  let editController: AbortController | null = null
  let editTimer: ReturnType<typeof setTimeout> | null = null

  const busy = computed(() => phase.value === 'submitting' || phase.value === 'pending' || phase.value === 'running')
  const isRunning = computed(() => busy.value || initializing.value)
  const elapsed = computed(() => elapsedSeconds(nowMs.value, startedAtMs.value))
  const isSlow = computed(() => busy.value && elapsed.value >= 10)
  const hasRecoverablePoll = computed(() => Boolean(error.value?.kind === 'poll' && jobId.value && threadId.value))
  const canEdit = computed(
    () => phase.value === 'done' && Boolean(result.value) && Boolean(threadId.value) && !editing.value && !busy.value,
  )
  const canSend = computed(() => {
    if (initializing.value || restoreError.value || busy.value || editing.value || pendingSubmission.value) return false
    if (hasRecoverablePoll.value) return false
    return ['idle', 'done', 'waiting_clarify', 'error'].includes(phase.value)
  })
  const nextAction = computed(() => {
    if (phase.value === 'submitting') return '正在连接你的行程助理…'
    if (phase.value === 'pending') return '排队中，马上开始…'
    if (phase.value === 'running') return nextActionLabel(stage.value)
    return ''
  })

  function stopTicker(): void {
    if (ticker !== null) {
      clearInterval(ticker)
      ticker = null
    }
  }

  function startTicker(): void {
    stopTicker()
    nowMs.value = Date.now()
    ticker = setInterval(() => {
      nowMs.value = Date.now()
    }, 1000)
  }

  function resolvePollWait(): void {
    if (pollTimer !== null) clearTimeout(pollTimer)
    pollTimer = null
    const resolve = pollResolve
    pollResolve = null
    resolve?.()
  }

  function stopPolling(): void {
    const controller = pollController
    pollController = null
    controller?.abort()
    resolvePollWait()
  }

  function resolveEditWait(): void {
    if (editTimer !== null) clearTimeout(editTimer)
    editTimer = null
  }

  function stopEditWait(): void {
    const controller = editController
    editController = null
    controller?.abort()
    resolveEditWait()
  }

  function waitForEditPoll(ms: number, controller: AbortController): Promise<void> {
    return new Promise((resolve) => {
      if (controller.signal.aborted) {
        resolve()
        return
      }
      let settled = false
      const finish = (): void => {
        if (settled) return
        settled = true
        if (editTimer !== null) clearTimeout(editTimer)
        editTimer = null
        controller.signal.removeEventListener('abort', finish)
        resolve()
      }
      editTimer = setTimeout(finish, ms)
      controller.signal.addEventListener('abort', finish, { once: true })
    })
  }

  function stopRestore(): void {
    const controller = restoreController
    restoreController = null
    controller?.abort()
  }

  function waitForNextPoll(ms: number, controller: AbortController): Promise<void> {
    return new Promise((resolve) => {
      if (controller.signal.aborted) {
        resolve()
        return
      }
      let settled = false
      const finish = (): void => {
        if (settled) return
        settled = true
        if (pollTimer !== null) clearTimeout(pollTimer)
        pollTimer = null
        if (pollResolve === finish) pollResolve = null
        controller.signal.removeEventListener('abort', finish)
        resolve()
      }
      pollResolve = finish
      pollTimer = setTimeout(finish, ms)
      controller.signal.addEventListener('abort', finish, { once: true })
    })
  }

  function persistSession(): void {
    if (!threadId.value) return
    writeStoredSession({ threadId: threadId.value, jobId: jobId.value, messages: messages.value })
  }

  function resetConversationState(): void {
    phase.value = 'idle'
    initializing.value = false
    restoreError.value = null
    homeNotice.value = null
    threadId.value = null
    jobId.value = null
    stage.value = null
    progressLog.value = []
    result.value = null
    clarify.value = null
    messages.value = []
    error.value = null
    draft.value = ''
    selectedClarifyAnswers.value = {}
    pendingSubmission.value = null
    busyNotice.value = null
    pollNotice.value = null
    startedAtMs.value = null
    restoreTarget = null
    lastJobId.value = null
    lastSubmittedText.value = null
    editing.value = false
    editError.value = null
    stopTicker()
    stopPolling()
    stopRestore()
    stopEditWait()
  }

  function beginNewSession(): void {
    generation += 1
    resetConversationState()
    threadId.value = createId('trip')
  }

  /** 清掉失效的当前会话，但不碰最近行程和已经保存的分享快照。 */
  function restart(): void {
    const activeThread = threadId.value
    const hasWork = Boolean(jobId.value || pendingSubmission.value) || busy.value
    if (activeThread && hasWork) {
      // 让后端取消还在排队/运行的任务，释放并发名额；失败不阻塞本地重置
      void tripApi.cancelThread(activeThread).catch(() => {})
    }
    clearStoredSession()
    beginNewSession()
  }

  function failJob(message?: string | null, options: { keepThread?: boolean } = {}): void {
    generation += 1
    stopPolling()
    stopTicker()
    stopRestore()
    stopEditWait()
    editing.value = false
    editError.value = null
    const text = message?.trim() || '这次没有排成功，请再试一次。'
    const lastUserMessage = [...messages.value].reverse().find((item) => item.role === 'user')?.text
    if (!draft.value.trim() && lastUserMessage) draft.value = lastUserMessage
    const keepThread = Boolean(options.keepThread && threadId.value)
    jobId.value = null
    if (keepThread) {
      // 后端 thread 状态还在：保留 threadId 与已存消息，下一条继续发到同一个 thread 沿用旧约束
      persistSession()
    } else {
      clearStoredSession()
      threadId.value = null
    }
    pendingSubmission.value = null
    result.value = null
    clarify.value = null
    stage.value = null
    progressLog.value = []
    busyNotice.value = null
    pollNotice.value = null
    startedAtMs.value = null
    initializing.value = false
    restoreError.value = null
    error.value = { kind: 'failed', message: text }
    phase.value = 'error'
  }

  function rememberCompletedResult(
    resultValue: TripResult,
    latestJobId: string | null,
    options: { fromEdit?: boolean } = {},
  ): void {
    stopTicker()
    stopPolling()
    const parts = buildTripTitle(resultValue)
    result.value = resultValue
    clarify.value = null
    error.value = null
    pendingSubmission.value = null
    busyNotice.value = null
    pollNotice.value = null
    startedAtMs.value = null
    initializing.value = false
    restoreError.value = null
    jobId.value = latestJobId
    lastJobId.value = latestJobId
    phase.value = 'done'
    // 编辑后保留用户当前查看的那一天/那个景点；只有新一版行程才回到第 1 天
    if (!options.fromEdit) viewEpoch.value += 1
    if (threadId.value) {
      persistSession()
      recentTrips.value = rememberRecentTrip({
        threadId: threadId.value,
        title: parts.title,
        city: parts.city,
        days: parts.days,
        updatedAt: Date.now(),
      })
    }
  }

  function showClarify(payload: ClarifyPayload | null | undefined, latestJobId: string | null): void {
    stopTicker()
    stopPolling()
    if (!payload || !Array.isArray(payload.questions) || payload.questions.length === 0) {
      failJob('需要补充的信息没拿到，请再发一次试试。')
      return
    }
    clarify.value = payload
    selectedClarifyAnswers.value = {}
    result.value = null
    error.value = null
    pendingSubmission.value = null
    busyNotice.value = null
    pollNotice.value = null
    startedAtMs.value = null
    initializing.value = false
    jobId.value = latestJobId
    lastJobId.value = latestJobId
    phase.value = 'waiting_clarify'
    persistSession()
  }

  /** 消费任意来源的 JobView；轮询、刷新恢复和 409 后找回任务都走这一处状态机。 */
  function applyJobView(view: JobView): ApplyResult {
    if (view.stage && view.stage !== stage.value) {
      stage.value = view.stage
      progressLog.value = appendStage(progressLog.value, view.stage)
    }
    if (BUSY_STATUSES.has(view.status)) {
      jobId.value = view.job_id
      phase.value = view.status === 'running' ? 'running' : 'pending'
      return 'waiting'
    }
    if (view.status === 'waiting_clarify') {
      showClarify(view.clarify, view.job_id)
      return 'terminal'
    }
    if (view.status === 'done') {
      if (!view.result || typeof view.result.reply !== 'string') {
        failJob('这次没有拿到完整行程，请再试一次。')
      } else {
        rememberCompletedResult(view.result, view.job_id)
      }
      return 'terminal'
    }
    if (view.status === 'failed') {
      failJob(view.error?.message, {
        keepThread: RECOVERABLE_FAILURE_CODES.has(view.error?.code ?? ''),
      })
      return 'terminal'
    }
    if (view.status === 'cancelled') {
      // 任务被取消（例如别处点了新行程/重新开始）：不是错误，回到可继续输入的状态
      settleCancelledJob()
      return 'terminal'
    }
    failJob('行程结果状态不太对，请再试一次。')
    return 'terminal'
  }

  function settleCancelledJob(): void {
    stopPolling()
    stopTicker()
    stopEditWait()
    editing.value = false
    editError.value = null
    jobId.value = null
    stage.value = null
    progressLog.value = []
    clarify.value = null
    result.value = null
    startedAtMs.value = null
    busyNotice.value = null
    pollNotice.value = null
    pendingSubmission.value = null
    error.value = null
    phase.value = 'idle'
    persistSession()
  }

  function stopForDeadline(): void {
    if (!threadId.value) return
    const lastUser = [...messages.value].reverse().find((item) => item.role === 'user')?.text
    if (!draft.value.trim() && lastUser) draft.value = lastUser
    stopPolling()
    stopTicker()
    stopEditWait()
    editing.value = false
    editError.value = null
    generation += 1
    clearStoredSession()
    jobId.value = null
    threadId.value = null
    pendingSubmission.value = null
    result.value = null
    clarify.value = null
    startedAtMs.value = null
    busyNotice.value = null
    pollNotice.value = null
    error.value = { kind: 'failed', message: '等了 4 分多钟还没出结果，先停下来了。可以再发一次试试。' }
    phase.value = 'error'
  }

  function pausePollingForNetwork(): void {
    const controller = pollController
    pollController = null
    controller?.abort()
    stopTicker()
    busyNotice.value = null
    error.value = {
      kind: 'poll',
      message: '连接中断了，先停了一下。任务还在后台，点“重新连接”接着等。',
    }
    phase.value = 'error'
    persistSession()
  }

  function pollAccepted(targetJobId: string, targetThreadId: string, epoch: number): void {
    stopPolling()
    const controller = new AbortController()
    pollController = controller
    let failures = 0

    const run = async (): Promise<void> => {
      while (epoch === generation && !controller.signal.aborted && pollController === controller) {
        const started = startedAtMs.value ?? Date.now()
        const remaining = MAX_WAIT_MS - (Date.now() - started)
        if (remaining <= 0) {
          stopForDeadline()
          return
        }
        try {
          const view = await tripApi.getJob(targetJobId, controller.signal)
          if (epoch !== generation || controller.signal.aborted || pollController !== controller) return
          failures = 0
          pollNotice.value = null
          if (view.job_id && view.job_id !== targetJobId) {
            // 后端永远返回同一个 job_id；对不上时宁可停下，也不能轮询错任务。
            failJob('行程任务对不上了，请重新提交一次。')
            return
          }
          const verdict = applyJobView(view)
          if (verdict === 'terminal' || !BUSY_STATUSES.has(view.status)) {
            if (pollController === controller) pollController = null
            return
          }
          if (threadId.value !== targetThreadId) return
        } catch (caught) {
          if (epoch !== generation || controller.signal.aborted || pollController !== controller) return
          if (isInvalidThreadError(caught) || (caught instanceof ApiError && caught.kind === 'http' && caught.status === 404)) {
            failJob('找不到原来的任务了，请重新发一次试试。')
            return
          }
          if (caught instanceof ApiError && caught.kind === 'http' && caught.status !== undefined && caught.status >= 400 && caught.status < 500 && caught.status !== 408 && caught.status !== 429) {
            failJob(readableError(caught, '获取行程进度失败，请再试一次。'))
            return
          }
          failures += 1
          if (isNetworkLike(caught)) health.value = 'offline'
          if (failures > MAX_POLL_FAILURES) {
            pausePollingForNetwork()
            return
          }
          pollNotice.value = '连接有点不稳定，正在重试…'
        }
        const stillRemaining = MAX_WAIT_MS - (Date.now() - (startedAtMs.value ?? started))
        if (stillRemaining <= 0) {
          stopForDeadline()
          return
        }
        await waitForNextPoll(Math.min(POLL_INTERVAL_MS, stillRemaining), controller)
      }
    }

    void run()
  }

  async function postSubmission(pending: PendingSubmission, epoch: number): Promise<void> {
    try {
      const accepted: JobAccepted = await tripApi.submitMessage(
        pending.threadId,
        { message: pending.message, client_msg_id: pending.clientMsgId },
      )
      if (epoch !== generation) return
      pendingSubmission.value = null
      lastSubmittedText.value = pending.message
      lastJobId.value = accepted.job_id
      jobId.value = accepted.job_id
      stage.value = null
      progressLog.value = []
      if (pending.clearDraft) {
        draft.value = ''
        selectedClarifyAnswers.value = {}
      }
      phase.value = accepted.status === 'running' ? 'running' : 'pending'
      persistSession()
      startTicker()
      pollAccepted(accepted.job_id, pending.threadId, epoch)
    } catch (caught) {
      if (epoch !== generation || isAbortLike(caught)) return
      const attempt = pendingSubmission.value ?? pending
      if (caught instanceof ApiError && caught.kind === 'http' && caught.status === 409) {
        // 这条消息没有入队；移除乐观气泡并把内容还给用户，再尝试接上原任务。
        pendingSubmission.value = null
        messages.value = messages.value.filter((item) => item.id !== attempt.optimisticId)
        if (attempt.clearDraft) draft.value = attempt.message
        await recoverFromBusy(attempt.threadId, epoch)
        return
      }
      if (caught instanceof ApiError && caught.kind === 'http') {
        // 明确的 HTTP 拒绝说明请求没有入队：不要留着会误导人的“已发出”气泡。
        pendingSubmission.value = null
        messages.value = messages.value.filter((item) => item.id !== attempt.optimisticId)
        if (attempt.clearDraft) draft.value = attempt.message
        if (caught.status !== undefined && caught.status >= 400 && caught.status < 500) {
          if (isInvalidThreadError(caught)) {
            clearStoredSession()
            threadId.value = null
            jobId.value = null
          }
          stopTicker()
          startedAtMs.value = null
          error.value = { kind: 'submission', message: readableError(caught, '发送失败，请稍后再试。') }
          phase.value = 'error'
          persistSession()
          return
        }
        error.value = { kind: 'submission', message: readableError(caught, '发送失败，请稍后再试。') }
        stopTicker()
        startedAtMs.value = null
        phase.value = 'error'
        persistSession()
        return
      }
      // 网络错误/超时：请求可能已被后端接收，必须保留同一 client_msg_id 供重试。
      if (isNetworkLike(caught)) health.value = 'offline'
      error.value = { kind: 'submission', message: readableError(caught, '发送失败，请稍后再试。') }
      stopTicker()
      startedAtMs.value = null
      phase.value = 'error'
      persistSession()
    }
  }

  async function recoverFromBusy(attemptedThread: string, epoch: number): Promise<void> {
    busyNotice.value = '上一条还在处理，请稍候。'
    stopPolling()
    stopTicker()
    const controller = new AbortController()
    restoreController = controller
    try {
      const thread = await tripApi.getThread(attemptedThread, controller.signal)
      if (epoch !== generation || controller.signal.aborted) return
      if (restoreController === controller) restoreController = null
      if (!thread.latest) {
        error.value = { kind: 'busy', message: '上一条还在处理，请稍后再试。' }
        phase.value = 'error'
        startedAtMs.value = null
        return
      }
      if (BUSY_STATUSES.has(thread.latest.status)) {
        threadId.value = attemptedThread
        jobId.value = thread.latest.job_id
        stage.value = null
        progressLog.value = []
        if (thread.latest.stage) {
          stage.value = thread.latest.stage
          progressLog.value = appendStage([], thread.latest.stage)
        }
        startedAtMs.value = estimateStartedAt(thread.latest)
        phase.value = thread.latest.status === 'running' ? 'running' : 'pending'
        error.value = null
        pendingSubmission.value = null
        persistSession()
        startTicker()
        pollAccepted(thread.latest.job_id, attemptedThread, epoch)
      } else {
        busyNotice.value = null
        const verdict = applyJobView(thread.latest)
        if (verdict === 'waiting') {
          startedAtMs.value = estimateStartedAt(thread.latest)
          startTicker()
          pollAccepted(thread.latest.job_id, attemptedThread, epoch)
        }
      }
    } catch (caught) {
      if (epoch !== generation || isAbortLike(caught)) return
      if (restoreController === controller) restoreController = null
      if (isInvalidThreadError(caught)) {
        clearStoredSession()
        threadId.value = null
        jobId.value = null
        error.value = { kind: 'submission', message: '原来的会话已经失效了，请重新发一次。' }
      } else {
        error.value = { kind: 'busy', message: readableError(caught, '上一条还在处理，请稍后再试。') }
      }
      startedAtMs.value = null
      phase.value = 'error'
    }
  }

  async function send(explicitText?: string): Promise<void> {
    if (!canSend.value) return
    const askingClarify = phase.value === 'waiting_clarify' && clarify.value !== null
    let raw = explicitText
    if (raw === undefined) {
      if (askingClarify) {
        const selectedValues = (clarify.value?.questions ?? [])
          .map((question) => selectedClarifyAnswers.value[question.field])
          .filter((value): value is string => Boolean(value))
        raw = buildClarifyMessage(selectedValues, draft.value)
      } else {
        raw = draft.value
      }
    }
    const message = raw.trim()
    if (!message) return
    if (message.length > 2000) {
      error.value = { kind: 'submission', message: '一次最多写 2000 个字，精简一点再发。' }
      phase.value = 'error'
      return
    }
    if (error.value?.kind === 'poll' && jobId.value) return

    const epoch = generation
    const targetThread = threadId.value ?? createId('trip')
    threadId.value = targetThread
    const pending: PendingSubmission = {
      threadId: targetThread,
      clientMsgId: createId('msg'),
      message,
      optimisticId: createId('m'),
      clearDraft: explicitText === undefined,
      isClarify: askingClarify,
    }
    pendingSubmission.value = pending
    messages.value.push({ id: pending.optimisticId, role: 'user', text: message })
    result.value = null
    clarify.value = null
    error.value = null
    editError.value = null
    busyNotice.value = null
    pollNotice.value = null
    stage.value = null
    progressLog.value = []
    jobId.value = null
    lastJobId.value = null
    startedAtMs.value = Date.now()
    phase.value = 'submitting'
    persistSession()
    await postSubmission(pending, epoch)
  }

  async function retryPendingSubmission(): Promise<void> {
    const pending = pendingSubmission.value
    if (!pending || busy.value || phase.value !== 'error' || error.value?.kind !== 'submission') return
    const epoch = generation
    error.value = null
    busyNotice.value = null
    pollNotice.value = null
    stage.value = null
    progressLog.value = []
    startedAtMs.value = Date.now()
    phase.value = 'submitting'
    await postSubmission(pending, epoch)
  }

  function recoverPolling(): void {
    const targetJob = jobId.value
    const targetThread = threadId.value
    if (!targetJob || !targetThread || error.value?.kind !== 'poll') return
    if (MAX_WAIT_MS - (Date.now() - (startedAtMs.value ?? Date.now())) <= 0) {
      stopForDeadline()
      return
    }
    error.value = null
    pollNotice.value = null
    phase.value = 'pending'
    persistSession()
    startTicker()
    pollAccepted(targetJob, targetThread, generation)
  }

  /**
   * P6 清单式编辑：提交一次编辑并等待编辑 job 完成。
   * - 成功：用后端返回的新结果替换（保留当前查看的日期/景点）；
   * - 失败/取消：保留旧结果，只在 editError 里给出中文提示；
   * - 并发/忙碌：直接提示，不动聊天任务状态。
   */
  async function editTrip(payload: EditPayload): Promise<void> {
    const thread = threadId.value
    if (!thread || !result.value || editing.value) return
    if (busy.value) {
      editError.value = '上一条还在处理，请稍候。'
      return
    }
    editing.value = true
    editError.value = null
    stopEditWait()
    const controller = new AbortController()
    editController = controller
    try {
      const accepted = await tripApi.submitEdit(
        thread,
        { ...payload, client_msg_id: createId('edit') },
        controller.signal,
      )
      if (editController !== controller || controller.signal.aborted) return
      const deadline = Date.now() + EDIT_WAIT_MS
      while (!controller.signal.aborted && editController === controller) {
        const view = await tripApi.getJob(accepted.job_id, controller.signal)
        if (editController !== controller || controller.signal.aborted) return
        if (view.status === 'done') {
          if (view.result && typeof view.result.reply === 'string') {
            rememberCompletedResult(view.result, view.job_id, { fromEdit: true })
          } else {
            editError.value = '调整没成功，原行程没动。'
          }
          return
        }
        if (view.status === 'failed') {
          editError.value = view.error?.message?.trim() || '调整没成功，原行程没动。'
          return
        }
        if (view.status === 'cancelled') {
          editError.value = '这次调整被取消了，原行程没动。'
          return
        }
        if (Date.now() >= deadline) {
          editError.value = '这次调整等太久了，先停一下；刷新页面看看是否已经生效。'
          return
        }
        await waitForEditPoll(EDIT_POLL_MS, controller)
      }
    } catch (caught) {
      if (controller.signal.aborted) return
      editError.value = readableError(caught, '调整没成功，请稍后再试。')
    } finally {
      if (editController === controller) {
        editController = null
        resolveEditWait()
        editing.value = false
      }
    }
  }

  async function fetchEditOptions(): Promise<EditOptions | null> {
    const thread = threadId.value
    if (!thread) return null
    try {
      return await tripApi.getEditOptions(thread)
    } catch (caught) {
      editError.value = readableError(caught, '候选地点没拿到，稍后再试。')
      return null
    }
  }

  function clearEditError(): void {
    editError.value = null
  }

  /** 结果页本地校验不通过时的提示（如锁定点不能删），复用同一个提示条。 */
  function notifyEditError(message: string): void {
    editError.value = message
  }

  function toggleClarifyAnswer(field: string, value: string): void {
    const next = { ...selectedClarifyAnswers.value }
    if (next[field] === value) delete next[field]
    else next[field] = value
    selectedClarifyAnswers.value = next
  }

  async function restoreThread(target: string, fromRecent: boolean): Promise<void> {
    generation += 1
    const epoch = generation
    stopPolling()
    stopTicker()
    stopRestore()
    stopEditWait()
    editing.value = false
    editError.value = null
    const cached = readStoredSession()
    phase.value = 'idle'
    initializing.value = true
    restoreError.value = null
    error.value = null
    result.value = null
    clarify.value = null
    jobId.value = null
    stage.value = null
    progressLog.value = []
    pendingSubmission.value = null
    busyNotice.value = null
    pollNotice.value = null
    startedAtMs.value = null
    selectedClarifyAnswers.value = {}
    restoreTarget = target
    threadId.value = target
    messages.value = cached?.threadId === target ? cached.messages : []
    homeNotice.value = null

    const controller = new AbortController()
    restoreController = controller
    try {
      const thread: ThreadView = await tripApi.getThread(target, controller.signal)
      if (epoch !== generation || controller.signal.aborted) return
      if (restoreController === controller) restoreController = null
      restoreTarget = null
      initializing.value = false
      if (!thread.latest) {
        clearStoredSession()
        threadId.value = createId('trip')
        messages.value = []
        return
      }
      if (BUSY_STATUSES.has(thread.latest.status)) {
        jobId.value = thread.latest.job_id
        stage.value = thread.latest.stage ?? null
        progressLog.value = appendStage([], thread.latest.stage)
        startedAtMs.value = estimateStartedAt(thread.latest)
        phase.value = thread.latest.status === 'running' ? 'running' : 'pending'
        persistSession()
        startTicker()
        pollAccepted(thread.latest.job_id, target, epoch)
        return
      }
      applyJobView(thread.latest)
    } catch (caught) {
      if (epoch !== generation || isAbortLike(caught)) return
      if (restoreController === controller) restoreController = null
      initializing.value = false
      if (isInvalidThreadError(caught)) {
        clearStoredSession()
        if (fromRecent) {
          recentTrips.value = forgetRecentTrip(target)
          homeNotice.value = '这段行程已经找不到了，已从最近记录里移除。'
        }
        restoreTarget = null
        threadId.value = createId('trip')
        messages.value = []
        return
      }
      restoreError.value = readableError(caught, '连不上后端服务，请确认服务已启动后再试。')
    }
  }

  async function initialize(): Promise<void> {
    if (initializing.value) return
    recentTrips.value = readRecentTrips()
    homeNotice.value = null
    const stored = readStoredSession()
    void refreshHealth()
    if (!stored) {
      restart()
      return
    }
    await restoreThread(stored.threadId, false)
  }

  async function retryRestore(): Promise<void> {
    if (initializing.value) return
    if (restoreTarget) {
      await restoreThread(restoreTarget, false)
    } else {
      await initialize()
    }
  }

  async function openRecent(target: string): Promise<void> {
    if (busy.value || initializing.value) return
    homeNotice.value = null
    clearStoredSession()
    await restoreThread(target, true)
  }

  async function refreshHealth(): Promise<void> {
    if (healthController) healthController.abort()
    const controller = new AbortController()
    healthController = controller
    try {
      const response = await tripApi.checkHealth(controller.signal)
      if (healthController !== controller || controller.signal.aborted) return
      health.value = response.status === 'ok' ? 'online' : 'offline'
    } catch (caught) {
      if (healthController !== controller || isAbortLike(caught)) return
      health.value = 'offline'
    } finally {
      if (healthController === controller) healthController = null
    }
  }

  function dismissHomeNotice(): void {
    homeNotice.value = null
  }

  function stopBackground(): void {
    stopTicker()
    stopPolling()
    stopRestore()
    stopEditWait()
    editing.value = false
    healthController?.abort()
    healthController = null
  }

  const progressDone = computed(() =>
    progressLog.value.length > 0 ? progressLog.value : uniqueStrings([stageDoneLabel(stage.value)]),
  )

  return {
    // state
    phase,
    initializing,
    restoreError,
    homeNotice,
    threadId,
    jobId,
    stage,
    progressLog,
    progressDone,
    result,
    clarify,
    messages,
    error,
    draft,
    selectedClarifyAnswers,
    recentTrips,
    health,
    startedAtMs,
    nowMs,
    pendingSubmission,
    busyNotice,
    pollNotice,
    lastJobId,
    lastSubmittedText,
    editing,
    editError,
    viewEpoch,
    // computed
    busy,
    isRunning,
    elapsed,
    isSlow,
    canSend,
    canEdit,
    hasRecoverablePoll,
    nextAction,
    // actions
    initialize,
    retryRestore,
    openRecent,
    send,
    editTrip,
    fetchEditOptions,
    clearEditError,
    notifyEditError,
    retryPendingSubmission,
    recoverPolling,
    toggleClarifyAnswer,
    restart,
    refreshHealth,
    dismissHomeNotice,
    stopBackground,
    restoreThread,
  }
}

export type TripStore = ReturnType<typeof createTripStore>

let activeStore: TripStore | null = null

/** App 范围内共用一个 store；轮询不依赖页面组件生命周期，刷新后才由 GET /threads/{id} 接管。 */
export function useTripStore(): TripStore {
  if (!activeStore) activeStore = createTripStore()
  return activeStore
}

// 供单元测试/调试彻底重建单例，不参与业务页面。
export function _resetActiveTripStore(): void {
  activeStore?.stopBackground()
  activeStore = null
}
