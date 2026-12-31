import { useEffect, useState } from 'react'
import {
  ArrowRight,
  CalendarDays,
  CalendarPlus,
  ChevronDown,
  ChevronRight,
  Command,
  FolderOpen,
  MailOpen,
  Monitor,
  Plus,
  RefreshCw,
} from 'lucide-react'
import { usePilo } from './context'
import { Action, Field, IconButton, Select, Switch } from './ui'
import { api, post, localDate, localTime, errorText } from './net'

type MacInfo = {
  available: boolean
  calendar: boolean
  apps: string[]
  shortcuts: string[]
  linked: boolean
}
type CalendarEvent = {
  id: string
  calendar: string
  calendar_id: string
  title: string
  start: string
  end: string
  editable: boolean
  all_day: boolean
  busy: boolean
  version: number
}
type Day = {
  events: CalendarEvent[]
  calendars: { title: string; id: string; account: string }[]
  default_id: string
  truncated: boolean
}
const hhmm = (v: string) => new Date(v).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
export function usePreview() {
  const { show } = usePilo()
  return async (kind: string, payload: Record<string, unknown> = {}) => {
    const card = await post('/actions', {
      kind,
      payload,
      request_id: crypto.randomUUID().replaceAll('-', ''),
    })
    window.dispatchEvent(new CustomEvent('pilo-activity'))
    show({ type: 'action', kind, data: { card } })
  }
}
function CalendarEdit({
  day,
  data,
  old,
  close,
}: {
  day: string
  data: Day
  old?: CalendarEvent
  close: () => void
}) {
  const [target, pick] = useState(old?.calendar_id || data.default_id || data.calendars[0]?.id || '')
  const [title, name] = useState(old?.title || ''),
    [start, begin] = useState(old ? localTime(new Date(old.start)) : day + 'T09:00'),
    [end, finish] = useState(old ? localTime(new Date(old.end)) : day + 'T10:00')
  const prepare = usePreview()
  async function preview() {
    await prepare(old ? 'calendar_move' : 'calendar_new', {
      id: old?.id || '',
      original: old ? day : null,
      version: old?.version ?? null,
      title,
      calendar_id: target,
      start: new Date(start).toISOString(),
      end: new Date(end).toISOString(),
    })
    close()
  }
  return (
    <div className="sheet mac-form">
      <h3>{old ? '调整日程' : '写入 Mac 日历'}</h3>
      {old ? (
        <p>
          {old.title} · {old.calendar}
        </p>
      ) : (
        <>
          <Field label="日程标题">
            <input
              maxLength={220}
              placeholder="例如，去花市买一盆薄荷"
              value={title}
              onChange={(e) => name(e.target.value)}
            />
          </Field>
          <Field label="保存到">
            <span className="select-wrap">
              <select value={target} onChange={(e) => pick(e.target.value)}>
                {data.calendars.map((c) => (
                  <option value={c.id} key={c.id}>
                    {c.title} · {c.account}
                  </option>
                ))}
              </select>
              <ChevronDown />
            </span>
          </Field>
        </>
      )}
      <div className="form-cols">
        <Field label="开始时间">
          <input
            type="datetime-local"
            value={start}
            onChange={(e) => {
              const v = e.target.value
              begin(v)
              if (v && start && end && Date.parse(end) > Date.parse(start))
                finish(localTime(new Date(Date.parse(v) + Date.parse(end) - Date.parse(start))))
            }}
          />
        </Field>
        <Field label="结束时间">
          <input type="datetime-local" value={end} onChange={(e) => finish(e.target.value)} />
        </Field>
      </div>
      <div className="actions">
        <div className="stretch" />
        <button className="ghost" onClick={close}>
          取消
        </button>
        <Action disabled={!title.trim() || !target || !(Date.parse(end) > Date.parse(start))} run={preview}>
          核对日程
          <ArrowRight />
        </Action>
      </div>
    </div>
  )
}
export function CalendarPanel({ compact = false }: { compact?: boolean }) {
  const { cfg, save, newChat, handoff } = usePilo()
  const [day, choose] = useState(() =>
      !compact && handoff?.section === '我的 Mac' && /^\d{4}-\d\d-\d\d$/.test(handoff.text)
        ? handoff.text
        : localDate(),
    ),
    [info, set] = useState<Day>(),
    [error, fail] = useState('')
  const [edit, form] = useState<CalendarEvent | 'new' | null>(null),
    [v, bump] = useState(0)
  useEffect(() => {
    const tick = () => bump((n) => n + 1)
    window.addEventListener('pilo-activity', tick)
    return () => window.removeEventListener('pilo-activity', tick)
  }, [])
  useEffect(() => {
    fail('')
    set(undefined)
    form(null)
    if (!cfg.calendar_link || !cfg.allow_tools || !day) return
    const c = new AbortController()
    api<Day>('/mac/calendar?day=' + day, 'GET', undefined, c.signal)
      .then(set)
      .catch((e) => {
        if (!c.signal.aborted) fail(errorText(e))
      })
    return () => c.abort()
  }, [day, cfg.calendar_link, cfg.allow_tools, v])
  if (!cfg.calendar_link || !cfg.allow_tools) return null
  const text = info?.events
    .map((e) => (e.all_day ? '全天' : hhmm(e.start) + ' – ' + hhmm(e.end)) + '　' + e.title)
    .join('\n')
  return (
    <section className={'mac-events ' + (compact ? 'section' : '')}>
      <div className="section-head">
        <h2>
          <CalendarDays />
          {compact ? 'Mac 日历' : '日历'}
        </h2>
        <div className="actions">
          {!compact && (
            <input type="date" aria-label="日历日期" value={day} onChange={(e) => choose(e.target.value)} />
          )}
          <IconButton label="刷新日历" icon={RefreshCw} onClick={() => bump(v + 1)} />
          {!!info?.calendars.length && (
            <button className="secondary" onClick={() => form('new')}>
              <Plus />
              新建日程
            </button>
          )}
        </div>
      </div>
      {edit && info && (
        <CalendarEdit
          key={edit === 'new' ? 'new' : edit.id}
          day={day}
          data={info}
          old={edit === 'new' ? undefined : edit}
          close={() => form(null)}
        />
      )}
      {error ? (
        <p className="inline-alert">{error}</p>
      ) : !info ? (
        <small>{day ? '正在向日历读取这一天…' : '请选择日期'}</small>
      ) : info.events.length === 0 ? (
        <p className="caption">这一天还没有日程。</p>
      ) : (
        <>
          <div className="sheet mac-agenda">
            {info.events.map((item, i) => (
              <button key={item.id + item.start + i} disabled={!item.editable} onClick={() => form(item)}>
                <time>{item.all_day ? '全天' : hhmm(item.start) + ' – ' + hhmm(item.end)}</time>
                <div>
                  <strong>{item.title || '未命名日程'}</strong>
                  <small>
                    {item.calendar}
                    {!item.editable ? ' · 只读' : ''}
                  </small>
                </div>
                {item.editable && <ChevronRight />}
              </button>
            ))}
          </div>
          {info.truncated && <p className="caption">只显示最前面的 300 项。</p>}
          {text && (
            <button
              className="text-btn"
              onClick={() =>
                newChat(false, '请按这一天的日历，帮我看看哪里能安排一段完整的时间。', '专注', [
                  { name: 'Mac 日历 · ' + day, text: text.slice(0, 12000) },
                ])
              }
            >
              把当天日程带入新对话
              <ArrowRight />
            </button>
          )}
        </>
      )}
      {!compact && (
        <Switch
          label="开会时安静"
          sub="只向日历询问此刻是否忙碌。暂停主动关心，保留你设定的定时提醒。"
          checked={cfg.meeting_quiet}
          onChange={(meeting_quiet) => save({ meeting_quiet })}
        />
      )}
    </section>
  )
}
export default function MyMac() {
  const { cfg, save, notify } = usePilo()
  const [info, set] = useState<MacInfo>(),
    [app, pick] = useState('日历'),
    [shortcut, select] = useState(''),
    [error, fail] = useState('')
  const prepare = usePreview()
  useEffect(() => {
    api<MacInfo>('/mac')
      .then((r) => {
        set(r)
        select(r.shortcuts[0] || '')
      })
      .catch((e) => fail(errorText(e)))
  }, [])
  if (!cfg.allow_tools) return <p className="inline-alert">本机工具已关闭，请先在隐私设置中开启。</p>
  if (!info) return <p className="caption">{error || '正在检查系统组件…'}</p>
  if (!info.available) return <p>本机应用和日历连接需要 macOS。</p>
  return (
    <div className="mac-panel">
      <div className="setting-row">
        <div>
          <h3>Mac 日历</h3>
          <p>
            {!info.calendar
              ? '请通过启动器安装日历组件。'
              : cfg.calendar_link
                ? '可以在这里查看和调整单次个人日程。「今日」也会显示当天的日程。'
                : '授权后可查看你选中的日期。写入前会再次确认，日历账户可能会同步到其他设备。'}
          </p>
        </div>
        {cfg.calendar_link ? (
          <Action className="secondary" run={() => save({ calendar_link: false })}>
            断开日历
          </Action>
        ) : (
          <Action
            disabled={!info.calendar}
            run={async () => {
              await post('/mac/calendar/connect')
              await save({})
              notify('已允许 Pilo 查看日历')
            }}
          >
            <CalendarPlus />
            连接日历
          </Action>
        )}
      </div>
      <CalendarPanel />
      <div className="sheet native-tools">
        <div>
          <FolderOpen />
          <div>
            <h3>打开应用</h3>
            <p>只打开选中的应用，不读取应用内容。</p>
          </div>
          <Select label="选择应用" value={app} values={info.apps} onChange={pick} />
          <Action className="secondary" run={() => prepare('app', { name: app })}>
            预览
          </Action>
        </div>
        <div>
          <MailOpen />
          <div>
            <h3>读一封选中的邮件</h3>
            <p>先在「邮件」里选中一封。确认后读取主题、发件人和正文，在本机分类，可带进对话起草回复。</p>
          </div>
          <Action className="secondary" run={() => prepare('mail')}>
            预览读取
          </Action>
        </div>
        <div>
          <Monitor />
          <div>
            <h3>识别当前应用</h3>
            <p>确认后有 3 秒切换窗口。只读应用名，画面需要在聊天里另行分享。</p>
          </div>
          <Action className="secondary" run={() => prepare('front')}>
            预览识别
          </Action>
        </div>
        <div>
          <Command />
          <div>
            <h3>快捷指令</h3>
            <p>
              {info.shortcuts.length
                ? '只运行你配置过的指令，执行前请核对它的全部步骤。'
                : '设置环境变量 PILO_SHORTCUTS，填入你信任的名称，多项用英文逗号分隔。'}
            </p>
          </div>
          {!!info.shortcuts.length && (
            <>
              <Select label="选择快捷指令" value={shortcut} values={info.shortcuts} onChange={select} />
              <Action className="secondary" run={() => prepare('shortcut', { name: shortcut })}>
                预览
              </Action>
            </>
          )}
        </div>
      </div>
      <p className="caption">
        文字文件、Office 文档、图片和 .eml
        邮件也可以在聊天输入框里通过「＋」选择。每次只会读取你选中的文件。
      </p>
    </div>
  )
}
