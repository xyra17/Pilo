import { useEffect, useRef, useState } from 'react'
import {
  Bell,
  Check,
  Cloud,
  Download,
  Feather,
  Laptop,
  LockKeyhole,
  Monitor,
  Moon,
  Palette,
  RefreshCw,
  ShieldCheck,
  Shuffle,
  Square,
  Smartphone,
  Sun,
  Sunset,
  Upload,
  UserRound,
  Volume2,
} from 'lucide-react'
import { Action, Dialog, Field, Pilo, Pick, Select, Segments, Switch, outfits, lookFor } from './ui'
import { usePilo } from './context'
import { api, post, request, errorText, dateLabel, saveBlob, modelLabel, localDate, awake } from './net'
import VoiceSettings from './VoiceSettings'
import { say, stopSpeaking, useReading } from './speech'
import wardrobe from './wardrobe.json'
import { inMacApp, notificationPermission } from './notifications'
import type { Config, SettingsTab } from './types'
import { DeviceSettings } from './devices'
const tabs = [
  ['我的资料', UserRound],
  ['外观', Palette],
  ['性格', Feather],
  ['模型', Monitor],
  ['声音', Volume2],
  ['提醒', Bell],
  ['隐私', LockKeyhole],
  ['设备', Smartphone],
] as const
function Profile() {
  const { cfg, save, notify } = usePilo()
  const [data, set] = useState({
    nickname: cfg.nickname,
    role: cfg.role,
    about: cfg.about,
    interests: cfg.interests,
    values: cfg.values,
  })
  const dirty = Object.entries(data).some(([k, v]) => v !== cfg[k as keyof Config])
  return (
    <>
      <div className="profile-heading">
        <span className="profile-avatar">
          {data.nickname ? Array.from(data.nickname)[0] : <UserRound />}
        </span>
        <div>
          <h3>{data.nickname || '认识一下你'}</h3>
          <p>只填你想让我知道的部分，随时可以修改或清空。</p>
        </div>
      </div>
      <div className="form-cols">
        <Field label="怎么称呼你">
          <input
            maxLength={40}
            placeholder="名字或昵称"
            value={data.nickname}
            onChange={(e) => set({ ...data, nickname: e.target.value })}
          />
        </Field>
        <Field label="当前角色">
          <input
            maxLength={120}
            placeholder="例如，产品设计师"
            value={data.role}
            onChange={(e) => set({ ...data, role: e.target.value })}
          />
        </Field>
      </div>
      <Field label="关于你">
        <textarea
          maxLength={1200}
          rows={3}
          placeholder="想让我了解的日常、作息和相处方式"
          value={data.about}
          onChange={(e) => set({ ...data, about: e.target.value })}
        />
      </Field>
      <Field label="最近在关注什么">
        <input
          maxLength={500}
          placeholder="工作项目、兴趣、想学的东西…"
          value={data.interests}
          onChange={(e) => set({ ...data, interests: e.target.value })}
        />
      </Field>
      <Field label="你看重的事">
        <input
          maxLength={500}
          placeholder="做决定时，希望我帮你留意什么？"
          value={data.values}
          onChange={(e) => set({ ...data, values: e.target.value })}
        />
      </Field>
      <div className="actions end">
        <Action
          run={async () => {
            await save(data)
            notify('资料已保存在本机')
          }}
          disabled={!dirty}
        >
          保存资料
        </Action>
      </div>
    </>
  )
}
function Appearance() {
  const { cfg, save, notify } = usePilo()
  const [selected, choose] = useState(cfg.avatar)
  const [collection, browse] = useState(cfg.avatar === 'ink' ? '云上日常' : wardrobe[cfg.avatar].collection)
  const picked = useRef(new Set<string>([cfg.avatar]))
  const reading = useReading()
  const previewing = reading?.id === 'outfit'
  const [pose, setPose] = useState(cfg.ink_pose)
  const current = selected === cfg.avatar && (selected !== 'ink' || pose === cfg.ink_pose)
  const outfit = wardrobe[selected]
  useEffect(() => () => stopSpeaking('outfit'), [])
  function tryOn(id: Config['avatar']) {
    stopSpeaking('outfit')
    picked.current.add(id)
    choose(id)
    browse(wardrobe[id].collection)
  }
  function surprise() {
    let options = outfits.filter((o) => !picked.current.has(o.id) && o.id !== cfg.avatar)
    if (!options.length) {
      picked.current.clear()
      options = outfits.filter((o) => o.id !== selected && o.id !== cfg.avatar)
    }
    tryOn(options[Math.floor(Math.random() * options.length)].id)
  }
  return (
    <>
      <div className="wardrobe-heading">
        <h2>Pilo 的衣橱</h2>
        <button className="shuffle-look" onClick={surprise}>
          <Shuffle />
          帮我挑
        </button>
      </div>
      <div
        className={'try-on' + (previewing && !reading.loading ? ' telling' : '')}
        data-wash={outfit.wash}
      >
        <Pilo key={selected} avatar={lookFor(selected, pose)} alt={outfit.name + '预览'} />
        <div>
          <div className="outfit-name">
            <h3 aria-live="polite">{outfit.name}</h3>
            <button
              className="outfit-speak"
              aria-label={previewing ? '停止这句' : '听听这句'}
              title={previewing ? '停止这句' : '听听这句'}
              onClick={() => say({ id: 'outfit', text: outfit.desc, cfg, notify })}
            >
              {previewing ? <Square /> : <Volume2 />}
            </button>
          </div>
          <p>{outfit.desc}</p>
          <Action
            className={current ? 'current-outfit' : 'small-primary'}
            disabled={current}
            run={async () => {
              await save({ avatar: selected, ...(selected === 'ink' ? { ink_pose: pose } : {}) })
              notify('已经换好啦')
            }}
          >
            {current ? (
              <>
                <Check />
                正在使用
              </>
            ) : selected === cfg.avatar ? (
              '换成这个姿态'
            ) : (
              '换成这个形象'
            )}
          </Action>
        </div>
      </div>
      <nav className="wardrobe-tabs" aria-label="衣橱分组">
        {['云上日常', '奇妙冒险', '经典'].map((group) => (
          <button key={group} aria-pressed={collection === group} onClick={() => browse(group)}>
            {group}
          </button>
        ))}
      </nav>
      <div className="outfits" role="group" aria-label="选择形象">
        {outfits
          .filter((o) => o.collection === collection)
          .map((o) => (
            <button
              key={o.id}
              aria-label={o.name}
              data-wash={o.wash}
              className={selected === o.id ? 'chosen' : ''}
              aria-pressed={selected === o.id}
              onClick={() => tryOn(o.id)}
            >
              <Pilo avatar={o.id} alt="" />
              <span>{o.name}</span>
              {cfg.avatar === o.id && (
                <i aria-label="正在使用">
                  <Check />
                </i>
              )}
            </button>
          ))}
      </div>
      {selected === 'ink' && (
        <div className="pose-picker">
          <Segments
            label="黑框眼镜姿态"
            value={pose}
            choices={['随场景', '招手', '阅读', '倾听']}
            onChange={(p) => setPose(p as Config['ink_pose'])}
          />
          <small>
            {pose === '随场景' ? '看资料时翻开书，听你说话时戴上耳机。' : '一直保持这个姿态，随时可以换。'}
          </small>
        </div>
      )}
      <hr />
      <div>
        <h3>背景</h3>
        <p>换一种光线，聊天记录和记忆都会保留。</p>
      </div>
      <div className="themes">
        {(
          [
            ['晴空', Sun],
            ['暮色', Sunset],
            ['月夜', Moon],
            ['跟随系统', Laptop],
          ] as const
        ).map(([v, Icon]) => (
          <button
            key={v}
            aria-pressed={cfg.background === v}
            className={cfg.background === v ? 'chosen' : ''}
            onClick={() => save({ background: v })}
          >
            <span>
              <Icon />
            </span>
            {v}
          </button>
        ))}
      </div>
    </>
  )
}
function Persona() {
  const { cfg, save, notify } = usePilo(),
    [style, set] = useState(cfg.style)
  const [info, view] = useState<{ identity: string; boundaries: string }>()
  useEffect(() => {
    api<{ identity: string; boundaries: string }>('/identity')
      .then(view)
      .catch((e) => notify(errorText(e)))
  }, [])
  return (
    <>
      <div className="profile-heading">
        <Pilo avatar={lookFor(cfg.avatar, cfg.ink_pose)} small />
        <div>
          <h3>你熟悉的 Pilo</h3>
          <p>换模型、换形象，也会沿用这份相处方式。</p>
        </div>
      </div>
      <Field label="说话语气">
        <Segments
          label="说话语气"
          value={cfg.tone}
          choices={['温柔', '坦率', '轻松', '理性']}
          onChange={(tone) => save({ tone })}
        />
      </Field>
      <Field label="回答长度">
        <Segments
          label="回答长度"
          value={cfg.detail}
          choices={['简短', '适中', '详细']}
          onChange={(detail) => save({ detail })}
        />
      </Field>
      <Field label="相处偏好">
        <textarea
          value={style}
          rows={4}
          placeholder="例如，别急着鼓励我，有不同意见就直说。"
          onChange={(e) => set(e.target.value)}
          maxLength={800}
        />
      </Field>
      <div className="actions end">
        <Action
          disabled={style === cfg.style}
          run={async () => {
            await save({ style })
            notify('已更新相处偏好')
          }}
        >
          保存偏好
        </Action>
      </div>
      <details>
        <summary>查看 Pilo 的身份与边界</summary>
        <p className="linebreak">{info?.identity}</p>
        <p className="linebreak">{info?.boundaries}</p>
      </details>
    </>
  )
}
function Models() {
  const { status, refresh, cfg, save, notify } = usePilo()
  const [usage, set] = useState<
    { model: string; turns: number; input: number; output: number; cost: number }[]
  >([])
  const [temp, change] = useState(cfg.temperature)
  useEffect(() => {
    api<typeof usage>('/usage')
      .then(set)
      .catch((e) => notify(errorText(e)))
  }, [])
  return (
    <>
      <div className="setting-row">
        <div>
          <h3>对话模型</h3>
          <p>本机优先。断开时不会自动切到云端。</p>
        </div>
        <Action className="secondary" run={() => refresh('status')}>
          <RefreshCw />
          刷新
        </Action>
      </div>
      <div className="model-list">
        {status.models.map((model) => (
          <Pick key={model} selected={status.model === model} onClick={() => save({ model })}>
            {model.startsWith('cloud:') ? <Cloud /> : <Monitor />}
            <span>
              {modelLabel(model)}
              <small>{model.startsWith('cloud:') ? status.cloud_host : '这台 Mac · Ollama'}</small>
            </span>
          </Pick>
        ))}
      </div>
      {!status.ready && (
        <p className="inline-alert">
          当前模型 {status.model} 不可用。请确认 Ollama 正在运行，并已安装相应模型。
        </p>
      )}
      <div className="setting-row">
        <div>
          <strong>回答的发散程度</strong>
          <p>较低更稳定，较高更灵活。</p>
        </div>
        <span className="range-control">
          <input
            type="range"
            min="0"
            max="1.5"
            step=".05"
            aria-label="发散程度"
            value={temp}
            onChange={(e) => change(+e.target.value)}
            onPointerUp={(e) => save({ temperature: +e.currentTarget.value })}
            onKeyUp={(e) => save({ temperature: +e.currentTarget.value })}
          />
          {temp.toFixed(2)}
        </span>
      </div>
      <div className="setting-row">
        <div>
          <strong>最长回答</strong>
          <p>每次生成的 Token 上限</p>
        </div>
        <Select
          label="最长回答"
          value={String(cfg.max_tokens)}
          values={['512', '1024', '1600', '2048', '4096', '8192']}
          onChange={(v) => save({ max_tokens: Number(v) })}
        />
      </div>
      <hr />
      <Switch
        label="允许云端模型"
        sub={
          status.cloud_available
            ? '已配置 ' + status.cloud_host + '，每轮发送前都会确认。'
            : '尚未配置。可在启动时设置兼容服务地址、模型名称和密钥。'
        }
        checked={cfg.cloud}
        onChange={(cloud) => save({ cloud })}
        disabled={!status.cloud_available}
      />
      {cfg.cloud && (
        <Switch
          label="允许云端参考资料和记忆"
          sub="仅在选中云端模型并确认发送后生效。"
          checked={cfg.share_profile_cloud}
          onChange={(share_profile_cloud) => save({ share_profile_cloud })}
        />
      )}
      <details>
        <summary>查看累计用量</summary>
        {usage.map((u) => (
          <div className="usage-row" key={u.model}>
            <strong>
              {modelLabel(u.model)} · {u.turns} 轮
            </strong>
            <p>
              输入 {u.input} · 输出 {u.output} Token{u.cost > 0 ? ' · 约 US$ ' + u.cost.toFixed(4) : ''}
            </p>
          </div>
        ))}
        <p>
          统计已完成的普通对话、本机技能对比和微信草稿。删除对话后保留不含内容的计数。云端费用按已配置的单价估算。
        </p>
      </details>
    </>
  )
}
function Attention() {
  const { cfg, save, notify } = usePilo()
  const [notifyState, set] = useState('checking')
  useEffect(() => {
    notificationPermission()
      .then(set)
      .catch(() => set('unsupported'))
  }, [])
  const focused = awake(cfg.focus_until)
  return (
    <>
      <Switch
        label="允许 Pilo 主动关心"
        sub="根据目标日期、你安排的关心和当天交流量生成消息。"
        checked={cfg.proactive}
        onChange={(proactive) => save({ proactive })}
      />
      {cfg.proactive && (
        <details className="nudge-options">
          <summary>选择哪些事情可以主动提起</summary>
          <Switch
            label="临近目标日期"
            checked={cfg.nudge_goals}
            onChange={(nudge_goals) => save({ nudge_goals })}
          />
          <Switch
            label="聊得多时，傍晚一起回顾"
            checked={cfg.nudge_reflection}
            onChange={(nudge_reflection) => save({ nudge_reflection })}
          />
          <Switch
            label="记忆快到期时提醒我"
            checked={cfg.nudge_memories}
            disabled={!cfg.personalization}
            onChange={(nudge_memories) => save({ nudge_memories })}
          />
          <Switch
            label="关心昨天的决定和约定"
            sub="只参考你确认过、尚未过期的记录。不会在通知中显示原文。"
            checked={cfg.nudge_decisions}
            disabled={!cfg.personalization}
            onChange={(nudge_decisions) => save({ nudge_decisions })}
          />
          <p>这些检查都在本机完成，不调用云端模型。普通提醒始终按时送达。</p>
        </details>
      )}
      <div className="setting-row">
        <div>
          <strong>每日上限</strong>
          <p>指定时间的普通提醒不计入次数。</p>
        </div>
        <Select
          label="每日上限"
          value={String(cfg.daily_limit)}
          values={['0', '1', '2', '3', '4', '5', '6', '7', '8']}
          onChange={(n) => save({ daily_limit: +n })}
        />
      </div>
      <div className="form-cols">
        <Field label="安静时段开始">
          <input
            type="time"
            value={cfg.quiet_start}
            onChange={(e) => e.target.value && save({ quiet_start: e.target.value })}
          />
        </Field>
        <Field label="结束">
          <input
            type="time"
            value={cfg.quiet_end}
            onChange={(e) => e.target.value && save({ quiet_end: e.target.value })}
          />
        </Field>
      </div>
      <div className="setting-row">
        <div>
          <strong>专注时间</strong>
          <p>{focused ? '暂停主动消息至 ' + dateLabel(cfg.focus_until) : '接下来一小时不接收主动关心。'}</p>
        </div>
        <Action
          className="secondary"
          run={() => save({ focus_until: focused ? '' : new Date(Date.now() + 3600000).toISOString() })}
        >
          {focused ? '恢复接收' : '专注一小时'}
        </Action>
      </div>
      <hr />
      <div>
        <h3>系统通知</h3>
        <p>
          {inMacApp
            ? 'Pilo 运行时可以在 Mac 上提醒你。关闭窗口后仍可接收，退出应用后暂停。'
            : '网页在后台打开时可以显示浏览器通知。关闭网页后，到期事项会留在「消息」里。'}
          系统通知会隐藏提醒内容。
        </p>
      </div>
      {notifyState === 'default' ? (
        <Action
          className="secondary fit"
          run={async () => {
            const state = await notificationPermission(true)
            set(state)
            if (state !== 'granted') notify('仍可在 Pilo 内查看消息')
          }}
        >
          <Bell />
          允许系统通知
        </Action>
      ) : (
        <p className="caption">
          {notifyState === 'granted'
            ? '已允许系统通知。'
            : notifyState === 'denied'
              ? inMacApp
                ? '通知已关闭，可以在 Mac 的「系统设置 → 通知」中开启。'
                : '通知已关闭，可在浏览器的网站设置中授权。'
              : notifyState === 'checking'
                ? '正在检查权限…'
                : '当前浏览器没有通知权限接口。'}
        </p>
      )}
    </>
  )
}

