import { useEffect, useState } from 'react'
import {
  Download,
  MessageCircle,
  Pin,
  PinOff,
  Search,
  Trash2,
  X,
  ArrowRight,
  ChevronRight,
} from 'lucide-react'
import { usePilo } from './context'
import { Action, Dialog, Empty, Field, IconButton, Select, Switch, scopes, kinds } from './ui'
import {
  api,
  post,
  request,
  ApiError,
  errorText,
  dateLabel,
  localDate,
  localTime,
  saveBlob,
  downloadText,
  modelLabel,
} from './net'
import type { Thread, Turn, Goal, GoalInput, ReminderInput, Recipe, MemoInput, Memo } from './types'
import Settings from './Settings'
import { ActionEditor } from './Tools'

function Find() {
  const { threads, openThread, notify } = usePilo()
  const [query, setQuery] = useState(''),
    [results, set] = useState(threads)
  useEffect(() => {
    if (!query.trim()) {
      set(threads)
      return
    }
    const c = new AbortController()
    const id = window.setTimeout(
      () =>
        api<Thread[]>('/threads?q=' + encodeURIComponent(query.trim()), 'GET', undefined, c.signal)
          .then(set)
          .catch((e) => {
            if (!c.signal.aborted) notify(errorText(e))
          }),
      140,
    )
    return () => {
      clearTimeout(id)
      c.abort()
    }
  }, [query, threads])
  return (
    <Dialog title="搜索对话" className="finder">
      <label className="search-box">
        <Search />
        <input
          data-focus
          placeholder="搜索标题或聊天内容"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
        {query && <IconButton label="清除搜索" icon={X} onClick={() => setQuery('')} />}
      </label>
      <div className="search-results">
        {results.length ? (
          results.map((t) => (
            <button key={t.id} onClick={() => openThread(t.id, t.match_turn ?? undefined)}>
              {t.pinned ? <Pin /> : <MessageCircle />}
              <span>{t.title}</span>
              <small>{dateLabel(t.updated, false)}</small>
            </button>
          ))
        ) : (
          <Empty
            avatar="reading"
            title={query ? '没有找到相关对话' : '还没有保存的对话'}
            description={query ? '试试更短的关键词。' : '新的聊天会自动出现在这里。'}
          />
        )}
      </div>
    </Dialog>
  )
}
function Manage({ item }: { item: Thread }) {
  const { notify, refresh, thread, show, confirm, newChat } = usePilo()
  const [title, set] = useState(item.title)
  async function update(data: { title?: string; pinned?: boolean }) {
    await api('/threads/' + item.id, 'PATCH', data)
    await refresh('threads')
    show(null)
  }
  async function remove() {
    await api('/threads/' + item.id, 'DELETE')
    if (thread === item.id) newChat()
    await refresh('all')
    notify('对话已删除')
  }
  async function exportChat() {
    const data = await api<Thread & { turns: Turn[] }>('/threads/' + item.id)
    downloadText(
      'Pilo-' + localDate() + '.md',
      '# ' +
        item.title +
        '\n\n' +
        data.turns.map((t) => '## 我\n\n' + t.question + '\n\n## Pilo\n\n' + t.answer).join('\n\n'),
    )
    notify('已导出对话')
  }
  return (
    <Dialog
      title="管理对话"
      footer={
        <>
          <button
            className="danger-link"
            onClick={() =>
              confirm(
                '删除这段对话？',
                '从这台 Mac 删除当前对话及相关回顾。你已单独确认的记忆会保留，可在「记忆」里移除。',
                remove,
              )
            }
          >
            <Trash2 />
            删除
          </button>
          <div className="stretch" />
          <button className="ghost" onClick={() => show(null)}>
            取消
          </button>
          <Action run={() => update({ title })} disabled={!title.trim()}>
            保存
          </Action>
        </>
      }
    >
      <Field label="对话标题">
        <input
          data-focus
          maxLength={120}
          value={title}
          onChange={(e) => set(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.nativeEvent.isComposing && title.trim()) update({ title })
          }}
        />
      </Field>
      <div className="actions">
        <Action className="secondary" run={() => update({ pinned: !item.pinned })}>
          {item.pinned ? <PinOff /> : <Pin />}
          {item.pinned ? '取消置顶' : '置顶对话'}
        </Action>
        <Action className="secondary" run={exportChat}>
          <Download />
          导出 Markdown
        </Action>
      </div>
    </Dialog>
  )
}

