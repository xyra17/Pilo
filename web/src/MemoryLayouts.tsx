import { type ReactNode } from 'react'
import {
  Bookmark,
  BookHeart,
  Check,
  ChevronDown,
  ChevronRight,
  Coffee,
  Heart,
  Languages,
  Layers,
  LayoutTemplate,
  MessagesSquare,
  Plus,
  UserRound,
} from 'lucide-react'
import { usePilo } from './context'
import { Ideas } from './Journal'
import { Pilo, Pop, Select, kinds, lookFor, scopes } from './ui'
import './memory-layouts.css'

const names = { companion: '陪伴', album: '画册', letter: '手写信' } as const
export type MemoryLayout = keyof typeof names
const layouts = Object.keys(names) as MemoryLayout[]
export function useMemoryLayout() {
  const { cfg, save } = usePilo()
  const layout = cfg.memory_layout
  function choose(next: MemoryLayout) {
    if (next !== layout) void save({ memory_layout: next }).catch(() => {})
  }
  return { layout, choose }
}

function MemoryPilo() {
  const { cfg } = usePilo()
  return <Pilo avatar={lookFor(cfg.avatar, cfg.ink_pose, '阅读')} alt="" />
}

export function LayoutPicker({
  layout,
  choose,
}: {
  layout: MemoryLayout
  choose: (layout: MemoryLayout) => void
}) {
  return (
    <Pop
      label="切换样式"
      align="right"
      className="memory-layout-menu"
      trigger={
        <>
          <LayoutTemplate />
          <span>样式</span>
          <ChevronDown />
        </>
      }
    >
      {layouts.map((key) => (
        <button
          type="button"
          key={key}
          aria-pressed={key === layout}
          className={key === layout ? 'selected' : ''}
          onClick={() => choose(key)}
        >
          <span aria-hidden="true" className={'layout-sample sample-' + key}>
            <MemoryPilo />
          </span>
          {names[key]}
          {key === layout && <Check className="pick-check" />}
        </button>
      ))}
    </Pop>
  )
}

export function ViewPicker({
  current,
  views,
  change,
}: {
  current: string
  views: { name: string; badge?: string | number }[]
  change: (v: string) => void
}) {
  return (
    <Pop
      label="切换记忆分类"
      className="memory-view-picker"
      trigger={
        <>
          <BookHeart />
          {current}
          <ChevronDown />
        </>
      }
    >
      {views.map(({ name, badge }) => (
        <button
          type="button"
          key={name}
          aria-pressed={current === name}
          className={current === name ? 'selected' : ''}
          onClick={() => change(name)}
        >
          {name}
          {!!badge && <small>{badge}</small>}
          {current === name && <Check className="pick-check" />}
        </button>
      ))}
    </Pop>
  )
}

export type MemoryDraft = { content: string; kind: string; scope: string }
export const blankMemory: MemoryDraft = { content: '', kind: '偏好', scope: '通用' }
const topics = [
  {
    label: '聊天方式',
    detail: '回答简短一点',
    prompt: '喜欢简短的回答，还是多一些细节？',
    icon: MessagesSquare,
    content: '我喜欢简短、直接的回答。',
    scope: '通用',
  },
  {
    label: '日常英语',
    detail: '用简单的英文对话',
    prompt: '想和 Pilo 练习什么场景的英语？',
    icon: Languages,
    content: '练口语时，请用简单的日常英语和我对话。',
    scope: '学习',
  },
  {
    label: '生活偏好',
    detail: '咖啡少放糖',
    prompt: '你平时喜欢喝什么样的咖啡？',
    icon: Coffee,
    content: '我喜欢少糖的咖啡。',
    scope: '生活',
  },
]
function topicsFor(confirm: (d: MemoryDraft) => void) {
  return topics.map(({ scope, content, ...item }) => ({
    ...item,
    open: () => confirm({ scope, content, kind: '偏好' }),
  }))
}

