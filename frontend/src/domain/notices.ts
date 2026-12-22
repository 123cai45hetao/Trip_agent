/**
 * 结果页只展示成稿回复、通知与提醒。
 * 诊断属于后端重试/排查用的过程信息，不进入成稿展示；这里仅对可见文字做去重，不改写原文。
 */

export interface NoticeSource {
  reply?: string | null
  notice?: string | null
  warnings?: readonly string[] | null
  budget?: { warnings?: readonly string[] | null } | null
}

export interface VisibleNotices {
  notice: string | null
  warnings: string[]
}

function tidy(text: string | null | undefined): string {
  return (text ?? '').replace(/\s+/g, ' ').trim()
}

/** 忽略空白、全半角与句末标点，只用于判断两段文字是否实际重复。 */
function comparable(text: string): string {
  return tidy(text)
    .normalize('NFKC')
    .replace(/\s+/g, '')
    .replace(/[，,。.!！?？；;：:、]+$/u, '')
    .toLocaleLowerCase('zh-CN')
}

function isCovered(text: string, existing: readonly string[]): boolean {
  const needle = comparable(text)
  if (!needle) return true
  return existing.some((item) => comparable(item).includes(needle))
}

function uniqueTexts(values: readonly string[]): string[] {
  const seen = new Set<string>()
  const result: string[] = []
  for (const value of values) {
    const text = tidy(value)
    const key = comparable(text)
    if (!key || seen.has(key)) continue
    seen.add(key)
    result.push(text)
  }
  return result
}

export function selectResultNotices(source: NoticeSource): VisibleNotices {
  const reply = tidy(source.reply)
  const budgetWarnings = source.budget ? uniqueTexts(source.budget.warnings ?? []) : []
  const alreadyVisible = [reply, ...budgetWarnings].filter(Boolean)

  // 预算卡已经逐条展示自己的提醒；顶层提醒区不再重复。
  const budgetKeys = new Set(budgetWarnings.map(comparable))
  const warnings = uniqueTexts(source.warnings ?? []).filter(
    (warning) => !budgetKeys.has(comparable(warning)),
  )

  const notice = tidy(source.notice)
  const visibleNotice = notice && !isCovered(notice, alreadyVisible) ? notice : null
  if (visibleNotice) alreadyVisible.push(visibleNotice)

  const visibleWarnings = warnings.filter((warning) => !comparable(reply).includes(comparable(warning)))
  return { notice: visibleNotice, warnings: visibleWarnings }
}
