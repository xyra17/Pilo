import { useMemo } from 'react'
import { ArrowUpRight, BookHeart, ChevronRight, Feather, MessagesSquare, Shirt, Stars } from 'lucide-react'
import { usePilo } from './context'
import { awake, localDate } from './net'
import { Pilo, lookFor, outfits } from './ui'

type Entry = { id: string; when: string; text: string; open?: () => void }

export default function PiloProfile({ switchTo }: { switchTo: (target: string) => void }) {
  const { cfg, threads, growth, memories, show, openThread } = usePilo()
  const outfit = outfits.find((o) => o.id === cfg.avatar)
  const first = threads.reduce<(typeof threads)[number] | undefined>(
    (prior, t) => (!prior || t.created < prior.created ? t : prior),
    undefined,
  )
  const moments = useMemo(
    () =>
      memories
        .filter((m) => m.enabled && (!m.expires || awake(m.expires)) && m.kind === '经历')
        .sort((a, b) => (b.occurred || b.created).localeCompare(a.occurred || a.created)),
    [memories],
  )
  const preferences = memories.filter(
    (m) =>
      m.enabled &&
      (!m.expires || awake(m.expires)) &&
      m.kind === '偏好' &&
      m.scope === '通用' &&
      ['倾听方式', '回复长度', '称呼', '讨论决定', '建议方式'].includes(m.subject || ''),
  )
  const entries: Entry[] = [
    ...preferences.map((m) => ({
      id: 'pref' + m.id,
      when: m.updated,
      text: '你确认了一条相处偏好。「' + m.content + '」',
      open: () => show({ type: 'memo', source: m }),
    })),
    ...growth.skills
      .filter((s) => s.active)
      .map((s) => ({
        id: 'method' + s.id,
        when: s.versions.find((v) => v.version === s.current)!.created,
        text: '「' + s.name + '」的第 ' + s.current + ' 版写好了，现在可以用它帮你。',
        open: () => switchTo('技能'),
      })),
    ...growth.feedback
      .filter((f) => f.feedback && f.thread)
      .map((f) => ({
        id: f.id,
        when: f.created,
        text: '你给这次回答留了建议。「' + f.feedback + '」',
        open: () => openThread(f.thread!, f.id),
      })),
  ]
  entries.sort((a, b) => b.when.localeCompare(a.when))
  const look = lookFor(cfg.avatar, cfg.ink_pose)
  return (
    <section className="pilo-profile">
      <header className="pilo-letter">
        <button
          className="pilo-portrait"
          aria-label="预览其他形象"
          onClick={() => show({ type: 'settings', tab: '外观' })}
        >
          <Pilo avatar={look} alt="Pilo" />
        </button>
        <div>
          <h2>嗨，我是 Pilo。</h2>
          <p>
            喜欢夜空、手作，还有讲到一半又想起来的小故事。你想静一静时，我会听。你在拿主意时，我也会说出不同的看法。
          </p>
          <div className="actions">
            <button className="text-btn" onClick={() => show({ type: 'settings', tab: '外观' })}>
              <Shirt />
              {outfit?.name}
            </button>
            <button className="text-btn" onClick={() => show({ type: 'settings', tab: '性格' })}>
              <Feather />
              {cfg.tone}的语气
              <ChevronRight />
            </button>
          </div>
        </div>
      </header>
      <div className="section profile-journal">
        <div className="section-head">
          <h2>
            <BookHeart />
            一起留下的片段
          </h2>
        </div>
        {first && (
          <button className="first-thread" onClick={() => openThread(first.id)}>
            <MessagesSquare />
            <span>本机最早保留的对话 · {localDate(new Date(first.created))}</span>
            <strong>{first.title}</strong>
            <ArrowUpRight />
          </button>
        )}
        {moments.slice(0, 5).map((m) => (
          <button className="journal-row" key={m.id} onClick={() => show({ type: 'memo', source: m })}>
            <time>{m.occurred || localDate(new Date(m.created))}</time>
            <span>{m.content}</span>
            <ChevronRight />
          </button>
        ))}
        {!moments.length && (
          <p className="caption">有想留下的一刻，点回答下方的「记下这一刻」，就可以收进这里。</p>
        )}
      </div>
      <div className="section profile-journal">
        <div className="section-head">
          <h2>
            <Stars />
            相处中学到的事
          </h2>
        </div>
        {entries.length ? (
          entries.slice(0, 12).map((entry) => (
            <button key={entry.id} className="journal-row" onClick={entry.open}>
              <time>{localDate(new Date(entry.when))}</time>
              <span>{entry.text}</span>
              <ChevronRight />
            </button>
          ))
        ) : (
          <p className="caption">以后，你对回答的反馈、确认过的相处偏好和启用的技能都会出现在这里。</p>
        )}
      </div>
      <p className="caption profile-note">
        我会根据语境调整表达。我是 AI，没有人的主观感受。你可以随时修改记忆和偏好。
      </p>
    </section>
  )
}
