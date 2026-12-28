import type { ShareSnapshot } from '@/types/api'
import type { ChatMessage, RecentTrip, StoredSession } from '@/types/ui'

const SESSION_KEY = 'tripick:session:v1'
const RECENT_KEY = 'tripick:recent:v1'
const SHARE_KEY_PREFIX = 'tripick:share:v1:'
const MAX_RECENT = 6
const MAX_MESSAGES_KEPT = 40
const MAX_MESSAGE_CHARS = 2000

function readJson(key: string): unknown {
  try {
    const raw = window.localStorage.getItem(key)
    return raw ? JSON.parse(raw) : null
  } catch {
    // 隐私模式、配额、旧版本脏数据都不应该让整个页面崩掉。
    return null
  }
}

function writeJson(key: string, value: unknown): boolean {
  try {
    window.localStorage.setItem(key, JSON.stringify(value))
    return true
  } catch {
    return false
  }
}

function removeKey(key: string): void {
  try {
    window.localStorage.removeItem(key)
  } catch {
    // 忽略不可用的本地存储。
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function readMessage(value: unknown): ChatMessage | null {
  if (!isRecord(value) || value.role !== 'user' || typeof value.id !== 'string' || typeof value.text !== 'string') return null
  if (!value.id || !value.text.trim()) return null
  return { id: value.id.slice(0, 80), role: 'user', text: value.text.slice(0, MAX_MESSAGE_CHARS) }
}

export function readStoredSession(): StoredSession | null {
  const raw = readJson(SESSION_KEY)
  if (!isRecord(raw) || typeof raw.threadId !== 'string' || !raw.threadId.trim()) return null
  const jobId = typeof raw.jobId === 'string' && raw.jobId.trim() ? raw.jobId : null
  const messages = Array.isArray(raw.messages)
    ? raw.messages.map(readMessage).filter((item): item is ChatMessage => item !== null).slice(-MAX_MESSAGES_KEPT)
    : []
  return { threadId: raw.threadId.slice(0, 80), jobId, messages }
}

export function writeStoredSession(session: StoredSession): boolean {
  return writeJson(SESSION_KEY, {
    threadId: session.threadId,
    jobId: session.jobId,
    messages: session.messages.slice(-MAX_MESSAGES_KEPT),
  })
}

export function clearStoredSession(): void {
  removeKey(SESSION_KEY)
}

function readRecent(value: unknown): RecentTrip | null {
  if (!isRecord(value) || typeof value.threadId !== 'string' || !value.threadId.trim()) return null
  if (typeof value.title !== 'string' || !value.title.trim()) return null
  const days = typeof value.days === 'number' && Number.isFinite(value.days) ? value.days : null
  return {
    threadId: value.threadId.slice(0, 80),
    title: value.title.slice(0, 80),
    city: typeof value.city === 'string' ? value.city.slice(0, 40) : '',
    days,
    updatedAt: typeof value.updatedAt === 'number' && Number.isFinite(value.updatedAt) ? value.updatedAt : 0,
  }
}

export function readRecentTrips(): RecentTrip[] {
  const raw = readJson(RECENT_KEY)
  if (!Array.isArray(raw)) return []
  const seen = new Set<string>()
  const trips: RecentTrip[] = []
  for (const item of raw) {
    const trip = readRecent(item)
    if (!trip || seen.has(trip.threadId)) continue
    seen.add(trip.threadId)
    trips.push(trip)
  }
  return trips.slice(0, MAX_RECENT)
}

export function rememberRecentTrip(trip: RecentTrip): RecentTrip[] {
  const next = [trip, ...readRecentTrips().filter((item) => item.threadId !== trip.threadId)].slice(0, MAX_RECENT)
  writeJson(RECENT_KEY, next)
  return next
}

export function forgetRecentTrip(threadId: string): RecentTrip[] {
  const next = readRecentTrips().filter((item) => item.threadId !== threadId)
  writeJson(RECENT_KEY, next)
  return next
}

function shareKey(threadId: string): string {
  return `${SHARE_KEY_PREFIX}${threadId}`
}

export function saveShareSnapshot(snapshot: ShareSnapshot): boolean {
  return writeJson(shareKey(snapshot.threadId), snapshot)
}

/** 只认当前版本的公开快照，避免旧版/手改的 localStorage 把私密字段带上分享页。 */
export function readShareSnapshot(threadId: string): ShareSnapshot | null {
  const raw = readJson(shareKey(threadId))
  // v2 起分享快照不再包含地图；旧版 v1 快照直接作废，重新从后端生成
  if (!isRecord(raw) || raw.version !== 2 || raw.threadId !== threadId) return null
  if (typeof raw.title !== 'string' || !isRecord(raw.data)) return null
  const data = raw.data
  if (!isRecord(data.constraints) || !isRecord(data.weather)) return null
  if (!isRecord(data.itinerary) || !Array.isArray(data.itinerary.days)) return null
  // 旧版快照仍带着回复、提醒或来源；只认新白名单，旧数据让它重新从后端生成。
  const allowedKeys = new Set(['constraints', 'itinerary', 'weather'])
  if (Object.keys(data).some((key) => !allowedKeys.has(key))) return null
  return raw as unknown as ShareSnapshot
}
