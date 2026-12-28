import { beforeEach, describe, expect, it, vi } from 'vitest'
import { computed, nextTick, ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'

import BudgetCard from '@/components/BudgetCard.vue'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import DayTimeline from '@/components/DayTimeline.vue'
import AddSpotSheet from '@/components/AddSpotSheet.vue'
import ResultView from '../ResultView.vue'
import type { TripResult } from '@/types/api'
import type { JobPhase } from '@/types/ui'

const holder = vi.hoisted(() => ({ store: null as unknown as Record<string, unknown> }))

vi.mock('@/stores/trip', () => ({
  useTripStore: () => holder.store,
}))
vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn() }),
}))

function makeTrip(): TripResult {
  return {
    reply: '排好了，按这个顺序走。',
    constraints: { city: '杭州', days: 2, start_date: '2026-12-30', party: 'solo', pace: 'normal', budget_total: 3000 },
    itinerary: {
      lodging: { poi_id: 'L', name: '测试酒店', address: '南山路 1 号' },
      totals: { spot_count: 3 },
      map: { provider: 'tencent', coordinate_system: 'gcj-02', status: 'unavailable', places: [], legs: [] },
      days: [
        {
          day: 1,
          date: '2026-12-30',
          start_anchor: null,
          end_anchor: { poi_id: 'L', name: '测试酒店', address: '南山路 1 号' },
          return_leg: { mode: '地铁/公交（腾讯路线）', travel_min: 10, travel_km: 2, arrive: '18:00' },
          items: [
            { kind: 'spot', segment: 'start', poi_id: 'p1', name: 'A点', arrive: '09:30', leave: '11:30', stay_min: 120, reason: '慢慢逛' },
            { kind: 'spot', segment: 'start', poi_id: 'p2', name: 'B点', arrive: '13:00', leave: '15:00', stay_min: 120, reason: '拍照' },
          ],
          unplaced: [],
        },
        {
          day: 2,
          date: '2026-12-31',
          start_anchor: { poi_id: 'L', name: '测试酒店', address: '南山路 1 号' },
          end_anchor: null,
          return_leg: null,
          items: [
            { kind: 'spot', segment: 'start', poi_id: 'p3', name: 'C点', arrive: '09:30', leave: '11:30', stay_min: 120, reason: '逛逛' },
          ],
          unplaced: [],
        },
      ],
    },
    budget: {
      currency: 'CNY',
      persons: 1,
      budget_total: 3000,
      estimated_total: 250,
      items: [
        { category: '门票', amount: null, note: '2 个景点票价均未核实，未计入' },
        { category: '住宿', amount: null, note: '1 晚住宿价格未核实，未计入' },
      ],
      warnings: [],
    },
    lodgings: [
      { poi_id: 'L', name: '测试酒店', address: '南山路 1 号', area: '西湖区', price_range: '未核实', lat: 30.2, lng: 120.1, verified: true },
    ],
    citations: [],
    edit: { locks: [{ poi_id: 'p1', name: 'A点', day: 1 }], manual_costs: { tickets: {}, lodging: null } },
  }
}

let store: Record<string, unknown>

function buildStore() {
  const result = ref<TripResult | null>(makeTrip())
  const draft = ref('')
  const busy = ref(false)
  const editing = ref(false)
  const editError = ref<string | null>(null)
  const phase = ref<JobPhase>('done')
  const viewEpoch = ref(1)
  const threadId = ref('trip-test-1')
  const editTrip = vi.fn().mockResolvedValue(undefined)
  const fetchEditOptions = vi.fn().mockResolvedValue({
    locks: [],
    candidates: [{ poi_id: 'p4', name: 'D点', category: '公园', tags: [], best_for: [], desc: '湖边散步' }],
  })
  const clearEditError = vi.fn(() => {
    editError.value = null
  })
  const notifyEditError = vi.fn((message: string) => {
    editError.value = message
  })
  return {
    result,
    draft,
    busy,
    editing,
    editError,
    phase,
    viewEpoch,
    threadId,
    canEdit: computed(() => !editing.value && !busy.value && phase.value === 'done'),
    editTrip,
    fetchEditOptions,
    clearEditError,
    notifyEditError,
    send: vi.fn(),
    refreshHealth: vi.fn(),
  }
}

