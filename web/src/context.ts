import { createContext, useContext } from 'react'
import type {
  Config,
  Status,
  Page,
  Thread,
  Modal,
  Today,
  Memo,
  Growth,
  Mode,
  Turn,
  Attachment,
} from './types'
export type Hub = {
  cfg: Config
  status: Status
  threads: Thread[]
  today: Today
  memories: Memo[]
  growth: Growth
  page: Page
  modal: Modal
  show: (m: Modal) => void
  notify: (msg: string) => void
  confirm: (
    title: string,
    message: string,
    run: () => Promise<unknown> | void,
    label?: string,
    danger?: boolean,
  ) => void
  save: (c: Partial<Config>) => Promise<void>
  refresh: (what?: 'threads' | 'today' | 'growth' | 'memories' | 'status' | 'all') => Promise<void>
  handoff: { section: string; text: string } | null
  planHandoff: (section: string, text?: string) => void
  go: (page: Page) => void
  openThread: (id: string, turn?: string) => void
  newChat: (temp?: boolean, prompt?: string, mode?: Mode, files?: Attachment[]) => void
  thread: string
  temporary: boolean
  turns: Turn[]
  busy: boolean
  setTurns: (t: Turn[]) => void
  setFiles: (f: Attachment[]) => void
  files: Attachment[]
  mode: Mode
  setMode: (m: Mode) => void
  voiceActive: boolean
  setVoiceActive: (v: boolean) => void
}
export const Context = createContext<Hub | null>(null)
export function usePilo() {
  const h = useContext(Context)
  if (!h) throw new Error('Pilo 未初始化')
  return h
}
