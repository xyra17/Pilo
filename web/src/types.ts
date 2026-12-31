export type Page = '对话' | '今日' | '记忆' | '成长' | '工具'
export type Mode = '自动' | '倾听' | '参谋' | '专注' | '创作'
export type Avatar = keyof typeof import('./wardrobe.json')
export type Config = {
  nickname: string
  about: string
  interests: string
  values: string
  role: string
  avatar: Avatar
  memory_layout: 'companion' | 'album' | 'letter'
  ink_pose: '随场景' | '招手' | '阅读' | '倾听'
  expressive: boolean
  tone: string
  detail: string
  style: string
  background: string
  model: string
  temperature: number
  max_tokens: number
  cloud: boolean
  personalization: boolean
  semantic: boolean
  learning: boolean
  proactive: boolean
  nudge_goals: boolean
  nudge_memories: boolean
  nudge_reflection: boolean
  nudge_decisions: boolean
  quiet_start: string
  quiet_end: string
  daily_limit: number
  focus_until: string
  voice: string
  voice_preset: 'bubble' | 'mochi' | 'pip' | 'original' | 'star' | 'cloud' | 'pine' | 'system'
  bubble_tone: '清亮' | '中性' | '温润'
  speech_mode: '中文' | '日常双语' | '英语陪练'
  speech_rate: number
  speak: boolean
  wake: string
  allow_plan: boolean
  calendar_link: boolean
  meeting_quiet: boolean
  plan_budget: number
  plan_rest: number
  allow_tools: boolean
  share_profile_cloud: boolean
}
export type Status = {
  ready: boolean
  model: string
  models: string[]
  cloud_available: boolean
  cloud_host: string
  default: string
}
export type Thread = {
  id: string
  match_turn?: string | null
  title: string
  created: string
  updated: string
  pinned: number
  count: number
}
export type MemoInput = {
  scope: string
  content: string
  kind?: string
  subject?: string
  occurred?: string | null
  expires?: string | null
  origin?: string
  replaces?: number
  expected_rev?: number
}
export type Memo = Required<Omit<MemoInput, 'replaces' | 'expected_rev'>> & {
  id: number
  enabled: number
  rev: number
  supersedes: number | null
  created: string
  updated: string
  last_used: string | null
  source: string
}
export type Attachment = { name: string; text: string; truncated?: boolean }
export type ReminderInput = { title: string; due: string; period: string; kind: string }
export type Reminder = ReminderInput & { id: string; state: string; created: string }
export type Notice = {
  id: string
  kind: string
  title: string
  detail: string
  created: string
  read: number
  source: string
}
export type GoalInput = {
  title: string
  description: string
  area: string
  due: string | null
  progress: number
}
export type Goal = GoalInput & { id: string; created: string; updated: string }
export type Today = {
  reminders: Reminder[]
  goals: Goal[]
  notices: Notice[]
  timezone: string
  now: string
}
export type Turn = {
  id: string
  thread: string | null
  question: string
  answer: string
  created: string
  rating: number
  feedback: string
  meta: {
    transient?: boolean
    context_excluded?: boolean
    practice_scene?: number | null
    context_turns?: number
    compact_context?: boolean
    action?: {
      kind: string
      label: string
      title?: string
      section?: string
      url?: string
      text?: string
      format?: string
      date?: string
      start?: string
      from?: string
    }
    checks?: string[]
    mode: Mode
    model: string
    mood: string
    files: string[]
    used: number[]
    candidates: MemoInput[]
    reminder?: ReminderInput
    reminder_id?: string
    skill?: { name: string; version: number; id: string }
    usage: { input: number; output: number; cost: number | null; seconds: number }
  }
}
export type Recipe = {
  name: string
  scope: string
  trigger: string
  steps: string
  positive: string
  negative: string
}
export type Version = {
  version: number
  created: string
  data: Recipe
  report: {
    changed?: number
    compared?: number
    passed: boolean
    at: string
    before: number
    model?: string
    seconds?: number
    tokens?: number
    concerns?: string[]
    cases: {
      input: string
      expected: boolean
      previous: boolean
      actual: boolean
      old?: string
      new?: string
      old_source?: 'template' | 'model'
      new_source?: 'template' | 'model'
    }[]
  } | null
  improvement?: { count: number; hint: string }
  results: { runs: number; good: number; bad: number; tokens: number; avg_seconds: number; cost: number }
}
export type Skill = { id: string; name: string; active: number; current: number; versions: Version[] }
export type Report = {
  id: string
  period: string
  start: string
  end: string
  created: string
  evidence: string[]
  body: {
    changes?: { id: number; old: number; kind: string; previous: string; content: string }[]
    lines: string[]
    next: string
    turns: number
    positive: number
    negative: number
    corrections: { thread: string; text: string }[]
    moments: { id: number; content: string; date?: string }[]
  }
}
export type Growth = {
  reports: Report[]
  skills: Skill[]
  templates: Recipe[]
  observed: {
    key: string
    text: string
    kind: string
    suggestion: string
    evidence: string[]
    confidence: string
    latest: string
    turn: string
    count: number
  }[]
  pending: { item: MemoInput; thread: string; created: string }[]
  drafts: { key: string; recipe: Recipe; count: number; evidence: string[]; confidence: string }[]
  feedback: Pick<Turn, 'id' | 'thread' | 'question' | 'rating' | 'feedback' | 'created'>[]
}
export type Network = {
  nodes: { id: string; name: string; text: string; kind: string; area: string; date: string }[]
  links: { a: string; b: string; reason: string }[]
}
export type SettingsTab = '我的资料' | '外观' | '性格' | '模型' | '声音' | '提醒' | '隐私' | '设备'
export type ModalState =
  | { type: 'settings'; tab: SettingsTab }
  | { type: 'search' }
  | { type: 'reminder'; data?: ReminderInput; turn?: string; initialTitle?: string }
  | {
      type: 'goal'
      data?: Goal
      initialTitle?: string
      draft?: Pick<GoalInput, 'title' | 'area' | 'description'>
    }
  | { type: 'memo'; data?: MemoInput; source?: Memo; onSaved?: () => void }
  | { type: 'thread'; item: Thread }
  | { type: 'notices' }
  | { type: 'voice' }
  | { type: 'action'; kind: string; data?: Record<string, unknown> }
  | { type: 'file'; data: Attachment }
  | { type: 'feedback'; data: Turn }
  | { type: 'export'; text: string }
  | { type: 'recipe'; data?: Recipe; id?: string }
  | { type: 'trace'; data: Turn }
  | {
      type: 'confirm'
      title: string
      message: string
      label: string
      danger?: boolean
      run: () => Promise<unknown> | void
    }
export type Modal = ModalState | null
