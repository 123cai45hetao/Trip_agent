import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'

import AddSpotSheet from '../AddSpotSheet.vue'
import BudgetCard from '../BudgetCard.vue'
import ConfirmDialog from '../ConfirmDialog.vue'
import DayTimeline from '../DayTimeline.vue'
import type { Budget, ItineraryDay } from '@/types/api'

beforeEach(() => {
  // jsdom 没有实现 <dialog> 的模态方法
  HTMLDialogElement.prototype.showModal = vi.fn()
  HTMLDialogElement.prototype.close = vi.fn(function (this: HTMLDialogElement) {
    this.dispatchEvent(new Event('close'))
  })
})

const DAYS: ItineraryDay[] = [
  {
    day: 1,
    date: '2026-12-30',
    items: [
      { kind: 'spot', segment: 'start', poi_id: 'p1', name: 'A点', arrive: '09:30', leave: '11:30', stay_min: 120, reason: '慢慢逛' },
      { kind: 'spot', segment: 'start', poi_id: 'p2', name: 'B点', arrive: '13:00', leave: '15:00', stay_min: 120, reason: '拍照' },
      { kind: 'spot', segment: 'start', poi_id: 'p3', name: 'C点', arrive: '15:30', leave: '17:00', stay_min: 90, reason: '看日落' },
    ],
    start_anchor: null,
    end_anchor: null,
    return_leg: null,
    unplaced: [],
  },
  {
    day: 2,
    date: '2026-12-31',
    items: [
      { kind: 'spot', segment: 'start', poi_id: 'p4', name: 'D点', arrive: '09:30', leave: '11:30', stay_min: 120, reason: '逛逛' },
    ],
    start_anchor: null,
    end_anchor: null,
    return_leg: null,
    unplaced: [],
  },
]

function findButton(wrapper: ReturnType<typeof mount>, text: string) {
  return wrapper.findAll('button').find((button) => button.text().includes(text))
}

