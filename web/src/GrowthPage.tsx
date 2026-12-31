import { useEffect, useMemo, useState } from 'react'
import {
  ArrowRight,
  BookHeart,
  CalendarDays,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  ClipboardCheck,
  FilePenLine,
  FlaskConical,
  GitBranch,
  Pause,
  PenLine,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Settings2,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  XCircle,
} from 'lucide-react'
import { usePilo } from './context'
import PiloProfile from './PiloProfile'
import { Action, IconButton, Segments, Select, Source } from './ui'
import { JournalScene, JournalBar } from './Journal'
import { api, post, dateLabel, localDate, errorText } from './net'
import type { Skill, Report } from './types'

function ReportView({ report: r }: { report: Report }) {
  const { memories, today, show, confirm, refresh, newChat } = usePilo()
  const b = r.body
  const start = new Date(r.start),
    end = new Date(Date.parse(r.end) - 1000)
  const date = (d: Date) => d.toLocaleDateString('zh-CN', { month: 'long', day: 'numeric' })
  return (
    <article className="sheet review">
      <div className="section-head">
        <div>
          <h2>{{ 日: '这一天', 周: '这一周', 月: '这个月', 年: '这一年' }[r.period] || ''}的回顾</h2>
          <p className="caption">
            {start.getFullYear()} 年 {date(start)}
            {r.period !== '日'
              ? ' — ' +
                (start.getFullYear() !== end.getFullYear() ? end.getFullYear() + ' 年 ' : '') +
                date(end)
              : ''}
          </p>
        </div>
        <IconButton
          icon={Trash2}
          label="删除回顾"
          onClick={() =>
            confirm(
              '删除这份回顾？',
              '这份回顾不会再自动生成。原始记录会保留，你以后也可以手动生成。',
              async () => {
                await api('/reviews/' + r.id, 'DELETE')
                await refresh('growth')
              },
            )
          }
        />
      </div>
      <div className="report-lines">
        {b.lines.map((l) => (
          <p key={l}>{l}</p>
        ))}
      </div>
      {!!b.changes?.length && (
        <div className="report-notes">
          <h3>你确认过的变化</h3>
          {b.changes.map((v) => (
            <div key={v.id} className="change-line">
              <span>{v.previous}</span>
              <ArrowRight />
              <strong>{v.content}</strong>
            </div>
          ))}
        </div>
      )}
      {b.moments.length > 0 && (
        <div className="report-notes">
          <h3>想留下的片段</h3>
          {b.moments.map((m) => (
            <p className="dated-moment" key={m.id}>
              {m.date && <time dateTime={m.date}>{m.date.replaceAll('-', '.')}</time>}
              {m.content}
            </p>
          ))}
        </div>
      )}
      {b.corrections.length > 0 && (
        <div className="report-notes">
          <h3>你对我的建议</h3>
          {b.corrections.map((m, i) => (
            <Source id={m.thread} key={i} label={m.text} />
          ))}
        </div>
      )}
      <button
        className="question-link"
        onClick={() =>
          newChat(false, '我们来聊聊这个问题。' + b.next, '自动', [
            { name: '我的回顾', text: b.lines.join('\n') },
          ])
        }
      >
        <Sparkles />
        <span>{b.next}</span>
        <ArrowRight />
      </button>
      {!!r.evidence.length && (
        <details>
          <summary>查看 {r.evidence.length} 条来源</summary>
          <div className="sources">
            {r.evidence.map((ref) => {
              if (ref.startsWith('m:')) {
                const m = memories.find((m) => 'm:' + m.id === ref)
                return m ? (
                  <button
                    key={ref}
                    className="text-btn source"
                    onClick={() => show({ type: 'memo', source: m })}
                  >
                    <BookHeart />
                    {m.content}
                  </button>
                ) : null
              }
              if (ref.startsWith('g:')) {
                const g = today.goals.find((g) => 'g:' + g.id === ref)
                return g ? (
                  <button
                    key={ref}
                    className="text-btn source"
                    onClick={() => show({ type: 'goal', data: g })}
                  >
                    {g.title}
                  </button>
                ) : null
              }
              return <Source key={ref} id={ref} />
            })}
          </div>
        </details>
      )}
    </article>
  )
}
// Local noon keeps calendar boundaries stable when the clock changes. Weeks start on Monday, as in growth.bounds.
function periodDates(day: string, period: string) {
  const start = new Date(day + 'T12:00:00')
  if (period === '周') start.setDate(start.getDate() - ((start.getDay() + 6) % 7))
  if (period === '月') start.setDate(1)
  if (period === '年') start.setMonth(0, 1)
  function step(count: number) {
    const d = new Date(start)
    if (period === '月') d.setMonth(d.getMonth() + count)
    else if (period === '年') d.setFullYear(d.getFullYear() + count)
    else d.setDate(d.getDate() + count * (period === '周' ? 7 : 1))
    return localDate(d)
  }
  const end = new Date(step(1) + 'T12:00:00')
  end.setDate(end.getDate() - 1)
  const md = (d: Date) => d.getMonth() + 1 + '月' + d.getDate() + '日'
  const year = start.getFullYear() + '年'
  const label =
    period === '周'
      ? (start.getFullYear() === new Date().getFullYear() ? '' : year) + md(start) + ' – ' + md(end)
      : period === '月'
        ? year + (start.getMonth() + 1) + '月'
        : period === '年'
          ? year
          : year + md(start)
  return { start: step(0), prev: step(-1), next: step(1), label }
}

