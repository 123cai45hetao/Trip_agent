import { getRuntimeMapKey } from './config'

export interface TencentLatLng {
  getLat(): number
  getLng(): number
}

export interface TencentLatLngBounds {
  extend(point: TencentLatLng): unknown
}

export interface TencentMapInstance {
  destroy(): void
  resize?(): void
  setCenter(center: TencentLatLng): void
  setZoom(zoom: number): void
  fitBounds?(bounds: TencentLatLngBounds, padding?: number): unknown
}

export interface TencentPointGeometry {
  id: string
  styleId: string
  position: TencentLatLng
  properties?: Record<string, unknown>
}

export interface TencentPathGeometry {
  id: string
  styleId: string
  paths: TencentLatLng[]
  properties?: Record<string, unknown>
}

export interface TencentOverlay<Geometry> {
  setMap?(map: TencentMapInstance | null): unknown
  setGeometries(geometries: Geometry[]): unknown
  on?(eventName: 'click', handler: (event: { geometry?: { id?: string } | null }) => void): unknown
}

export interface TencentMapNamespace {
  Map: new (
    container: HTMLElement,
    options: { center: TencentLatLng; zoom: number; viewMode?: string; pitch?: number; rotation?: number },
  ) => TencentMapInstance
  LatLng: new (lat: number, lng: number) => TencentLatLng
  LatLngBounds?: new (
    southWest?: TencentLatLng,
    northEast?: TencentLatLng,
  ) => TencentLatLngBounds
  MultiMarker: new (options: {
    id: string
    map: TencentMapInstance
    styles: Record<string, unknown>
    geometries: TencentPointGeometry[]
  }) => TencentOverlay<TencentPointGeometry>
  MultiPolyline: new (options: {
    id: string
    map: TencentMapInstance
    styles: Record<string, unknown>
    geometries: TencentPathGeometry[]
  }) => TencentOverlay<TencentPathGeometry>
  MarkerStyle: new (options: {
    width: number
    height: number
    anchor?: { x: number; y: number }
    src: string
  }) => unknown
  PolylineStyle: new (options: {
    color: string
    width: number
    borderWidth?: number
    borderColor?: string
    lineCap?: 'butt' | 'round' | 'square'
    lineJoin?: 'round' | 'miter' | 'bevel'
    dashArray?: number[]
  }) => unknown
}

export type TencentMapFailure = 'missing-key' | 'timeout' | 'load-failed' | 'unavailable'

export class TencentMapSdkError extends Error {
  readonly reason: TencentMapFailure

  constructor(reason: TencentMapFailure) {
    super('Tencent map SDK unavailable')
    this.name = 'TencentMapSdkError'
    this.reason = reason
  }
}

type TencentWindow = Window & { TMap?: TencentMapNamespace }

const SDK_ID = 'tripick-tencent-map-sdk'
const SDK_URL = 'https://map.qq.com/api/gljs'
const DEFAULT_TIMEOUT_MS = 12_000

let sdkPromise: Promise<TencentMapNamespace> | null = null
let sdkKey = ''
let callbackSequence = 0

export function getTencentMapKey(): string {
  // 运行期下发（GET /api/config）优先，其次构建期注入（本地开发常用）
  return getRuntimeMapKey() || (import.meta.env.VITE_TENCENT_MAP_KEY ?? '').trim()
}

/**
 * 按需加载腾讯地图 JS GL。地图 key 只进入脚本查询串，不写日志，也不放进异常信息。
 * 没有 key 时立即失败，由地图组件回退到本地路线示意。
 */
export function loadTencentMapSdk(
  key: string = getTencentMapKey(),
  options: { timeoutMs?: number } = {},
): Promise<TencentMapNamespace> {
  const normalizedKey = key.trim()
  if (!normalizedKey) return Promise.reject(new TencentMapSdkError('missing-key'))

  const existing = (window as TencentWindow).TMap
  if (existing) return Promise.resolve(existing)
  if (sdkPromise && sdkKey === normalizedKey) return sdkPromise

  sdkKey = normalizedKey
  sdkPromise = new Promise<TencentMapNamespace>((resolve, reject) => {
    const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS
    const callbackName = `__tripickTencentMapReady_${Date.now()}_${++callbackSequence}`
    const globalScope = window as unknown as Record<string, unknown>
    let settled = false
    let timer: number | undefined

    const script = document.createElement('script')
    script.id = SDK_ID
    script.async = true
    script.dataset.loading = 'true'

    const cleanup = () => {
      if (timer !== undefined) window.clearTimeout(timer)
      delete globalScope[callbackName]
    }

    const fail = (reason: TencentMapFailure) => {
      if (settled) return
      settled = true
      cleanup()
      script.remove()
      sdkPromise = null
      sdkKey = ''
      reject(new TencentMapSdkError(reason))
    }

    const finish = () => {
      if (settled) return
      const sdk = (window as TencentWindow).TMap
      if (!sdk) {
        fail('unavailable')
        return
      }
      settled = true
      cleanup()
      delete script.dataset.loading
      resolve(sdk)
    }

    globalScope[callbackName] = finish
    script.onerror = () => fail('load-failed')
    script.onload = finish
    // 部分旧内核只触发 onreadystatechange；标准类型已移除该事件。
    ;(script as HTMLScriptElement & { onreadystatechange?: () => void }).onreadystatechange = finish
    const query = new URLSearchParams({ v: '1.exp', key: normalizedKey, callback: callbackName })
    script.src = `${SDK_URL}?${query.toString()}`
    timer = window.setTimeout(() => fail('timeout'), timeoutMs)
    document.head.appendChild(script)
  })

  return sdkPromise
}

/** 仅供单元测试隔离 SDK 加载器的模块状态。 */
export function resetTencentMapSdkLoaderForTests(): void {
  sdkPromise = null
  sdkKey = ''
  document.getElementById(SDK_ID)?.remove()
}
