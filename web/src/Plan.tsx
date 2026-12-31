import Workload from './Workload'
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  ArrowRight,
  ArrowUpRight,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Circle,
  FilePlus,
  Link2,
  Link2Off,
  ListTodo,
  Plus,
  RefreshCw,
  RotateCcw,
  Search,
  Sparkles,
} from 'lucide-react'
import { usePilo } from './context'
import { Action, Field, IconButton, Segments, Switch } from './ui'
import { api, post, localDate, errorText } from './net'

type PlanStatus = { enabled: boolean; connected: boolean; name?: string; address: string }
export type Task = {
  id: string
  title: string
  done: boolean
  status: string
  date: string
  version: number
  goalId: string
  goalTitle: string
  estimatedMinutes: number
  actualMinutes: number | null
  priority: string
}
type Source = { id: string; title: string; snippet: string; citation: string; source_url?: string }
type Approval = {
  id: string
  status: string
  change_hash: string
  change_set_version: number
  policy_decision: { risk?: string; outcome?: string; reasons?: string[] }
  change_set: Record<string, unknown>
  review_snapshot: Record<string, unknown>
}
type Run = {
  id: string
  request: string
  status: string
  state_version: number
  steps: { id: string; tool_name: string; status: string; rationale: string }[]
  approvals: Approval[]
  result: unknown
  error: unknown
  events: { id: string; summary: string }[]
  created_at: string
}
const statuses: Record<string, string> = {
  pending: '待确认',
  running: '执行中',
  queued: '排队中',
  completed: '已完成',
  succeeded: '已完成',
  failed: '失败',
  waiting_approval: '等待审批',
  awaiting_approval: '等待审批',
  rejected: '已拒绝',
  cancelled: '已取消',
  rolled_back: '已撤销',
  undone: '已撤销',
  paused: '已暂停',
  approved: '已确认',
  blocked: '受限',
}
const label = (k: string) => statuses[k] || k
export function PlanTasks({ short = false }: { short?: boolean }) {
  const { show, newChat, cfg } = usePilo()
  const [day, setDay] = useState(localDate()),
    [data, set] = useState<Task[]>(),
    [error, fail] = useState('')
  const load = useCallback(async () => {
    fail('')
    try {
      set(await api<Task[]>('/plan/tasks?date=' + day))
    } catch (e) {
      fail(errorText(e))
      set(undefined)
    }
  }, [day])
  useEffect(() => {
    if (day) load()
  }, [load, day])
  const left = data?.filter((t) => !t.done) || []
  const text =
    data
      ?.map(
        (t) =>
          '[' +
          (t.done ? '已完成' : '待办') +
          '] ' +
          t.title +
          ' · ' +
          t.goalTitle +
          ' · ' +
          t.date +
          ' · 预计 ' +
          t.estimatedMinutes +
          ' 分钟',
      )
      .join('\n') || ''
  return (
    <div>
      <div className="plan-task-bar">
        {!short && (
          <input type="date" aria-label="任务日期" value={day} onChange={(e) => setDay(e.target.value)} />
        )}
        {data && (
          <span>
            {data.length} 项 · {left.length} 项未完成
          </span>
        )}
        <div className="stretch" />
        <IconButton label="刷新任务" icon={RefreshCw} onClick={load} />
        <button
          className="secondary"
          disabled={!cfg.allow_tools || !day}
          onClick={() => show({ type: 'action', kind: 'plan_add', data: { date: day } })}
        >
          <Plus />
          添加任务
        </button>
      </div>
      {error ? (
        <div className="inline-alert">{error}</div>
      ) : !data ? (
        <p className="caption">正在读取 PlanPilot…</p>
      ) : data.length === 0 ? (
        <div className="quiet-row">
          <span className="line-icon">
            <ListTodo />
          </span>
          <p>所选日期没有任务。</p>
        </div>
      ) : (
        <>
          <div className="sheet plan-tasks">
            {data.map((t) => (
              <button
                key={t.id}
                className="plan-task"
                onClick={() => show({ type: 'action', kind: 'plan_update', data: { ...t } })}
                disabled={!cfg.allow_tools}
              >
                {t.done ? <CheckCircle2 className="success" /> : <Circle />}
                <div>
                  <strong>{t.title}</strong>
                  <p>
                    {t.goalTitle} · {t.estimatedMinutes} 分钟 · {t.done ? '已完成' : '待办'}
                  </p>
                </div>
                <ChevronRight />
              </button>
            ))}
          </div>
          <button
            className="text-btn plan-handoff"
            onClick={() =>
              newChat(false, '结合我选中的任务，帮我分析一下今天怎么安排。', '专注', [
                { name: 'PlanPilot · ' + day, text },
              ])
            }
          >
            <Sparkles />
            带到对话里整理
            <ArrowRight />
          </button>
        </>
      )}
    </div>
  )
}
export function PlanToday() {
  const [ready, set] = useState(false)
  useEffect(() => {
    api<PlanStatus>('/plan/status')
      .then((r) => set(r.connected))
      .catch(() => {})
  }, [])
  return ready ? (
    <section className="section">
      <div className="section-head">
        <h2>
          <ListTodo />
          PlanPilot 任务
        </h2>
      </div>
      <PlanTasks short />
    </section>
  ) : null
}
function Knowledge() {
  const { newChat, show } = usePilo()
  const [q, query] = useState(''),
    [items, set] = useState<Source[]>()
  async function search() {
    set(await api<Source[]>('/plan/search?q=' + encodeURIComponent(q)))
  }
  return (
    <>
      <div className="tool-search">
        <label className="search-box">
          <Search />
          <input value={q} placeholder="在 PlanPilot 中查资料" onChange={(e) => query(e.target.value)} />
        </label>
        <Action disabled={!q.trim()} run={search}>
          搜索
        </Action>
        <button className="secondary" onClick={() => show({ type: 'action', kind: 'plan_note' })}>
          <FilePlus />
          新建笔记
        </button>
      </div>
      {items?.length === 0 && <p className="caption">没有找到匹配的资料。</p>}
      {items?.map((s, i) => (
        <div className="knowledge-row" key={s.id + i}>
          <h3>{s.title}</h3>
          <p>{s.snippet}</p>
          <small>{s.citation}</small>
          <button
            className="text-btn"
            onClick={() =>
              newChat(false, '请根据这段资料整理重点，标明引用。', '专注', [
                { name: s.title, text: s.snippet + '\n来源：' + s.citation },
              ])
            }
          >
            引用到对话
            <ArrowUpRight />
          </button>
        </div>
      ))}
    </>
  )
}
function Runs({ initial }: { initial: string }) {
  const { confirm, notify, handoff } = usePilo()
  const [text, change] = useState(initial || handoff?.text || ''),
    [run, set] = useState<Run>(),
    [runs, list] = useState<Run[]>([]),
    [high, acceptHigh] = useState(false)
  const [investigate, toggle] = useState(false),
    [stopAuto, stop] = useState(false)
  const selected = useRef('')
  const load = async (id: string) => {
    selected.current = id
    const data = await api<Run>('/plan/runs/' + id)
    if (selected.current === id) set(data)
  }
  useEffect(() => {
    api<Run[]>('/plan/runs')
      .then(list)
      .catch((e) => notify(errorText(e)))
  }, [])
  useEffect(() => {
    acceptHigh(false)
    stop(false)
  }, [run?.id, run?.state_version])
  useEffect(() => {
    if (!run || stopAuto || !['running', 'queued', 'approved'].includes(run.status)) return
    const t = setInterval(
      () =>
        load(run.id).catch((e) => {
          stop(true)
          notify(errorText(e))
        }),
      3000,
    )
    return () => clearInterval(t)
  }, [run?.id, run?.status, stopAuto])
  async function start() {
    const data = await post<Run>('/plan/runs', {
      request: text,
      mode: investigate ? 'investigation' : 'action',
    })
    selected.current = data.id
    set(data)
    list([data, ...runs].slice(0, 12))
    change('')
  }
  async function review(a: Approval, accept: boolean) {
    if (!run) return
    const current = await post<Run>('/plan/runs/' + run.id + '/review?accept=' + accept, {
      approval_id: a.id,
      change_hash: a.change_hash,
      change_set_version: a.change_set_version,
      run_state_version: run.state_version,
      high_risk_confirmed: high,
    })
    set(current)
    acceptHigh(false)
  }
  return (
    <div className="plan-runs">
      <Field
        label="把这件事交给 PlanPilot 预览"
        hint="只提交下面的请求。执行和撤销由 PlanPilot 管理，需启动其后台处理服务。"
      >
        <textarea
          placeholder="例如，明天上午的汇报提前到今天准备，先看看时间能否放下。"
          rows={3}
          value={text}
          maxLength={2000}
          onChange={(e) => change(e.target.value)}
        />
      </Field>
      <div className="setting-row">
        <Switch label="只发起调查" checked={investigate} onChange={toggle} />
        <Action run={start} disabled={text.trim().length < 2}>
          提交预览
          <ArrowRight />
        </Action>
      </div>
      {!!runs.length && (
        <span className="select-wrap">
          <select
            aria-label="已有的预览"
            value={run?.id || ''}
            onChange={(e) => {
              if (e.target.value) load(e.target.value).catch((err) => notify(errorText(err)))
            }}
          >
            <option value="">选择已有记录</option>
            {runs.map((r) => (
              <option value={r.id} key={r.id}>
                {r.request.slice(0, 45)}
              </option>
            ))}
          </select>
          <ChevronDown />
        </span>
      )}
      {run && (
        <div className="run-detail">
          <div className="section-head">
            <h3>{label(run.status)}</h3>
            <Action className="secondary" run={() => load(run.id)}>
              <RefreshCw />
              刷新进度
            </Action>
          </div>
          <p className="support">{run.request}</p>
          {run.status === 'queued' && (
            <p className="caption">等待 PlanPilot 后台处理。长时间没有变化时，请检查其任务队列。</p>
          )}
          {run.steps.map((s, i) => (
            <p key={s.id} className="caption">
              {i + 1}. {s.rationale || s.tool_name} · {label(s.status)}
            </p>
          ))}
          {run.approvals.map((a) => (
            <div key={a.id} className="approval-item">
              <h3>
                变更预览 · 第 {a.change_set_version} 版 · {label(a.status)}
              </h3>
              <pre>{JSON.stringify(a.change_set, null, 2)}</pre>
              {!!a.policy_decision?.reasons?.length && (
                <p className="caption">{a.policy_decision.reasons.join(' · ')}</p>
              )}
              {a.status === 'pending' && (
                <>
                  {a.policy_decision?.risk === 'high' && (
                    <Switch label="我已核对高风险变更" checked={high} onChange={acceptHigh} />
                  )}
                  <div className="actions">
                    <Action className="secondary" run={() => review(a, false)}>
                      拒绝
                    </Action>
                    <Action
                      disabled={
                        a.policy_decision?.outcome === 'deny' ||
                        (a.policy_decision?.risk === 'high' && !high)
                      }
                      run={() => review(a, true)}
                    >
                      确认这份变更
                    </Action>
                  </div>
                </>
              )}
            </div>
          ))}
          {!!run.result && (
            <details open>
              <summary>PlanPilot 回执</summary>
              <pre>{JSON.stringify(run.result, null, 2)}</pre>
            </details>
          )}
          {!!run.error && (
            <div className="inline-alert">
              {typeof run.error === 'string' ? run.error : 'PlanPilot 没能完成此请求，请核对结果。'}
            </div>
          )}
          {['completed', 'succeeded'].includes(run.status) &&
            run.approvals.some((a) => a.status === 'approved') && (
              <button
                className="secondary"
                onClick={() =>
                  confirm(
                    '向 PlanPilot 提交撤销？',
                    'PlanPilot 会检查原操作是否仍可撤销。',
                    async () => set(await post<Run>('/plan/runs/' + run.id + '/undo')),
                    '提交撤销',
                  )
                }
              >
                <RotateCcw />
                请求撤销
              </button>
            )}
        </div>
      )}
    </div>
  )
}
export default function PlanPanel() {
  const { cfg, save, notify, handoff } = usePilo(),
    [status, set] = useState<PlanStatus>(),
    [tab, change] = useState(handoff?.section || '任务')
  const [proposal, write] = useState('')
  const [user, setUser] = useState(''),
    [password, setPassword] = useState('')
  const load = useCallback(
    () =>
      api<PlanStatus>('/plan/status')
        .then(set)
        .catch((e) => notify(errorText(e))),
    [],
  )
  useEffect(() => {
    load()
  }, [cfg.allow_plan])
  async function login() {
    try {
      await post('/plan/login', { identifier: user, password })
      await load()
      notify('已连接本机 PlanPilot')
    } finally {
      setPassword('')
    }
  }
  async function disconnect() {
    await post('/plan/logout')
    await save({ allow_plan: false })
    await load()
    setUser('')
  }
  return (
    <div className="plan-panel">
      <div className="setting-row">
        <div>
          <h3>PlanPilot</h3>
          <p>
            {status?.address} {status?.connected ? ' · ' + status.name : ''}
          </p>
        </div>
        {status?.connected ? (
          <Action className="secondary" run={disconnect}>
            <Link2Off />
            断开
          </Action>
        ) : (
          <Switch
            label="允许连接"
            checked={cfg.allow_plan}
            onChange={(allow_plan) => save({ allow_plan })}
          />
        )}
      </div>
      {!cfg.allow_plan && (
        <div className="plan-intro">
          <PiloIntro />
          <div>
            <h3>把手上的工作接过来</h3>
            <p>读取当天任务、搜索项目资料，或先看一份改期预览。原始任务和笔记继续由 PlanPilot 管理。</p>
            <p>
              你可以选取资料带入对话，或直接询问近期工作量。开启后使用本机账号登录，口令不写入本机数据库。
            </p>
          </div>
        </div>
      )}
      {cfg.allow_plan && !status?.connected && (
        <div className="plan-login">
          <p className="caption">请先启动 PlanPilot 后端。登录会话仅在本次 Pilo 服务运行期间有效。</p>
          <Field label="PlanPilot 账号">
            <input
              value={user}
              autoComplete="username"
              placeholder="用户名或邮箱"
              onChange={(e) => setUser(e.target.value)}
            />
          </Field>
          <Field label="密码">
            <input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
          <Action disabled={!user.trim() || !password} run={login}>
            <Link2 />
            连接 PlanPilot
          </Action>
        </div>
      )}
      {status?.connected && (
        <>
          <Segments
            label="PlanPilot 功能"
            choices={['任务', '工作量', '资料', '操作预览']}
            value={tab}
            onChange={change}
          />
          {tab === '任务' ? (
            <PlanTasks />
          ) : tab === '工作量' ? (
            <Workload
              preview={(v) => {
                write(v)
                change('操作预览')
              }}
            />
          ) : tab === '资料' ? (
            <Knowledge />
          ) : (
            <Runs initial={proposal} />
          )}
        </>
      )}
    </div>
  )
}
function PiloIntro() {
  return <img className="plan-art" src="/art/pilo-working.webp" alt="正在工作的 Pilo" />
}