function Privacy() {
  const { cfg, save, notify, confirm } = usePilo()
  const [password, change] = useState(''),
    [file, set] = useState<File | null>(null)
  const fileRef = useRef<HTMLInputElement>(null)
  async function backup() {
    const res = await request('/backup', 'POST', { password })
    saveBlob(await res.blob(), 'Pilo-' + localDate() + '.pilo')
    change('')
    notify('加密备份已生成，请保管好口令')
  }
  async function restore() {
    if (!file) return
    const data = new FormData()
    data.append('file', file)
    data.append('password', password)
    const info = await post<{ threads: number; memories: number; ticket: string }>('/restore/check', data)
    confirm(
      '用备份替换本机记录？',
      '备份中有 ' +
        info.threads +
        ' 段对话和 ' +
        info.memories +
        ' 条记忆。将先在本机保存一份用同一口令加密的恢复前副本，再替换数据。',
      async () => {
        await post('/restore', { ticket: info.ticket })
        window.location.reload()
      },
      '恢复备份',
    )
  }
  return (
    <>
      <div className="privacy-intro">
        <ShieldCheck />
        <div>
          <h3>默认保存在这台 Mac</h3>
          <p>本机数据库由当前系统账户访问，未单独加密。临时对话不写历史、记忆或学习记录。</p>
        </div>
      </div>
      <Switch
        label="参考个人资料和记忆"
        sub="关闭后保留已确认内容，回答时不再引用。"
        checked={cfg.personalization}
        onChange={(personalization) => save({ personalization })}
      />
      <Switch
        label="本机语义检索"
        sub="使用本机嵌入模型寻找相关内容。不可用时按关键词匹配。"
        checked={cfg.semantic}
        onChange={(semantic) => save({ semantic })}
      />
      <Switch
        label="学习建议与自动回顾"
        sub="从普通对话提议偏好与重复做法。只有你确认的记忆和启用的技能才会生效。"
        checked={cfg.learning}
        onChange={(learning) => save({ learning })}
      />
      <Switch
        label="允许使用工具"
        sub="关闭后停用工具预览和执行。你仍可以整理已有记录。"
        checked={cfg.allow_tools}
        onChange={(allow_tools) => save({ allow_tools })}
      />
      <hr />
      <div>
        <h3>加密备份与迁移</h3>
        <p>包含聊天、记忆、设置、目标、提醒、技能和活动记录。不会包含密钥、连接凭证和原始附件。</p>
      </div>
      <Field label="备份口令" hint="至少 10 个字符。忘记口令将无法恢复。">
        <input
          autoComplete="new-password"
          type="password"
          value={password}
          maxLength={256}
          onChange={(e) => change(e.target.value)}
        />
      </Field>
      <div className="actions">
        <Action className="secondary" disabled={password.length < 10} run={backup}>
          <Download />
          导出加密备份
        </Action>
        <input
          type="file"
          accept=".pilo"
          ref={fileRef}
          hidden
          onChange={(e) => set(e.target.files?.[0] || null)}
        />
        <button className="secondary" onClick={() => fileRef.current?.click()}>
          <Upload />
          选择备份
        </button>
      </div>
      {file && (
        <div className="setting-row">
          <div>
            <strong>{file.name}</strong>
          </div>
          <Action disabled={password.length < 10} run={restore}>
            检查并恢复
          </Action>
        </div>
      )}
    </>
  )
}

