/**
 * 与 `app/api/schemas.py` 及统一结果快照对齐的接口类型。
 * 后端结果里的业务字段一律按“原值展示”，这里只描述结构，不在类型层推导业务规则。
 */

export type Party =
  | 'solo'
  | 'couple'
  | 'friends'
  | 'family_kids'
  | 'family_elders'
  | 'unknown'
  | string

export interface TripConstraints {
  city?: string | null
  days?: number | null
  start_date?: string | null
  budget_total?: number | null
  party?: Party | null
  pace?: string | null
  interests?: string[]
  must_go?: string[]
}

export interface ClarifyQuestion {
  field: string
  text: string
}

export interface ClarifyPayload {
  round: number
  max_rounds: number
  questions: ClarifyQuestion[]
}

export interface JobError {
  code: string
  message: string
}

export interface JobView {
  job_id: string
  thread_id: string
  status: string
  stage?: string | null
  error?: JobError | null
  clarify?: ClarifyPayload | null
  result?: TripResult | null
  created_at: number
  started_at?: number | null
  finished_at?: number | null
}

export interface ThreadView {
  thread_id: string
  created_at: number
  updated_at: number
  jobs: Record<string, unknown>[]
  latest?: JobView | null
}

export interface JobAccepted {
  job_id: string
  thread_id: string
  status: string
}

export interface MessagePayload {
  message: string
  client_msg_id: string
}

export interface HealthOut {
  status: string
}

export interface Anchor {
  poi_id?: string | null
  name?: string | null
  address?: string | null
}

export interface ReturnLeg {
  mode?: string | null
  travel_min?: number | null
  travel_km?: number | null
  arrive?: string | null
}

/** 一条时间轴项目：景点、午餐/晚餐、以及同一景点的续留段（segment === 'continue'）。 */
export interface ItineraryItem {
  kind?: 'spot' | 'lunch' | 'dinner' | string
  segment?: string | null
  poi_id?: string | null
  name: string
  arrive?: string | null
  leave?: string | null
  stay_min?: number | null
  travel_mode?: string | null
  travel_min?: number | null
  travel_km?: number | null
  reason?: string | null
  evidence_ids?: string[]
}

export interface Weather {
  text?: string | null
  temp_min?: number | null
  temp_max?: number | null
  rain_prob?: number | null
  sunrise?: string | null
  sunset?: string | null
}

export interface ItineraryDay {
  day?: number
  date?: string | null
  start_time?: string | null
  end_time?: string | null
  total_travel_min?: number | null
  total_km?: number | null
  items?: ItineraryItem[]
  start_anchor?: Anchor | null
  end_anchor?: Anchor | null
  return_leg?: ReturnLeg | null
  unplaced?: string[]
  weather?: Weather | null
}

export interface ItineraryTotals {
  spot_count?: number | null
  total_km?: number | null
  total_travel_min?: number | null
}

export type MapTravelMode = 'transit' | 'walk' | 'drive' | 'bicycling'

export interface MapPlace {
  id: string
  kind: 'spot' | 'lodging'
  name: string
  lat: number
  lng: number
  day_index: number
  item_index?: number | null
}

export interface MapLeg {
  id: string
  day_index: number
  kind: 'start' | 'between' | 'return'
  from_place_id: string
  to_place_id: string
  to_item_index?: number | null
  mode: MapTravelMode
  duration_min: number
  distance_km: number
  source: 'tencent' | 'estimate'
  /** 按行进方向排列的 [纬度, 经度]，坐标系统见 ItineraryMap.coordinate_system。 */
  polyline: [number, number][]
}

/**
 * 后端只会在“每个地点与每段路线都来自腾讯”时给出 ready。
 * 其余情况整份 map 都不可绘制，前端应明确回退到行程顺序示意图。
 */
export interface ItineraryMap {
  provider: 'tencent'
  coordinate_system: 'gcj-02'
  status: 'ready' | 'unavailable'
  places: MapPlace[]
  legs: MapLeg[]
}

export interface Itinerary {
  generated_at?: string | null
  constraints?: TripConstraints
  lodging?: Anchor | null
  assumptions?: string[]
  days?: ItineraryDay[]
  totals?: ItineraryTotals
  map?: ItineraryMap | null
}

export interface BudgetItem {
  category: string
  amount?: number | null
  note?: string | null
}

