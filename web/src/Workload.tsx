import { useEffect, useState } from 'react'
import {
  ArrowUpRight,
  CalendarDays,
  ChevronRight,
  Clock3,
  FileText,
  MoveRight,
  RefreshCw,
} from 'lucide-react'
import { usePilo } from './context'
import { Action, Field } from './ui'
import { api, errorText, localDate } from './net'
import type { Task } from './Plan'

type Project = {
  goal_id: string
  title: string
  deadline: string
  total_tasks: number
  completed_tasks: number
  debt_count: number
  streak_days: number
  estimated_completion_date: string
}
type ProjectDetail = {
  project: { id: string; title: string; description: string; deadline: string; daily_hours: number }
  progress: Project
  tasks: { id: string; title: string; date: string; status: string }[]
}
type LoadData = {
  date: string
  start: string
  week_start: string
  budget: number
  rest: number
  non_task_minutes: number
  remaining: number | null
  days: { date: string; pending: number; minutes: number; unestimated: number }[]
  overdue: number
  queue: Task[]
  history: Task[]
  done: number
  total: number
  projects: Project[]
  workdays: number
  median_workday: number | null
  estimates: { project: string; samples: number; percent: number; confidence: string; examples: Task[] }[]
  hours: {
    work_date: string
    start_time: string
    end_time: string
    duration_minutes: number
    ends_next_day: boolean
  }[]
  blocks: { label: string; startHour: number; durationMinutes: number; progress: number }[]
  overview: string
  weekly: string
}
const duration = (v: number) =>
  v >= 60 ? Math.floor(v / 60) + ' 小时' + (v % 60 ? ' ' + (v % 60) + ' 分钟' : '') : v + ' 分钟'
const niceDay = (day: string) => new Date(day + 'T12:00').toLocaleDateString('zh-CN', { weekday: 'short' })
const clock = (h: number) =>
  String(Math.floor(h)).padStart(2, '0') + ':' + String(Math.round((h % 1) * 60)).padStart(2, '0')