function MemoEditor({ data, source, onSaved }: { data?: MemoInput; source?: Memo; onSaved?: () => void }) {
  const { show, refresh, notify, confirm, turns, setTurns } = usePilo()
  const initial = data || source
  const [content, setContent] = useState(initial?.content || ''),
    [kind, setKind] = useState(initial?.kind || '偏好'),
    [scope, setScope] = useState(initial?.scope || '通用')
  const [subject, setSubject] = useState(initial?.subject || ''),
    [expires, setExpires] = useState(initial?.expires ? localTime(new Date(initial.expires)) : '')
  const [occurred, setOccurred] = useState(initial?.occurred || localDate()),
    [conflict, setConflict] = useState<Memo | null>(null)
  async function save(replace?: Memo) {
    const body: MemoInput = {
      content,
      kind,
      scope,
      subject,
      expires: expires ? new Date(expires).toISOString() : null,
      origin: initial?.origin || '',
      occurred: ['经历', '心情', '决定', '约定'].includes(kind) ? occurred || null : null,
      replaces: replace?.id,
      expected_rev: replace?.rev,
    }
    try {
      await post('/memories', { ...body, suggested_content: data?.origin ? data.content : '' })
      if (data?.origin)
        setTurns(
          turns.map((t) =>
            t.id === data.origin
              ? {
                  ...t,
                  meta: {
                    ...t.meta,
                    candidates: t.meta.candidates.filter((x) => x.content !== data.content),
                  },
                }
              : t,
          ),
        )
      await Promise.all([refresh('memories'), refresh('growth')])
      onSaved?.()
      show(null)
      notify(replace ? '记忆已更新' : '已记在这台 Mac 上')
    } catch (e) {
      if (
        e instanceof ApiError &&
        e.code === 409 &&
        typeof e.detail === 'object' &&
        e.detail !== null &&
        'conflict' in e.detail
      ) {
        setConflict(e.detail.conflict as Memo)
        return
      }
      throw e
    }
  }
  async function remove() {
    await api('/memories/' + source!.id, 'DELETE')
    await refresh('all')
    notify('已忘记这条内容')
  }
  return (
    <Dialog
      title={source ? '编辑记忆' : data?.origin ? '确认记忆' : '新增记忆'}
      className="editor"
      footer={
        <>
          {source && (
            <button
              className="danger-link"
              onClick={() =>
                confirm(
                  '忘记这条内容？',
                  '这条记忆和检索索引会删除。原对话与其他版本可单独删除。',
                  remove,
                  '忘记',
                )
              }
            >
              <Trash2 />
              忘记
            </button>
          )}
          <div className="stretch" />
          <button className="ghost" onClick={() => show(null)}>
            取消
          </button>
          <Action run={() => save(conflict || source)} disabled={content.trim().length < 2}>
            {conflict ? '替换旧偏好' : source ? '保存更改' : '确认记住'}
          </Action>
        </>
      }
    >
      <Field label="希望 Pilo 记住什么">
        <textarea
          data-focus
          rows={4}
          placeholder="例如，给领导的汇报先说结论"
          maxLength={800}
          value={content}
          onChange={(e) => {
            setContent(e.target.value)
            setConflict(null)
          }}
        />
      </Field>
      <div className="form-cols">
        <Field label="类别">
          <Select
            label="类别"
            value={kind}
            values={kinds}
            onChange={(v) => {
              setKind(v)
              setConflict(null)
            }}
          />
        </Field>
        <Field label="使用场景">
          <Select
            label="使用场景"
            value={scope}
            values={scopes}
            onChange={(v) => {
              setScope(v)
              setConflict(null)
            }}
          />
        </Field>
      </div>
      <Field label="主题（可选）" hint="同一场景和主题的偏好变更时，我会先和你核对。">
        <input
          value={subject}
          maxLength={64}
          placeholder="例如，汇报开头、称呼、某个人的名字"
          onChange={(e) => {
            setSubject(e.target.value)
            setConflict(null)
          }}
        />
      </Field>
      {['经历', '心情', '决定', '约定'].includes(kind) && (
        <Field label="发生日期">
          <input type="date" value={occurred} onChange={(e) => setOccurred(e.target.value)} />
        </Field>
      )}
      <Switch
        label="设置到期时间"
        sub="到期后不再主动引用，仍可查看和删除。"
        checked={!!expires}
        onChange={(v) => setExpires(v ? localTime(new Date(Date.now() + 7 * 86400000)) : '')}
      />
      {expires && (
        <Field label="有效期至">
          <input
            type="datetime-local"
            value={expires}
            min={localTime(new Date())}
            onChange={(e) => setExpires(e.target.value)}
          />
        </Field>
      )}
      {source && (
        <p className="caption">
          来自{source.source === '来自对话' ? '对话' : source.source} · 第 {source.rev} 版 ·{' '}
          {source.last_used ? '上次使用于 ' + dateLabel(source.last_used) : '还没有被引用'}
        </p>
      )}
      {conflict && (
        <div className="inline-alert">
          <strong>已有一条同主题的偏好</strong>
          <p>{conflict.content}</p>
          <small>替换后，旧内容会留在「历史版本」中。</small>
        </div>
      )}
    </Dialog>
  )
}

