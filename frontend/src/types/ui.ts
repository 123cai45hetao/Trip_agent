import type { TripResult } from './api'

export type JobPhase =
  | 'idle'
  | 'submitting'
  | 'pending'
  | 'running'
  | 'waiting_clarify'
  | 'done'
  | 'error'

export type ErrorKind = 'submission' | 'poll' | 'busy' | 'failed'

export interface ChatMessage {
  id: string
  role: 'user'
  text: string
}

export interface UiError {
  message: string
  kind: ErrorKind
}

export interface RecentTrip {
  threadId: string
  title: string
  city: string
  days: number | null
  updatedAt: number
}

export interface StoredSession {
  threadId: string
  jobId: string | null
  messages: ChatMessage[]
}

export type HealthState = 'checking' | 'online' | 'offline'

/** 保存结果与最近会话时用到的纯展示助手类型。 */
export interface TripTitleParts {
  title: string
  city: string
  days: number | null
}

export type { TripResult }
