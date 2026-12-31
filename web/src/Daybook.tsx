import { useState, useEffect } from 'react'
import {
  AlarmClock,
  BookOpen,
  Footprints,
  Languages,
  MessagesSquare,
  Sun,
  Timer,
  ArrowRight,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Focus,
  Pause,
  Plus,
  Settings2,
  Target,
} from 'lucide-react'
import { usePilo } from './context'
import { localDate, awake } from './net'
import { Action, IconButton, lookFor, art } from './ui'
import { Ideas, JournalScene, JournalBar } from './Journal'
import { PlanToday } from './Plan'
import { CalendarPanel } from './MyMac'
import { AgendaRow, GoalRow, Routines } from './TodayPage'
import './daybook.css'

const format = (m: number) => [Math.floor(m / 60), m % 60].map((v) => String(v).padStart(2, '0')).join(':')
const panes = [
  ['日程', CalendarDays],
  ['提醒', AlarmClock],
  ['目标', Target],
  ['Mac 日历', Clock3],
] as const
const dayNames = '一二三四五六日'
function offset(d: Date, n: number) {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + n, 12)
}

function GoalIdeas() {
  const { show, newChat } = usePilo()
  const draft = (title: string, area: string, description: string) =>
    show({ type: 'goal', draft: { title, area, description } })
  return (
    <JournalScene
      scene="goals"
      title="想慢慢做成哪件事？"
      description="从一个小目标开始，随时回来看看进展。"
    >
      <div className="journal-inline">
        <button
          className="primary"
          onClick={() =>
            newChat(false, '我想定一个长期目标。先问问我想做成什么，再陪我把它拆成几个小步骤。', '专注')
          }
        >
          <MessagesSquare />和 Pilo 一起想
        </button>
        <Ideas
          choices={[
            {
              label: '练习口语',
              detail: '每天聊 5 分钟英语',
              icon: Languages,
              open: () =>
                draft('用英语完成一次日常对话', '学习', '每天和 Pilo 聊 5 分钟，先试试用英语点一杯咖啡。'),
            },
            {
              label: '坚持散步',
              detail: '晚饭后走 15 分钟',
              icon: Footprints,
              open: () => draft('连续一周饭后散步', '健康', '从今天晚饭后开始，出门走 15 分钟。'),
            },
            {
              label: '读完一本书',
              detail: '睡前读 10 页',
              icon: BookOpen,
              open: () => draft('读完一本想读的书', '生活', '选好书放在床头，每晚睡前读 10 页。'),
            },
          ]}
        />
      </div>
    </JournalScene>
  )
}

function FirstReminder({ sent }: { sent: boolean }) {
  const { show } = usePilo()
  function at(minutes: number) {
    const d = new Date()
    if (minutes) d.setMinutes(d.getMinutes() + minutes, 0, 0)
    else {
      d.setDate(d.getDate() + 1)
      d.setHours(9, 0, 0, 0)
    }
    show({ type: 'reminder', data: { title: '', period: '一次', kind: '提醒', due: d.toISOString() } })
  }
  return sent ? (
    <JournalScene
      scene="reminders"
      title="还没有发出过提醒"
      description="已经送达的单次提醒会留在这里，方便你回来查看。"
    />
  ) : (
    <JournalScene
      scene="reminders"
      title="下一件事，几点提醒你？"
      description="选个时间，再告诉我需要提醒的事。"
    >
      <div className="journal-inline quick-times">
        <button onClick={() => at(10)}>
          <Timer />
          10 分钟后
        </button>
        <button onClick={() => at(60)}>
          <Clock3 />1 小时后
        </button>
        <button onClick={() => at(0)}>
          <Sun />
          明早 9 点
        </button>
      </div>
    </JournalScene>
  )
}