export interface Budget {
  currency?: string | null
  persons?: number | null
  budget_total?: number | null
  estimated_total?: number | null
  remaining_vs_budget?: number | null
  over_budget?: boolean | null
  items?: BudgetItem[]
  warnings?: string[]
  assumptions?: string[]
}

export interface Citation {
  ev_id: string
  title?: string | null
  url?: string | null
  source_type?: string | null
  publish_date?: string | null
  fetched_at?: string | null
  is_stale?: boolean | null
}

export interface Lodging {
  name: string
  area?: string | null
  price_range?: string | null
  address?: string | null
  poi_id?: string | null
  evidence_ids?: string[]
  lat?: number | null
  lng?: number | null
  district?: string | null
  category?: string | null
  verified?: boolean
  source?: string
}

/** P6 清单式编辑：锁定在某一天的地点（不能删、不能移走，换一批/太赶保留）。 */
export interface EditLock {
  poi_id: string
  name?: string | null
  day: number
}

/** 用户在结果页手填的预算：门票按景点、住宿为一次付清总价。 */
export interface ManualCosts {
  tickets?: Record<string, number | null>
  lodging?: number | null
}

export interface ResultEdit {
  locks?: EditLock[]
  manual_costs?: ManualCosts
}

export type EditOp =
  | 'lock'
  | 'unlock'
  | 'remove'
  | 'add'
  | 'move'
  | 'optimize_day'
  | 'set_cost'
  | 'set_hotel'

export interface EditPayload {
  op: EditOp
  poi_id?: string
  day?: number
  position?: number
  kind?: 'ticket' | 'lodging'
  amount?: number | null
  name?: string
}

export interface EditRequest extends EditPayload {
  client_msg_id: string
}

export interface EditOptionCandidate {
  poi_id: string
  name: string
  category?: string | null
  tags?: string[]
  best_for?: string[]
  desc?: string | null
}

export interface EditOptions {
  locks: EditLock[]
  candidates: EditOptionCandidate[]
  manual_costs?: ManualCosts
}

export interface Diagnostics {
  code?: string
  message?: string | null
  suggestions?: string[]
}

export interface KbMatchedTerm {
  term: string
  category?: string | null
  matched_keyword?: string | null
}

export interface KnowledgeBase {
  city?: string | null
  matched_terms?: KbMatchedTerm[]
  holiday?: Record<string, unknown>
  spots?: unknown[]
  examples?: unknown[]
}

export interface TripResult {
  reply: string
  notice?: string | null
  error?: JobError | null
  warnings?: string[]
  diagnostics?: Diagnostics | null
  itinerary?: Itinerary | null
  budget?: Budget | null
  weather?: Record<string, Weather> | null
  citations?: Citation[]
  lodgings?: Lodging[]
  assumptions?: string[]
  constraints?: TripConstraints | null
  kb?: KnowledgeBase | null
  search_queries?: string[]
  stage?: string | null
  /** P6 清单式编辑状态（锁 + 手填预算）；分享快照不包含此字段。 */
  edit?: ResultEdit | null
}

/** 分享页使用的公开子集：不包含预算、住宿、检索词、知识库与生成时间。 */
export interface ShareItineraryDay
  extends Pick<
    ItineraryDay,
    | 'day'
    | 'date'
    | 'start_time'
    | 'end_time'
    | 'total_travel_min'
    | 'total_km'
    | 'items'
    | 'start_anchor'
    | 'end_anchor'
    | 'return_leg'
    | 'unplaced'
  > {}

/** 分享行程只带日程与概况；地图（坐标/折线）整体不进分享。 */
export interface ShareItinerary {
  totals?: ItineraryTotals
  days: ShareItineraryDay[]
}

export interface ShareConstraints {
  city?: string | null
  days?: number | null
  start_date?: string | null
  party?: Party | null
}

/**
 * 对外分享只允许出现行程本身。
 * 回复、提醒、诊断、引用、预算、住宿和检索记录都不在这个白名单内。
 */
export interface ShareResult {
  constraints: ShareConstraints
  itinerary: ShareItinerary
  weather: Record<string, Weather>
}

export interface ShareSnapshot {
  version: 2
  threadId: string
  savedAt: number
  title: string
  data: ShareResult
}

export interface CancelOut {
  ok: boolean
  cancelled: number
  cancelling: number
}

export interface PublicConfig {
  map_key: string
}
