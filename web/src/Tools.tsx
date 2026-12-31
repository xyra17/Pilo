import { useCallback, useEffect, useState } from 'react'
import {
  ArrowRight,
  CalendarDays,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clipboard,
  Clock3,
  Download,
  FileText,
  Globe,
  History,
  Laptop,
  ListTodo,
  Mail,
  MessageCircle,
  Mic,
  Plug,
  ScanText,
  Settings2,
  ShieldCheck,
  Smartphone,
  Sparkles,
  Trash2,
  Undo2,
} from 'lucide-react'
import { usePilo } from './context'
import { Action, Dialog, Empty, Field, PageHeader, Select, Segments, Switch } from './ui'
import { api, post, request, localTime, localDate, saveBlob, dateLabel, errorText } from './net'
import PlanPanel from './Plan'
import MyMac from './MyMac'
import Weixin from './Weixin'
import Research, { Sources, type PublicData } from './Research'
type ToolStatus = {
  search: boolean
  names: Record<string, string>
  vision: boolean
  asr: boolean
  plan: boolean
  mcp: boolean
}
type EventRow = { id: string; kind: string; ref: string; summary: string; at: string }
type Mcp = { name: string; description: string; schema: Record<string, unknown> }
type Card = {
  id: string
  kind: string
  payload: Record<string, unknown>
  label: string
  state: string
  created: string
  expires: string
  digest: string
  result: PublicData & {
    summary: string
    name?: string
    text?: string
    url?: string
    undo?: boolean
    size?: number
    item?: { title: string }
  }
}
const catalog = [
  ['document', '文档工坊', '生成 Word、PDF、表格或演示文稿', FileText],
  ['web', '阅读网页', '提取公开网页的正文，带入对话', Globe],
  ['calendar', '日历事件', '创建可导入日历的 .ics 文件', CalendarDays],
  ['email', '邮件草稿', '准备一封可以继续编辑的邮件', Mail],
  ['wechat', '微信草稿', '润色后复制，自己选择发给谁', MessageCircle],
  ['mcp', 'MCP 工具', '仅连接已配置的本机工具', Plug],
] as const
const names: Record<string, string> = {
  document: '导出文档',
  calendar: '准备日历事件',
  email: '起草邮件',
  wechat: '准备微信草稿',
  web: '读取公开网页',
  mcp: '调用本机 MCP 工具',
  plan_add: '添加 PlanPilot 任务',
  plan_update: '更新 PlanPilot 任务',
  plan_note: '保存 PlanPilot 笔记',
}
const stages: Record<string, string> = {
  pending: '待确认',
  running: '进行中',
  rejected: '已拒绝',
  expired: '已过期',
  done: '已完成',
  undone: '已撤销',
  failed: '未完成',
  unknown: '结果待核对',
}
const ext: Record<string, string> = {
  Word: 'docx',
  PDF: 'pdf',
  Excel: 'xlsx',
  演示文稿: 'pptx',
  Markdown: 'md',
  纯文本: 'txt',
}
const fields: Record<string, string> = {
  repo: '公开项目',
  query: '搜索词',
  path: '文件路径',
  peer: '回复给',
  ref: '原消息编号',
  calendar: '日历',
  account: '账户',
  end: '结束时间',
  calendar_id: '日历编号',
  date: '日期',
  new_date: '新日期',
  priority: '优先级',
  title: '标题',
  to: '收件人',
  format: '格式',
  text: '内容',
  content: '正文',
  url: '网页地址',
  minutes: '分钟',
  start: '开始时间',
  id: '编号',
  goalId: '项目',
  goalTitle: '项目',
  done: '已完成',
  version: '版本',
  before: '原任务',
  changes: '本次变更',
  arguments: '调用参数',
  name: '工具名称',
  server: '本机服务',
}
const stateTone = (state: string) =>
  ['failed', 'unknown'].includes(state) ? 'warn' : state === 'done' ? 'success' : ''
