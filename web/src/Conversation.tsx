import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import {
  ArrowDown,
  ArrowUp,
  AudioLines,
  Check,
  ChevronDown,
  Clipboard,
  Cloud,
  Download,
  FileText,
  Focus,
  Heart,
  Headphones,
  Lightbulb,
  LockKeyhole,
  Mic,
  Paperclip,
  PenTool,
  Plus,
  RefreshCw,
  ScanText,
  Shirt,
  Sparkles,
  Square,
  SunMedium,
  ThumbsDown,
  ThumbsUp,
  Volume2,
  VolumeX,
  X,
  AlarmClock,
  BookHeart,
  ArrowUpRight,
  LoaderCircle,
  EyeOff,
  Compass,
  type LucideIcon,
} from 'lucide-react'
import { usePilo } from './context'
import { Pilo, IconButton, Pop, Pick, Action, lookFor } from './ui'
import { post, request, errorText, dateLabel } from './net'
import type { Attachment, Mode, Turn } from './types'
import Voice from './Voice'
import { say, stopSpeaking, practiceLine, useReading, type VoiceTurn } from './speech'
import wardrobe from './wardrobe.json'

const modes: [Mode, LucideIcon, string][] = [
  ['自动', Sparkles, '跟着话题调整'],
  ['倾听', Headphones, '先听你说，少给建议'],
  ['参谋', Compass, '分析取舍，给出判断'],
  ['专注', Focus, '把事情推进一步'],
  ['创作', PenTool, '一起打磨想法和文字'],
]
const starters: [string, LucideIcon, Mode, string][] = [
  ['聊聊心情', Heart, '倾听', '今天我想跟你说说，'],
  ['理一理今天', SunMedium, '专注', '陪我理一理今天要做的事。'],
  ['一起想点子', Lightbulb, '创作', '我有一个想法，想和你一起琢磨一下。'],
]
type Props = {
  draft: string
  setDraft: (s: string) => void
  setThread: (s: string) => void
  setBusy: (b: boolean) => void
  controller: RefObject<AbortController | null>
  focus: string
}
function Welcome({ listen }: { listen: boolean }) {
  const { cfg, show, temporary, mode, files, voiceActive, notify } = usePilo()
  const speaking = useReading()?.id === 'hello'
  const outfit = wardrobe[cfg.avatar]
  useEffect(() => () => stopSpeaking('hello'), [cfg.avatar, temporary])
  const look = lookFor(
    cfg.avatar,
    cfg.ink_pose,
    listen || voiceActive ? '倾听' : files.length ? '阅读' : mode,
  )
  const alt =
    look === 'ink-listen'
      ? '戴着黑框眼镜和耳机倾听的 Pilo'
      : look === 'ink-read'
        ? '戴着黑框眼镜读书的 Pilo'
        : look === 'ink'
          ? '戴着黑框眼镜，坐在云上向你招手的 Pilo'
          : 'Pilo'
  const h = new Date().getHours()
  const greeting =
    h < 5 ? '夜深了' : h < 9 ? '早安' : h < 12 ? '上午好' : h < 14 ? '中午好' : h < 18 ? '下午好' : '晚上好'
  const name = cfg.nickname ? Array.from(cfg.nickname).slice(0, 10).join('') : ''
  return (
    <div className={'hello' + (speaking ? ' saying-hi' : '')} data-wash={outfit.wash}>
      <button
        className="hero-art"
        aria-label="给 Pilo 换个形象"
        title="给 Pilo 换个形象"
        onClick={() => {
          stopSpeaking('hello')
          show({ type: 'settings', tab: '外观' })
        }}
      >
        <Pilo avatar={look} alt={alt} />
        <span className="dress-tip">
          <Shirt />
          换个形象
        </span>
      </button>
      <h1>
        {temporary ? '临时对话' : greeting + (name ? '，' + name : '，我在呢')}
        {!temporary && !listen && !voiceActive && (
          <button
            className="hello-voice"
            aria-label={speaking ? '停止问候' : '听 Pilo 说一句'}
            title={speaking ? '停止问候' : '听 Pilo 说一句'}
            onClick={() => say({ id: 'hello', text: outfit.desc, cfg, notify })}
          >
            <svg viewBox="0 0 30 30" aria-hidden="true">
              <path
                d="M5 15 8 5M13 18 22 9M16 25 26 23"
                fill="none"
                stroke="currentColor"
                strokeWidth="3.3"
                strokeLinecap="round"
              />
            </svg>
            <span aria-hidden="true">{speaking ? '停止' : '听听 Pilo'}</span>
          </button>
        )}
      </h1>
      <p aria-live="polite">
        {speaking
          ? outfit.desc
          : temporary
            ? '只在这个窗口里聊，离开后不留记录。'
            : h < 5
              ? '还没睡呀，想说点什么吗？'
              : '今天想和我聊点什么？'}
      </p>
    </div>
  )
}
function Response({
  turn: t,
  regenerate,
  last,
  working = false,
}: {
  turn: Turn
  last: boolean
  working?: boolean
  regenerate: () => void
}) {
  const { cfg, show, notify, refresh, memories, temporary, turns, setTurns, busy, today, go, planHandoff } =
    usePilo()
  const playback = useReading()
  const reading = playback?.id === t.id
  const slow = playback?.id === 'slow-' + t.id
  const line = !working && !t.meta.files.length && t.meta.mood !== '专注' ? practiceLine(t.answer) : ''
  const [copied, setCopied] = useState(false),
    [skip, setSkip] = useState<string[]>([])
  const saved = (s: string, scope: string) =>
    memories.some((m) => m.content === s && m.scope === scope && m.enabled)
  const draft = t.meta.reminder
  const action = t.meta.action
  function openAction() {
    if (!action) return
    if (action.kind === 'goal') {
      show({ type: 'goal', initialTitle: action.title })
      return
    }
    if (action.kind === 'today') {
      go('今日')
      return
    }
    if (action.kind === 'growth') {
      go('成长')
      return
    }
    if (action.kind === 'memories') {
      go('记忆')
      return
    }
    if (action.kind === 'reminder') {
      show({ type: 'reminder', initialTitle: action.title, turn: t.id })
      return
    }
    if (
      action.kind === 'plan_run' ||
      action.kind === 'plan' ||
      action.kind === 'mac' ||
      action.kind === 'research'
    ) {
      planHandoff(action.section || '操作预览', action.text)
      return
    }
    if (action.kind === 'plan_add' && !cfg.allow_plan) {
      planHandoff('任务')
      return
    }
    const previous = turns[turns.findIndex((r) => r.id === t.id) - 1]
    const text =
      action.from === 'previous' ? previous?.answer : action.from === 'answer' ? t.answer : action.text
    show({
      type: 'action',
      kind: action.kind,
      data: { ...action, text, title: action.title || (action.kind === 'document' ? 'Pilo 文稿' : '') },
    })
  }
  async function dismiss(which: string) {
    setSkip((skip) => [...skip, which])
    try {
      const meta = await post<Turn['meta']>('/turns/' + t.id + '/dismiss', { which })
      setTurns(turns.map((r) => (r.id === t.id ? { ...r, meta } : r)))
    } catch (e) {
      setSkip((skip) => skip.filter((x) => x !== which))
      notify(errorText(e))
    }
  }
  const scheduled = today.reminders.find((r) =>
    t.meta.reminder_id
      ? r.id === t.meta.reminder_id
      : draft && r.title === draft.title && Math.abs(Date.parse(r.due) - Date.parse(draft.due)) < 60000,
  )
  const [shown, setShown] = useState(false)
  useEffect(() => {
    if (!working) setShown(true)
  }, [working])
  const positive = async () => {
    if (temporary) return
    const rating = t.rating === 1 ? 0 : 1
    await post('/turns/' + t.id + '/feedback', { rating, feedback: '' })
    setTurns(turns.map((r) => (r.id === t.id ? { ...t, rating, feedback: '' } : r)))
    await refresh('growth')
  }
  return (
    <article className="turn" id={'turn-' + t.id}>
      <div className="user-row">
        <div className="user-bubble">
          {t.meta.files.length > 0 && (
            <div className="file-names">
              {t.meta.files.map((f, i) => (
                <span key={i}>
                  <Paperclip />
                  {f}
                </span>
              ))}
            </div>
          )}
          {t.question}
        </div>
      </div>
      <div className="answer-row">
        <div className="answer-face">
          <Pilo
            avatar={
              working &&
              wardrobe[cfg.avatar].collection === '经典' &&
              !['ink', 'cloud'].includes(cfg.avatar)
                ? 'thinking'
                : lookFor(
                    cfg.avatar,
                    cfg.ink_pose,
                    t.meta.mood === '倾听' || t.meta.mode === '倾听'
                      ? '倾听'
                      : working || t.meta.files.length
                        ? '阅读'
                        : t.meta.mood,
                  )
            }
            small
          />
        </div>
        <div className="answer">
          <div className="answer-label">
            <strong>Pilo</strong>
            {t.meta.transient && <span>本轮未保存</span>}
            {(t.meta.mood === '倾听' || working) && <span>{working ? '正在想…' : '在听'}</span>}
          </div>
          {t.answer ? (
            <div className="markdown">
              <Markdown
                remarkPlugins={[remarkGfm]}
                components={{
                  img: ({ alt }) => <span>{alt || '图片'}</span>,
                  a: ({ href, children }) =>
                    /^https?:\/\//.test(href || '') ? (
                      <a href={href} target="_blank" rel="noreferrer noopener">
                        {children}
                        <ArrowUpRight />
                      </a>
                    ) : (
                      <span>{children}</span>
                    ),
                  table: ({ children }) => (
                    <div className="table-wrap">
                      <table>{children}</table>
                    </div>
                  ),
                }}
              >
                {t.answer}
              </Markdown>
              {working && <i className="cursor" />}
            </div>
          ) : (
            <div className="thinking" aria-label="正在思考">
              <i />
              <i />
              <i />
            </div>
          )}
          {!working && !!t.meta.checks?.length && (
            <div className="inline-alert grounded">
              <strong>有些表述值得再核对</strong>
              {t.meta.checks.map((c) => (
                <p key={c}>{c}</p>
              ))}
            </div>
          )}
          {!working &&
            t.meta.candidates.map((c, i) => {
              const done = saved(c.content, c.scope)
              if (skip.includes(c.content) || done) return null
              return (
                <div className="suggestion" key={i}>
                  <BookHeart />
                  <div>
                    <strong>
                      要我记住这{c.kind === '经历' ? '段' : '条'}
                      {c.kind || '偏好'}吗？
                    </strong>
                    <p>{c.content}</p>
                    <small>
                      适用范围 · {c.scope}
                      {c.expires ? ' · 到 ' + dateLabel(c.expires) + ' 为止' : ''}
                    </small>
                    <div className="actions">
                      <button
                        className="small-primary"
                        onClick={() =>
                          show({ type: 'memo', data: { ...c, origin: t.id, kind: c.kind || '偏好' } })
                        }
                      >
                        查看并确认
                      </button>
                      <button className="ghost" onClick={() => dismiss(c.content)}>
                        先不用
                      </button>
                    </div>
                  </div>
                </div>
              )
            })}
          {!working &&
            draft &&
            !skip.includes('reminder') &&
            !scheduled &&
            Date.parse(draft.due) > Date.now() && (
              <div className="suggestion">
                <AlarmClock />
                <div>
                  <strong>{draft.title}</strong>
                  <p>
                    {dateLabel(draft.due)} · {draft.period}
                  </p>
                  <div className="actions">
                    <button
                      className="small-primary"
                      onClick={() => show({ type: 'reminder', data: draft, turn: t.id })}
                    >
                      确认提醒
                    </button>
                    <button className="ghost" onClick={() => dismiss('reminder')}>
                      取消
                    </button>
                  </div>
                </div>
              </div>
            )}
          {!working && !temporary && action && (
            <button className="suggested-action" onClick={openAction}>
              <ArrowUpRight />
              {action.label}
            </button>
          )}
          {!working && scheduled && (
            <div className="receipt">
              <Check />
              {scheduled.state === 'paused'
                ? '提醒已暂停'
                : scheduled.state === 'done'
                  ? '已提醒'
                  : '已安排提醒'}
            </div>
          )}
          {shown && !working && (
            <div className="answer-actions">
              <IconButton
                label={copied ? '已复制' : '复制回答'}
                icon={copied ? Check : Clipboard}
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(t.answer)
                    setCopied(true)
                    setTimeout(() => setCopied(false), 1500)
                  } catch {
                    notify('请在浏览器中允许复制')
                  }
                }}
              />
              <IconButton
                label={reading ? '停止朗读' : '朗读回答'}
                icon={reading ? VolumeX : Volume2}
                onClick={() => say({ id: t.id, text: t.answer, cfg, notify, mood: t.meta.mood })}
              />
              {line && (
                <button
                  className="slow-line"
                  title={line}
                  aria-pressed={slow}
                  onClick={() => say({ id: 'slow-' + t.id, text: line, cfg, slower: true, notify })}
                >
                  {slow ? <Square /> : <Headphones />}
                  {slow ? '停止慢听' : '慢听英文'}
                </button>
              )}
              {!temporary && !t.meta.transient && (
                <>
                  <Action
                    title="有帮助"
                    className={'icon-btn ' + (t.rating === 1 ? 'marked' : '')}
                    run={positive}
                  >
                    <ThumbsUp aria-label="有帮助" />
                  </Action>
                  <IconButton
                    label="告诉 Pilo 哪里需要改进"
                    className={t.rating === -1 ? 'marked' : ''}
                    icon={ThumbsDown}
                    onClick={() => show({ type: 'feedback', data: t })}
                  />
                  <IconButton
                    label="记下这一刻"
                    icon={BookHeart}
                    onClick={() =>
                      show({
                        type: 'memo',
                        data: {
                          kind: '经历',
                          scope: '通用',
                          content: t.question.slice(0, 800),
                          origin: t.id,
                        },
                      })
                    }
                  />
                </>
              )}
              <IconButton
                label="导出回答"
                icon={Download}
                onClick={() => show({ type: 'export', text: t.answer })}
              />
              {last && !t.meta.transient && (
                <IconButton
                  label="重新生成"
                  disabled={busy || !!t.meta.files.length}
                  icon={RefreshCw}
                  onClick={regenerate}
                />
              )}
              <button className="trace" onClick={() => show({ type: 'trace', data: t })}>
                {t.meta.used.length
                  ? '参考了 ' + t.meta.used.length + ' 条记忆'
                  : t.meta.skill?.name || '回答详情'}
                <ChevronDown />
              </button>
            </div>
          )}
        </div>
      </div>
    </article>
  )
}

