import type { ReactNode } from 'react'
import { ChevronDown, Lightbulb, type LucideIcon } from 'lucide-react'
import { usePilo } from './context'
import { lookFor, Pilo, Pop } from './ui'
import './journal.css'

type Scene = 'memory' | 'growth' | 'reminders' | 'goals'

/** Scenery fills the page behind the controls. The wardrobe always supplies the foreground. */
export function JournalScene({
  scene,
  title,
  description,
  children,
}: {
  scene: Scene
  title: string
  description?: string
  children?: ReactNode
}) {
  const { cfg } = usePilo()
  const look = lookFor(
    cfg.avatar,
    cfg.ink_pose,
    scene === 'memory' ? '阅读' : scene === 'growth' ? '倾听' : '',
  )
  return (
    <section className={'journal-scene scene-' + scene}>
      <div className="journal-landscape" aria-hidden="true">
        <img className="journal-sky" src={'/art/journal-' + scene + '.webp'} alt="" draggable={false} />
      </div>
      <Pilo avatar={look} className="journal-pilo" alt="" />
      <div className="journal-copy">
        <h2>{title}</h2>
        {description && <p>{description}</p>}
        {children}
      </div>
    </section>
  )
}

export function JournalBar({
  title,
  children,
  actions,
  compact,
}: {
  title: string
  children: ReactNode
  actions: ReactNode
  compact?: ReactNode
}) {
  return (
    <header className="page-title journal-bar">
      <h1>{title}</h1>
      {compact}
      <div className="tab-row" role="group" aria-label={title + '视图'}>
        {children}
      </div>
      <div className="actions">{actions}</div>
    </header>
  )
}

export function Ideas({
  choices,
}: {
  choices: readonly { label: string; detail: string; icon: LucideIcon; open: () => void }[]
}) {
  return (
    <Pop
      label="找点灵感"
      className="journal-ideas"
      above
      trigger={
        <>
          <Lightbulb />
          找点灵感
          <ChevronDown />
        </>
      }
    >
      {choices.map(({ label, detail, icon: Icon, open }) => (
        <button type="button" key={label} onClick={open}>
          <Icon />
          <span>
            <strong>{label}</strong>
            <small>{detail}</small>
          </span>
        </button>
      ))}
    </Pop>
  )
}
