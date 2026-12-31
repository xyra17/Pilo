import { useCallback, useEffect, useRef, useState } from 'react'
import {
  ArrowUp,
  Check,
  ChevronDown,
  EyeOff,
  LoaderCircle,
  LockKeyhole,
  Monitor,
  Plus,
  QrCode,
  RefreshCw,
  Square,
} from 'lucide-react'
import { Action, Field, IconButton, Pilo } from './ui'
import { usePilo } from './context'
import { api, post, request, dateLabel, errorText } from './net'
import type { Avatar, Thread, Turn } from './types'

type Session = { id: string; name: string; approved: boolean; created: string; seen: string; code: string }
type DeviceStatus = {
  active: boolean
  origin?: string
  fingerprint?: string
  qr: boolean
  remaining: number
  sessions: Session[]
}
type Pet = { available: boolean; running: boolean }
type PhoneState = {
  name: string
  approved: boolean
  avatar: Avatar | 'ink-listen' | 'ink-read'
  code: string
}
type PairThread = Pick<Thread, 'id' | 'title' | 'updated'>
type PairTurn = Pick<Turn, 'id' | 'question' | 'answer' | 'created'>

export function DeviceSettings() {
  const { threads, notify } = usePilo()
  const [devices, set] = useState<DeviceStatus>(),
    [selected, pick] = useState(''),
    [qr, key] = useState(0),
    [pet, change] = useState<Pet>()
  const load = useCallback(async () => {
    const [info, state] = await Promise.all([api<DeviceStatus>('/devices'), api<Pet>('/desktop')])
    set(info)
    change(state)
  }, [])
  useEffect(() => {
    load().catch((e) => notify(errorText(e)))
    const id = setInterval(() => {
      if (!document.hidden) load().catch(() => {})
    }, 3500)
    return () => clearInterval(id)
  }, [load])
  async function start() {
    set(await post<DeviceStatus>('/devices/start'))
    key(Date.now())
  }
  async function stop() {
    set(await post<DeviceStatus>('/devices/stop'))
    notify('已关闭手机连接')
  }
  async function revoke(id: string) {
    set(await api<DeviceStatus>('/devices/' + id, 'DELETE'))
    notify('已移除这台设备')
  }
  return (
    <>
      <div className="setting-row">
        <div>
          <h3>桌面伙伴</h3>
          <p>点一下回到 Pilo 工作台，拖动换位置，右键可以隐藏。</p>
        </div>
        <Action
          className="secondary"
          disabled={!pet?.available}
          run={async () => {
            change(await post<Pet>(pet?.running ? '/desktop/close' : '/desktop/open'))
          }}
        >
          <Monitor />
          {pet?.running ? '收起伙伴' : pet?.available ? '放到桌面' : '尚未安装'}
        </Action>
      </div>
      <div className="setting-row">
        <div>
          <h3>屏幕文字识别</h3>
          <p>点输入框的加号，每次只读取你选中的一张截图。取完画面立即停止共享。</p>
        </div>
      </div>
      <hr />
      <div className="setting-row">
        <div>
          <h3>手机续聊</h3>
          <p>
            {devices?.active
              ? '仅在当前局域网开放加密连接。'
              : '默认关闭。开启后，在可信的同一 Wi-Fi 下扫码。'}
          </p>
        </div>
        {devices?.active ? (
          <Action className="secondary" run={stop}>
            关闭连接
          </Action>
        ) : (
          <Action className="secondary" run={start}>
            <QrCode />
            开始配对
          </Action>
        )}
      </div>
      {devices?.active && (
        <>
          <div className="device-instructions">
            {devices.qr ? (
              <img src={'/api/devices/qr?' + qr} alt="手机配对二维码" />
            ) : (
              <button className="secondary" onClick={() => start().catch((e) => notify(errorText(e)))}>
                <RefreshCw />
                生成新码
              </button>
            )}
            <div>
              <strong>{devices.qr ? '扫码后在 Mac 上核对' : '二维码已使用或已过期'}</strong>
              <p>
                {devices.qr
                  ? '剩余 ' + devices.remaining + ' 秒，仅能使用一次。'
                  : '已授权的设备不受影响。'}
              </p>
              <small>{devices.origin}</small>
            </div>
          </div>
          <details>
            <summary>首次连接时核对 HTTPS 证书</summary>
            <p>
              本机临时签发证书，手机可能提示无法验证。请核对地址和下方 SHA-256
              指纹。无法核对或不一致时，请停止配对。
            </p>
            <p className="fingerprint">{devices.fingerprint}</p>
          </details>
          {devices.sessions.map((s) => (
            <div key={s.id} className="device-row">
              <div className="setting-row">
                <div>
                  <strong>{s.name}</strong>
                  <p>{s.approved ? '已允许 · ' + dateLabel(s.seen) : '请在手机上核对这组六位数'}</p>
                </div>
                {!s.approved && <span className="pair-code">{s.code}</span>}
              </div>
              {!s.approved && (
                <Field label="可额外共享一段已有对话">
                  <span className="select-wrap">
                    <select value={selected} onChange={(e) => pick(e.target.value)}>
                      <option value="">仅允许在这台手机新建的对话</option>
                      {threads.map((t) => (
                        <option value={t.id} key={t.id}>
                          {t.title}
                        </option>
                      ))}
                    </select>
                    <ChevronDown />
                  </span>
                </Field>
              )}
              <div className="actions end">
                <Action className="ghost" run={() => revoke(s.id)}>
                  {s.approved ? '撤销访问' : '拒绝'}
                </Action>
                {!s.approved && (
                  <Action
                    className="small-primary"
                    run={async () => {
                      set(await post<DeviceStatus>('/devices/' + s.id + '/admit', { thread: selected }))
                      pick('')
                      notify('配对完成')
                    }}
                  >
                    号码一致，允许访问
                  </Action>
                )}
              </div>
            </div>
          ))}
        </>
      )}
      <p className="caption">
        手机只可访问授权的对话和这台手机新建的对话。使用 Mac
        本机模型，不传入个人档案、记忆或技能。关闭此连接、重启服务或满 7 天后，需要重新配对。
      </p>
    </>
  )
}

