import About from './About'
import { JournalScene, JournalBar } from './Journal'
import {
  AlbumCover,
  AlbumTopics,
  blankMemory,
  LayoutPicker,
  MemoryComposer,
  useMemoryLayout,
  ViewPicker,
  type MemoryDraft,
} from './MemoryLayouts'
import { useEffect, useState } from 'react'
import {
  ArrowUpRight,
  ArrowLeft,
  LockKeyhole,
  ChevronRight,
  Link2,
  Pencil,
  Plus,
  RotateCcw,
  Search,
  Sparkles,
  Trash2,
  UserRound,
  X,
} from 'lucide-react'
import { usePilo } from './context'
import { Action, IconButton, Select, kinds, scopes } from './ui'
import { api, post, dateLabel, localDate, awake, errorText } from './net'
import type { Memo, Network as GraphData } from './types'

function Graph() {
  const { memories, show, today, notify } = usePilo(),
    [data, set] = useState<GraphData>(),
    [key, pick] = useState('')
  useEffect(() => {
    api<GraphData>('/graph')
      .then((value) => {
        set(value)
        pick(value.links[0]?.a || value.nodes[0]?.id || '')
      })
      .catch((e) => notify(errorText(e)))
  }, [memories, today.goals.length])
  const center = data?.nodes.find((n) => n.id === key)
  if (!data) return <p className="caption">正在整理关联…</p>
  if (!center)
    return (
      <JournalScene
        scene="memory"
        title="从第一条记忆开始"
        description="你确认的知识、人物、决定和长期目标会在这里串起来。"
      />
    )
  const near = data.links
    .filter((r) => r.a === key || r.b === key)
    .map((l) => ({ node: data.nodes.find((n) => n.id === (l.a === key ? l.b : l.a))!, reason: l.reason }))
  const shown = near.slice(0, 7)
  function edit() {
    if (key.startsWith('m:')) show({ type: 'memo', source: memories.find((m) => 'm:' + m.id === key) })
    else show({ type: 'goal', data: today.goals.find((g) => 'g:' + g.id === key) })
  }
  return (
    <>
      <div className="graph-choose">
        <label>从这里出发</label>
        <span className="select-wrap">
          <select aria-label="关联起点" value={key} onChange={(e) => pick(e.target.value)}>
            {data.nodes.map((n) => (
              <option key={n.id} value={n.id}>
                {n.kind} · {n.name}
              </option>
            ))}
          </select>
        </span>
      </div>
      <div className="graph-map">
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          {shown.map(({ node }, i) => {
            const a = (Math.PI * 2 * i) / shown.length - Math.PI / 2
            return (
              <line
                key={node.id}
                x1="50"
                y1="50"
                x2={50 + 32 * Math.cos(a)}
                y2={50 + 35 * Math.sin(a)}
                stroke="currentColor"
                vectorEffect="non-scaling-stroke"
                strokeWidth="1.4"
                strokeDasharray="4 4"
              />
            )
          })}
        </svg>
        <button className="node center" onClick={edit}>
          <small>{center.kind}</small>
          <span>{center.name}</span>
        </button>
        {shown.map(({ node, reason }, i) => {
          const a = (Math.PI * 2 * i) / shown.length - Math.PI / 2
          return (
            <button
              key={node.id}
              className="node"
              title={node.text + ' · ' + reason}
              style={{ left: 50 + 32 * Math.cos(a) + '%', top: 50 + 35 * Math.sin(a) + '%' }}
              onClick={() => pick(node.id)}
            >
              <small>{node.kind}</small>
              <span>{node.name}</span>
            </button>
          )
        })}
      </div>
      <div className="sheet graph-detail">
        <div className="section-head">
          <h3>{center.name}</h3>
          <IconButton label="编辑当前记录" icon={Pencil} onClick={edit} />
        </div>
        <p className="support">{center.text}</p>
        <small>
          {near.length
            ? '以下关联根据共同词语或场景生成，仅供参考。'
            : '还没找到相同场景或关键词的其他记录。'}
        </small>
        {near.map(({ node, reason }) => (
          <button key={node.id} onClick={() => pick(node.id)}>
            <Link2 />
            <span>{node.name}</span>
            <small>{reason}</small>
            <ChevronRight />
          </button>
        ))}
      </div>
    </>
  )
}