const mountOptions = {
  global: {
    stubs: {
      teleport: true,
      ItineraryMap: true,
      MessageComposer: true,
      NotesPanel: true,
      ShareDialog: true,
    },
  },
}

function mountView() {
  return mount(ResultView, mountOptions)
}

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = vi.fn()
  HTMLDialogElement.prototype.close = vi.fn(function (this: HTMLDialogElement) {
    this.dispatchEvent(new Event('close'))
  })
  document.body.innerHTML = ''
  store = buildStore()
  holder.store = store
})

describe('ResultView 清单编辑接线', () => {
  it('编辑后 reply 为空时不再显示「拾程说」播报气泡', () => {
    ;(store.result as ReturnType<typeof ref>).value = { ...makeTrip(), reply: '' }
    const wrapper = mountView()
    expect(wrapper.find('.reply-bubble').exists()).toBe(false)
  })

  it('锁定点删除被拦截并提示先解锁；普通点先弹确认、确认后才提交 remove', async () => {
    const wrapper = mountView()
    const timeline = wrapper.findComponent(DayTimeline)
    expect(timeline.props('editable')).toBe(true)
    expect(timeline.props('locks')).toEqual([{ poi_id: 'p1', name: 'A点', day: 1 }])

    await timeline.vm.$emit('remove-spot', 'p1')
    await nextTick()
    expect(store.notifyEditError).toHaveBeenCalledWith('「A点」已锁定，先解锁再删除。')
    expect(store.editTrip).not.toHaveBeenCalled()
    expect(wrapper.find('.edit-toast').text()).toContain('先解锁再删除')

    await timeline.vm.$emit('remove-spot', 'p2')
    await nextTick()
    expect(wrapper.findComponent(ConfirmDialog).exists()).toBe(true)
    expect(wrapper.findComponent(ConfirmDialog).props('title')).toContain('B点')
    expect(store.editTrip).not.toHaveBeenCalled()

    await wrapper.findComponent(ConfirmDialog).vm.$emit('confirm')
    await nextTick()
    expect(store.editTrip).toHaveBeenCalledWith({ op: 'remove', poi_id: 'p2' })
    expect(wrapper.findComponent(ConfirmDialog).exists()).toBe(false)
  })

  it('锁/解锁、移动（含 position=0）、优化路线、锁定点移动拦截都走对应 op', async () => {
    const wrapper = mountView()
    const timeline = wrapper.findComponent(DayTimeline)

    await timeline.vm.$emit('toggle-lock', 'p1')
    await timeline.vm.$emit('toggle-lock', 'p2')
    expect(store.editTrip).toHaveBeenNthCalledWith(1, { op: 'unlock', poi_id: 'p1' })
    expect(store.editTrip).toHaveBeenNthCalledWith(2, { op: 'lock', poi_id: 'p2' })

    await timeline.vm.$emit('move-spot', { poiId: 'p2', day: 2 })
    await timeline.vm.$emit('move-spot', { poiId: 'p2', day: 1, position: 0 })
    expect(store.editTrip).toHaveBeenNthCalledWith(3, { op: 'move', poi_id: 'p2', day: 2 })
    expect(store.editTrip).toHaveBeenNthCalledWith(4, { op: 'move', poi_id: 'p2', day: 1, position: 0 })

    await timeline.vm.$emit('move-spot', { poiId: 'p1', day: 1, position: 1 })
    expect(store.notifyEditError).toHaveBeenCalledWith('「A点」已锁定，先解锁再移动。')
    expect(store.editTrip).toHaveBeenCalledTimes(4)

    await timeline.vm.$emit('optimize-day', 1)
    expect(store.editTrip).toHaveBeenNthCalledWith(5, { op: 'optimize_day', day: 1 })
  })

  it('添加地点：拉候选 → 弹层展示 → 选中按指定缝隙插入', async () => {
    const wrapper = mountView()
    const timeline = wrapper.findComponent(DayTimeline)

    await timeline.vm.$emit('open-add', { day: 1, position: 1 })
    await flushPromises()

    expect(store.fetchEditOptions).toHaveBeenCalledTimes(1)
    const sheet = wrapper.findComponent(AddSpotSheet)
    expect(sheet.exists()).toBe(true)
    expect(sheet.props('day')).toBe(1)
    expect(sheet.props('positionLabel')).toBe('第 1 个景点之后')
    expect(sheet.props('candidates')).toHaveLength(1)

    await sheet.vm.$emit('pick', 'p4')
    await nextTick()
    expect(store.editTrip).toHaveBeenCalledWith({ op: 'add', poi_id: 'p4', day: 1, position: 1 })
    expect(wrapper.findComponent(AddSpotSheet).exists()).toBe(false)
  })

  it('门票在景点卡片上填、住宿总价在预算卡上填，都转成 set_cost', async () => {
    const wrapper = mountView()
    const timeline = wrapper.findComponent(DayTimeline)
    expect(timeline.props('editable')).toBe(true)
    expect(timeline.props('tickets')).toEqual({})

    const budget = wrapper.findComponent(BudgetCard)
    expect(budget.props('editable')).toBe(true)
    expect(budget.props('showLodging')).toBe(true)
    expect(budget.find('.manual__input').exists()).toBe(true)
    expect(timeline.findAll('.spot-ticket__input')).toHaveLength(2)   // 当前显示第 1 天：A、B 两张卡片
    expect(budget.findAll('.manual__input')).toHaveLength(1)

    await timeline.vm.$emit('set-ticket', { poiId: 'p2', amount: 80 })
    await timeline.vm.$emit('set-ticket', { poiId: 'p2', amount: null })
    await budget.vm.$emit('set-lodging', 900)
    expect(store.editTrip).toHaveBeenNthCalledWith(1, { op: 'set_cost', kind: 'ticket', poi_id: 'p2', amount: 80 })
    expect(store.editTrip).toHaveBeenNthCalledWith(2, { op: 'set_cost', kind: 'ticket', poi_id: 'p2', amount: null })
    expect(store.editTrip).toHaveBeenNthCalledWith(3, { op: 'set_cost', kind: 'lodging', amount: 900 })
  })

  it('自定义酒店表单只填酒店名，不再带总价输入与说明文案；合法提交 set_hotel', async () => {
    const wrapper = mountView()
    const form = wrapper.find('.hotel-form')
    expect(form.exists()).toBe(true)
    expect(form.find('input[type="number"]').exists()).toBe(false)
    expect(form.text()).not.toContain('腾讯地图核实坐标')
    expect(form.text()).not.toContain('查不到会提示')

    await form.trigger('submit')
    expect(store.notifyEditError).toHaveBeenCalledWith('先填酒店名，腾讯地图核实到坐标后才能设为住宿。')
    expect(store.editTrip).not.toHaveBeenCalled()

    await form.find('input[type="text"]').setValue('西湖国宾馆')
    await form.trigger('submit')
    await flushPromises()
    expect(store.editTrip).toHaveBeenCalledWith({ op: 'set_hotel', name: '西湖国宾馆' })
  })

  it('编辑中禁用操作并把 busy 传给时间轴/预算；错误提示可手动关闭', async () => {
    store.editing = ref(true)
    const wrapper = mountView()
    expect(wrapper.findComponent(DayTimeline).props('busy')).toBe(true)
    expect(wrapper.findComponent(BudgetCard).props('busy')).toBe(true)
    expect(wrapper.find('.hotel-form__btn').attributes('disabled')).toBeDefined()

    ;(store.editError as ReturnType<typeof ref>).value = '调整没成功，原行程没动。'
    await nextTick()
    const toast = wrapper.find('.edit-toast')
    expect(toast.exists()).toBe(true)
    expect(toast.text()).toContain('调整没成功')
    await toast.find('.edit-toast__close').trigger('click')
    expect(store.clearEditError).toHaveBeenCalled()
  })
})
