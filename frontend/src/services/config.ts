import type { PublicConfig } from '@/types/api'
import { requestJson } from './http'

/**
 * 运行期公开配置（来自后端 GET /api/config，只含可公开的浏览器端地图 JS key）。
 * 构建期注入不了前端 key 的部署环境（如魔搭）靠它拿到地图 key；
 * 拿不到就回退构建期 VITE 变量，再没有则由地图组件降级为路线示意。
 */
let cache: PublicConfig | null = null
let pending: Promise<PublicConfig> | null = null

/** 已缓存的运行期地图 key（未加载/未配置时返回空串）。 */
export function getRuntimeMapKey(): string {
  return cache?.map_key?.trim() ?? ''
}

/** 拉取运行期配置（同一时刻只发一次请求；失败不缓存，下一次调用可重试）。 */
export function loadPublicConfig(): Promise<PublicConfig> {
  if (cache) return Promise.resolve(cache)
  if (!pending) {
    pending = requestJson<PublicConfig>('/config', { timeoutMs: 5000 })
      .then((data) => {
        cache = { map_key: typeof data?.map_key === 'string' ? data.map_key.trim() : '' }
        return cache
      })
      .catch(() => ({ map_key: '' }))
      .finally(() => {
        pending = null
      })
  }
  return pending
}

/** 仅供单元测试隔离模块状态。 */
export function resetPublicConfigForTests(): void {
  cache = null
  pending = null
}