export default function Settings({ initial }: { initial: SettingsTab }) {
  const [tab, set] = useState<SettingsTab>(initial)
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    ref.current?.scrollTo(0, 0)
    document
      .querySelector('.settings-nav .active')
      ?.scrollIntoView({ behavior: 'instant', block: 'nearest', inline: 'nearest' })
  }, [tab])
  return (
    <Dialog title="设置" className="settings">
      <div className="settings-nav">
        {tabs.map(([name, Icon]) => (
          <button
            key={name}
            className={tab === name ? 'active' : ''}
            aria-pressed={tab === name}
            onClick={() => set(name)}
          >
            <Icon />
            {name}
          </button>
        ))}
      </div>
      <div className="settings-pane" ref={ref} key={tab}>
        {tab !== '声音' && tab !== '外观' && <h2>{tab}</h2>}
        {tab === '我的资料' ? (
          <Profile />
        ) : tab === '外观' ? (
          <Appearance />
        ) : tab === '性格' ? (
          <Persona />
        ) : tab === '模型' ? (
          <Models />
        ) : tab === '声音' ? (
          <VoiceSettings />
        ) : tab === '提醒' ? (
          <Attention />
        ) : tab === '隐私' ? (
          <Privacy />
        ) : (
          <DeviceSettings />
        )}
      </div>
    </Dialog>
  )
}