describe('DayTimeline 清单编辑', () => {
  it('可编辑时展示锁/移/删/添加缝隙/优化路线，并按锁状态禁用移动', async () => {
    const wrapper = mount(DayTimeline, {
      props: {
        days: DAYS,
        activeDay: 0,
        editable: true,
        locks: [{ poi_id: 'p1', name: 'A点', day: 1 }],
      },
    })

    // 锁 badge 与卡片高亮
    expect(wrapper.find('.spot-card--locked').text()).toContain('A点')
    expect(wrapper.find('.spot-card__lock-badge').text()).toContain('已锁定 · 第 1 天')

    const cards = wrapper.findAll('.spot-card')
    expect(cards).toHaveLength(3)
    const locked = cards[0]!
    const middle = cards[1]!

    // 锁定点：可以解锁、可以点删除（由父组件拦截提示），上移/下移禁用
    const lockBtn = locked.findAll('button').find((b) => b.text().includes('解锁'))!
    await lockBtn.trigger('click')
    expect(wrapper.emitted('toggle-lock')?.[0]).toEqual(['p1'])
    expect(locked.findAll('button').find((b) => b.text() === '上移')!.attributes('disabled')).toBeDefined()
    expect(locked.findAll('button').find((b) => b.text() === '下移')!.attributes('disabled')).toBeDefined()
    expect(locked.findAll('button').find((b) => b.text() === '删除')!.attributes('disabled')).toBeUndefined()

    // 未锁定的中间点：上移/下移/删除都用对位置（不提供跨天移动）
    await middle.findAll('button').find((b) => b.text() === '上移')!.trigger('click')
    expect(wrapper.emitted('move-spot')?.[0]).toEqual([{ poiId: 'p2', day: 1, position: 0 }])
    await middle.findAll('button').find((b) => b.text() === '下移')!.trigger('click')
    expect(wrapper.emitted('move-spot')?.[1]).toEqual([{ poiId: 'p2', day: 1, position: 2 }])
    expect(wrapper.find('select').exists()).toBe(false)
    await middle.findAll('button').find((b) => b.text() === '删除')!.trigger('click')
    expect(wrapper.emitted('remove-spot')?.[0]).toEqual(['p2'])

    // 首尾边界的移动按钮禁用（中间点上下都可用）
    expect(cards[0]!.findAll('button').find((b) => b.text() === '上移')!.attributes('disabled')).toBeDefined()
    expect(cards[0]!.findAll('button').find((b) => b.text() === '下移')!.attributes('disabled')).toBeDefined()
    expect(cards[1]!.findAll('button').find((b) => b.text() === '上移')!.attributes('disabled')).toBeUndefined()
    expect(cards[1]!.findAll('button').find((b) => b.text() === '下移')!.attributes('disabled')).toBeUndefined()
    expect(cards[2]!.findAll('button').find((b) => b.text() === '上移')!.attributes('disabled')).toBeUndefined()
    expect(cards[2]!.findAll('button').find((b) => b.text() === '下移')!.attributes('disabled')).toBeDefined()

    // 缝隙添加：最前 / 第 1 个之后 / 末尾
    const addButtons = wrapper.findAll('.gap-btn')
    expect(addButtons.map((b) => b.text())).toEqual([
      '＋ 在当天最前添加地点',
      '＋ 在此添加地点',
      '＋ 在此添加地点',
      '＋ 在当天末尾添加地点',
    ])
    await addButtons[0]!.trigger('click')
    await addButtons[1]!.trigger('click')
    await addButtons[3]!.trigger('click')
    expect(wrapper.emitted('open-add')).toEqual([
      [{ day: 1, position: 0 }],
      [{ day: 1, position: 1 }],
      [{ day: 1, position: 3 }],
    ])

    // 优化路线
    await findButton(wrapper, '优化路线')!.trigger('click')
    expect(wrapper.emitted('optimize-day')?.[0]).toEqual([1])
  })

  it('只有 1 个地点的天：优化路线按钮禁用；编辑中所有操作禁用', () => {
    const one = mount(DayTimeline, {
      props: { days: DAYS, activeDay: 1, editable: true },
    })
    expect(findButton(one, '优化路线')!.attributes('disabled')).toBeDefined()

    const busy = mount(DayTimeline, {
      props: { days: DAYS, activeDay: 0, editable: true, busy: true },
    })
    expect(busy.find('.day-edit-actions').text()).toContain('正在更新行程')
    expect(findButton(busy, '优化路线')!.attributes('disabled')).toBeDefined()
    expect(busy.findAll('.gap-btn').every((b) => b.attributes('disabled') !== undefined)).toBe(true)
  })

  it('分享页/只读模式（editable=false）不渲染任何编辑按钮', () => {
    const wrapper = mount(DayTimeline, {
      props: { days: DAYS, activeDay: 0, publicMode: true },
    })
    expect(wrapper.find('.spot-tools').exists()).toBe(false)
    expect(wrapper.find('.gap-btn').exists()).toBe(false)
    expect(wrapper.find('.day-edit-actions').exists()).toBe(false)
    expect(wrapper.find('.spot-ticket').exists()).toBe(false)
    expect(wrapper.find('select').exists()).toBe(false)
  })

  it('门票直接填在景点卡片上：回填已有值、按数字/清空上抛、非法回退、busy 禁用', async () => {
    const wrapper = mount(DayTimeline, {
      props: {
        days: DAYS,
        activeDay: 0,
        editable: true,
        tickets: { p1: 50 },
      },
    })
    const inputs = wrapper.findAll('.spot-ticket__input')
    expect(inputs).toHaveLength(3)
    expect((inputs[0]!.element as HTMLInputElement).value).toBe('50')
    expect((inputs[1]!.element as HTMLInputElement).value).toBe('')

    await inputs[1]!.setValue('30.4')
    expect(wrapper.emitted('set-ticket')?.[0]).toEqual([{ poiId: 'p2', amount: 30 }])

    await inputs[0]!.setValue('')
    expect(wrapper.emitted('set-ticket')?.[1]).toEqual([{ poiId: 'p1', amount: null }])

    const before = wrapper.emitted('set-ticket')!.length
    await inputs[1]!.setValue('-2')
    expect(wrapper.emitted('set-ticket')!.length).toBe(before)
    expect((inputs[1]!.element as HTMLInputElement).value).toBe('')

    await wrapper.setProps({ busy: true })
    expect(wrapper.findAll('.spot-ticket__input').every((i) => i.attributes('disabled') !== undefined)).toBe(true)
  })

  it('优化路线只保留按钮本身（无外包文字容器），只在更新中显示进度', async () => {
    const wrapper = mount(DayTimeline, { props: { days: DAYS, activeDay: 0, editable: true } })
    expect(wrapper.find('.day-edit-actions').text()).toBe('优化路线')

    await wrapper.setProps({ busy: true })
    expect(wrapper.find('.day-edit-actions').text()).toContain('正在更新行程')
  })
})