export default function Conversation({ draft, setDraft, setThread, setBusy, controller, focus }: Props) {
  const h = usePilo()
  const {
    cfg,
    show,
    status,
    notify,
    thread,
    temporary,
    turns,
    setTurns,
    busy,
    mode,
    setMode,
    files,
    setFiles,
    refresh,
    voiceActive,
    setVoiceActive,
  } = h
  const [pending, setPending] = useState<Turn | null>(null),
    [failure, setFailure] = useState(''),
    [uploading, setUploading] = useState(false),
    [listen, setListen] = useState(false)
  const textarea = useRef<HTMLTextAreaElement>(null),
    scroll = useRef<HTMLDivElement>(null),
    upload = useRef<HTMLInputElement>(null),
    nearEnd = useRef(true)
  const [showBottom, setShowBottom] = useState(false)
  const selected = modes.find((m) => m[0] === mode)!,
    ModeIcon = selected[1]
  const empty = !turns.length && !pending
  const [typing, setTyping] = useState(false)
  const model = temporary && status.model.startsWith('cloud:') ? status.default : status.model
  const cloud = model.startsWith('cloud:')
  const composing = useRef(false)
  const live = useRef(true)
  const previousBusy = useRef(false)
  useEffect(() => {
    const state =
      listen || (voiceActive && !busy)
        ? 'listening'
        : busy
          ? 'thinking'
          : uploading || files.length || mode === '专注'
            ? 'working'
            : mode === '倾听'
              ? 'listening'
              : failure
                ? 'error'
                : previousBusy.current
                  ? 'success'
                  : 'idle'
    previousBusy.current = busy
    if (!temporary) post('/desktop/state', { state }).catch(() => {})
  }, [listen, voiceActive, busy, uploading, temporary, failure, files.length, mode])
  useEffect(() => {
    live.current = true
    const hide = () => {
      stopSpeaking()
      setListen(false)
      setVoiceActive(false)
    }
    window.addEventListener('pilo-hide', hide)
    const onVisibility = () => {
      if (document.hidden) hide()
    }
    document.addEventListener('visibilitychange', onVisibility)
    return () => {
      live.current = false
      window.removeEventListener('pilo-hide', hide)
      document.removeEventListener('visibilitychange', onVisibility)
    }
  }, [])
  useEffect(() => {
    if (!busy) setPending(null)
  }, [busy])
  useEffect(() => {
    setFailure('')
    setPending(null)
    setListen(false)
    nearEnd.current = true
  }, [temporary, thread])
  useLayoutEffect(() => {
    const el = textarea.current
    if (el) {
      el.style.height = '0'
      el.style.height = Math.min(el.scrollHeight, 180) + 'px'
    }
  }, [draft, empty])
  useLayoutEffect(() => {
    const s = scroll.current
    if (s && nearEnd.current) {
      s.scrollTop = s.scrollHeight
    }
  }, [turns.length, pending, thread])
  useEffect(() => {
    if (focus && !busy) {
      const el = document.getElementById('turn-' + focus)
      el?.scrollIntoView({ block: 'center' })
      el?.classList.add('flash')
      const timer = setTimeout(() => el?.classList.remove('flash'), 2400)
      return () => clearTimeout(timer)
    }
  }, [focus])
  async function attach(list: File[]) {
    if (uploading || !list.length) return
    if (files.length + list.length > 6) {
      notify('一次最多添加 6 份资料')
      return
    }
    if (list.some((f) => f.size > 15 * 1024 * 1024)) {
      notify('单个文件请控制在 15 MB 内')
      return
    }
    setUploading(true)
    try {
      const added: Attachment[] = []
      for (const f of list) {
        const data = new FormData()
        data.append('file', f)
        added.push(await post<Attachment>('/extract', data))
      }
      if (live.current) setFiles([...files, ...added])
    } catch (e) {
      notify(errorText(e))
    } finally {
      setUploading(false)
    }
  }
  async function capture() {
    let stream: MediaStream | undefined
    try {
      stream = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: false })
      const video = document.createElement('video')
      video.srcObject = stream
      video.muted = true
      await video.play()
      const canvas = document.createElement('canvas')
      canvas.width = video.videoWidth
      canvas.height = video.videoHeight
      canvas.getContext('2d')?.drawImage(video, 0, 0)
      stream.getTracks().forEach((t) => t.stop())
      const blob = await new Promise<Blob | null>((res) => canvas.toBlob(res, 'image/png'))
      if (blob) await attach([new File([blob], '屏幕文字.png', { type: 'image/png' })])
    } catch (e) {
      if (!(e instanceof DOMException && e.name === 'NotAllowedError'))
        notify('当前浏览器无法读取屏幕，可直接粘贴截图。')
    } finally {
      stream?.getTracks().forEach((t) => t.stop())
    }
  }
  async function send(text = draft, regenerate?: Turn, share = false, voice?: VoiceTurn) {
    const question = text.trim()
    if (!question || busy || uploading || controller.current) return
    const scene = voice?.practice_scene ?? regenerate?.meta.practice_scene ?? undefined
    const attached = scene !== undefined || regenerate ? [] : files
    if (cloud && !share) {
      h.confirm(
        '把这轮对话发到云端？',
        '将向 ' +
          status.cloud_host +
          ' 发送问题、近期对话' +
          (attached.length ? '和附件文字' : '') +
          (cfg.share_profile_cloud && scene === undefined
            ? '，并附上相关个人资料与记忆。'
            : '。不会附加个人资料或记忆。'),
        () => send(text, regenerate, true, voice),
        '本次发送',
        false,
      )
      return
    }
    const current = new AbortController()
    controller.current = current
    const before = regenerate ? turns.slice(0, -1) : turns
    const context = temporary
      ? before
          .slice(-8)
          .map(({ question, answer, meta }) => ({ question, answer, practice_scene: meta.practice_scene }))
      : []
    const turn: Turn = {
      question,
      answer: '',
      created: new Date().toISOString(),
      id: 'pending',
      thread: thread || null,
      rating: 0,
      feedback: '',
      meta: {
        mode,
        model,
        mood: '',
        used: [],
        candidates: [],
        files: attached.map((f) => f.name),
        usage: { input: 0, output: 0, cost: 0, seconds: 0 },
      },
    }
    const active = () => controller.current === current && !current.signal.aborted && live.current
    nearEnd.current = true
    setBusy(true)
    setPending(turn)
    setFailure('')
    stopSpeaking()
    if (!regenerate && scene === undefined) {
      setDraft('')
      setFiles([])
    }
    let done = false
    try {
      const response = await request(
        '/stream',
        'POST',
        {
          message: question,
          spoken: !!voice,
          speech_mode: scene !== undefined ? '英语陪练' : voice?.speech_mode,
          practice_scene: scene,
          temporary,
          thread: thread || null,
          replace: temporary ? null : regenerate?.id || null,
          mode,
          model,
          files: attached.map(({ name, text }) => ({ name, text })),
          history: context,
          share,
        },
        current.signal,
      )
      const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader()
      let buffer = ''
      for (;;) {
        const out = await reader.read()
        if (out.done) break
        buffer += out.value
        const lines = buffer.split('\n')
        buffer = lines.pop()!
        for (const line of lines) {
          if (!active()) return
          if (!line) continue
          const item = JSON.parse(line)
          if (item.event === 'error') throw new Error(item.detail)
          if (item.event === 'start') setPending({ ...turn, meta: { ...turn.meta, mood: item.mood } })
          if (item.event === 'delta')
            setPending((last) => (last ? { ...last, answer: last.answer + item.text } : last))
          if (item.event === 'done') {
            done = true
            const result: Turn = item.turn
            setPending(null)
            if (!result.meta.transient) setThread(result.thread || '')
            setTurns([...before, result])
            if (!temporary) {
              refresh('threads').catch(() => {})
              refresh('memories').catch(() => {})
            }
            if (!document.hidden && (voice ? voice.canPlay() : cfg.speak))
              say({ id: result.id, text: result.answer, cfg, notify, mood: result.meta.mood })
          }
        }
      }
      if (!done && active()) throw new Error('连接中断了，请重新发送。')
    } catch (e) {
      if (active()) {
        setFailure(errorText(e))
        if (!regenerate) {
          setDraft(question)
          setFiles(files)
        }
      }
    } finally {
      if (controller.current === current) {
        controller.current = null
        setBusy(false)
        setPending(null)
      }
    }
  }
  function stop() {
    if (controller.current) {
      controller.current.abort()
      controller.current = null
      setBusy(false)
      if (pending) {
        setDraft(pending.question)
        setPending(null)
      }
      notify('已停止生成')
    }
    stopSpeaking()
  }
  function starter(next: Mode, text: string) {
    setMode(next)
    if (!draft.trim() || starters.some(([, , , prompt]) => prompt === draft)) setDraft(text)
    textarea.current?.focus()
  }
  const regenRef = useRef(false)
  function regen(turn: Turn) {
    regenRef.current = true
    send(turn.question, turn).finally(() => {
      regenRef.current = false
    })
  }
  const views = pending && regenRef.current ? turns.slice(0, -1) : turns
  return (
    <div
      className={'conversation ' + (empty ? 'is-empty' : 'has-chat')}
      onDragOver={(e) => e.preventDefault()}
      onDrop={(e) => {
        e.preventDefault()
        attach(Array.from(e.dataTransfer.files))
      }}
    >
      {empty ? (
        <Welcome listen={listen} />
      ) : (
        <div
          className="scroll-chat"
          ref={scroll}
          onScroll={(e) => {
            const v = e.currentTarget
            nearEnd.current = v.scrollHeight - v.scrollTop - v.clientHeight < 110
            setShowBottom(!nearEnd.current)
          }}
        >
          <div className="messages">
            {views.map((t, i) => (
              <Response
                key={t.id}
                turn={t}
                last={i === views.length - 1 && !pending}
                regenerate={() => regen(t)}
              />
            ))}
            {pending && <Response turn={pending} last={false} working regenerate={() => {}} />}
          </div>
        </div>
      )}
      <div className="chat-dock">
        {!empty && showBottom && (
          <IconButton
            className="to-bottom"
            icon={ArrowDown}
            label="回到最新回复"
            onClick={() => {
              nearEnd.current = true
              scroll.current?.scrollTo({ top: scroll.current.scrollHeight, behavior: 'smooth' })
            }}
          />
        )}
        {failure && (
          <div role="alert" className="fail-message">
            {failure}
            <button
              onClick={() => {
                setFailure('')
                refresh('status')
              }}
            >
              检查连接
            </button>
            <IconButton label="关闭提示" icon={X} onClick={() => setFailure('')} />
          </div>
        )}
        {(listen || voiceActive) && (
          <Voice
            single={listen}
            setSingle={setListen}
            send={(text, voice) => send(text, undefined, false, voice)}
            insert={(s) => setDraft(draft + s)}
            stop={stop}
          />
        )}
        <div className={'composer ' + (temporary ? 'temporary' : '') + (busy ? ' busy' : '')}>
          {!!files.length && (
            <div className="attachments">
              {files.map((f, i) => (
                <div key={i}>
                  <button onClick={() => show({ type: 'file', data: f })}>
                    <FileText />
                    {f.name}
                  </button>
                  <IconButton
                    label="移除附件"
                    icon={X}
                    onClick={() => setFiles(files.filter((_, n) => n !== i))}
                  />
                </div>
              ))}
            </div>
          )}
          <textarea
            id="composer"
            rows={1}
            ref={textarea}
            placeholder={
              temporary
                ? '这次聊天不会留下记录…'
                : mode === '倾听'
                  ? '慢慢说，我在听…'
                  : '跟 Pilo 说点什么…'
            }
            value={draft}
            maxLength={12000}
            aria-label="给 Pilo 发消息"
            aria-describedby={
              draft.length > 10000 ? 'composer-count' : typing ? 'composer-help' : undefined
            }
            onFocus={() => setTyping(true)}
            onBlur={() => setTyping(false)}
            onChange={(e) => setDraft(e.target.value)}
            onCompositionStart={() => {
              composing.current = true
            }}
            onCompositionEnd={() => {
              composing.current = false
            }}
            onPaste={(e) => {
              if (e.clipboardData.files.length) {
                e.preventDefault()
                attach(Array.from(e.clipboardData.files))
              }
            }}
            onKeyDown={(e) => {
              if (
                e.key === 'Enter' &&
                !e.shiftKey &&
                !e.nativeEvent.isComposing &&
                !composing.current &&
                e.keyCode !== 229
              ) {
                e.preventDefault()
                if (!busy) send()
              }
            }}
          />
          <div className="composer-controls">
            <div className="row">
              <input
                hidden
                multiple
                type="file"
                ref={upload}
                accept=".txt,.md,.csv,.json,.pdf,.docx,.xlsx,.pptx,.png,.jpg,.jpeg,.webp,.ics,.eml,.html,.log,.heic,.js,.ts,.tsx,.jsx,.py,.go,.rs,.swift,.css,.sql,.tsv,.yaml,.yml,.java,.sh,.toml"
                onChange={(e) => {
                  attach(Array.from(e.target.files || []))
                  e.target.value = ''
                }}
              />
              <Pop
                above
                className="add"
                label="添加资料"
                trigger={uploading ? <LoaderCircle className="spin" /> : <Plus />}
              >
                <button onClick={() => upload.current?.click()}>
                  <Paperclip />
                  添加文件或图片
                </button>
                {!!navigator.mediaDevices && 'getDisplayMedia' in navigator.mediaDevices && (
                  <button onClick={capture}>
                    <ScanText />
                    识别一张屏幕截图
                  </button>
                )}
                {!temporary && (
                  <button onClick={() => show({ type: 'reminder' })}>
                    <AlarmClock />
                    设置提醒
                  </button>
                )}
                <small>资料只在本轮发送给模型</small>
              </Pop>
              <Pop
                above
                className="mode"
                label="对话方式"
                trigger={
                  <>
                    <ModeIcon />
                    {mode}
                    <ChevronDown />
                  </>
                }
              >
                {modes.map(([name, Icon, desc]) => (
                  <Pick key={name} selected={mode === name} onClick={() => setMode(name)}>
                    <Icon />
                    <span>
                      <strong>{name}</strong>
                      <small>{desc}</small>
                    </span>
                  </Pick>
                ))}
              </Pop>
            </div>
            {draft.length > 10000 ? (
              <small id="composer-count">{draft.length}/12000</small>
            ) : (
              typing && (
                <small id="composer-help" className="typing-tip">
                  回车发送<span> · Shift + 回车换行</span>
                </small>
              )
            )}
            <div className="row right-controls">
              <IconButton
                icon={listen ? Square : Mic}
                label={listen ? '结束听写' : '语音输入'}
                className={'mic ' + (listen ? 'recording' : '')}
                disabled={uploading || voiceActive || busy}
                onClick={() => {
                  if (listen)
                    document.querySelector<HTMLButtonElement>('.dictating .small-primary')?.click()
                  else setListen(true)
                }}
              />
              {busy ? (
                <IconButton className="send stop" icon={Square} label="停止生成" onClick={stop} />
              ) : draft.trim() ? (
                <IconButton
                  className="send"
                  icon={ArrowUp}
                  label="发送"
                  disabled={uploading}
                  onClick={() => send()}
                />
              ) : (
                <IconButton
                  className="send wave"
                  icon={AudioLines}
                  label="语音对话"
                  disabled={uploading || listen}
                  onClick={() => {
                    stopSpeaking()
                    setVoiceActive(!voiceActive)
                  }}
                />
              )}
            </div>
          </div>
        </div>
        {empty && !temporary && !voiceActive && !listen && draft.length <= 10000 && (
          <div className="starters">
            {starters.map(([label, Icon, option, prompt]) => (
              <button key={label} onClick={() => starter(option, prompt)}>
                <Icon />
                {label}
              </button>
            ))}
          </div>
        )}
      </div>
      <div className="privacy-note">
        {temporary ? (
          <>
            <EyeOff />
            临时对话不会保存或用于学习
          </>
        ) : cloud ? (
          <>
            <Cloud />
            保存在这台 Mac · 本轮使用云端模型
          </>
        ) : (
          <>
            <LockKeyhole />
            对话保存在这台 Mac 上
          </>
        )}
      </div>
    </div>
  )
}
