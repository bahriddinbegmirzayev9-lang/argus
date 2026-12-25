import { hasExtras } from '../../app/extras'
import { useState, type FormEvent, type ReactNode } from 'react'
import type { Layout } from '../../api/client'
import { say } from '../../app/ui'
import { Confirm } from '../../design/Confirm'
import { Button, Choice, IconButton, Popover, TextField } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import {
  add, arrange, begin, BEGINNINGS, canAdd, differs, forget, keepAgain, keepAs, layouts, load, rename, useSpace,
  type Beginning, type SpaceKind,
} from '../../state/space'
import { useAct } from '../../state/useAct'
import type { Size } from './geometry'
import css from './Spatial.module.css'
import { ICONS } from './Window'

const KINDS = ['talk', 'now', 'source', 'note', 'body', 'core'] as const satisfies readonly SpaceKind[]
const LONGEST_NAME = 80

/** One line and a button, for a name. */
function NameForm({ label, action, first = '', onName }: { label: string; action: string; first?: string; onName: (name: string) => Promise<void> }) {
  const t = useT()
  const [name, setName] = useState(first)
  const { busy, failed, act } = useAct()
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (name.trim()) void act(() => onName(name.trim()))
  }
  return (
    <form className={css.name} onSubmit={submit}>
      <TextField aria-label={label} placeholder={label} maxLength={LONGEST_NAME} value={name} onChange={(e) => setName(e.target.value)} />
      <Button type="submit" disabled={busy || !name.trim()}>
        {action}
      </Button>
      {failed && <p role="alert">{errorText(t, failed)}</p>}
    </form>
  )
}

function Layouts({ all, current, size, onRemove, onDone }: {
  all: readonly Layout[]
  current: Layout | null
  size: Size
  onRemove: (layout: Layout) => void
  onDone: () => void
}) {
  const t = useT()
  const [renaming, setRenaming] = useState(false)
  /** What was there and was not kept is not lost. */
  const go = (name: string, back: () => void) => {
    onDone()
    say(t.space.now(name), { label: t.space.back, run: back })
  }
  return (
    <div className={css.menu}>
      {all.map((layout) => (
        <Choice key={layout.id} icon={layout.id === current?.id ? 'check' : 'spatial'} onClick={() => go(layout.name, load(layout))}>
          <span>{layout.name}</span>
        </Choice>
      ))}
      <NameForm
        label={t.space.nameNew}
        action={t.space.keep}
        onName={async (name) => {
          await keepAs(name)
          onDone()
          say(t.space.kept(name))
        }}
      />
      {current && (
        <>
          <hr />
          {renaming ? (
            <NameForm
              label={t.space.rename(current.name)}
              action={t.space.renameAction}
              first={current.name}
              onName={async (name) => {
                await rename(current, name)
                onDone()
              }}
            />
          ) : (
            <Choice icon="edit" onClick={() => setRenaming(true)}>
              {t.space.rename(current.name)}
            </Choice>
          )}
          <Choice
            icon="trash"
            danger
            onClick={() => {
              onDone()
              onRemove(current)
            }}
          >
            {t.space.remove(current.name)}
          </Choice>
        </>
      )}
      <hr />
      <p>{t.space.beginnings}</p>
      {(Object.keys(BEGINNINGS) as Beginning[]).map((one) => (
        <Choice key={one} icon="spatial" onClick={() => go(t.space.beginning[one], begin(one, size))}>
          {t.space.beginning[one]}
        </Choice>
      ))}
    </div>
  )
}

/** What belongs to the whole workspace: which arrangement it is, what can be added to it, and how to bring order into it. */
export function Bar({ size, phone, children }: { size: Size; phone: boolean; children?: ReactNode }) {
  const t = useT()
  const { value } = layouts.useLoaded()
  const space = useSpace()
  const [removing, setRemoving] = useState<Layout | null>(null)
  const { busy, failed, act } = useAct()
  const current = value?.find((one) => one.id === space.layoutId) ?? null
  const changed = current !== null && differs(space, current)
  const name = current?.name ?? t.space.unnamed
  return (
    <header className={css.bar}>
      {children}
      <h1 tabIndex={-1}>{t.nav.spatial}</h1>
      <Popover
        label={t.space.layouts}
        button={(opens) => (
          <Button className={css.layout} data-loose={changed || !current || undefined} aria-label={`${t.space.layouts}: ${name}${changed ? `, ${t.space.changed}` : ''}`} {...opens}>
            <i aria-hidden="true" />
            <span>{name}</span>
          </Button>
        )}
      >
        {(close) => <Layouts all={value ?? []} current={current} size={size} onRemove={setRemoving} onDone={close} />}
      </Popover>
      {current && changed && (
        <>
          <Button disabled={busy} onClick={() => void act(() => keepAgain(current))}>
            {t.space.keep}
          </Button>
          <IconButton icon="undo" label={t.space.goBack(current.name)} onClick={() => load(current)} />
        </>
      )}
      {failed && <p role="alert">{errorText(t, failed)}</p>}
      <Popover label={t.space.add} button={(opens) => <IconButton icon="plus" label={t.space.add} {...opens} />}>
        {(close) => (
          <div className={css.menu}>
            {KINDS.filter((kind) => kind !== 'source' || hasExtras()).map((kind) => (
              <Choice
                key={kind}
                icon={ICONS[kind]}
                disabled={!canAdd(space.items, kind)}
                onClick={() => {
                  add(kind, size)
                  close()
                }}
              >
                <span className={css.kind}>
                  {t.space.kinds[kind]}
                  <small>{t.space.about[kind]}</small>
                </span>
              </Choice>
            ))}
          </div>
        )}
      </Popover>
      {!phone && (
        <Popover label={t.space.arrange} button={(opens) => <IconButton icon="all" label={t.space.arrange} {...opens} />}>
          {(close) => (
            <div className={css.menu}>
              {(['around', 'side'] as const).map((how) => (
                <Choice
                  key={how}
                  icon={how === 'around' ? 'home' : 'all'}
                  onClick={() => {
                    arrange(how, size)
                    close()
                  }}
                >
                  {t.space.arranges[how]}
                </Choice>
              ))}
              <hr />
              <ul>
                {t.space.how.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
            </div>
          )}
        </Popover>
      )}
      <Confirm
        open={removing !== null}
        title={t.space.removeTitle}
        action={t.space.removeAction}
        onClose={() => setRemoving(null)}
        onConfirm={async () => {
          if (removing) await forget(removing)
        }}
      >
        <p>{removing && t.space.removeHint(removing.name)}</p>
      </Confirm>
    </header>
  )
}