const fire = () => window.dispatchEvent(new CustomEvent('pilo-activity'))
function displayKey(k: string, v: unknown): string {
  if ((k === 'start' || k === 'end') && typeof v === 'string') return dateLabel(v)
  if (k === 'before' && v && typeof v === 'object' && 'calendar' in v && 'start' in v && 'end' in v)
    return String(v.calendar) + ' · ' + dateLabel(String(v.start)) + ' – ' + dateLabel(String(v.end))
  if (k === 'priority')
    return ({ low: '低', medium: '中', high: '高' } as Record<string, string>)[String(v)] || String(v)
  if (typeof v === 'boolean') return v ? '是' : '否'
  if (typeof v === 'object') return JSON.stringify(v, null, 2)
  return String(v)
}
function ActionDetail({ item, update }: { item: Card; update: (card: Card) => void }) {
  const { show, confirm, newChat, notify } = usePilo()
  const pending = item.state === 'pending',
    done = item.state === 'done'
  const p = item.payload,
    r = item.result
  async function act(command: string) {
    if (command === 'approve') {
      const next = await post<Card>('/actions/' + item.id + '/approve', { digest: item.digest })
      update(next)
    }
    if (command === 'reject') {
      await post('/actions/' + item.id + '/reject')
      show(null)
      notify('已放弃，未执行')
    }
    fire()
  }
  async function undo() {
    await post('/actions/' + item.id + '/undo')
    fire()
    show(null)
    notify('已撤销并核对')
  }
  async function download() {
    const res = await request('/actions/' + item.id + '/file')
    saveBlob(await res.blob(), String(p.title || 'Pilo') + '.' + String(p.format))
  }
  async function forget() {
    await api('/actions/' + item.id, 'DELETE')
    fire()
    show(null)
    notify('已移除本机操作记录')
  }
  return (
    <Dialog
      title={pending ? '确认操作' : item.label}
      className="action-detail"
      footer={
        <>
          {pending ? (
            <>
              <Action className="ghost" run={() => act('reject')}>
                拒绝
              </Action>
              <div className="stretch" />
              <button className="secondary" onClick={() => show(null)}>
                稍后再说
              </button>
              <Action run={() => act('approve')}>
                {item.kind === 'weixin_reply' ? '确认发送到微信' : '确认执行'}
              </Action>
            </>
          ) : (
            <>
              <button
                className="danger-link"
                disabled={item.state === 'running'}
                onClick={() =>
                  confirm(
                    '移除本机操作记录？',
                    '只移除预览和回执。已执行的外部操作不会自动撤销。',
                    forget,
                    '移除',
                  )
                }
              >
                <Trash2 />
                移除记录
              </button>
              <div className="stretch" />
              {done && r.undo && (
                <button
                  className="secondary"
                  onClick={() =>
                    confirm('撤销本次修改？', '将核对最新版本，内容变化后不会继续撤销。', undo, '确认撤销')
                  }
                >
                  <Undo2 />
                  撤销
                </button>
              )}
              <button className="primary" onClick={() => show(null)}>
                完成
              </button>
            </>
          )}
        </>
      }
    >
      <div className="action-title">
        <span className="line-icon">
          {done ? <CheckCircle2 /> : pending ? <ShieldCheck /> : <History />}
        </span>
        <div>
          <h3>{pending ? item.label : stages[item.state]}</h3>
          <p className={'caption ' + stateTone(item.state)}>
            {pending
              ? '本次确认有效至 ' + dateLabel(item.expires)
              : item.state === 'undone'
                ? '已确认撤销'
                : r.summary || dateLabel(item.created)}
          </p>
        </div>
      </div>
      <div className="preview-fields">
        {Object.entries(p)
          .filter(([k, v]) => v !== null && v !== '' && !(k === 'minutes' && item.kind !== 'calendar'))
          .map(([k, v]) => (
            <div key={k}>
              <span>
                {k === 'ref' && item.kind === 'github'
                  ? '版本'
                  : k === 'before' && item.kind === 'calendar_move'
                    ? '原日程'
                    : fields[k] || k}
              </span>
              <pre>{displayKey(k, v)}</pre>
            </div>
          ))}
      </div>
      {pending && (
        <p className="caption">
          {item.kind === 'search'
            ? '将把以上搜索词发送至 Brave Search，不附带本机对话。'
            : item.kind === 'github'
              ? '将向 GitHub 请求上述公开资料，不使用你的浏览器登录信息。'
              : item.kind === 'weixin_reply'
                ? '确认会将这段文字发送到上方微信账号的当前会话。此操作无法在 Pilo 中撤回。'
                : item.kind.startsWith('calendar_')
                  ? '确认后会修改系统日历。请核对日历、标题和时间。'
                  : item.kind === 'front'
                    ? '确认后，请在 3 秒内切到目标应用。'
                    : item.kind === 'mail'
                      ? '确认后只读取当前选中的一封邮件。发件人与正文会留在本机操作记录，可随时移除。'
                      : item.kind === 'app'
                        ? '确认后，系统将打开所选应用。'
                        : item.kind === 'shortcut'
                          ? '快捷指令可能更改文件或账户。请在快捷指令应用里核对其全部步骤，无法在这里撤销。'
                          : item.kind.startsWith('plan_')
                            ? '确认后会修改当前连接的 PlanPilot 账号。' +
                              (item.kind === 'plan_note'
                                ? '保存的笔记请在 PlanPilot 中管理。'
                                : '如果任务版本发生变化，操作会停止。')
                            : item.kind === 'web'
                              ? '确认后由这台 Mac 访问该网页，不附带浏览器账户或聊天内容。'
                              : item.kind === 'mcp'
                                ? '参数将交给这个本机 MCP 服务。服务可能执行外部操作，无法保证撤销。'
                                : '只会生成本机文件或文字草稿，不会发布、发送或修改系统日历。'}
        </p>
      )}
      {done && r.size && item.kind !== 'wechat' && (
        <Action className="secondary" run={download}>
          <Download />
          下载 {String(p.format).toUpperCase()} 文件
        </Action>
      )}
      {done && item.kind === 'wechat' && (
        <Action
          className="secondary"
          run={async () => {
            await navigator.clipboard.writeText(String(p.text))
            notify('已复制，请在微信里检查后发送')
          }}
        >
          <Clipboard />
          复制到剪贴板
        </Action>
      )}
      {done && <Sources result={r} />}
      {done && r.text && (
        <>
          <div className="inline-alert">
            <strong>{r.name}</strong>
            <p className="linebreak">{r.text.slice(0, 1000)}</p>
            {r.text.length > 1000 && <small>已展示前 1,000 个字</small>}
          </div>
          <button
            className="secondary"
            onClick={() =>
              newChat(
                false,
                item.kind === 'github'
                  ? '请评估这份 GitHub 项目资料。区分已核对和未验证的内容，说明怎么复用、哪些部分不建议采用。'
                  : item.kind === 'mail'
                    ? '请帮我整理这封邮件中的请求、截止时间和一份回复草稿。不要发送。'
                    : '请梳理这份资料的重点，并指出哪些信息还不确定。',
                '专注',
                [{ name: r.name || item.label, text: r.text! + (r.url ? '\n来源：' + r.url : '') }],
              )
            }
          >
            <Sparkles />
            带入新对话
          </button>
        </>
      )}
    </Dialog>
  )
}
export function ActionEditor({ kind, data = {} }: { kind: string; data?: Record<string, unknown> }) {
  const { show, notify } = usePilo()
  const [card, set] = useState<Card | undefined>(data.card as Card | undefined)
  const [title, name] = useState(String(data.title || '')),
    [text, change] = useState(String(data.text || '')),
    [to, email] = useState('')
  const [date, day] = useState(String(data.date || localDate())),
    [start, time] = useState(
      localTime(data.start ? new Date(String(data.start)) : new Date(Date.now() + 3600000)),
    ),
    [minutes, duration] = useState('30')
  const [format, type] = useState(String(data.format || 'Word')),
    [url, address] = useState(String(data.url || '')),
    [priority, prio] = useState('中'),
    [done, toggle] = useState(Boolean(data.done))
  const [mcp, servers] = useState<Mcp[]>([]),
    [tool, choose] = useState(''),
    [args, params] = useState('{}'),
    [error, setError] = useState('')
  const [goal, setGoal] = useState(String(data.goalId || '')),
    [goals, setGoals] = useState<{ id: string; title: string }[]>([])
  const selected = mcp.find((t) => t.name === tool)
  useEffect(() => {
    if (card) return
    if (kind === 'mcp')
      api<Mcp[]>('/mcp/tools')
        .then((x) => {
          servers(x)
          choose(x[0]?.name || '')
        })
        .catch((e) => setError(errorText(e)))
    if (kind === 'plan_add' || kind === 'plan_note')
      api<typeof goals>('/plan/goals')
        .then(setGoals)
        .catch((e) => notify(errorText(e)))
  }, [kind])
  async function preview() {
    let payload: Record<string, unknown> = { title: title || names[kind], text }
    if (kind === 'web') payload = { url }
    if (kind === 'document') payload.format = ext[format]
    if (kind === 'calendar') {
      payload.start = new Date(start).toISOString()
      payload.minutes = +minutes
      payload.text = text || title
    }
    if (kind === 'email') payload.to = to
    if (kind === 'plan_add')
      payload = {
        title,
        date,
        goalId: goal,
        priority: ({ 低: 'low', 中: 'medium', 高: 'high' } as Record<string, string>)[priority],
      }
    if (kind === 'plan_note') payload = { title, content: text, goalId: goal }
    if (kind === 'plan_update')
      payload = { id: data.id, date: data.date, version: data.version, done, new_date: date }
    if (kind === 'mcp') {
      let input
      try {
        input = JSON.parse(args)
      } catch {
        throw new Error('参数需要使用有效的 JSON 格式')
      }
      payload = { name: tool, arguments: input }
    }
    const result = await post<Card>('/actions', {
      kind,
      payload,
      request_id: crypto.randomUUID().replaceAll('-', ''),
    })
    set(result)
    fire()
  }
  if (card)
    return (
      <ActionDetail
        item={card}
        update={(value) => {
          set(value)
          fire()
        }}
      />
    )
  const ok =
    kind === 'web'
      ? url.startsWith('https://')
      : kind === 'mcp'
        ? tool
        : kind === 'plan_update'
          ? !!date && (date !== data.date || done !== data.done)
          : kind === 'plan_add'
            ? title.trim() && date
            : kind === 'calendar'
              ? title.trim() && start
              : kind === 'wechat'
                ? text.trim()
                : title.trim() && text.trim()
  return (
    <Dialog
      title={names[kind]}
      footer={
        <>
          <button className="ghost" onClick={() => show(null)}>
            取消
          </button>
          <Action run={preview} disabled={!ok}>
            预览操作
            <ArrowRight />
          </Action>
        </>
      }
    >
      {kind === 'web' ? (
        <>
          <Field label="公开网页" hint="只读取 HTTPS 页面中的可见文字，不执行脚本或自动登录。">
            <input
              data-focus
              value={url}
              onChange={(e) => address(e.target.value)}
              placeholder="https://…"
              type="url"
            />
          </Field>
        </>
      ) : kind === 'mcp' ? (
        <>
          {error ? (
            <div className="inline-alert">{error}</div>
          ) : !mcp.length ? (
            <p>尚未找到允许调用的工具。</p>
          ) : (
            <>
              <Field label="已允许的工具">
                <Select label="工具名称" values={mcp.map((t) => t.name)} value={tool} onChange={choose} />
              </Field>
              <p className="caption">{selected?.description}</p>
              <details>
                <summary>参数格式</summary>
                <pre className="file-text">{JSON.stringify(selected?.schema, null, 2)}</pre>
              </details>
              <Field label="调用参数 · JSON">
                <textarea rows={6} value={args} onChange={(e) => params(e.target.value)} />
              </Field>
            </>
          )}
        </>
      ) : (
        <>
          {kind === 'document' && (
            <Field label="文件格式">
              <Select label="文件格式" value={format} values={Object.keys(ext)} onChange={type} />
            </Field>
          )}
          {kind === 'email' && (
            <Field label="收件人（可选）">
              <input
                value={to}
                type="email"
                onChange={(e) => email(e.target.value)}
                placeholder="name@example.com"
              />
            </Field>
          )}
          {kind !== 'wechat' && kind !== 'plan_update' && (
            <Field label={kind === 'email' ? '邮件主题' : kind === 'document' ? '文件标题' : '标题'}>
              <input
                data-focus
                maxLength={120}
                value={title}
                placeholder="给它起个名字"
                onChange={(e) => name(e.target.value)}
              />
            </Field>
          )}
          {kind === 'plan_update' && (
            <>
              <div className="inline-alert">
                <strong>{title}</strong>
                <p>
                  {String(data.goalTitle)} · 第 {String(data.version)} 版
                </p>
              </div>
              <Switch label="标记完成" checked={done} onChange={toggle} />
            </>
          )}
          {kind === 'calendar' && (
            <div className="form-cols">
              <Field label="开始">
                <input type="datetime-local" value={start} onChange={(e) => time(e.target.value)} />
              </Field>
              <Field label="时长（分钟）">
                <Select
                  label="时长"
                  value={minutes}
                  values={['15', '30', '45', '60', '90', '120', '180']}
                  onChange={duration}
                />
              </Field>
            </div>
          )}
          {['plan_add', 'plan_update'].includes(kind) && (
            <Field label="安排日期">
              <input type="date" value={date} onChange={(e) => day(e.target.value)} />
            </Field>
          )}
          {kind === 'plan_add' && (
            <Field label="优先级">
              <Segments label="优先级" value={priority} choices={['低', '中', '高']} onChange={prio} />
            </Field>
          )}
          {['plan_add', 'plan_note'].includes(kind) && goals.length > 0 && (
            <Field label="关联项目">
              <span className="select-wrap">
                <select value={goal} onChange={(e) => setGoal(e.target.value)}>
                  <option value="">默认位置</option>
                  {goals.map((g) => (
                    <option key={g.id} value={g.id}>
                      {g.title}
                    </option>
                  ))}
                </select>
                <ChevronDown />
              </span>
            </Field>
          )}
          {!['plan_add', 'plan_update'].includes(kind) && (
            <Field
              label={kind === 'calendar' ? '说明（可选）' : '正文'}
              hint={
                kind === 'document'
                  ? '使用 # 开头的标题分段。Excel 支持制表符和 Markdown 表格。'
                  : undefined
              }
            >
              <textarea
                rows={6}
                maxLength={30000}
                placeholder="粘贴或输入正文…"
                value={text}
                onChange={(e) => change(e.target.value)}
              />
            </Field>
          )}
          {['email', 'wechat'].includes(kind) && (
            <p className="caption">这里只会生成草稿。你可以检查后再自行发送。</p>
          )}
        </>
      )}
    </Dialog>
  )
}

