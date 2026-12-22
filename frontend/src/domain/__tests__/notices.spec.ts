import { describe, expect, it } from 'vitest'
import { selectResultNotices } from '@/domain/notices'

describe('selectResultNotices', () => {
  it('removes budget reminders already shown on the budget card', () => {
    const budgetWarning =
      '4 个景点门票、1 晚住宿价格未核实，当前估算只含餐饮与市内交通，不是整趟总花费'
    const visible = selectResultNotices({
      reply: '深圳的行程已经排好，门票和住宿价格未核实，未计入估算。',
      warnings: [budgetWarning, '实际开放时间和交通安排请以出发前查询为准'],
      budget: { warnings: [budgetWarning] },
    })

    expect(visible).toEqual({
      notice: null,
      warnings: ['实际开放时间和交通安排请以出发前查询为准'],
    })
  })

  it('ignores legacy diagnostics instead of rendering them as draft notices', () => {
    // API 仍可能返回诊断字段供排查；这里用运行时对象验证展示层不会把它带出来。
    const source = {
      reply: '行程已经排好，可以出发前再核对开放时间。',
      diagnostics: {
        message: '第 2 天路上要 280 分钟，太赶',
        suggestions: ['少选 1 个景点', '稍后再去'],
      },
    }

    const visible = selectResultNotices(source)
    expect(visible).toEqual({ notice: null, warnings: [] })
    expect(visible).not.toHaveProperty('diagnostics')
  })

  it('keeps warnings when there is no budget card to show them', () => {
    const warning = '1 晚住宿价格未核实，当前估算不含住宿'
    const visible = selectResultNotices({
      reply: '行程已排好。',
      warnings: [warning, `${warning}。`],
    })

    expect(visible.warnings).toEqual([warning])
  })

  it('keeps warnings even when diagnostics describe the same problem', () => {
    const warning = '第 3 天行程较满，长途移动后预留休息时间'
    const source = {
      reply: '第 3 天给你留了自由活动时间。',
      warnings: [warning],
      diagnostics: { message: '第 3 天排得过满', suggestions: ['把博物馆往后挪'] },
    }

    const visible = selectResultNotices(source)
    expect(visible).toEqual({ notice: null, warnings: [warning] })
  })

  it('hides warnings already written in full in the reply', () => {
    const visible = selectResultNotices({
      reply: '周末景区客流会增加，建议提前预约。行程已经排好。',
      warnings: ['周末景区客流会增加，建议提前预约。', '实际开放时间以景区公告为准'],
    })

    expect(visible.warnings).toEqual(['实际开放时间以景区公告为准'])
  })

  it('suppresses an exact notice duplicate and keeps unique notice text', () => {
    const duplicate = selectResultNotices({
      reply: '周末景区客流会增加，建议提前预约。',
      notice: '周末景区客流会增加，建议提前预约',
    })
    expect(duplicate.notice).toBeNull()

    const unique = selectResultNotices({
      reply: '行程见下方。',
      notice: '这是一版初排，欢迎继续调整。',
    })
    expect(unique.notice).toBe('这是一版初排，欢迎继续调整。')
  })
})