export function AlbumCover({ compact, children }: { compact: boolean; children: ReactNode }) {
  const { show } = usePilo()
  return (
    <section className={'memory-cover' + (compact ? ' compact' : '')} aria-label="记忆画册">
      <img className="cover-sky" src="/art/journal-memory.webp" alt="" draggable={false} />
      <MemoryPilo />
      <div className="album-intro">
        <h2 aria-hidden="true">记忆</h2>
        <p>只记下你确认过的事，随时可以修改或忘记。</p>
        <div>
          {children}
          <button className="secondary" onClick={() => show({ type: 'settings', tab: '我的资料' })}>
            <UserRound />
            我的资料
          </button>
        </div>
      </div>
    </section>
  )
}
export function AlbumTopics({ confirm }: { confirm: (d: MemoryDraft) => void }) {
  return (
    <div className="album-topics">
      {topicsFor(confirm).map(({ label, prompt, icon: Icon, open }) => (
        <button type="button" key={label} onClick={open}>
          <span className="album-topic-icon">
            <Icon />
          </span>
          <strong>{label}</strong>
          <span>{prompt}</span>
          <ChevronRight />
        </button>
      ))}
    </div>
  )
}

export function MemoryComposer({
  layout,
  draft,
  update,
  confirm,
  autoFocus,
}: {
  layout: MemoryLayout
  draft: MemoryDraft
  update: (d: MemoryDraft) => void
  confirm: (d: MemoryDraft, suggestion?: boolean) => void
  autoFocus: boolean
}) {
  const { show } = usePilo()
  const letter = layout === 'letter'
  const companion = layout === 'companion'
  return (
    <section className={'memory-writing writing-' + layout}>
      {companion && (
        <>
          <div className="companion-sky" aria-hidden="true">
            <img src="/art/journal-memory.webp" alt="" draggable={false} />
          </div>
          <MemoryPilo />
          <h2>想让我记住什么？</h2>
        </>
      )}
      <form
        className={letter ? 'memory-letter' : 'memory-pad'}
        onSubmit={(event) => {
          event.preventDefault()
          confirm({ ...draft, content: draft.content.trim() })
        }}
      >
        {letter && (
          <>
            <h2>
              写给 Pilo <Heart aria-hidden="true" />
            </h2>
            <button
              type="button"
              className="letter-stamp"
              title="更换 Pilo 形象"
              aria-label="更换邮票上的 Pilo 形象"
              onClick={() => show({ type: 'settings', tab: '外观' })}
            >
              <MemoryPilo />
            </button>
            <svg className="postmark" aria-hidden="true" viewBox="0 0 100 40">
              {[6, 14, 22, 30].map((y) => (
                <path key={y} d={'M1 ' + y + 'q11 -5 25 0t25 0 25 0 23 0'} />
              ))}
            </svg>
          </>
        )}
        <textarea
          aria-label="写下记忆"
          placeholder={letter ? '有件小事，想让你记住…' : '比如，和我练英语时，语速慢一点…'}
          autoFocus={autoFocus}
          rows={letter ? 3 : 2}
          maxLength={800}
          value={draft.content}
          onChange={(event) => update({ ...draft, content: event.target.value })}
          onKeyDown={(event) => {
            if (
              event.key === 'Enter' &&
              !event.shiftKey &&
              !event.nativeEvent.isComposing &&
              event.keyCode !== 229
            ) {
              event.preventDefault()
              event.currentTarget.form?.requestSubmit()
            }
          }}
        />
        <div className={letter ? 'letter-tools' : 'pad-tools'}>
          {letter && (
            <>
              <div className="letter-choice">
                <Bookmark />
                <Select
                  label="记忆类别"
                  value={draft.kind}
                  values={kinds}
                  onChange={(kind) => update({ ...draft, kind })}
                />
              </div>
              <div className="letter-choice">
                <Layers />
                <Select
                  label="适用场景"
                  value={draft.scope}
                  values={scopes}
                  onChange={(scope) => update({ ...draft, scope })}
                />
              </div>
            </>
          )}
          <Ideas choices={topicsFor((data) => confirm(data, true))} />
          <button type="submit" className="primary">
            <Plus />
            新增记忆
          </button>
        </div>
      </form>
    </section>
  )
}
