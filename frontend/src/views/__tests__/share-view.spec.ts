import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'

import { buildShareSnapshot } from '@/services/share'
import { saveShareSnapshot } from '@/services/storage'
import type { TripResult } from '@/types/api'
import ShareView from '../ShareView.vue'

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn() }),
}))

function shareTrip(): TripResult {
  return {
    reply: '排好了',
    constraints: { city: '杭州', days: 2, start_date: '2026-12-30', party: 'solo' },
    itinerary: {
      totals: { spot_count: 2 },
      days: [
        {
          day: 1,
          date: '2026-12-30',
          start_time: '09:30',
          end_time: '18:00',
          total_travel_min: 20,
          total_km: 3.2,
          start_anchor: null,
          end_anchor: { poi_id: 'L', name: '某酒店', address: '某路 1 号' },
          return_leg: { mode: '地铁/公交（腾讯路线）', travel_min: 10, travel_km: 1.2, arrive: '18:00' },
          items: [
            { kind: 'spot', segment: 'start', poi_id: 'p1', name: '西湖', arrive: '09:30', leave: '12:00', stay_min: 150, reason: '慢慢逛' },
          ],
          unplaced: [],
        },
        {
          day: 2,
          date: '2026-12-31',
          start_anchor: { poi_id: 'L', name: '某酒店', address: '某路 1 号' },
          end_anchor: null,
          return_leg: null,
          items: [
            { kind: 'spot', segment: 'start', poi_id: 'p2', name: '灵隐寺', arrive: '09:30', leave: '12:00', stay_min: 150, reason: '看古建' },
          ],
          unplaced: [],
        },
      ],
      map: {
        provider: 'tencent',
        coordinate_system: 'gcj-02',
        status: 'ready',
        places: [
          { id: 'd0-start', kind: 'lodging', name: '某酒店', lat: 30.25, lng: 120.15, day_index: 0, item_index: null },
          { id: 'd0-s0', kind: 'spot', name: '西湖', lat: 30.24, lng: 120.14, day_index: 0, item_index: 0 },
        ],
        legs: [
          {
            id: 'd0-l0', day_index: 0, kind: 'return', from_place_id: 'd0-s0', to_place_id: 'd0-start',
            to_item_index: null, mode: 'transit', duration_min: 10, distance_km: 1.2, source: 'tencent',
            polyline: [[30.24, 120.14], [30.25, 120.15]],
          },
        ],
      },
    },
    weather: { '2026-12-30': { text: '晴', temp_min: 5, temp_max: 12 } },
    edit: { locks: [{ poi_id: 'p1', name: '西湖', day: 1 }], manual_costs: { tickets: { p1: 66 }, lodging: 888 } },
  } as TripResult
}

beforeEach(() => {
  window.localStorage.clear()
})

describe('ShareView 分享页（无地图只读）', () => {
  it('不渲染地图与编辑控件，只展示每日时间轴；数据也不含地图/编辑隐私', async () => {
    const snapshot = buildShareSnapshot('trip-share-1', shareTrip())
    saveShareSnapshot(snapshot)
    expect(JSON.stringify(snapshot)).not.toContain('polyline')
    expect(JSON.stringify(snapshot)).not.toContain('30.24')
    expect(JSON.stringify(snapshot.data)).not.toContain('66')

    const wrapper = mount(ShareView, { props: { threadId: 'trip-share-1' } })
    await Promise.resolve()
    await Promise.resolve()

    expect(wrapper.find('.share-sheet').exists()).toBe(true)
    expect(wrapper.find('.share-hero__map').exists()).toBe(false)
    expect(wrapper.find('.itinerary-map').exists()).toBe(false)
    expect(wrapper.text()).not.toContain('地图')
    expect(wrapper.text()).toContain('西湖')
    // 只读：没有任何编辑按钮/输入框
    expect(wrapper.find('.spot-tools').exists()).toBe(false)
    expect(wrapper.find('.gap-btn').exists()).toBe(false)
    expect(wrapper.find('.day-edit-actions').exists()).toBe(false)
    expect(wrapper.find('.spot-ticket').exists()).toBe(false)
    // 住宿信息（锚点名/地址）不公开，但仍保留“从住宿出发/回住宿”的结构
    expect(wrapper.text()).not.toContain('某酒店')
    expect(wrapper.text()).not.toContain('某路')
    expect(wrapper.text()).toContain('前往住宿')
    // 页面不放介绍性文案，删掉后不留空容器
    expect(wrapper.find('.share-hero__lead').exists()).toBe(false)
    expect(wrapper.find('.share-meta').exists()).toBe(false)
    expect(wrapper.find('.share-hero__note').exists()).toBe(false)
    expect(wrapper.find('.share-plan__hint').exists()).toBe(false)
    const text = wrapper.text()
    for (const phrase of ['每天的路线', '先选一天看看安排', '每天先去哪', '说一句想去哪儿', '只展示安排与天气']) {
      expect(text).not.toContain(phrase)
    }
  })
})
