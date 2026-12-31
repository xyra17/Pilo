import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { flushSync } from 'react-dom'
import {
  PanelLeft,
  SquarePen,
  Menu,
  Search,
  CalendarDays,
  BookHeart,
  Sprout,
  Blocks,
  Settings2,
  Ellipsis,
  Pin,
  ChevronDown,
  Bell,
  MessageCircleDashed,
  EyeOff,
  Cloud,
  Monitor,
  CloudOff,
  LoaderCircle,
  UserRound,
} from 'lucide-react'
import '@fontsource/nunito/latin-900.css'
import '@fontsource/nunito/latin-800.css'
import './styles.css'
import './pages.css'
import './responsive.css'
import './voice.css'
import './wardrobe.css'
import { api, errorText, modelLabel } from './net'
import type {
  Config,
  Page,
  Mode,
  Thread,
  Today,
  Growth,
  Memo,
  Modal,
  Status,
  Turn,
  Attachment,
} from './types'
import { Context, type Hub, usePilo } from './context'
import { Pop, IconButton, Pilo, Pick, lookFor } from './ui'
import Conversation from './Conversation'
import Sky from './Sky'
import { stopSpeaking } from './speech'
import { inMacApp } from './notifications'

const PhoneApp = lazy(() => import('./devices').then((m) => ({ default: m.PhoneApp })))
const Dialogs = lazy(() => import('./Dialogs'))
const Daybook = lazy(() => import('./Daybook'))
const Memories = lazy(() => import('./Memories'))
const GrowthPage = lazy(() => import('./GrowthPage'))
const Tools = lazy(() => import('./Tools'))

const nav = [
  ['今日', CalendarDays],
  ['记忆', BookHeart],
  ['成长', Sprout],
  ['工具', Blocks],
] as const
const isPhone = () => window.matchMedia('(max-width: 780px)').matches
function Nav({ close, collapse }: { close: () => void; collapse: () => void }) {
  const { cfg, threads, thread, show, newChat, go, page, openThread, today, temporary } = usePilo()
  const [fold, setFold] = useState(false)
  const list = useMemo(() => {
    const recent = threads.slice(0, 100)
    // A thread opened from search or a recap must still have a management menu.
    if (!thread || recent.some((t) => t.id === thread)) return recent
    const current = threads.find((t) => t.id === thread)
    if (current) recent.splice(recent.filter((t) => t.pinned).length, 0, current)
    return recent
  }, [thread, threads])
  const unread = today.notices.filter((n) => !n.read).length
  return (
    <aside className="sidebar" aria-label="侧栏" id="sidebar">
      <div className="brand-row">
        <button className="brand" aria-label="Pilo 首页" onClick={() => newChat()}>
          <img src="/mark.svg" alt="" />
          Pilo
        </button>
        <IconButton icon={PanelLeft} label="收起侧栏" onClick={() => (isPhone() ? close() : collapse())} />
      </div>
      <div className="side-main">
        <button
          className={'nav-item new-chat ' + (page === '对话' && !thread && !temporary ? 'current' : '')}
          onClick={() => newChat()}
        >
          <SquarePen />
          新对话<kbd>⌘ K</kbd>
        </button>
        <nav aria-label="工作区">
          {nav.map(([name, Icon]) => (
            <button
              key={name}
              className={'nav-item ' + (page === name ? 'current' : '')}
              aria-current={page === name ? 'page' : undefined}
              onClick={() => go(name)}
            >
              <Icon />
              {name}
              {name === '今日' && unread > 0 && <span className="count">{unread}</span>}
            </button>
          ))}
        </nav>
      </div>
      <div className="history">
        <div className="history-heading">
          <button className="history-title" aria-expanded={!fold} onClick={() => setFold(!fold)}>
            最近对话
            <ChevronDown className={fold ? 'folded' : ''} />
          </button>
          <IconButton
            icon={Search}
            label="搜索对话"
            aria-haspopup="dialog"
            onClick={() => show({ type: 'search' })}
          />
        </div>
        {!fold && (
          <div className="thread-list">
            {!list.length && <p className="no-recent">聊过的话题会留在这里</p>}
            {list.map((t) => (
              <div
                className={'thread-row ' + (page === '对话' && t.id === thread ? 'selected' : '')}
                key={t.id}
              >
                <button className="thread-title" onClick={() => openThread(t.id)} title={t.title}>
                  {!!t.pinned && <Pin />}
                  <span>{t.title}</span>
                </button>
                <IconButton
                  className="thread-more"
                  label={'管理对话 ' + t.title}
                  icon={Ellipsis}
                  onClick={() => show({ type: 'thread', item: t })}
                />
              </div>
            ))}
            {threads.length > 100 && (
              <button className="text-btn" onClick={() => show({ type: 'search' })}>
                查看所有对话
              </button>
            )}
          </div>
        )}
      </div>
      <div className="side-foot">
        <button className="profile" onClick={() => show({ type: 'settings', tab: '我的资料' })}>
          <span className="profile-avatar">
            {cfg.nickname ? Array.from(cfg.nickname)[0] : <UserRound />}
          </span>
          <span>{cfg.nickname || '我的空间'}</span>
          <Settings2 />
        </button>
      </div>
    </aside>
  )
}