const BUDGET: Budget = {
  currency: 'CNY',
  persons: 1,
  budget_total: 3000,
  estimated_total: 250,
  items: [
    { category: '餐饮', amount: 240, note: '按 1 人 × 2 天估算' },
    { category: '市内交通', amount: 10, note: '2 段' },
    { category: '门票', amount: null, note: '2 个景点票价均未核实，未计入' },
    { category: '住宿', amount: null, note: '1 晚住宿价格未核实，未计入' },
  ],
  warnings: [],
}

describe('BudgetCard 手填住宿总价', () => {
  it('只保留住宿总价输入：回填/改值/清空上抛，非法值回退', async () => {
    const wrapper = mount(BudgetCard, {
      props: {
        budget: BUDGET,
        lodgingCost: 800,
        editable: true,
        showLodging: true,
      },
    })
    const inputs = wrapper.findAll('.manual__input')
    expect(inputs).toHaveLength(1)
    expect((inputs[0]!.element as HTMLInputElement).value).toBe('800')
    expect(wrapper.find('.budget__scope').text()).toContain('仅含餐饮与市内交通')

    await inputs[0]!.setValue('900.6')
    expect(wrapper.emitted('set-lodging')?.[0]).toEqual([901])

    await inputs[0]!.setValue('')
    expect(wrapper.emitted('set-lodging')?.[1]).toEqual([null])

    const emittedBefore = wrapper.emitted('set-lodging')!.length
    await inputs[0]!.setValue('-5')
    expect(wrapper.emitted('set-lodging')!.length).toBe(emittedBefore)
    expect((inputs[0]!.element as HTMLInputElement).value).toBe('800')
  })

  it('已填写的门票/住宿会改口径文案；busy 时禁用；单天/非编辑不显示手填区', async () => {
    const filled: Budget = {
      ...BUDGET,
      estimated_total: 1090,
      warnings: ['5 个景点门票、2 晚住宿价格未核实，未计入估算'],
      items: BUDGET.items!.map((item) =>
        item.category === '门票'
          ? { ...item, amount: 50, note: '您已填写的 1 个景点门票（还有 1 个未填）' }
          : item.category === '住宿'
            ? { ...item, amount: 800, note: '您已填写的住宿总价（一次付清，不乘晚数）' }
            : item,
      ),
    }
    const wrapper = mount(BudgetCard, {
      props: { budget: filled, lodgingCost: 800, editable: true },
    })
    expect(wrapper.find('.budget__scope').text()).toContain('您已填写的门票/住宿')
    // 精简文案：预算提醒不再带“啰嗦两句”标题，手填区只剩“住宿总价”
    expect(wrapper.text()).not.toContain('啰嗦两句')
    expect(wrapper.find('.budget__warnings').text()).toContain('未核实')
    expect(wrapper.find('.manual').text()).toContain('住宿总价')
    expect(wrapper.find('.manual').text()).not.toContain('一次付清的总价')

    await wrapper.setProps({ busy: true })
    expect(wrapper.findAll('.manual__input').every((i) => i.attributes('disabled') !== undefined)).toBe(true)

    const readonly = mount(BudgetCard, { props: { budget: BUDGET } })
    expect(readonly.find('.manual').exists()).toBe(false)

    const singleDay = mount(BudgetCard, {
      props: { budget: BUDGET, editable: true, showLodging: false },
    })
    expect(singleDay.find('.manual').exists()).toBe(false)
  })
})

