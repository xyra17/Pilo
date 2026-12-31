import { useCallback, useEffect, useRef, useState } from 'react'
import {
  ArrowRight,
  ArrowUpRight,
  FileText,
  Link2Off,
  MessageCircle,
  ScanLine,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { usePilo } from './context'
import { Action, Field, IconButton } from './ui'
import { api, post, dateLabel, errorText } from './net'
import type { Attachment } from './types'
import { usePreview } from './MyMac'

type Message = {
  id: string
  text: string
  received: string
  file?: { name: string; image: boolean }
  can_reply: boolean
  sent: boolean
}
type WX = {
  state: 'off' | 'expired' | 'wait' | 'scanned' | 'pin' | 'connected'
  peer: string
  messages: Message[]
  detail: string
}
function Received({ msg, reload }: { msg: Message; reload: () => Promise<unknown> }) {
  const { newChat, confirm, today } = usePilo(),
    prepare = usePreview()
  const [text, set] = useState(''),
    [file, attach] = useState<Attachment>()
  const path = '/weixin/items/' + msg.id
  return (
    <article className="sheet wx-received">
      <div className="section-head">
        <small>{dateLabel(msg.received)} 收到</small>
        <IconButton
          label="清除微信消息"
          icon={Trash2}
          onClick={() =>
            confirm(
              '从 Pilo 收件箱清除？',
              '微信中的原消息、你已经保留的草稿、对话和操作记录不受影响。',
              async () => {
                await api(path, 'DELETE')
                await reload()
              },
              '清除',
            )
          }
        />
      </div>
      {msg.text && <p className="linebreak">{msg.text}</p>}
      {msg.file && (
        <>
          <div className="file-tile">
            <FileText />
            <span>{msg.file.name}</span>
            {!file && (
              <Action className="text-btn" run={async () => attach(await post<Attachment>(path + '/file'))}>
                读取附件
              </Action>
            )}
          </div>
          {file && (
            <details>
              <summary>查看提取的文字{file.truncated ? '（部分）' : ''}</summary>
              <pre className="file-text">{file.text}</pre>
            </details>
          )}
        </>
      )}
      {(!!msg.text || file) && (
        <button
          className="text-btn"
          onClick={() =>
            newChat(false, msg.text || '帮我梳理这份从微信带来的资料。', '自动', file ? [file] : [])
          }
        >
          带进本机对话
          <ArrowUpRight />
        </button>
      )}
      {msg.sent ? (
        <p className="success">已收到微信服务的回复回执。</p>
      ) : !msg.can_reply ? (
        <p className="caption">无法继续回复这条消息，请先在微信里核对。</p>
      ) : (
        <>
          <Field label="回复草稿">
            <textarea
              rows={3}
              value={text}
              maxLength={2000}
              placeholder="在这里写回复，预览后由你确认发送。"
              onChange={(e) => set(e.target.value)}
            />
          </Field>
          <div className="actions">
            {!!msg.text && (
              <Action
                className="secondary"
                run={async () => set((await post<{ text: string }>(path + '/draft')).text)}
              >
                <Sparkles />
                本机起草
              </Action>
            )}
            {today.notices.length > 0 && (
              <span className="select-wrap">
                <select
                  aria-label="选择一条通知"
                  value=""
                  onChange={(e) => {
                    if (e.target.value) set(e.target.value)
                  }}
                >
                  <option value="">选一条通知</option>
                  {today.notices.map((n) => (
                    <option key={n.id} value={n.title + '。' + n.detail}>
                      {n.title}
                    </option>
                  ))}
                </select>
              </span>
            )}
            <div className="stretch" />
            <Action disabled={!text.trim()} run={() => prepare('weixin_reply', { ref: msg.id, text })}>
              预览回复
              <ArrowRight />
            </Action>
          </div>
        </>
      )}
    </article>
  )
}
export default function Weixin() {
  const { cfg, notify } = usePilo()
  const [state, set] = useState<WX>(),
    [pin, type] = useState(''),
    [error, fail] = useState(''),
    [serial, bump] = useState(0)
  const current = useRef(0)
  const load = useCallback(async () => {
    const key = ++current.current
    const info = await api<WX>('/weixin')
    if (key === current.current) set(info)
  }, [])
  useEffect(() => {
    load().catch((e) => fail(errorText(e)))
    return () => {
      current.current++
    }
  }, [load])
  const ready = state?.state === 'connected'
  const waiting = state?.state === 'wait' || state?.state === 'scanned'
  useEffect(() => {
    if (!ready && !waiting) return
    let live = true,
      t = 0
    const c = new AbortController()
    async function refresh() {
      const key = ++current.current
      try {
        const result = ready
          ? await api<WX>('/weixin', 'GET', undefined, c.signal)
          : await post<WX>('/weixin/poll', {}, c.signal)
        if (!live || current.current !== key) return
        set(result)
        fail('')
      } catch (e) {
        if (live && current.current === key) fail(errorText(e))
      }
      if (live) t = window.setTimeout(refresh, ready ? 3200 : 1400)
    }
    t = window.setTimeout(refresh, ready ? 1800 : 230)
    return () => {
      live = false
      clearTimeout(t)
      c.abort()
    }
  }, [ready, waiting, serial])
  async function start() {
    fail('')
    current.current++
    set(await post<WX>('/weixin/start'))
    bump((v) => v + 1)
  }
  async function close() {
    fail('')
    current.current++
    set(await post<WX>('/weixin/close'))
    type('')
    notify('微信连接已关闭，临时收件箱已清空')
  }
  async function verify() {
    try {
      const r = await post<WX>('/weixin/poll', { code: pin })
      set(r)
      if (r.state === 'pin') fail('请核对手机上的验证码。')
    } finally {
      type('')
    }
  }
  if (!cfg.allow_tools) return <p className="inline-alert">本机工具已关闭，微信连接已停用。</p>
  return (
    <div className="wx-channel">
      <div className="setting-row">
        <div>
          <h3>微信收件箱</h3>
          <p>
            {ready
              ? state.peer + ' · 只接收这个账号发给机器人的消息'
              : '通过微信 iLink 连接自己的账号。只接收你发给机器人的内容。'}
          </p>
        </div>
        {waiting || ready || state?.state === 'pin' ? (
          <Action className="secondary" run={close}>
            <Link2Off />
            {ready ? '断开' : '取消连接'}
          </Action>
        ) : (
          <Action run={start}>
            <ScanLine />
            获取二维码
          </Action>
        )}
      </div>
      {(error || state?.detail) && <p className="inline-alert">{error || state?.detail}</p>}
      {(waiting || state?.state === 'pin') && (
        <div className="sheet wx-connect">
          <img src={'/api/weixin/qr?v=' + serial} alt="微信个人连接二维码" width="180" height="180" />
          <div>
            <h3>
              {state?.state === 'scanned'
                ? '请在手机上确认'
                : state?.state === 'pin'
                  ? '需要微信验证码'
                  : '用自己的微信扫码'}
            </h3>
            {state?.state === 'pin' ? (
              <>
                <Field label="微信提供的验证码">
                  <input
                    inputMode="numeric"
                    type="password"
                    autoComplete="one-time-code"
                    value={pin}
                    onChange={(e) => type(e.target.value.replace(/\D/g, '').slice(0, 10))}
                  />
                </Field>
                <Action disabled={pin.length < 4} run={verify}>
                  向微信验证
                </Action>
              </>
            ) : (
              <p className="support">
                二维码只用于本次会话，请不要分享。账号能否绑定以微信返回的结果为准。
              </p>
            )}
          </div>
        </div>
      )}
      {ready ? (
        <>
          <p className="caption">
            待处理消息只在内存中保留 30 分钟，最多 40
            条。附件由你选择读取。断开会清空收件箱。发送预览和操作回执会进入本机操作记录，可以单独删除。
          </p>
          {!state.messages.length && (
            <div className="quiet-row">
              <span className="line-icon">
                <MessageCircle />
              </span>
              <div>
                <strong>等你从微信发来第一条消息</strong>
                <p>可以是文字、文件或图片。回复前会让你确认。</p>
              </div>
            </div>
          )}
          {state.messages.map((msg) => (
            <Received msg={msg} key={msg.id} reload={load} />
          ))}
        </>
      ) : (
        <div className="plan-intro">
          <img className="plan-art" src="/art/pilo-attentive.webp" alt="" />
          <div>
            <h3>从手机带来一件小事</h3>
            <p>
              发给 Pilo 的文字、图片和文件会来到这里。可以单独请本机模型起草回复，或者选一条 Pilo
              通知回给自己。
            </p>
            <p>
              连接会向微信请求二维码，授权后在本次服务运行期间接收消息。Pilo
              不读取通讯录和其他对话，也不会自动发送。
            </p>
          </div>
        </div>
      )}
    </div>
  )
}