function Top({ collapsed, toggle }: { collapsed: boolean; toggle: () => void }) {
  const { cfg, page, status, show, save, temporary, newChat, today, busy, go } = usePilo()
  const active = temporary && status.model.startsWith('cloud:') ? status.default : status.model
  const ready = status.models.includes(active)
  const unread = today.notices.some((n) => !n.read)
  return (
    <header className="topbar">
      <div className="row">
        <IconButton
          className={'sidebar-toggle ' + (!collapsed ? 'mobile-only' : '')}
          icon={collapsed ? PanelLeft : Menu}
          label="展开侧栏"
          aria-controls="sidebar"
          onClick={toggle}
        />
        {page === '对话' && (
          <Pop
            className="model"
            label="切换模型"
            trigger={
              <>
                <span className={'signal ' + (ready ? 'ready' : '')} />
                {modelLabel(active)}
                <ChevronDown />
              </>
            }
          >
            <small>对话模型</small>
            {status.models
              .filter((m) => !temporary || !m.startsWith('cloud:'))
              .map((m) => (
                <Pick key={m} selected={m === active} onClick={() => save({ model: m })}>
                  {m.startsWith('cloud:') ? <Cloud /> : <Monitor />}
                  {modelLabel(m)}
                </Pick>
              ))}
            {!ready && (
              <p className="menu-hint">
                <CloudOff />
                当前模型未连接
              </p>
            )}
            <hr />
            <button onClick={() => show({ type: 'settings', tab: '模型' })}>
              <Settings2 />
              模型设置
            </button>
          </Pop>
        )}
        {page !== '对话' && (
          <button className="to-chat" onClick={() => go('对话')}>
            <MessageCircleDashed />
            回到对话
          </button>
        )}
      </div>
      <div className="row top-actions">
        {page === '对话' && (
          <button
            aria-pressed={temporary}
            aria-label={temporary ? '退出临时对话' : '临时对话'}
            className={'temp-btn ' + (temporary ? 'on' : '')}
            onClick={() => newChat(!temporary)}
            disabled={busy}
          >
            {temporary ? <EyeOff /> : <MessageCircleDashed />}
            <span>{temporary ? '退出临时对话' : '临时对话'}</span>
          </button>
        )}
        <button
          className="icon-btn outfit-toggle"
          aria-label="更换 Pilo 形象"
          title="更换 Pilo 形象 ⇧⌘P"
          onClick={() => show({ type: 'settings', tab: '外观' })}
        >
          <Pilo avatar={lookFor(cfg.avatar, cfg.ink_pose)} alt="" />
        </button>
        <IconButton
          icon={Bell}
          label={unread ? '有未读消息' : '消息'}
          className="notifications"
          onClick={() => show({ type: 'notices' })}
        >
          {unread && <i />}
        </IconButton>
      </div>
    </header>
  )
}