function ReminderEditor({
  data,
  turn,
  initialTitle,
}: {
  data?: ReminderInput
  turn?: string
  initialTitle?: string
}) {
  const { refresh, show, notify, turns, setTurns } = usePilo()
  const [title, setTitle] = useState(data?.title || initialTitle || ''),
    [due, setDue] = useState(localTime(data ? new Date(data.due) : new Date(Date.now() + 3600000)))
  const [period, setPeriod] = useState(data?.period || '一次'),
    [kind, setKind] = useState(data?.kind || '提醒')
  async function save() {
    const result = await post<{ id: string; duplicate: boolean }>('/reminders', {
      title,
      due: new Date(due).toISOString(),
      period,
      kind,
      origin: turn || '',
    })
    if (turn)
      setTurns(
        turns.map((t) =>
          t.id === turn ? { ...t, meta: { ...t.meta, reminder: undefined, reminder_id: result.id } } : t,
        ),
      )
    await refresh('today')
    show(null)
    notify(
      result.duplicate
        ? '已有相同提醒，没有重复添加'
        : '已安排在 ' + dateLabel(new Date(due).toISOString()),
    )
  }
  return (
    <Dialog
      title={data ? '确认提醒' : '新建提醒'}
      footer={
        <>
          <button className="ghost" onClick={() => show(null)}>
            取消
          </button>
          <Action run={save} disabled={!title.trim() || !due || Date.parse(due) <= Date.now()}>
            确认安排
          </Action>
        </>
      }
    >
      <Field label="提醒内容">
        <input
          data-focus
          maxLength={240}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder="给绿植浇水"
        />
      </Field>
      <Field label="时间">
        <input
          type="datetime-local"
          min={localTime(new Date())}
          value={due}
          onChange={(e) => setDue(e.target.value)}
        />
      </Field>
      <Field label="重复">
        <Select
          label="重复"
          value={period}
          values={['一次', '每天', '工作日', '每周', '每月', '每年']}
          onChange={setPeriod}
        />
      </Field>
      {['提醒', '关心'].includes(kind) ? (
        <Switch
          label="可以晚点再问我"
          sub={
            kind === '关心'
              ? '安静时段或专注期间会推迟，并计入主动关心次数。'
              : '按约定时间提醒，不受安静时段和专注模式影响。'
          }
          checked={kind === '关心'}
          onChange={(v) => setKind(v ? '关心' : '提醒')}
        />
      ) : (
        <p className="inline-alert">
          「{kind}」会按此时间在本机整理最新记录，受主动关心、安静时段和每日上限约束。不会自动发送到外部。
        </p>
      )}
      <p className="caption">Mac 上的 Pilo 服务运行时检查到期事项。休眠或关闭服务时的提醒在恢复后补上。</p>
    </Dialog>
  )
}
function GoalEditor({
  data,
  initialTitle,
  draft,
}: {
  data?: Goal
  initialTitle?: string
  draft?: Pick<GoalInput, 'title' | 'area' | 'description'>
}) {
  const { refresh, show, notify, confirm } = usePilo()
  const [title, setTitle] = useState(data?.title || draft?.title || initialTitle || ''),
    [description, setDescription] = useState(data?.description || draft?.description || ''),
    [area, setArea] = useState(data?.area || draft?.area || '生活'),
    [progress, setProgress] = useState(data?.progress || 0),
    [due, setDue] = useState(data?.due || '')
  async function save() {
    await api('/goals' + (data ? '/' + data.id : ''), data ? 'PUT' : 'POST', {
      title,
      description,
      area,
      progress,
      due: due || null,
    })
    await refresh('today')
    show(null)
    notify(progress === 100 ? '目标达成，辛苦了！' : '目标已保存')
  }
  return (
    <Dialog
      title={data ? '更新目标' : '新建目标'}
      footer={
        <>
          {data && (
            <button
              className="danger-link"
              onClick={() =>
                confirm('删除这个目标？', '目标和相关进度记录都将移除。', async () => {
                  await api('/goals/' + data.id, 'DELETE')
                  await refresh('today')
                })
              }
            >
              <Trash2 />
              删除
            </button>
          )}
          <div className="stretch" />
          <button className="ghost" onClick={() => show(null)}>
            取消
          </button>
          <Action run={save} disabled={!title.trim()}>
            保存目标
          </Action>
        </>
      }
    >
      <Field label="想做成的事">
        <input
          data-focus
          value={title}
          placeholder="例如，学会自由泳"
          maxLength={120}
          onChange={(e) => setTitle(e.target.value)}
        />
      </Field>
      <Field label="下一步和想法">
        <textarea
          value={description}
          rows={3}
          placeholder="准备从哪里开始？"
          maxLength={1500}
          onChange={(e) => setDescription(e.target.value)}
        />
      </Field>
      <div className="form-cols">
        <Field label="领域">
          <Select
            label="领域"
            value={area}
            values={['生活', '工作', '健康', '学习', '关系', '财务', '创作', '其他']}
            onChange={setArea}
          />
        </Field>
        <Field label="目标日期（可选）">
          <input type="date" value={due} onChange={(e) => setDue(e.target.value)} />
        </Field>
      </div>
      <Field label={'当前进度 · ' + progress + '%'}>
        <input
          type="range"
          min="0"
          max="100"
          value={progress}
          onChange={(e) => setProgress(+e.target.value)}
        />
      </Field>
    </Dialog>
  )
}

