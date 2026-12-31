import {
  AlarmClock,
  ArrowRight,
  Check,
  CheckCircle2,
  ChevronRight,
  Pause,
  Play,
  Plus,
  Repeat2,
  Sparkles,
  X,
} from 'lucide-react'
import { usePilo } from './context'
import { Action, IconButton, Pop } from './ui'
import { api, post, dateLabel, localDate } from './net'
import type { Goal, Reminder } from './types'

export function GoalRow({ g }: { g: Goal }) {
  const { show } = usePilo()
  const late = g.progress < 100 && g.due && g.due < localDate()
  return (
    <button className="goal-row" onClick={() => show({ type: 'goal', data: g })}>
      <div className="goal-text">
        <span className="eyebrow">
          {g.area}
          {g.due && ' · ' + (late ? '原定 ' : '') + g.due.slice(5).replace('-', ' 月 ') + ' 日'}
        </span>
        <h3>{g.title}</h3>
        {g.description && <p>{g.description}</p>}
      </div>
      <div className="progress-part">
        <span>
          {g.progress === 100 ? (
            <>
              <Check />
              已完成
            </>
          ) : (
            g.progress + '%'
          )}
        </span>
        <progress max={100} value={g.progress} aria-label={g.title + '进度'} />
      </div>
      <ChevronRight />
    </button>
  )
}

export function AgendaRow({ r }: { r: Reminder }) {
  const { confirm, refresh, notify } = usePilo()
  const local = new Date(r.due)
  const today = localDate(local) === localDate()
  const past = Date.parse(r.due) <= Date.now()
  return (
    <div className="schedule-row">
      <div className="due-time">
        <strong>{local.toTimeString().slice(0, 5)}</strong>
        <small>{today ? '今天' : dateLabel(r.due, false)}</small>
      </div>
      <span className={'due-mark ' + (r.state === 'done' ? 'done' : '')}>
        {r.state === 'done' ? <CheckCircle2 /> : r.kind === '关心' ? <Sparkles /> : <AlarmClock />}
      </span>
      <div className="schedule-text">
        <strong>{r.title}</strong>
        <p>
          {r.state === 'done' ? '已提醒' : r.state === 'paused' ? '已暂停' : past ? '等待送达' : r.kind}
          {r.period !== '一次' && (
            <>
              <Repeat2 />
              {r.period}
            </>
          )}
        </p>
      </div>
      {r.state !== 'done' && r.period !== '一次' && (
        <Action
          className="icon-btn"
          title={r.state === 'paused' ? '恢复重复提醒' : '暂停重复提醒'}
          run={async () => {
            await post('/reminders/' + r.id + '/toggle')
            await refresh('today')
            notify(r.state === 'paused' ? '已恢复提醒' : '已暂停提醒')
          }}
        >
          {r.state === 'paused' ? <Play /> : <Pause />}
        </Action>
      )}
      <IconButton
        icon={X}
        label={'移除提醒 ' + r.title}
        onClick={() =>
          confirm(
            r.state === 'done' ? '移除这条提醒记录？' : '取消提醒？',
            r.period === '一次' ? r.title : '之后也不再重复提醒「' + r.title + '」。',
            async () => {
              await api('/reminders/' + r.id, 'DELETE')
              await refresh('today')
            },
            r.state === 'done' ? '移除' : '取消提醒',
          )
        }
      />
    </div>
  )
}
export function Routines() {
  const { show, cfg } = usePilo()
  const options = [
    ['晨间梳理', '每天', '每天看看提醒和目标', 9, 0],
    ['每周回顾', '每周', '周五一起收尾', 17, 5],
    ['目标检查', '每周', '周一看一眼长期计划', 10, 1],
    ['记忆复核', '每月', '每月检查快到期的记忆', 10, 1],
  ] as const
  const optionsList = (
    <>
      <p className="caption">按约定时间在本机整理，送达「消息」。不访问外部服务，也不会消耗云端额度。</p>
      {(!cfg.proactive || !cfg.daily_limit) && (
        <button className="text-btn" onClick={() => show({ type: 'settings', tab: '提醒' })}>
          请先开启主动关心和每日额度
          <ArrowRight />
        </button>
      )}
      {options.map(([kind, period, title, hour, day]) => (
        <button
          disabled={!cfg.proactive || !cfg.daily_limit}
          key={kind}
          onClick={() => {
            const d = new Date()
            d.setHours(hour, 0, 0, 0)
            if (period === '每月') {
              d.setDate(1)
              if (+d <= Date.now()) d.setMonth(d.getMonth() + 1)
            } else if (period === '每周') {
              d.setDate(d.getDate() + ((day + 7 - d.getDay()) % 7))
              if (+d <= Date.now()) d.setDate(d.getDate() + 7)
            } else if (+d <= Date.now()) d.setDate(d.getDate() + 1)
            show({ type: 'reminder', data: { kind, period, title, due: d.toISOString() } })
          }}
        >
          <strong>{kind}</strong>
          <span>{title}</span>
          <Plus />
        </button>
      ))}
    </>
  )
  return (
    <Pop
      label="安排周期性整理"
      className="journal-routines"
      align="right"
      trigger={
        <>
          <Repeat2 />
          周期整理
        </>
      }
    >
      {optionsList}
    </Pop>
  )
}