const initialToday: Today = { goals: [], notices: [], reminders: [], timezone: '', now: '' }
const initialGrowth: Growth = {
  reports: [],
  skills: [],
  templates: [],
  observed: [],
  pending: [],
  drafts: [],
  feedback: [],
}
function firstPaint(): Config | null {
  const info = document.querySelector<HTMLMetaElement>('meta[name="pilo-appearance"]')
  if (!info) return null
  try {
    return JSON.parse(info.content) as Config
  } catch {
    return null
  }
}
function App() {
  const [cfg, setCfg] = useState<Config | null>(firstPaint),
    [status, setStatus] = useState<Status>({
      ready: false,
      model: '',
      models: [],
      default: '',
      cloud_available: false,
      cloud_host: '',
    })
  const [threads, setThreads] = useState<Thread[]>([]),
    [today, setToday] = useState<Today>(initialToday),
    [growth, setGrowth] = useState<Growth>(initialGrowth),
    [memories, setMemories] = useState<Memo[]>([])
  const [page, setPage] = useState<Page>('对话'),
    [modal, show] = useState<Modal>(null),
    [thread, setThread] = useState(''),
    [turns, setTurns] = useState<Turn[]>([])
  const [files, setFiles] = useState<Attachment[]>([]),
    [temporary, setTemp] = useState(false),
    [mode, setMode] = useState<Mode>('自动'),
    [busy, setBusy] = useState(false)
  const [handoff, setHandoff] = useState<Hub['handoff']>(null)
  const [draft, setDraft] = useState(''),
    [voiceActive, setVoiceActive] = useState(false),
    [toast, setToast] = useState(''),
    [failure, setFailure] = useState('')
  const [mobile, setMobile] = useState(false),
    [collapsed, setCollapsed] = useState(false),
    [focus, setFocus] = useState('')
  const timer = useRef(0),
    loadId = useRef(0),
    pending = useRef<AbortController | null>(null),
    seen = useRef<Set<string> | null>(null)
  const notify = useCallback((s: string) => {
    const dialog = document.querySelector('dialog[open]')
    if (dialog) {
      dialog.querySelector('.toast-local')?.remove()
      const item = document.createElement('div')
      item.className = 'toast-local'
      item.setAttribute('role', 'status')
      item.textContent = s
      dialog.appendChild(item)
      setTimeout(() => item.remove(), 3900)
      return
    }
    setToast(s)
    clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setToast(''), 3900)
  }, [])
  const refresh = useCallback(
    async (what: 'threads' | 'today' | 'growth' | 'memories' | 'status' | 'all' = 'all') => {
      const jobs: Promise<unknown>[] = []
      if (what === 'all' || what === 'threads') jobs.push(api<Thread[]>('/threads').then(setThreads))
      if (what === 'all' || what === 'memories') jobs.push(api<Memo[]>('/memories').then(setMemories))
      if (what === 'all' || what === 'growth') jobs.push(api<Growth>('/growth').then(setGrowth))
      if (what === 'all' || what === 'status') jobs.push(api<Status>('/status').then(setStatus))
      if (what === 'all' || what === 'today')
        jobs.push(
          api<Today>('/today').then((value) => {
            setToday(value)
            const fresh = value.notices.filter((n) => !n.read && !seen.current?.has(n.id))
            if (seen.current && fresh.length) {
              const item = fresh[0]
              notify(item.title)
              if (
                !inMacApp &&
                'Notification' in window &&
                Notification.permission === 'granted' &&
                document.hidden
              ) {
                try {
                  const n = new Notification('Pilo', {
                    body: '有一条新提醒，点开看看吧。',
                    tag: item.id,
                    icon: '/mark.svg',
                  })
                  n.onclick = () => {
                    window.focus()
                    show({ type: 'notices' })
                  }
                } catch {
                  /* browser may require service worker */
                }
              }
            }
            seen.current = new Set(value.notices.map((n) => n.id))
          }),
        )
      await Promise.all(jobs)
    },
    [notify],
  )
  useEffect(() => {
    api<Config>('/settings')
      .then(setCfg)
      .catch((e) => {
        setCfg(null)
        setFailure(errorText(e))
      })
    refresh().catch((e) => notify(errorText(e)))
    const id = window.setInterval(() => {
      refresh('today').catch(() => {})
    }, 15000)
    const sync = () => {
      if (!document.hidden) {
        refresh('status').catch(() => {})
        refresh('today').catch(() => {})
        api<Config>('/settings')
          .then(setCfg)
          .catch(() => {})
      }
    }
    const readNotices = () => {
      sync()
      if (!document.querySelector('dialog[open]')) show({ type: 'notices' })
    }
    window.addEventListener('pilo-notices', readNotices)
    document.addEventListener('visibilitychange', sync)
    return () => {
      clearInterval(id)
      document.removeEventListener('visibilitychange', sync)
      window.removeEventListener('pilo-notices', readNotices)
    }
  }, [refresh, notify])
  useEffect(() => {
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    function apply() {
      const bg = cfg?.background
      document.documentElement.dataset.theme =
        bg === '月夜' || (bg === '跟随系统' && mq.matches) ? 'night' : bg === '暮色' ? 'dusk' : 'day'
    }
    apply()
    mq.addEventListener('change', apply)
    return () => mq.removeEventListener('change', apply)
  }, [cfg?.background])
  async function save(c: Partial<Config>) {
    try {
      const updated = await api<Config>('/settings', 'PATCH', c)
      setCfg(updated)
      if ('model' in c || 'cloud' in c) await refresh('status')
      if ('learning' in c) await refresh('growth')
    } catch (e) {
      notify(errorText(e))
      throw e
    }
  }
  const confirm: Hub['confirm'] = (title, message, run, label = '删除', danger = true) =>
    show({ type: 'confirm', title, message, run, label, danger })
  function leave() {
    loadId.current++
    pending.current?.abort()
    pending.current = null
    setBusy(false)
    setVoiceActive(false)
    stopSpeaking()
    setMobile(false)
    show(null)
    setFocus('')
  }
  function transition(run: () => void) {
    if (temporary && (turns.length || busy || draft || files.length)) {
      confirm(
        '结束临时对话？',
        '离开后，当前窗口里的临时消息和附件会清空，无法从历史找回。',
        run,
        '结束并清空',
      )
    } else if (page !== '对话' && (draft || files.length)) {
      confirm('切换对话？', '对话里还有未发送的草稿或附件。继续会清空这些内容。', run, '继续切换')
    } else run()
  }
  const newChat: Hub['newChat'] = (temp = false, text = '', nextMode = '自动', f = []) =>
    transition(() => {
      leave()
      setThread('')
      setTurns([])
      setTemp(temp)
      setDraft(text)
      setFiles(f)
      setMode(nextMode)
      setPage('对话')
      window.setTimeout(() => {
        if (!isPhone()) document.querySelector<HTMLTextAreaElement>('#composer')?.focus()
      }, 50)
    })
  function planHandoff(section: string, text = '') {
    transition(() => {
      leave()
      setHandoff({ section, text })
      setPage('工具')
    })
  }
  function go(next: Page) {
    setHandoff(null)
    if (next === '对话') {
      setPage(next)
      setMobile(false)
      return
    }
    const run = () => {
      if (temporary) {
        setTurns([])
        setDraft('')
        setFiles([])
        setTemp(false)
      }
      leave()
      setPage(next)
      refresh().catch((e) => notify(errorText(e)))
    }
    if (temporary) transition(run)
    else run()
  }
  function openThread(id: string, turn?: string) {
    transition(() => {
      leave()
      const key = ++loadId.current
      api<Thread & { turns: Turn[] }>('/threads/' + id)
        .then((row) => {
          if (loadId.current !== key) return
          setTemp(false)
          setThread(id)
          setTurns(row.turns)
          setDraft('')
          setFiles([])
          setMode(row.turns.at(-1)?.meta.mode || '自动')
          setPage('对话')
          setFocus(turn || '')
        })
        .catch((e) => notify(errorText(e)))
    })
  }
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (e.key === 'Escape' && mobile) {
        setMobile(false)
        return
      }
      if (modal || !(e.metaKey || e.ctrlKey)) return
      if (e.shiftKey && e.key.toLowerCase() === 'p') {
        e.preventDefault()
        show({ type: 'settings', tab: '外观' })
      } else if (e.key.toLowerCase() === 'k') {
        e.preventDefault()
        newChat()
      }
      if (e.key.toLowerCase() === 'f' && !e.shiftKey) {
        e.preventDefault()
        show({ type: 'search' })
      }
      if (e.key === ',') {
        e.preventDefault()
        show({ type: 'settings', tab: '我的资料' })
      }
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  })
  if (!cfg)
    return (
      <div className="boot">
        <Pilo avatar="ink" />
        {failure ? (
          <>
            <p>{failure}</p>
            <button className="primary" onClick={() => window.location.reload()}>
              重新连接
            </button>
          </>
        ) : (
          <LoaderCircle className="spin" />
        )}
      </div>
    )
  const hub: Hub = {
    handoff,
    planHandoff,
    cfg,
    status,
    threads,
    today,
    growth,
    memories,
    page,
    modal,
    show,
    notify,
    confirm,
    save,
    refresh,
    go,
    openThread,
    newChat,
    thread,
    temporary,
    turns,
    busy,
    setTurns,
    files,
    setFiles,
    mode,
    setMode,
    voiceActive,
    setVoiceActive,
  }
  return (
    <Context.Provider value={hub}>
      <div
        className={
          'app ' +
          (page === '今日' ? 'day-mode ' : '') +
          (collapsed ? 'collapsed ' : '') +
          (mobile ? 'sidebar-open ' : '') +
          (page === '对话' ? 'chat-mode' : 'page-mode')
        }
      >
        <Nav
          close={() => setMobile(false)}
          collapse={() => (page === '今日' ? setMobile(false) : setCollapsed(true))}
        />
        {mobile && (
          <button className="side-backdrop" aria-label="关闭侧栏" onClick={() => setMobile(false)} />
        )}
        <main
          className={'main ' + (page === '对话' && !turns.length && !busy ? 'welcome' : '')}
          inert={mobile || undefined}
        >
          <Sky />
          <Top
            collapsed={collapsed || page === '今日'}
            toggle={() => (isPhone() || page === '今日' ? setMobile(true) : setCollapsed(false))}
          />
          <Suspense
            fallback={
              <div className="loading">
                <LoaderCircle className="spin" />
              </div>
            }
          >
            {page === '对话' ? (
              <Conversation
                draft={draft}
                setDraft={setDraft}
                setThread={setThread}
                setBusy={setBusy}
                controller={pending}
                focus={focus}
              />
            ) : page === '今日' ? (
              <Daybook />
            ) : (
              <div
                className={'page-scroll' + (page === '记忆' || page === '成长' ? ' journal-scroll' : '')}
                key={page}
              >
                <div className="page-wrap">
                  {page === '记忆' ? <Memories /> : page === '成长' ? <GrowthPage /> : <Tools />}
                </div>
              </div>
            )}
          </Suspense>
        </main>
        <Suspense fallback={null}>{modal && <Dialogs key={modal.type} />}</Suspense>
        {toast && (
          <div role="status" className="toast" onClick={() => setToast('')}>
            {toast}
          </div>
        )}
      </div>
    </Context.Provider>
  )
}
const root = createRoot(document.getElementById('root')!)
if (location.protocol === 'https:') {
  root.render(
    <Suspense fallback={null}>
      <PhoneApp />
    </Suspense>,
  )
} else {
  // Commit the local shell before the first paint, even on a cold launch.
  // Loading the user's settings and model status can finish independently.
  flushSync(() => root.render(<App />))
}