function RecipeEditor({ data, id }: { data?: Recipe; id?: string }) {
  const { show, notify, refresh } = usePilo()
  const [v, set] = useState<Recipe>(
    data || { name: '', scope: '通用', steps: '', trigger: '', positive: '', negative: '' },
  )
  function field(key: keyof Recipe, label: string, placeholder: string) {
    const props = {
      value: v[key],
      placeholder,
      onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
        set({ ...v, [key]: e.target.value }),
    }
    return (
      <Field label={label}>
        {key === 'steps' ? (
          <textarea {...props} rows={4} maxLength={1200} />
        ) : (
          <input {...props} maxLength={key === 'name' ? 40 : key === 'trigger' ? 48 : 200} />
        )}
      </Field>
    )
  }
  async function save() {
    await post('/skills' + (id ? '/' + id + '/versions' : ''), v)
    await refresh('growth')
    show(null)
    notify('已存为草稿，检查通过后可以启用')
  }
  return (
    <Dialog
      title={id ? '创建新版本' : '起草一个技能'}
      footer={
        <>
          <button className="ghost" onClick={() => show(null)}>
            取消
          </button>
          <Action run={save} disabled={Object.values(v).some((s) => !s.trim())}>
            保存草稿
          </Action>
        </>
      }
    >
      {field('name', '名称', '例如，会议小结')}
      <div className="form-cols">
        {field('trigger', '触发词', '会议')}
        <Field label="使用场景">
          <Select
            label="使用场景"
            value={v.scope}
            values={scopes}
            onChange={(scope) => set({ ...v, scope })}
          />
        </Field>
      </div>
      {field('steps', 'Pilo 应该怎么做', '说明回答的顺序、格式和需要保留的细节。')}
      {field('positive', '应该使用的例子', '帮我整理会议记录')}
      {field('negative', '不该使用的例子', '随便聊聊')}
      <p className="caption">
        只保存回答方法。技能不会自行执行代码、发消息或取得新的工具权限。请用虚构的测试内容。
      </p>
    </Dialog>
  )
}
function Feedback({ data: t }: { data: Turn }) {
  const { show, refresh, notify, turns, setTurns } = usePilo()
  const [text, set] = useState(t.feedback)
  async function save(rating: number) {
    const feedback = rating ? text : ''
    await post('/turns/' + t.id + '/feedback', { feedback, rating })
    setTurns(turns.map((x) => (x.id === t.id ? { ...x, rating, feedback } : x)))
    await refresh('growth')
    show(null)
    notify(rating ? '反馈已保留，可以在「成长」查看' : '已移除反馈')
  }
  return (
    <Dialog
      title="希望我下次怎么做？"
      footer={
        <>
          {t.rating !== 0 && (
            <Action className="ghost" run={() => save(0)}>
              撤回反馈
            </Action>
          )}
          <div className="stretch" />
          <button className="ghost" onClick={() => show(null)}>
            取消
          </button>
          <Action run={() => save(-1)}>保存反馈</Action>
        </>
      }
    >
      <Field label="哪里可以改进" hint="这只是一条反馈。长期偏好需要你另外确认。">
        <textarea
          rows={4}
          maxLength={600}
          value={text}
          placeholder="例如，我更希望你先说结论。"
          data-focus
          onChange={(e) => set(e.target.value)}
        />
      </Field>
    </Dialog>
  )
}
function Trace({ data: t }: { data: Turn }) {
  const { memories, show } = usePilo(),
    m = t.meta,
    usage = m.usage
  return (
    <Dialog title="这次回答" className="trace-dialog">
      {m.transient && (
        <p className="inline-alert">按你的要求，这一轮只在窗口里显示，离开后不会进入历史。</p>
      )}
      {m.context_excluded && <p className="caption">这一轮没有带入过去的对话、资料、记忆或技能。</p>}
      <div className="info-row">
        <span>对话方式</span>
        <strong>
          {m.mode} · {m.mood}
        </strong>
      </div>
      <div className="info-row">
        <span>模型</span>
        <strong>{usage.input || usage.output ? modelLabel(m.model) : '本机规则'}</strong>
      </div>
      <div className="info-row">
        <span>用时</span>
        <strong>{usage.seconds.toFixed(1)} 秒</strong>
      </div>
      <div className="info-row">
        <span>Token 用量</span>
        <strong>
          输入 {usage.input} · 输出 {usage.output}
        </strong>
      </div>
      {m.model.startsWith('cloud:') && (
        <div className="info-row">
          <span>预计费用</span>
          <strong>{usage.cost === null ? '未设置单价' : 'US$ ' + usage.cost}</strong>
        </div>
      )}
      <div className="info-row">
        <span>对话上下文</span>
        <strong>
          {m.context_turns || 0} 轮{m.compact_context ? '和更早的发言节选' : ''}
        </strong>
      </div>
      <div className="info-row">
        <span>使用技能</span>
        <strong>{m.skill ? m.skill.name + ' · 第 ' + m.skill.version + ' 版' : '无'}</strong>
      </div>
      <div className="info-row">
        <span>参考记忆</span>
        <strong>{m.used.length} 条</strong>
      </div>
      {m.used.map((id) => {
        const memo = memories.find((r) => r.id === id)
        return memo ? (
          <button key={id} className="item-link" onClick={() => show({ type: 'memo', source: memo })}>
            {memo.content}
            <ChevronRight />
          </button>
        ) : (
          <p key={id} className="caption">
            这条记忆已移除。
          </p>
        )
      })}
      <p className="caption">
        表达状态是根据这轮话和上下文选择的回应方式。它不代表对你的性格或情绪作出了判断。
      </p>
    </Dialog>
  )
}
function Notices() {
  const { today, refresh, show, go, save, notify } = usePilo()
  async function hide(id: string, action: string) {
    if (action === 'delete') await api('/notices/' + id, 'DELETE')
    else await post('/notices/' + id + '/' + action, action === 'snooze' ? { minutes: 10 } : undefined)
    if (action === 'mute') {
      await save({})
      notify('已关闭这类主动消息，可在提醒偏好中重新开启')
    }
    await refresh('today')
  }
  return (
    <Dialog
      title="消息"
      footer={
        <>
          <button className="ghost" onClick={() => show({ type: 'settings', tab: '提醒' })}>
            提醒偏好
          </button>
          <div className="stretch" />
          <button className="secondary" onClick={() => go('今日')}>
            去看今日
            <ArrowRight />
          </button>
        </>
      }
    >
      {!today.notices.length && (
        <Empty avatar="sitting" title="现在很安静" description="到时间的提醒和主动关心会出现在这里。" />
      )}
      {today.notices.map((n) => (
        <div key={n.id} className="notice-row">
          <div className="row">
            {!n.read && <span className="signal ready" />}
            <strong>{n.title}</strong>
          </div>
          <p>
            {n.detail} · {dateLabel(n.created)}
          </p>
          <div className="actions">
            {['回顾', '每周回顾', '记忆', '决定', '记忆复核'].includes(n.kind) && (
              <button className="text-btn" onClick={() => go(n.kind.includes('回顾') ? '成长' : '记忆')}>
                去看看
                <ArrowRight />
              </button>
            )}
            {!n.read && (
              <Action className="text-btn" run={() => hide(n.id, 'read')}>
                标为已读
              </Action>
            )}
            <Action className="text-btn" run={() => hide(n.id, 'snooze')}>
              10 分钟后提醒
            </Action>
            {['目标', '回顾', '记忆', '决定'].includes(n.kind) && (
              <Action className="text-btn" run={() => hide(n.id, 'mute')}>
                不再推送这类消息
              </Action>
            )}
            <Action className="text-btn" run={() => hide(n.id, 'delete')}>
              移除
            </Action>
          </div>
        </div>
      ))}
    </Dialog>
  )
}
function Export({ text }: { text: string }) {
  const { show, notify } = usePilo(),
    [format, setFormat] = useState('Word'),
    [name, setName] = useState('Pilo · ' + localDate())
  async function download() {
    const ext: Record<string, string> = {
      Word: 'docx',
      PDF: 'pdf',
      Markdown: 'md',
      演示文稿: 'pptx',
      Excel: 'xlsx',
      邮件草稿: 'eml',
    }
    const file = ext[format]
    if (file === 'md') downloadText(name + '.md', text)
    else {
      const res = await request('/documents', 'POST', { text, title: name, format: file })
      saveBlob(await res.blob(), name + '.' + file)
    }
    show(null)
    notify('文件已生成')
  }
  return (
    <Dialog
      title="导出回答"
      footer={
        <>
          <button className="ghost" onClick={() => show(null)}>
            取消
          </button>
          <Action run={download} disabled={!name.trim()}>
            <Download />
            下载文件
          </Action>
        </>
      }
    >
      <Field label="文件名">
        <input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} />
      </Field>
      <Field label="格式">
        <Select
          label="格式"
          value={format}
          values={['Word', 'PDF', 'Markdown', '演示文稿', 'Excel', '邮件草稿']}
          onChange={setFormat}
        />
      </Field>
      <p className="caption">只导出这条回答。邮件草稿是本机文件，不会自动发送。</p>
    </Dialog>
  )
}
export default function Dialogs() {
  const { modal: m, show, files, setFiles } = usePilo()
  if (!m) return null
  switch (m.type) {
    case 'settings':
      return <Settings initial={m.tab} />
    case 'search':
      return <Find />
    case 'thread':
      return <Manage {...m} />
    case 'memo':
      return <MemoEditor {...m} />
    case 'reminder':
      return <ReminderEditor {...m} />
    case 'goal':
      return <GoalEditor {...m} />
    case 'feedback':
      return <Feedback {...m} />
    case 'recipe':
      return <RecipeEditor {...m} />
    case 'trace':
      return <Trace {...m} />
    case 'export':
      return <Export {...m} />
    case 'action':
      return (
        <ActionEditor
          key={m.kind + String((m.data?.card as { id?: string } | undefined)?.id || '')}
          {...m}
        />
      )
    case 'notices':
      return <Notices />
    case 'file':
      return (
        <Dialog
          title={m.data.name}
          footer={
            <>
              <button
                className="danger-link"
                onClick={() => {
                  setFiles(files.filter((f) => f !== m.data))
                  show(null)
                }}
              >
                移除附件
              </button>
              <div className="stretch" />
              <button className="secondary" onClick={() => show(null)}>
                完成
              </button>
            </>
          }
        >
          <p className="caption">
            先核对提取结果。发送时，每份资料最多取前 {Math.floor(12000 / Math.max(1, files.length))}{' '}
            个字。原文件不会添加到历史。
          </p>
          <pre className="file-text">{m.data.text}</pre>
        </Dialog>
      )
    case 'confirm':
      return (
        <Dialog
          title={m.title}
          className="confirm"
          footer={
            <>
              <button className="ghost" onClick={() => show(null)}>
                取消
              </button>
              <Action
                className={m.danger ? 'danger' : 'primary'}
                run={async () => {
                  show(null)
                  await m.run()
                }}
              >
                {m.label}
              </Action>
            </>
          }
        >
          <p className="support">{m.message}</p>
        </Dialog>
      )
    default:
      return null
  }
}
