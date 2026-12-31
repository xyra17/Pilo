import { BookHeart, ChevronRight, Clock3, Lightbulb, UserRound } from 'lucide-react'
import { usePilo } from './context'
import { Action, Pilo, Source, lookFor } from './ui'
import { awake, dateLabel, post } from './net'
import type { MemoInput } from './types'

export default function About() {
  const { cfg, growth, memories, show, refresh, turns, setTurns } = usePilo()
  const items = memories.filter((m) => m.enabled && (!m.expires || awake(m.expires)))
  const notes = [
    ['目前的角色', cfg.role],
    ['关于你', cfg.about],
    ['最近关注', cfg.interests],
    ['在意的事', cfg.values],
    ['相处方式', cfg.style],
  ].filter((x) => x[1])
  async function decline(m: MemoInput) {
    await post('/turns/' + m.origin + '/dismiss', { which: m.content })
    setTurns(
      turns.map((t) =>
        t.id === m.origin
          ? {
              ...t,
              meta: { ...t.meta, candidates: t.meta.candidates.filter((c) => c.content !== m.content) },
            }
          : t,
      ),
    )
    await refresh('growth')
  }
  return (
    <div className="about">
      <div className="about-intro">
        <Pilo avatar={lookFor(cfg.avatar, cfg.ink_pose)} alt="" />
        <div>
          <h2>{cfg.nickname ? '关于' + cfg.nickname : '我对你的了解'}</h2>
          <p>你确认过的事和我留意到的规律分开放。哪些值得记住，由你来选。</p>
          <button className="text-btn" onClick={() => show({ type: 'settings', tab: '我的资料' })}>
            <UserRound />
            编辑个人资料
          </button>
        </div>
      </div>
      <section className="section">
        <div className="section-head">
          <h2>
            <BookHeart />
            你确认过的事
          </h2>
          <small>{items.length} 条有效记忆</small>
        </div>
        {notes.length > 0 && (
          <div className="sheet profile-notes">
            {notes.map(([k, v]) => (
              <div key={k}>
                <span>{k}</span>
                <p>{v}</p>
              </div>
            ))}
          </div>
        )}
        {items.length ? (
          <div className="sheet grouped-memos">
            {Array.from(new Set(items.map((m) => m.kind))).map((kind) => {
              const list = items.filter((m) => m.kind === kind)
              return (
                <details key={kind}>
                  <summary>
                    {kind} · {list.length}
                  </summary>
                  {list.map((m) => (
                    <button key={m.id} onClick={() => show({ type: 'memo', source: m })}>
                      <span>{m.content}</span>
                      <small>{m.scope}</small>
                      <ChevronRight />
                    </button>
                  ))}
                </details>
              )
            })}
          </div>
        ) : (
          <p className="caption">还没有确认过的记忆。可以先从一件生活小事开始。</p>
        )}
      </section>
      <section className="section">
        <div className="section-head">
          <h2>
            <Clock3 />
            等你确认
          </h2>
          <small>{growth.pending.length} 条</small>
        </div>
        {!growth.pending.length && <p className="caption">对话中暂时没决定要不要记住的事，会留在这里。</p>}
        {growth.pending.map(({ item, thread, created }) => (
          <div key={item.origin + item.content} className="sheet observation">
            <small>
              {item.kind || '偏好'} · {item.scope} · {dateLabel(created)}
            </small>
            <p>{item.content}</p>
            <div className="sources">
              <Source id={thread} turn={item.origin} label="查看原对话" />
            </div>
            <div className="actions">
              <button className="small-primary" onClick={() => show({ type: 'memo', data: item })}>
                编辑并确认
              </button>
              <Action className="ghost" run={() => decline(item)}>
                先不用
              </Action>
            </div>
          </div>
        ))}
      </section>
      <section className="section">
        <div className="section-head">
          <h2>
            <Lightbulb />
            近期观察
          </h2>
          <small>近 90 天的对话</small>
        </div>
        {!growth.observed.length ? (
          <p className="caption">
            {cfg.learning ? '等相似的情况多出现几次，再一起判断。' : '学习建议已关闭，现有记忆不受影响。'}
          </p>
        ) : (
          <p className="caption">
            同一种情况在至少 3 天、3 段对话里出现 6 次，才会标为「较稳定」。未经确认不会用于回答。
          </p>
        )}
        {growth.observed.map((p) => (
          <div key={p.key} className="sheet observation">
            <div className="section-head">
              <strong>{p.text}</strong>
              <small>{p.confidence}</small>
            </div>
            <p className="support">可以记成「{p.suggestion}」</p>
            <div className="sources">
              {p.evidence.map((id, i) => (
                <Source id={id} turn={i === 0 ? p.turn : undefined} key={id} />
              ))}
            </div>
            <div className="actions">
              <button
                className="small-primary"
                onClick={() =>
                  show({ type: 'memo', data: { kind: p.kind, scope: '通用', content: p.suggestion } })
                }
              >
                编辑并确认
              </button>
              <Action
                className="ghost"
                run={async () => {
                  await post('/growth/decline?name=' + encodeURIComponent(p.key))
                  await refresh('growth')
                }}
              >
                不再建议
              </Action>
            </div>
          </div>
        ))}
      </section>
    </div>
  )
}