export default function Daybook() {
  const { cfg, today, save, show, newChat } = usePilo()
  const [now, clock] = useState(() => new Date()),
    [picked, pick] = useState<Date>(),
    [month, browse] = useState<Date>(),
    [pane, change] = useState('日程')
  const [filter, choose] = useState('待提醒'),
    [goalFilter, filterGoals] = useState('全部')
  const current = picked || now,
    day = localDate(current),
    isToday = day === localDate(now)
  const first = new Date((month || current).getFullYear(), (month || current).getMonth(), 1, 12)
  const start = offset(first, -((first.getDay() + 6) % 7))
  const active = today.reminders.filter((r) => r.state === 'active')
  const selected = active.filter((r) => localDate(new Date(r.due)) === day)
  const pending = today.goals.filter((g) => g.progress < 100)
  const done = today.goals.filter((g) => g.progress === 100)
  const goals = goalFilter === '进行中' ? pending : goalFilter === '已完成' ? done : today.goals
  const focused = awake(cfg.focus_until)
  const reminders = today.reminders.filter((r) =>
    filter === '已提醒' ? r.state === 'done' : r.state !== 'done',
  )
  if (filter === '已提醒') reminders.reverse()
  useEffect(() => {
    const timer = setInterval(() => clock(new Date()), 30000)
    return () => clearInterval(timer)
  }, [])
  function select(d: Date) {
    pick(localDate(d) === localDate(now) ? undefined : d)
    browse(undefined)
    change('日程')
  }
  const rows = selected
    .map((r) => {
      const t = new Date(r.due)
      return {
        id: r.id,
        label: r.title,
        min: t.getHours() * 60 + t.getMinutes(),
        detail: r.period === '一次' ? '提醒' : r.period,
      }
    })
    .sort((a, b) => a.min - b.min)
  const source = rows.map((r) => format(r.min) + ' ' + r.label)
  const plan = () =>
    newChat(
      false,
      '帮我理一理' + (isToday ? '今天' : day) + '的安排。',
      '专注',
      source.length ? [{ name: day + ' 的安排', text: source.join('\n') }] : [],
    )
  function reminder() {
    if (isToday) return show({ type: 'reminder' })
    const d = new Date(current)
    d.setHours(9, 0, 0, 0)
    show({ type: 'reminder', data: { title: '', kind: '提醒', period: '一次', due: d.toISOString() } })
  }
  const look = lookFor(cfg.avatar, cfg.ink_pose)
  const selectedMonth = first.getMonth()
  const dayHeading = current.toLocaleDateString('zh-CN', { month: 'long', day: 'numeric' })
  const next = rows.find((r) => !isToday || r.min >= now.getHours() * 60 + now.getMinutes())
  const week = current.toLocaleDateString('zh-CN', { weekday: 'long' })
  return (
    <div className="book page-scroll">
      <aside className="book-rail">
        <div className="book-month">
          <strong>
            {first.getFullYear()} 年 {selectedMonth + 1} 月
          </strong>
          <div>
            <IconButton
              label="上个月"
              icon={ChevronLeft}
              onClick={() => browse(new Date(first.getFullYear(), selectedMonth - 1, 1))}
            />
            <IconButton
              label="下个月"
              icon={ChevronRight}
              onClick={() => browse(new Date(first.getFullYear(), selectedMonth + 1, 1))}
            />
          </div>
        </div>
        <div className="book-dates" aria-label="选择日期">
          {Array.from(dayNames).map((s) => (
            <span key={s}>{s}</span>
          ))}
          {Array.from({ length: 42 }, (_, i) => {
            const d = offset(start, i),
              date = localDate(d)
            return (
              <button
                key={date}
                onClick={() => select(d)}
                aria-label={date}
                aria-pressed={date === day}
                className={[
                  d.getMonth() !== selectedMonth ? 'adjacent' : '',
                  date === localDate(now) ? 'now' : '',
                  active.some((r) => localDate(new Date(r.due)) === date) ? 'marked' : '',
                ].join(' ')}
              >
                {d.getDate()}
              </button>
            )
          })}
        </div>
        <nav aria-label="日程导航">
          {panes.map(([s, Icon]) =>
            s === 'Mac 日历' && !(cfg.calendar_link && cfg.allow_tools) ? null : (
              <button
                className={'nav-item ' + (pane === s ? 'current' : '')}
                aria-current={pane === s ? 'page' : undefined}
                key={s}
                onClick={() => change(s)}
              >
                <Icon />
                {s === '日程' ? '我的日程' : s === '提醒' ? '全部提醒' : s === '目标' ? '长期目标' : s}
                {s === '提醒' && active.length > 0 && <small>{active.length}</small>}
                {s === '目标' && pending.length > 0 && <small>{pending.length}</small>}
              </button>
            ),
          )}
        </nav>
        <button className="nav-item book-pref" onClick={() => show({ type: 'settings', tab: '提醒' })}>
          <Settings2 />
          提醒偏好
        </button>
      </aside>
      <section
        className={'book-paper' + (pane === '提醒' || pane === '目标' ? ' journal-scroll' : '')}
        key={pane}
      >
        <div className={'book-column' + (pane === '提醒' || pane === '目标' ? ' journal-page' : '')}>
          {pane === '日程' ? (
            <>
              <input
                type="date"
                className="book-mobile-date"
                aria-label="选择日期"
                value={day}
                onChange={(e) => {
                  if (e.target.value) select(new Date(e.target.value + 'T12:00:00'))
                }}
              />
              <header className="book-head">
                <div>
                  <h1>
                    {dayHeading}
                    <span>{week}</span>
                    {!isToday && (
                      <button className="text-btn" onClick={() => select(now)}>
                        回到今天
                      </button>
                    )}
                  </h1>
                </div>
                <div className="book-controls">
                  <Action
                    className="secondary"
                    run={() =>
                      save({ focus_until: focused ? '' : new Date(Date.now() + 3600000).toISOString() })
                    }
                  >
                    {focused ? <Pause /> : <Focus />}
                    {focused ? '结束专注' : '专注一小时'}
                  </Action>
                  {day >= localDate(now) && (
                    <button className="primary" onClick={reminder}>
                      <Plus />
                      新建提醒
                    </button>
                  )}
                </div>
              </header>
              <div className={'book-greeting' + (!rows.length ? ' empty-day' : '')}>
                <img className="day-pilo" src={art(look)} alt="Pilo" />
                <div>
                  <h2>
                    {rows.length
                      ? isToday
                        ? now.getHours() >= 18
                          ? '晚上好，慢慢收尾吧'
                          : now.getHours() < 12
                            ? '早上好，今天从哪儿开始？'
                            : '下午好，按自己的节奏来'
                        : '这一天的安排'
                      : isToday
                        ? '今天还有很多留白'
                        : '这一天还空着'}
                  </h2>
                  <p>
                    {rows.length
                      ? next
                        ? '下一件　' + format(next.min) + '　' + next.label
                        : '这一天没有更多安排了。'
                      : isToday
                        ? '想先做点什么？我陪你。'
                        : '选个时间，留给想做的事。'}
                  </p>
                  <button className="text-btn" onClick={plan}>
                    和 Pilo 理一理
                    <ArrowRight />
                  </button>
                </div>
              </div>
              <div className="book-subhead">
                <h3>{isToday ? '今日日程' : '当日日程'}</h3>
              </div>
              <div className="book-timeline">
                {rows.map((r) => (
                  <button
                    key={r.id}
                    className="book-entry"
                    onClick={() => {
                      choose('待提醒')
                      change('提醒')
                    }}
                  >
                    <time>{format(r.min)}</time>
                    <i />
                    <strong>{r.label}</strong>
                    <span>日常</span>
                    <small>{r.detail}</small>
                    <ChevronRight />
                  </button>
                ))}
                {!rows.length && (
                  <div className="book-blank">
                    <Clock3 />
                    暂无日程
                  </div>
                )}
              </div>
              {isToday && cfg.allow_plan && <PlanToday />}
            </>
          ) : pane === '提醒' ? (
            <>
              <JournalBar
                title="全部提醒"
                actions={
                  <>
                    <Routines />
                    <button
                      className="primary"
                      onClick={() => {
                        choose('待提醒')
                        show({ type: 'reminder' })
                      }}
                    >
                      <Plus />
                      新建提醒
                    </button>
                  </>
                }
              >
                {['待提醒', '已提醒'].map((name) => {
                  const count = today.reminders.filter(
                    (r) => (r.state === 'done') === (name === '已提醒'),
                  ).length
                  return (
                    <button
                      key={name}
                      className={name === filter ? 'selected' : ''}
                      aria-pressed={name === filter}
                      onClick={() => choose(name)}
                    >
                      {name}
                      {count > 0 && <small>{count}</small>}
                    </button>
                  )
                })}
              </JournalBar>
              {reminders.length ? (
                <div className="book-list">
                  {reminders.map((r) => (
                    <AgendaRow key={r.id} r={r} />
                  ))}
                </div>
              ) : (
                <FirstReminder sent={filter === '已提醒'} />
              )}
            </>
          ) : pane === '目标' ? (
            <>
              <JournalBar
                title="长期目标"
                actions={
                  <button
                    className="primary"
                    onClick={() => {
                      filterGoals('全部')
                      show({ type: 'goal' })
                    }}
                  >
                    <Plus />
                    添加目标
                  </button>
                }
              >
                {['全部', '进行中', '已完成'].map((name, i) => (
                  <button
                    key={name}
                    className={goalFilter === name ? 'selected' : ''}
                    aria-pressed={goalFilter === name}
                    onClick={() => filterGoals(name)}
                  >
                    {name}
                    {today.goals.length > 0 && <small>{[today.goals, pending, done][i].length}</small>}
                  </button>
                ))}
              </JournalBar>
              {today.goals.length || goalFilter === '已完成' ? (
                <>
                  {goals.length ? (
                    <div className="book-list">
                      {goals.map((g) => (
                        <GoalRow key={g.id} g={g} />
                      ))}
                    </div>
                  ) : (
                    <JournalScene
                      scene="goals"
                      title={goalFilter === '已完成' ? '还没有完成的目标' : '手头的目标都完成了'}
                      description={
                        goalFilter === '已完成'
                          ? '进度到 100% 时，目标就会出现在这里。'
                          : '回头看看，已经走了这么远。'
                      }
                    >
                      <button className="secondary" onClick={() => filterGoals('全部')}>
                        查看全部目标
                      </button>
                    </JournalScene>
                  )}
                </>
              ) : (
                <GoalIdeas />
              )}
            </>
          ) : (
            <CalendarPanel />
          )}
        </div>
      </section>
    </div>
  )
}
