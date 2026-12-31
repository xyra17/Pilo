import {
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type ReactNode,
} from 'react'
import { Check, ChevronDown, X, LoaderCircle, FolderOpen, ArrowLeft, type LucideIcon } from 'lucide-react'
import { usePilo } from './context'
import { errorText } from './net'
import type { Avatar } from './types'
import wardrobe from './wardrobe.json'

export const outfits = (Object.keys(wardrobe) as Avatar[]).map((id) => ({ id, ...wardrobe[id] }))
const wideLooks = new Set<string>([
  'ink',
  'ink-read',
  'ink-listen',
  'cloud',
  ...outfits.filter((o) => o.collection !== '经典').map((o) => o.id),
])
export const scopes = [
  '通用',
  '领导汇报',
  '工作汇报',
  '工作',
  '生活',
  '学习',
  '创作',
  '运动',
  '日记',
  '关系',
]
export const kinds = ['偏好', '事实', '经历', '关系', '心情', '方法', '约定', '决定', '知识']
export function lookFor(avatar: Avatar, pose: string, scene = '') {
  if (avatar !== 'ink') return avatar
  const intent = pose === '随场景' ? scene : pose
  return intent === '倾听' ? 'ink-listen' : ['阅读', '专注', '参谋'].includes(intent) ? 'ink-read' : 'ink'
}
export const art = (id: string) => (id === 'classic' ? '/art/cloud.svg' : '/art/pilo-' + id + '.webp')
export function Pilo({
  avatar,
  small = false,
  className = '',
  alt = 'Pilo',
}: {
  avatar: string
  small?: boolean
  className?: string
  alt?: string
}) {
  return (
    <span
      className={
        'pilo-art ' + (small ? 'portrait ' : '') + (wideLooks.has(avatar) ? 'cloudy ' : '') + className
      }
    >
      <img src={art(avatar)} alt={alt} draggable="false" data-look={avatar} />
    </span>
  )
}
export function IconButton({
  icon: Icon,
  label,
  children,
  className = '',
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { icon: LucideIcon; label: string }) {
  return (
    <button type="button" className={'icon-btn ' + className} title={label} aria-label={label} {...props}>
      <Icon />
      {children}
    </button>
  )
}
export function Action({
  run,
  children,
  className = 'primary',
  disabled = false,
  title,
}: {
  run: () => unknown
  children: ReactNode
  className?: string
  disabled?: boolean
  title?: string
}) {
  const [busy, setBusy] = useState(false),
    { notify } = usePilo()
  return (
    <button
      type="button"
      className={className}
      disabled={disabled || busy}
      title={title}
      onClick={async () => {
        if (busy) return
        setBusy(true)
        try {
          await run()
        } catch (e) {
          notify(errorText(e))
        } finally {
          setBusy(false)
        }
      }}
    >
      {busy ? <LoaderCircle className="spin" aria-label="处理中" /> : null}
      {children}
    </button>
  )
}
export function Dialog({
  title,
  children,
  onClose,
  footer,
  className = '',
  back,
}: {
  title: string
  children: ReactNode
  onClose?: () => void
  footer?: ReactNode
  className?: string
  back?: () => void
}) {
  const { show } = usePilo(),
    label = useId(),
    ref = useRef<HTMLDialogElement>(null)
  const close = onClose || (() => show(null))
  useLayoutEffect(() => {
    const d = ref.current!
    d.showModal()
    const input = d.querySelector<HTMLElement>('[data-focus]')
    if (input) input.focus()
    else d.focus()
    return () => d.close()
  }, [])
  const outside = useRef(false)
  return (
    <dialog
      ref={ref}
      className={'dialog ' + className}
      aria-labelledby={label}
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
      onPointerDown={(e) => {
        outside.current = e.target === ref.current
      }}
      onClick={(e) => {
        if (outside.current && e.target === ref.current) close()
      }}
    >
      <div className="dialog-shell">
        <header className="dialog-head">
          {back && <IconButton icon={ArrowLeft} label="返回" onClick={back} />}
          <h2 id={label}>{title}</h2>
          <IconButton label="关闭" icon={X} onClick={close} />
        </header>
        <div className="dialog-body">{children}</div>
        {footer && <footer className="dialog-foot">{footer}</footer>}
      </div>
    </dialog>
  )
}
export function Pop({
  trigger,
  children,
  align = 'left',
  above = false,
  className = '',
  label,
}: {
  trigger: ReactNode
  children: ReactNode
  align?: string
  above?: boolean
  className?: string
  label: string
}) {
  const [open, set] = useState(false),
    box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const out = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) set(false)
    }
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        set(false)
        box.current?.querySelector('button')?.focus()
      }
    }
    document.addEventListener('pointerdown', out)
    document.addEventListener('keydown', key)
    return () => {
      document.removeEventListener('pointerdown', out)
      document.removeEventListener('keydown', key)
    }
  }, [open])
  return (
    <div className={'pop ' + className} ref={box}>
      <button
        type="button"
        className="trigger"
        aria-label={label}
        title={label}
        aria-expanded={open}
        onClick={() => set(!open)}
      >
        {trigger}
      </button>
      {open && (
        <div
          className={'popup ' + align + (above ? ' above' : '')}
          onClick={(e) => {
            if ((e.target as HTMLElement).closest('button')) set(false)
          }}
        >
          {children}
        </div>
      )}
    </div>
  )
}
export function Select({
  value,
  values,
  onChange,
  label,
  disabled,
}: {
  value: string
  values: string[]
  onChange: (s: string) => void
  label: string
  disabled?: boolean
}) {
  return (
    <span className="select-wrap">
      <select
        disabled={disabled}
        aria-label={label}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        {values.map((v) => (
          <option key={v}>{v}</option>
        ))}
      </select>
      <ChevronDown />
    </span>
  )
}
export function Switch({
  label,
  sub,
  checked,
  onChange,
  disabled,
}: {
  label: string
  sub?: ReactNode
  checked: boolean
  onChange: (v: boolean) => unknown
  disabled?: boolean
}) {
  return (
    <div className="setting-row">
      <div>
        <strong>{label}</strong>
        {sub && <p>{sub}</p>}
      </div>
      <button
        type="button"
        role="switch"
        aria-label={label}
        aria-checked={checked}
        disabled={disabled}
        className="switch"
        onClick={() => onChange(!checked)}
      >
        <span />
      </button>
    </div>
  )
}
export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: ReactNode }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
      {hint && <small>{hint}</small>}
    </label>
  )
}
export function Empty({
  avatar = 'sitting',
  title,
  description,
  children,
}: {
  avatar?: string
  title: string
  description?: string
  children?: ReactNode
}) {
  return (
    <div className="empty">
      <Pilo avatar={avatar} alt="" />
      <h3>{title}</h3>
      {description && <p>{description}</p>}
      {children}
    </div>
  )
}
export function Segments({
  value,
  choices,
  onChange,
  label,
}: {
  value: string
  choices: string[]
  onChange: (s: string) => void
  label: string
}) {
  return (
    <div className="segments" role="group" aria-label={label}>
      {choices.map((q) => (
        <button
          key={q}
          className={value === q ? 'selected' : ''}
          aria-pressed={value === q}
          onClick={() => onChange(q)}
        >
          {q}
        </button>
      ))}
    </div>
  )
}
export function PageHeader({
  title,
  description,
  children,
}: {
  title: string
  description: string
  children?: ReactNode
}) {
  return (
    <header className="page-title">
      <div>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
      <div className="actions">{children}</div>
    </header>
  )
}
export function Source({ id, label, turn }: { id: string; label?: string; turn?: string }) {
  const { threads, openThread } = usePilo(),
    t = threads.find((t) => t.id === id)
  return t ? (
    <button className="text-btn source" onClick={() => openThread(id, turn)}>
      <FolderOpen />
      {label || t.title}
    </button>
  ) : null
}
export function Pick({
  selected,
  children,
  onClick,
}: {
  selected: boolean
  children: ReactNode
  onClick: () => void
}) {
  return (
    <button className={selected ? 'selected' : ''} onClick={onClick} aria-pressed={selected}>
      {children}
      {selected && <Check className="pick-check" />}
    </button>
  )
}