function ProjectRow({ p }: { p: Project }) {
  const [detail, set] = useState<ProjectDetail>(),
    [open, toggle] = useState(false)
  const { newChat, show, cfg } = usePilo()
  async function select() {
    if (!detail) set(await api<ProjectDetail>('/plan/goals/' + encodeURIComponent(p.goal_id)))
    toggle(!open)
  }
  return (
    <div className="project-item">
      <Action className="project-open" run={select}>
        <span>
          <strong>{p.title}</strong>
          <small>
            {p.deadline ? p.deadline + ' 截止' : '未定截止日'} · {p.debt_count} 项积压
          </small>
        </span>
        <span>
          {p.completed_tasks} / {p.total_tasks} 项
        </span>
        <ChevronRight className={open ? 'down' : ''} />
      </Action>
      {open && detail && (
        <div className="project-details">
          {detail.project.description && <p>{detail.project.description}</p>}
          <p className="caption">
            每天计划 {detail.project.daily_hours} 小时 · 连续 {p.streak_days} 天
            {p.estimated_completion_date ? ' · 预计 ' + p.estimated_completion_date + ' 完成' : ''}
          </p>
          {detail.tasks.length > 0 && (
            <details>
              <summary>展开项目任务 · {detail.tasks.length} 项</summary>
              {detail.tasks.map((t) => (
                <p key={t.id}>
                  {t.date}　{t.title}
                </p>
              ))}
            </details>
          )}
          <div className="actions">
            <button
              className="text-btn"
              onClick={() =>
                newChat(false, '根据选中的项目记录，帮我理清阻碍和接下来的两步。', '专注', [
                  {
                    name: p.title.slice(0, 220),
                    text: [
                      p.title,
                      detail.project.description,
                      '截止日 ' + p.deadline,
                      '已完成 ' + p.completed_tasks + ' 项，共 ' + p.total_tasks + ' 项',
                      ...detail.tasks.map((t) => t.date + ' ' + t.title + ' ' + t.status),
                    ]
                      .filter(Boolean)
                      .join('\n')
                      .slice(0, 12000),
                  },
                ])
              }
            >
              带到对话
              <ArrowUpRight />
            </button>
            {cfg.allow_tools && (
              <button
                className="text-btn"
                onClick={() =>
                  show({
                    type: 'action',
                    kind: 'plan_note',
                    data: { goalId: p.goal_id, title: p.title.slice(0, 80) + ' · 项目记录' },
                  })
                }
              >
                写一条项目记录
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
export default function Workload({ preview }: { preview: (request: string) => void }) {
  const { cfg, save, notify, show, newChat } = usePilo()
  const [day, date] = useState(localDate()),
    [budget, limit] = useState(String(cfg.plan_budget || '')),
    [rest, reserve] = useState(String(cfg.plan_rest || ''))
  const [data, set] = useState<LoadData>(),
    [error, fail] = useState(''),
    [refresh, bump] = useState(0)
  const valid =
    !!day &&
    +budget >= 0 &&
    +budget <= 1440 &&
    +rest >= 0 &&
    +rest <= Math.min(+budget, 720) &&
    Number.isInteger(+budget) &&
    Number.isInteger(+rest)
  useEffect(() => {
    if (!valid) return
    const c = new AbortController()
    fail('')
    const id = setTimeout(
      () =>
        api<LoadData>(
          '/plan/workload?day=' + day + '&budget=' + Number(budget) + '&rest=' + Number(rest),
          'GET',
          undefined,
          c.signal,
        )
          .then(set)
          .catch((e) => {
            if (!c.signal.aborted) {
              set(undefined)
              fail(errorText(e))
            }
          }),
      250,
    )
    return () => {
      clearTimeout(id)
      c.abort()
    }
  }, [day, budget, rest, refresh, valid])
  const current =
    data && data.date === day && data.budget === +budget && data.rest === +rest && valid ? data : undefined
  const maximum = Math.max(60, ...(current?.days.map((d) => d.minutes) || []))
  return (
    <div className="workload">
      <header className="work-plan">
        <Field label="查看日期">
          <input type="date" value={day} onChange={(e) => date(e.target.value)} />
        </Field>
        <Field label="可用时间（分钟）">
          <input
            type="number"
            min="0"
            max="1440"
            placeholder="不设上限"
            value={budget}
            onChange={(e) => limit(e.target.value)}
          />
        </Field>
        <Field label="留给休息（分钟）">
          <input
            type="number"
            min="0"
            max="720"
            placeholder="暂未设定"
            value={rest}
            onChange={(e) => reserve(e.target.value)}
          />
        </Field>
        <Action
          className="secondary"
          run={async () => {
            await save({ plan_budget: Number(budget), plan_rest: Number(rest) })
            notify('可用时间和休息偏好已保存')
          }}
          disabled={!valid}
        >
          保存偏好
        </Action>
      </header>
      {!valid ? (
        <p className="inline-alert">请核对日期和分钟数。休息时间不能超过可用时间。</p>
      ) : error ? (
        <p className="inline-alert">
          {error}{' '}
          <button onClick={() => bump(refresh + 1)} className="text-btn">
            <RefreshCw />
            重试
          </button>
        </p>
      ) : !current ? (
        <p className="caption">正在核对任务、项目和工时…</p>
      ) : (
        <>
          <div className="sheet load-summary">
            <div className="section-head">
              <div>
                <h2>
                  {current.days[0].pending} 项待办，预计 {duration(current.days[0].minutes)}
                </h2>
                <p className="caption">
                  {current.overdue} 项逾期另计
                  {current.non_task_minutes > 0 ? ' · 其他日程 ' + duration(current.non_task_minutes) : ''}
                  {current.days[0].unestimated ? ' · ' + current.days[0].unestimated + ' 项待估时' : ''}
                </p>
              </div>
              {current.remaining !== null && (
                <strong className={current.remaining < 0 ? 'warm' : 'success'}>
                  {current.remaining < 0 ? '超出 ' : '余下 '}
                  {duration(Math.abs(current.remaining))}
                </strong>
              )}
            </div>
            <div className="forecast" aria-label="未来七天的待办预估用时">
              {current.days.map((d) => (
                <button
                  key={d.date}
                  title={d.date + ' · ' + d.pending + ' 项待办 · ' + duration(d.minutes)}
                  onClick={() => date(d.date)}
                  aria-pressed={d.date === day}
                >
                  <span>{d.minutes || '–'}</span>
                  <div>
                    <i style={{ height: Math.max((d.minutes / maximum) * 100, 3) + '%' }} />
                  </div>
                  <strong>{niceDay(d.date)}</strong>
                  <small>{d.date.slice(5).replace('-', '/')}</small>
                </button>
              ))}
            </div>
            <p className="caption">按分钟计算，只统计记录过的任务。点选一天可以切换查看日期。</p>
            <div className="actions">
              <button
                className="text-btn"
                onClick={() =>
                  newChat(false, '帮我用这份工作量记录安排下一步，把休息时间留出来。', '专注', [
                    { name: '工作量分析 · ' + day, text: current.overview },
                  ])
                }
              >
                一起安排
                <ArrowUpRight />
              </button>
              {cfg.allow_tools && (
                <button
                  className="text-btn"
                  onClick={() =>
                    preview(
                      '请检查 ' +
                        day +
                        ' 的工作量。先处理高优先级和快到期的任务，为其他任务给出改期预览。' +
                        (current.budget
                          ? '可用 ' + current.budget + ' 分钟，其中留出 ' + current.rest + ' 分钟休息。'
                          : ''),
                    )
                  }
                >
                  生成改期预览
                  <MoveRight />
                </button>
              )}
            </div>
          </div>
          {!!current.queue.length && (
            <section>
              <h3>建议先看</h3>
              <p className="caption">按优先级、项目截止日和任务日期排序，包含过去 28 天尚未完成的记录。</p>
              <div className="sheet plan-tasks">
                {current.queue.slice(0, 8).map((t) => (
                  <button
                    key={t.id}
                    className="plan-task"
                    disabled={!cfg.allow_tools}
                    onClick={() => show({ type: 'action', kind: 'plan_update', data: { ...t } })}
                  >
                    <Clock3 />
                    <div>
                      <strong>{t.title}</strong>
                      <p>
                        {t.goalTitle} · {t.date} · {t.estimatedMinutes} 分钟
                      </p>
                    </div>
                    <ChevronRight />
                  </button>
                ))}
              </div>
            </section>
          )}
          {current.blocks.length > 0 && (
            <section>
              <h3>当天日程</h3>
              {current.blocks.map((b, i) => (
                <p key={i} className="support">
                  {clock(b.startHour)} · {b.label} · {b.durationMinutes} 分钟
                </p>
              ))}
            </section>
          )}
          <section>
            <div className="section-head">
              <h3>
                <CalendarDays />
                过去 7 天
              </h3>
              {!!current.total && (
                <button
                  className="secondary"
                  onClick={() =>
                    show({
                      type: 'action',
                      kind: 'document',
                      data: { format: 'Word', title: day + ' 工作周报', text: current.weekly },
                    })
                  }
                  disabled={!cfg.allow_tools}
                >
                  <FileText />
                  整理周报
                </button>
              )}
            </div>
            <p className="caption">
              {current.week_start} 到 {current.date}，共完成 {current.done} / {current.total}{' '}
              项。按任务安排日期统计。
            </p>
            {!!current.total && (
              <details>
                <summary>查看工作记录</summary>
                {current.history.map((t) => (
                  <p key={t.id}>
                    {t.date} · {t.done ? '已完成' : '待办'} · {t.title}
                    {t.actualMinutes ? ' · 实际 ' + duration(t.actualMinutes) : ''}
                  </p>
                ))}
              </details>
            )}
            {current.workdays > 0 && (
              <details>
                <summary>
                  前 28 天中有 {current.workdays} 天记了工时，每天的中位数是{' '}
                  {duration(current.median_workday || 0)}
                </summary>
                <p className="caption">上下班间隔包含休息，不代表可安排任务的时间。</p>
                {current.hours.map((h) => (
                  <p key={h.work_date}>
                    {h.work_date}　{h.start_time} – {h.ends_next_day ? '次日 ' : ''}
                    {h.end_time}　{duration(h.duration_minutes)}
                  </p>
                ))}
              </details>
            )}
          </section>
          {!!current.estimates.length && (
            <section>
              <h3>估时与实际</h3>
              <p className="caption">按项目比较近 28 天的已完成任务。仅列出至少 3 项有估时和实耗的项目。</p>
              {current.estimates.map((t, i) => (
                <details key={i}>
                  <summary>
                    {t.project} · 用时比预估
                    {t.percent === 0
                      ? '相符'
                      : t.percent > 0
                        ? '多 ' + t.percent + '%'
                        : '少 ' + -t.percent + '%'}
                  </summary>
                  <small>
                    {t.samples} 项任务的中位数 · {t.confidence}
                  </small>
                  {t.examples.map((v, j) => (
                    <p key={j}>
                      {v.date}　{v.title} · 预计 {v.estimatedMinutes}，实际 {v.actualMinutes} 分钟
                    </p>
                  ))}
                </details>
              ))}
            </section>
          )}
          {current.projects.length > 0 && (
            <section>
              <h3>项目进度</h3>
              <div className="sheet">
                {current.projects.map((p) => (
                  <ProjectRow key={p.goal_id} p={p} />
                ))}
              </div>
            </section>
          )}
        </>
      )}
    </div>
  )
}