describe('AddSpotSheet 添加地点弹层', () => {
  const candidates = [
    { poi_id: 'F', name: 'F点', category: '公园', tags: ['自然'], best_for: ['solo'], desc: '湖边散步看日落' },
    { poi_id: 'G', name: 'G点', category: '博物馆', tags: [], best_for: [], desc: '室内看展' },
  ]

  it('列出候选并点击上抛 poiId', async () => {
    const wrapper = mount(AddSpotSheet, {
      props: { day: 2, positionLabel: '第 1 个景点之后', candidates, loading: false, error: null },
      global: { stubs: { teleport: true } },
    })
    expect(wrapper.text()).toContain('DAY 2 · 添加地点')
    expect(wrapper.text()).toContain('第 1 个景点之后')
    const items = wrapper.findAll('.add-sheet__item')
    expect(items).toHaveLength(2)
    expect(items[0]!.text()).toContain('湖边散步看日落')
    await items[1]!.trigger('click')
    expect(wrapper.emitted('pick')?.[0]).toEqual(['G'])
  })

  it('加载中/空/出错各有状态文案，不显示旧列表', () => {
    const loading = mount(AddSpotSheet, {
      props: { day: 1, positionLabel: '当天末尾', candidates, loading: true, error: null },
      global: { stubs: { teleport: true } },
    })
    expect(loading.text()).toContain('正在整理可选景点')
    expect(loading.find('.add-sheet__item').exists()).toBe(false)

    const empty = mount(AddSpotSheet, {
      props: { day: 1, positionLabel: '当天末尾', candidates: [], loading: false, error: null },
      global: { stubs: { teleport: true } },
    })
    expect(empty.text()).toContain('没有可添加的地点')

    const error = mount(AddSpotSheet, {
      props: { day: 1, positionLabel: '当天末尾', candidates: [], loading: false, error: '候选没拿到' },
      global: { stubs: { teleport: true } },
    })
    expect(error.find('.add-sheet__state--error').text()).toBe('候选没拿到')
  })
})

describe('ConfirmDialog 删除确认', () => {
  it('确认/关闭各自上抛事件，busy 时按钮禁用', async () => {
    const wrapper = mount(ConfirmDialog, {
      props: { title: '删除「B点」？', message: '删除后会重新连线', confirmLabel: '删除', danger: true },
      global: { stubs: { teleport: true } },
    })
    const confirm = wrapper.findAll('button').find((b) => b.text() === '删除')!
    await confirm.trigger('click')
    expect(wrapper.emitted('confirm')).toHaveLength(1)

    const cancel = wrapper.findAll('button').find((b) => b.text() === '先不')!
    await cancel.trigger('click')
    expect(wrapper.emitted('close')).toHaveLength(1)

    const busy = mount(ConfirmDialog, {
      props: { title: '删除「B点」？', message: 'x', busy: true },
      global: { stubs: { teleport: true } },
    })
    expect(busy.find('.confirm-dialog__btn--primary').text()).toBe('处理中…')
    await busy.find('.confirm-dialog__btn--primary').trigger('click')
    expect(busy.emitted('confirm')).toBeUndefined()
  })
})