export default function Tools() {
  const { cfg, show, notify, handoff } = usePilo()
  const [tab, pick] = useState(
      handoff
        ? ['搜索', 'GitHub'].includes(handoff.section)
          ? '网络'
          : ['我的 Mac', '微信'].includes(handoff.section)
            ? handoff.section
            : 'PlanPilot'
        : '常用工具',
    ),
    [caps, set] = useState<ToolStatus>(),
    [records, list] = useState<Card[]>([]),
    [log, setLog] = useState<EventRow[]>([])
  const load = useCallback(async () => {
    try {
      const [c, a, l] = await Promise.all([
        api<ToolStatus>('/tools'),
        api<Card[]>('/actions'),
        api<EventRow[]>('/activity'),
      ])
      set(c)
      list(a)
      setLog(l)
    } catch (e) {
      notify(errorText(e))
    }
  }, [])
  useEffect(() => {
    load()
    window.addEventListener('pilo-activity', load)
    return () => window.removeEventListener('pilo-activity', load)
  }, [load, tab])
  const pending = records.filter((a) => a.state === 'pending')
  function open(item: Card) {
    show({ type: 'action', kind: item.kind, data: { card: item } })
  }
  return (
    <div>
      <PageHeader title="工具" description="你来选资料、看预览。每项操作都有记录可查。">
        <button className="secondary" onClick={() => show({ type: 'settings', tab: '隐私' })}>
          <Settings2 />
          工具权限
        </button>
      </PageHeader>
      <div className="tab-row">
        {['常用工具', 'PlanPilot', '我的 Mac', '网络', '微信', '操作记录', '活动'].map((v) => (
          <button
            key={v}
            className={v === tab ? 'selected' : ''}
            aria-pressed={v === tab}
            onClick={() => pick(v)}
          >
            {v}
            {v === '操作记录' && !!pending.length && <small>{pending.length} 待确认</small>}
          </button>
        ))}
      </div>
      {tab === '常用工具' && (
        <>
          {!cfg.allow_tools && (
            <div className="inline-alert">工具已关闭。可以到「工具权限」里重新开启。</div>
          )}
          <div className="tool-grid">
            {catalog.map(([kind, title, desc, Icon]) => (
              <button key={kind} disabled={!cfg.allow_tools} onClick={() => show({ type: 'action', kind })}>
                <span className="line-icon">
                  <Icon />
                </span>
                <div>
                  <h3>{title}</h3>
                  <p>{kind === 'mcp' && !caps?.mcp ? '待配置 · 仅限本机服务' : desc}</p>
                </div>
                <ChevronRight />
              </button>
            ))}
          </div>
          <section className="section">
            <div className="section-head">
              <h2>连接与设备</h2>
            </div>
            <div className="sheet connections">
              <button onClick={() => pick('网络')}>
                <Globe />
                <strong>网络资料</strong>
                <span>网页搜索与 GitHub</span>
                <ChevronRight />
              </button>
              <button onClick={() => pick('微信')}>
                <MessageCircle />
                <strong>微信收件箱</strong>
                <span>仅限扫码本人</span>
                <ChevronRight />
              </button>
              <button onClick={() => pick('我的 Mac')}>
                <Laptop />
                <strong>我的 Mac</strong>
                <span>应用、日历与邮件</span>
                <ChevronRight />
              </button>
              <button onClick={() => pick('PlanPilot')}>
                <ListTodo />
                <strong>PlanPilot</strong>
                <span>{caps?.plan ? '已连接' : '未连接'}</span>
                <ChevronRight />
              </button>
              <button onClick={() => show({ type: 'settings', tab: '声音' })}>
                <Mic />
                <strong>本机语音转写</strong>
                <span>{caps?.asr ? '可用' : '待配置'}</span>
                <ChevronRight />
              </button>
              <button onClick={() => show({ type: 'settings', tab: '设备' })}>
                <ScanText />
                <strong>图片与屏幕文字</strong>
                <span>{caps?.vision ? '可用' : '待安装'}</span>
                <ChevronRight />
              </button>
              <button onClick={() => show({ type: 'settings', tab: '设备' })}>
                <Smartphone />
                <strong>手机与桌面伙伴</strong>
                <span>管理设备</span>
                <ChevronRight />
              </button>
            </div>
          </section>
          <p className="caption tools-note">
            <ShieldCheck />
            工具不会因为模型的一段回复自动执行。预览 15 分钟后失效。
          </p>
        </>
      )}
      {tab === 'PlanPilot' && <PlanPanel />}
      {tab === '我的 Mac' && <MyMac />}
      {tab === '网络' &&
        (cfg.allow_tools ? (
          <Research available={!!caps?.search} />
        ) : (
          <p>本机工具已关闭，请从「工具权限」开启。</p>
        ))}
      {tab === '微信' && <Weixin />}
      {tab === '操作记录' &&
        (records.length ? (
          <div className="sheet action-list">
            {records.map((a) => (
              <button key={a.id} onClick={() => open(a)}>
                <span className="line-icon">
                  {a.state === 'done' ? <CheckCircle2 /> : a.state === 'pending' ? <Clock3 /> : <History />}
                </span>
                <div>
                  <h3>{a.label}</h3>
                  <p>
                    {String(
                      a.payload.title ||
                        a.payload.name ||
                        a.payload.url ||
                        a.result.summary ||
                        dateLabel(a.created),
                    )}
                  </p>
                </div>
                <small className={stateTone(a.state)}>{stages[a.state]}</small>
                <ChevronRight />
              </button>
            ))}
          </div>
        ) : (
          <Empty
            avatar="checking"
            title="还没有工具操作"
            description="预览、确认、拒绝和回执都会留在这里。"
          />
        ))}
      {tab === '活动' &&
        (log.length ? (
          <div className="sheet activity-log">
            {log.map((e) => (
              <div key={e.id}>
                <small>{dateLabel(e.at)}</small>
                <strong>{e.kind}</strong>
                <span>{e.summary}</span>
              </div>
            ))}
          </div>
        ) : (
          <Empty
            avatar="sitting"
            title="还没有活动"
            description="这里会记录已确认的记忆、目标进展、反馈和工具操作。"
          />
        ))}
    </div>
  )
}