function MemoEntry({ memo: m, history, timeline }: { memo: Memo; history?: boolean; timeline?: boolean }) {
  const { show, confirm, refresh, notify, openThread } = usePilo()
  const expired = !!m.expires && !awake(m.expires)
  async function remove() {
    await api('/memories/' + m.id, 'DELETE')
    await refresh('all')
    notify('已忘记这条内容')
  }
  async function restore() {
    await post('/memories/' + m.id + '/restore')
    await refresh('memories')
    notify('已恢复选中的版本')
  }
  return (
    <article className={'memo-entry ' + (timeline ? 'timeline' : '')}>
      {timeline && <time>{m.occurred || localDate(new Date(m.created))}</time>}
      <div className="memo-core">
        <div className="memo-top">
          <span className="category">{m.kind}</span>
          <span>{m.scope}</span>
          {m.subject && <span>{m.subject}</span>}
          {m.rev > 1 && <span>第 {m.rev} 版</span>}
          {expired && <span className="warn">已到期</span>}
          {!m.enabled && !expired && <span>已更替</span>}
          <div className="stretch" />
          {!history && (
            <IconButton icon={Pencil} label="编辑记忆" onClick={() => show({ type: 'memo', source: m })} />
          )}
          {history && !expired && (
            <IconButton
              icon={RotateCcw}
              label="恢复此版本"
              onClick={() =>
                confirm('恢复第 ' + m.rev + ' 版？', '恢复后，当前版本将移到历史。', restore, '恢复', false)
              }
            />
          )}
          <IconButton
            icon={Trash2}
            label="忘记这条内容"
            onClick={() =>
              confirm('忘记这条内容？', '将移除记忆和检索索引，原对话及其他版本仍然保留。', remove, '忘记')
            }
          />
        </div>
        <p>{m.content}</p>
        <div className="memo-meta">
          <span>{dateLabel(m.updated, false)}</span>
          <span>{m.source}</span>
          {m.expires && <span>有效至 {dateLabel(m.expires)}</span>}
          {m.last_used && <span>上次引用于 {dateLabel(m.last_used, false)}</span>}
          {!!m.origin && (
            <Action
              className="text-btn"
              run={async () => {
                const { thread } = await api<{ thread: string }>('/turns/' + m.origin + '/source')
                openThread(thread, m.origin)
              }}
            >
              原对话
              <ArrowUpRight />
            </Action>
          )}
        </div>
      </div>
    </article>
  )
}
export default function Memories() {
  const { cfg, show, memories, growth } = usePilo()
  const { layout, choose: chooseLayout } = useMemoryLayout()
  const [draft, update] = useState(blankMemory)
  const [adding, setAdding] = useState(false)
  const [view, change] = useState('全部记忆'),
    [query, search] = useState(''),
    [scope, choose] = useState('所有场景'),
    [kind, filter] = useState('所有类别')
  const active = memories.filter((m) => m.enabled && (!m.expires || awake(m.expires)))
  const old = memories.filter((m) => !active.includes(m))
  const timeline = view === '时光线',
    history = view === '历史版本'
  const subset = history
    ? old
    : timeline
      ? active
          .filter((m) => ['经历', '心情', '约定', '决定', '关系'].includes(m.kind))
          .sort((a, b) => (b.occurred || b.created).localeCompare(a.occurred || a.created))
      : active
  const visible = subset.filter(
    (m) =>
      (scope === '所有场景' || m.scope === scope) &&
      (kind === '所有类别' || kind === m.kind) &&
      [m.content, m.subject].join('').toLowerCase().includes(query.trim().toLowerCase()),
  )
  if (!layout) return null
  const views = [
    { name: '全部记忆', badge: active.length || undefined },
    {
      name: '关于我',
      badge: growth.pending.length
        ? growth.pending.length + ' 待确认'
        : growth.observed.length
          ? growth.observed.length + ' 条观察'
          : undefined,
    },
    { name: '时光线' },
    { name: '关联图' },
    { name: '历史版本' },
  ]
  const album = layout === 'album'
  const empty = view === '全部记忆' && !active.length
  const writing = view === '全部记忆' && (adding || (empty && !album))
  const hasDraft = !!draft.content || draft.kind !== blankMemory.kind || draft.scope !== blankMemory.scope
  function pickView(next: string) {
    change(next)
    setAdding(false)
    search('')
    filter('所有类别')
    choose('所有场景')
  }
  function confirmDraft(data: MemoryDraft, suggestion = false) {
    show({
      type: 'memo',
      data,
      onSaved: () => {
        if (!suggestion) update(blankMemory)
        pickView('全部记忆')
      },
    })
  }
  const compose = writing ? (
    (album || active.length > 0) && (
      <button className="secondary" onClick={() => setAdding(false)}>
        <ArrowLeft />
        {active.length ? '返回列表' : '收起'}
      </button>
    )
  ) : (
    <button
      className="primary"
      onClick={() => {
        pickView('全部记忆')
        setAdding(true)
      }}
    >
      <Plus />
      {hasDraft ? '继续写' : '新增记忆'}
    </button>
  )
  return (
    <div className={'journal-page memory-page layout-' + layout}>
      {album && <AlbumCover compact={!empty}>{compose}</AlbumCover>}
      <JournalBar
        title="记忆"
        compact={<ViewPicker current={view} views={views} change={pickView} />}
        actions={
          <>
            {!album && (
              <button
                className="journal-tool"
                title="我的资料"
                onClick={() => show({ type: 'settings', tab: '我的资料' })}
                aria-label="我的资料"
              >
                <UserRound />
                <span>我的资料</span>
              </button>
            )}
            <button
              className="journal-tool"
              aria-label="记忆与隐私设置"
              title="记忆与隐私设置"
              onClick={() => show({ type: 'settings', tab: '隐私' })}
            >
              <LockKeyhole />
              <span>{cfg.personalization ? '隐私设置' : '个性化已关'}</span>
            </button>
            {!album && compose}
            <LayoutPicker
              layout={layout}
              choose={(next) => {
                if (next === 'album' && writing && hasDraft) setAdding(true)
                void chooseLayout(next)
              }}
            />
          </>
        }
      >
        {views.map(({ name, badge }) => (
          <button
            key={name}
            aria-pressed={view === name}
            className={view === name ? 'selected' : ''}
            onClick={() => pickView(name)}
          >
            {name}
            {!!badge && <small>{badge}</small>}
          </button>
        ))}
      </JournalBar>
      {writing ? (
        <MemoryComposer
          layout={layout}
          draft={draft}
          update={update}
          confirm={confirmDraft}
          autoFocus={adding}
        />
      ) : empty ? (
        <AlbumTopics confirm={(data) => confirmDraft(data, true)} />
      ) : view === '关于我' ? (
        <About />
      ) : view === '关联图' ? (
        <Graph />
      ) : (
        <>
          {!!subset.length && (
            <div className="filterbar">
              <label className="search-box">
                <Search />
                <input value={query} onChange={(e) => search(e.target.value)} placeholder="搜索记忆" />
                {query && <IconButton label="清空" icon={X} onClick={() => search('')} />}
              </label>
              <Select label="筛选类别" value={kind} values={['所有类别', ...kinds]} onChange={filter} />
              <Select label="筛选场景" value={scope} values={['所有场景', ...scopes]} onChange={choose} />
            </div>
          )}
          {visible.length ? (
            <div className={timeline ? 'memo-timeline' : 'sheet memo-list'}>
              {visible.map((m) => (
                <MemoEntry key={m.id} memo={m} history={history} timeline={timeline} />
              ))}
            </div>
          ) : (
            <JournalScene
              scene="memory"
              title={
                subset.length ? '没有相符的记忆' : history ? '暂时没有旧版本' : '哪一刻，想多记一会儿？'
              }
              description={
                subset.length
                  ? '换个关键词或筛选条件试试。'
                  : history
                    ? '修改过的旧内容和已到期的记忆会留在这里。'
                    : '记下经历、心情、约定或决定，按发生的日子慢慢翻看。'
              }
            >
              {subset.length ? (
                <button
                  className="secondary"
                  onClick={() => {
                    search('')
                    choose('所有场景')
                    filter('所有类别')
                  }}
                >
                  清除筛选
                </button>
              ) : timeline ? (
                <button
                  className="secondary"
                  onClick={() => show({ type: 'memo', data: { scope: '通用', kind: '经历', content: '' } })}
                >
                  <Plus />
                  记录这一刻
                </button>
              ) : null}
            </JournalScene>
          )}
        </>
      )}
      {!writing &&
        view === '全部记忆' &&
        visible.length > 0 &&
        !!(growth.pending.length + growth.observed.length) && (
          <button className="sheet observation observations-open" onClick={() => pickView('关于我')}>
            <Sparkles />
            <span>
              还有 {growth.pending.length} 条待确认的记忆，{growth.observed.length} 条近期观察
            </span>
            <ChevronRight />
          </button>
        )}
    </div>
  )
}