function Review() {
  const { growth, refresh, notify, show } = usePilo()
  const [period, setPeriod] = useState(
    growth.reports.find((r) => r.period === '周')?.period || growth.reports[0]?.period || '周',
  )
  const [day, setDate] = useState(() => localDate())
  const range = periodDates(day, period)
  const current = range.next > localDate()
  const [older, update] = useState<Report[]>([]),
    [hasMore, more] = useState(false)
  const list = useMemo(() => {
    const rows = [
      ...growth.reports.filter((r) => r.period === period),
      ...older.filter((r) => r.period === period),
    ]
    return [...new Map(rows.map((r) => [r.id, r])).values()].sort((a, b) => b.start.localeCompare(a.start))
  }, [growth.reports, older, period])
  const report = list.find((r) => localDate(new Date(r.start)) === range.start)
  useEffect(() => {
    let live = true
    update([])
    more(false)
    api<Report[]>('/reviews?period=' + encodeURIComponent(period))
      .then((items) => {
        if (live) {
          update(items)
          more(items.length === 30)
        }
      })
      .catch((e) => {
        if (live) notify(errorText(e))
      })
    return () => {
      live = false
    }
  }, [period, growth.reports, notify])
  async function loadEarlier() {
    const items = await api<Report[]>(
      '/reviews?period=' + encodeURIComponent(period) + '&offset=' + older.length,
    )
    update((old) => [...old, ...items])
    more(items.length === 30)
  }
  async function create() {
    await post('/reviews', { day, period })
    await refresh('growth')
    notify('回顾已更新')
  }
  const generate = (
    <Action className="primary" run={create}>
      {report ? <RefreshCw /> : <Sparkles />}
      {report ? '更新' : '生成'}
      {period}回顾
    </Action>
  )
  const toolbar = (
    <div className="review-tools journal-period">
      <Segments label="回顾周期" value={period} choices={['日', '周', '月', '年']} onChange={setPeriod} />
      <div className="range-stepper">
        <IconButton label={'上一' + period} icon={ChevronLeft} onClick={() => setDate(range.prev)} />
        <label className="range-date">
          <CalendarDays />
          <span>{range.label}</span>
          <input
            aria-label="选择日期"
            type="date"
            max={localDate()}
            value={day}
            onChange={(event) => {
              const d = event.target.value
              if (d && event.target.validity.valid) setDate(d)
            }}
          />
        </label>
        <IconButton
          label={'下一' + period}
          icon={ChevronRight}
          disabled={current}
          onClick={() => setDate(range.next)}
        />
      </div>
      {!!list.length && generate}
    </div>
  )
  const moment = (
    <div className="journal-inline">
      {!list.length && generate}
      <button
        className="secondary"
        onClick={() =>
          show({ type: 'memo', data: { kind: '经历', scope: '日记', occurred: day, content: '' } })
        }
      >
        <PenLine />
        记一件事
      </button>
      {!current && (
        <button className="text-btn" onClick={() => setDate(localDate())}>
          回到{period === '日' ? '今天' : '本' + period}
        </button>
      )}
    </div>
  )
  if (!list.length)
    return (
      <JournalScene
        scene="growth"
        title="一起回顾这段时光"
        description="把聊过的事、记下的片段和目标进展放在一起。"
      >
        {toolbar}
        {moment}
      </JournalScene>
    )
  return (
    <>
      {toolbar}
      <div className="review-grid">
        {report ? (
          <ReportView report={report} />
        ) : (
          <article className="sheet review-missing">
            <h2>这段时间还没有回顾</h2>
            <p className="caption">可以用已有的记录生成回顾，也可以先记下一件事。</p>
            {moment}
          </article>
        )}
        {!!list.length && (
          <div className="review-index">
            <h3>以往的{period}回顾</h3>
            {list.map((r) => (
              <button
                key={r.id}
                className={report?.id === r.id ? 'selected' : ''}
                onClick={() => setDate(localDate(new Date(r.start)))}
              >
                <CalendarDays />
                {localDate(new Date(r.start))} · {r.period}回顾
              </button>
            ))}
            {hasMore && (
              <Action className="text-btn" run={loadEarlier}>
                更早的回顾
              </Action>
            )}
          </div>
        )}
      </div>
    </>
  )
}
function SkillView({ skill: s }: { skill: Skill }) {
  const { show, refresh, notify, confirm } = usePilo()
  const [chosen, pick] = useState<number>(s.versions[0].version),
    [running, run] = useState(false)
  const v = s.versions.find((v) => v.version === chosen) || s.versions[0],
    report = v.report
  const active = s.current === v.version && s.active === 1
  useEffect(() => pick(s.versions[0].version), [s.versions[0].version])
  async function compare(full = false) {
    run(true)
    try {
      await post('/skills/' + s.id + '/' + v.version + '/test?generate=' + full)
      await refresh('growth')
    } finally {
      run(false)
    }
  }
  async function apply(enabled: boolean) {
    await post('/skills/' + s.id + '/switch', { version: v.version, active: enabled })
    await refresh('growth')
    notify(enabled ? '已启用第 ' + v.version + ' 版' : '技能已停用')
  }
  return (
    <article className="sheet skill">
      <div className="section-head">
        <div className="row">
          <span className="line-icon">
            <GitBranch />
          </span>
          <div>
            <h3>{v.data.name}</h3>
            <p className="caption">
              {s.active ? '正在使用第 ' + s.current + ' 版' : s.current ? '已停用' : '草稿，尚未启用'}
            </p>
          </div>
        </div>
        <div className="row">
          <Select
            label="技能版本"
            value={'第 ' + v.version + ' 版'}
            values={s.versions.map((r) => '第 ' + r.version + ' 版')}
            onChange={(s) => pick(+s.split(' ')[1])}
          />
          <IconButton
            label="删除技能"
            icon={Trash2}
            onClick={() =>
              confirm('删除这个技能？', '此方法及所有历史版本都会移除。', async () => {
                await api('/skills/' + s.id, 'DELETE')
                await refresh('growth')
              })
            }
          />
        </div>
      </div>
      <div className="skill-copy">
        <small>
          {v.data.scope} · 遇到「{v.data.trigger}」时
        </small>
        <p>{v.data.steps}</p>
      </div>
      <div className="skill-results">
        已使用 {v.results.runs} 次 · {v.results.good} 次有帮助 · {v.results.bad} 次需改进
        {!!v.results.runs && (
          <p className="caption">
            平均用时 {v.results.avg_seconds} 秒 · 共 {v.results.tokens} Token
            {v.results.cost ? ' · 约 US$ ' + v.results.cost : ''}
          </p>
        )}
      </div>
      {v.improvement && (
        <div className="inline-alert">
          <strong>{v.improvement.count} 次反馈指向同一个问题</strong>
          <p>{v.improvement.hint}</p>
          <button
            className="text-btn"
            onClick={() =>
              show({
                type: 'recipe',
                id: s.id,
                data: { ...v.data, steps: v.data.steps + ' ' + v.improvement!.hint },
              })
            }
          >
            把这条建议写入新版草稿
            <ArrowRight />
          </button>
        </div>
      )}
      {report && (
        <div className="test-results">
          <div className="row">
            <strong className={report.passed ? 'success' : 'warn'}>
              {report.passed ? <CheckCircle2 /> : <CircleAlert />}
              {report.passed ? '场景检查通过' : '请修改触发条件或例子'}
            </strong>
            <small>{dateLabel(report.at)}</small>
          </div>
          {report.cases.map((c, i) => (
            <div className="case" key={i}>
              <div className="case-head">
                {c.actual === c.expected ? <Check /> : <XCircle />}
                <span>{c.input}</span>
                <small>{c.actual ? '使用' : '跳过'}</small>
              </div>
              {c.old && (
                <details>
                  <summary>查看两版回答 · {report.model}</summary>
                  <strong>
                    {report.before ? '第 ' + report.before + ' 版' : '未使用这项技能'}
                    {c.old_source === 'template' ? ' · 本机模板' : ''}
                  </strong>
                  <p>{c.old}</p>
                  <strong>
                    第 {v.version} 版{c.new_source === 'template' ? ' · 本机模板' : ''}
                  </strong>
                  <p>{c.new}</p>
                </details>
              )}
            </div>
          ))}
          {!!report.concerns?.length && (
            <div className="inline-alert">
              {report.concerns.map((c) => (
                <p key={c}>{c}</p>
              ))}
            </div>
          )}
          {report.model && (
            <p className="caption">
              本机对比耗时 {report.seconds} 秒，共 {report.tokens} Token。没有调用外部工具。
            </p>
          )}
          <p className="caption">
            {report.model
              ? report.changed === 0
                ? '候选版和原版在这组示例上的回答相同，暂时看不出改进。'
                : '请比较上面的实际回答，看看哪些改动值得保留。'
              : '这里只检查是否该触发。可用本机模型生成两版回答，再比较实际效果。'}
          </p>
        </div>
      )}
      {running && <p className="caption">正在使用相同示例进行检查，生成对照回答可能需要几分钟。</p>}
      <div className="actions">
        <Action className="secondary" run={() => compare(false)} disabled={running}>
          <ClipboardCheck />
          检查场景
        </Action>
        <Action className="secondary" run={() => compare(true)} disabled={running}>
          <FlaskConical />
          对比回答
        </Action>
        <button className="secondary" onClick={() => show({ type: 'recipe', data: v.data, id: s.id })}>
          <PenLine />
          改一版
        </button>
        <div className="stretch" />
        {active ? (
          <Action className="secondary" run={() => apply(false)}>
            <Pause />
            停用
          </Action>
        ) : (
          <Action run={() => apply(true)} disabled={!report?.passed || running}>
            {s.current > v.version ? (
              <>
                <RotateCcw />
                恢复此版
              </>
            ) : (
              <>
                <Play />
                启用此版
              </>
            )}
          </Action>
        )}
      </div>
    </article>
  )
}
function Methods() {
  const { growth, show, refresh } = usePilo()
  return (
    <>
      <p className="support section-description">
        技能是一套可重复使用的回答方法。先在正例、反例和临时例外上检查，再由你决定是否启用。
      </p>
      {growth.drafts.map((d) => (
        <article key={d.recipe.name} className="sheet observation">
          <h3>
            <Sparkles />
            试试「{d.recipe.name}」？
          </h3>
          <p className="support">
            已遇到 {d.count} 次相似请求，{d.confidence}。{d.recipe.steps}
          </p>
          <div className="sources">
            {d.evidence.map((id) => (
              <Source id={id} key={id} />
            ))}
          </div>
          <div className="actions">
            <button className="small-primary" onClick={() => show({ type: 'recipe', data: d.recipe })}>
              查看草稿
            </button>
            <Action
              className="ghost"
              run={async () => {
                await post('/growth/decline?name=' + encodeURIComponent(d.key))
                await refresh('growth')
              }}
            >
              不再建议
            </Action>
          </div>
        </article>
      ))}
      {growth.skills.map((s) => (
        <SkillView skill={s} key={s.id} />
      ))}
      <section className="section">
        <div className="section-head">
          <h2>从常见场景开始</h2>
          <small>选择后可编辑</small>
        </div>
        <div className="template-list">
          {growth.templates.map((t) => (
            <button key={t.name} onClick={() => show({ type: 'recipe', data: t })}>
              <span className="line-icon">
                <FilePenLine />
              </span>
              <div>
                <h3>{t.name}</h3>
                <p>{t.steps}</p>
              </div>
              <ChevronRight />
            </button>
          ))}
        </div>
      </section>
    </>
  )
}
export default function GrowthPage() {
  const { growth, cfg, show, openThread } = usePilo()
  const [view, set] = useState('回顾')
  return (
    <div className="journal-page growth-page">
      <JournalBar
        title="成长"
        actions={
          view === '技能' ? (
            <button className="primary" onClick={() => show({ type: 'recipe' })}>
              <Plus />
              新建技能
            </button>
          ) : (
            <button
              className="journal-tool"
              aria-label={cfg.learning ? '学习设置' : '自动学习已关'}
              onClick={() => show({ type: 'settings', tab: '隐私' })}
            >
              <Settings2 />
              <span>{cfg.learning ? '学习设置' : '自动学习已关'}</span>
            </button>
          )
        }
      >
        {['回顾', '技能', '反馈', '关于 Pilo'].map((v) => (
          <button
            key={v}
            aria-pressed={view === v}
            className={view === v ? 'selected' : ''}
            onClick={() => set(v)}
          >
            {v}
            {v === '技能' && growth.drafts.length > 0 && <small>{growth.drafts.length} 个建议</small>}
          </button>
        ))}
      </JournalBar>
      {view === '关于 Pilo' ? (
        <PiloProfile switchTo={set} />
      ) : view === '回顾' ? (
        <Review />
      ) : view === '技能' ? (
        <Methods />
      ) : growth.feedback.length ? (
        <div className="sheet feedback-list">
          {growth.feedback.map((f) => (
            <button key={f.id} onClick={() => f.thread && openThread(f.thread, f.id)}>
              {f.rating === 1 ? <ThumbsUp /> : <ThumbsDown />}
              <div>
                <strong>{f.question}</strong>
                <p>{f.feedback || (f.rating === 1 ? '有帮助' : '需要改进')}</p>
              </div>
              <small>{dateLabel(f.created)}</small>
              <ChevronRight />
            </button>
          ))}
        </div>
      ) : (
        <JournalScene
          scene="growth"
          title="我会认真听你的反馈"
          description="用回答下方的赞或踩标出有用和需要改进的地方，之后可以回到原对话查看。"
        />
      )}
    </div>
  )
}
