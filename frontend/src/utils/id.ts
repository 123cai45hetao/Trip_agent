/** 生成只含安全字符的本地 ID；不用于鉴权，只用于幂等和列表 key。 */
export function createId(prefix = ''): string {
  const random = globalThis.crypto?.randomUUID?.()
    ?? `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`
  return prefix ? `${prefix}-${random}` : random
}
