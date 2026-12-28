/**
 * 只负责把后端 stage 翻译成用户能看懂的进度文案。
 * 未知或未列出的阶段一律给通用描述，绝不把内部代码直接渲染到界面上。
 */

interface StageCopy {
  /** 这一节点「刚完成」的事情 */
  done: string
  /** 正在做的下一步 */
  next: string
}

const STAGE_COPY: Record<string, StageCopy> = {
  parse: { done: '理解你的旅行想法', next: '看看还缺哪些信息' },
  clarify: { done: '整理好想确认的问题', next: '等你补充几个细节' },
  kb_match: { done: '匹配城市的特色玩法', next: '查找合适的景点资料' },
  research: { done: '搜集并整理景点资料', next: '核实景点和住宿信息' },
  poi_verify: { done: '核实景点和住宿', next: '挑选值得去的景点' },
  select: { done: '挑好景点，写好推荐理由', next: '排每天的顺序和路上时间' },
  solve: { done: '排好每天的路线和时间', next: '查天气、算预算，做最后检查' },
  compose: { done: '查好天气，算好预算', next: '整理最后的行程细节' },
  feedback: { done: '理解你的调整意见', next: '重新挑选合适的景点' },
  select_fallback: { done: '换了一批备选景点', next: '继续安排每天的路线' },
  restart: { done: '要换个目的地重新开始', next: '重新理解新的旅行想法' },
  edit: { done: '按你的调整更新了行程', next: '正在更新行程…' },
}

export function stageDoneLabel(stage?: string | null): string | null {
  if (!stage) return null
  return STAGE_COPY[stage]?.done ?? null
}

export function nextActionLabel(stage?: string | null): string {
  if (!stage) return '正在整理你的行程…'
  return STAGE_COPY[stage]?.next ?? '继续完善你的行程…'
}

/** 同一阶段可能因为重试/轮询重复上报，只在变化时追加，避免进度清单刷屏。 */
export function appendStage(log: string[], stage?: string | null): string[] {
  const label = stageDoneLabel(stage)
  if (!label) return log
  if (log[log.length - 1] === label) return log
  return [...log, label]
}

// 前端比后端看门狗（240s）多等 10 秒，让后端有时间把任务标成 timeout 并返回明确失败
export const MAX_WAIT_MS = 250_000
export const SLOW_HINT_SECONDS = 10

export function elapsedSeconds(nowMs: number, startedAtMs: number | null, floor = 0): number {
  if (startedAtMs == null) return 0
  return Math.max(floor, Math.floor((nowMs - startedAtMs) / 1000))
}