export function PhoneApp() {
  const [token] = useState(() => new URLSearchParams(location.hash.slice(1)).get('pair') || '')
  const [device, set] = useState<PhoneState>(),
    [name, rename] = useState('我的手机'),
    [fail, error] = useState(''),
    [waiting, wait] = useState(false),
    [ready, loaded] = useState(false)
  const [threads, list] = useState<PairThread[]>([]),
    [turns, update] = useState<PairTurn[]>([]),
    [thread, pick] = useState(''),
    [draft, type] = useState(''),
    [pending, current] = useState<PairTurn | null>(null)
  const [temporary, temp] = useState(false),
    [menu, open] = useState(false)
  const bottom = useRef<HTMLDivElement>(null),
    controller = useRef<AbortController | null>(null)
  const allowed = !!device?.approved
  const refresh = useCallback(async () => {
    try {
      const state = await api<PhoneState>('/phone/status')
      set(state)
      loaded(true)
      if (state.approved) list(await api<PairThread[]>('/phone/threads'))
    } catch {
      set(undefined)
      loaded(true)
      list([])
      update([])
      pick('')
      type('')
      controller.current?.abort()
    }
  }, [])
  useEffect(() => {
    if (location.hash) history.replaceState(null, '', '/')
    refresh()
  }, [])
  useEffect(() => {
    if (!device) return
    const id = setInterval(
      () => {
        if (!document.hidden) refresh()
      },
      allowed ? 9000 : 2000,
    )
    return () => clearInterval(id)
  }, [!!device, allowed])
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: 'end' })
  }, [turns.length, pending?.answer])
  async function pair() {
    wait(true)
    try {
      await post('/phone/claim', { name, key: token })
      await refresh()
      error('')
    } catch (e) {
      error(errorText(e))
    } finally {
      wait(false)
    }
  }
  async function leave() {
    await post('/phone/logout').catch(() => {})
    set(undefined)
    list([])
    pick('')
    update([])
    type('')
    open(false)
  }
  function reset(id = '', privateMode = false) {
    if (temporary && (turns.length || draft) && !window.confirm('结束后，这段临时对话会消失。确定离开吗？'))
      return
    controller.current?.abort()
    controller.current = null
    current(null)
    type('')
    pick(id)
    temp(privateMode)
    open(false)
    update([])
    error('')
    if (id)
      api<PairTurn[]>('/phone/threads/' + id)
        .then(update)
        .catch((e) => error(errorText(e)))
  }
  async function send() {
    if (pending || !draft.trim()) return
    const abort = new AbortController()
    controller.current = abort
    const question = draft.trim()
    type('')
    error('')
    const message = { id: 'pending', created: new Date().toISOString(), question, answer: '' }
    current(message)
    try {
      const res = await request(
        '/phone/stream',
        'POST',
        {
          message: question,
          temporary,
          thread: thread || null,
          history: temporary
            ? turns.slice(-8).map((t) => ({ question: t.question, answer: t.answer }))
            : [],
        },
        abort.signal,
      )
      const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader()
      let buffer = '',
        done = false
      for (;;) {
        const chunk = await reader.read()
        if (chunk.done) break
        buffer += chunk.value
        const lines = buffer.split('\n')
        buffer = lines.pop()!
        for (const line of lines) {
          if (!line || abort.signal.aborted) continue
          const event = JSON.parse(line)
          if (event.event === 'delta') current((m) => m && { ...m, answer: m.answer + event.text })
          if (event.event === 'error') throw new Error(event.detail)
          if (event.event === 'done') {
            done = true
            update([...turns, event.turn])
            current(null)
            if (!event.turn.meta?.transient) pick(event.turn.thread || '')
            refresh()
          }
        }
      }
      if (!done && !abort.signal.aborted) throw new Error('连接结束，请在 Mac 上检查配对状态。')
    } catch (e) {
      if (!abort.signal.aborted) {
        error(errorText(e))
        type(question)
      }
    } finally {
      if (controller.current === abort) {
        controller.current = null
        current(null)
      }
    }
  }
  function stop() {
    controller.current?.abort()
    controller.current = null
    type(pending?.question || '')
    current(null)
  }
  if (!allowed)
    return (
      <main className="phone-app pairing">
        <Pilo avatar="ink" />
        <h1>Pilo</h1>
        {!ready ? (
          <LoaderCircle className="spin" />
        ) : device ? (
          <>
            <p>在 Mac 上确认这组号码</p>
            <strong className="pair-code">{device.code}</strong>
            <button className="ghost" onClick={leave}>
              取消配对
            </button>
          </>
        ) : token ? (
          <>
            <p>给这台设备起个名字，然后在 Mac 上确认。</p>
            <input
              aria-label="设备名称"
              value={name}
              onChange={(e) => rename(e.target.value)}
              maxLength={48}
            />
            <button className="primary" onClick={pair} disabled={waiting || !name.trim()}>
              申请配对
            </button>
          </>
        ) : (
          <p>在 Mac 上打开「设置 → 设备」，扫描新二维码进行配对。</p>
        )}
        {fail && <p className="warn">{fail}</p>}
      </main>
    )
  return (
    <main className="phone-app paired-chat">
      <header>
        <button className="brand" onClick={() => open(!menu)}>
          <img src="/mark.svg" alt="" />
          Pilo
          <ChevronDown />
        </button>
        <div className="stretch" />
        <button className="temp-btn" onClick={() => reset('', !temporary)}>
          {temporary ? <Check /> : <EyeOff />}
          {temporary ? '退出临时' : '临时对话'}
        </button>
        <IconButton icon={Plus} label="新对话" onClick={() => reset()} />
      </header>
      {menu && (
        <div className="phone-threads">
          <h3>已共享的对话</h3>
          {threads.map((t) => (
            <button key={t.id} onClick={() => reset(t.id)}>
              {t.title}
            </button>
          ))}
          <button className="danger-link" onClick={leave}>
            断开这台手机
          </button>
        </div>
      )}
      <div className="phone-history">
        {!turns.length && !pending && (
          <div className="phone-welcome">
            <Pilo avatar={device.avatar} />
            <h1>{temporary ? '临时对话' : '我在呢'}</h1>
            <p>{temporary ? '离开后，这段聊天会消失。' : '现在可以从手机继续聊了。'}</p>
          </div>
        )}
        {[...turns, ...(pending ? [pending] : [])].map((t) => (
          <div className="turn" key={t.id}>
            <div className="user-row">
              <div className="user-bubble">{t.question}</div>
            </div>
            <div className="answer-row">
              <Pilo avatar={device.avatar} small />
              <p className="linebreak">{t.answer || '正在想…'}</p>
            </div>
          </div>
        ))}
        <div ref={bottom} />
      </div>
      {fail && <div className="inline-alert">{fail}</div>}
      <div className="phone-dock">
        <textarea
          id="composer"
          aria-label="给 Pilo 发消息"
          value={draft}
          placeholder="跟 Pilo 说点什么…"
          rows={1}
          onChange={(e) => type(e.target.value)}
          maxLength={12000}
        />
        {pending ? (
          <IconButton icon={Square} label="停止生成" onClick={stop} />
        ) : (
          <IconButton label="发送" icon={ArrowUp} disabled={!draft.trim()} onClick={send} />
        )}
      </div>
      <div className="privacy-note">
        <LockKeyhole />
        {temporary ? '不保存临时对话' : '由已配对的 Mac 处理和保存'}
      </div>
    </main>
  )
}
