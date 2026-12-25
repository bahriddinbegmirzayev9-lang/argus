import { useEffect, useState } from 'react'
import { say } from '../../app/ui'
import { api, type Always, type DesktopProgram, type DesktopState, type DesktopView, type DesktopWindow, type Permissions } from '../../api/client'
import { Button, Segmented, TextField } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { plain } from '../../i18n/plain'
import { desktop } from '../../state/desktop'
import { useAct } from '../../state/useAct'
import page from '../page.module.css'
import { Page, Panel } from '../Page'
import { FullControl } from '../security/FullControl'
import { usePermit } from '../security/usePermit'
import css from './Computer.module.css'
import { Care, ScreenMap } from './ScreenMap'
import { LivePanel } from './LivePanel'
import { ComputerSwitches } from './Switches'

const LOOK_AGAIN_MS = 2500
/** What the system needs so that programs can be asked for the names of their buttons. */
const FOR_NAMES = ['python3-gi', 'gir1.2-atspi-2.0', 'at-spi2-core']
const DEEDS = ['show', 'maximize', 'minimize', 'close'] as const
const PACES = ['quick', 'usual', 'slow'] as const

/** Something that only the user can do for this computer, or a switch of the desktop that they may turn on. */
function Needs({ state }: { state: DesktopState }) {
  const t = useT()
  const { busy, failed, act } = useAct()
  const packages = [...state.missing, ...(state.names === 'missing' ? FOR_NAMES : [])]
  if (state.kind !== 'x11' || (packages.length === 0 && state.names === 'on')) return null
  return (
    <Panel title={packages.length ? t.desktop.missing : t.desktop.names}>
      {packages.length > 0 ? (
        <>
          <p className={page.muted}>{t.desktop.missingHint}</p>
          <pre className={css.command} tabIndex={0}>
            sudo apt install {packages.join(' ')}
          </pre>
        </>
      ) : (
        <>
          <p className={css.wide}>{t.desktop.namesHint}</p>
          <Button
            disabled={busy}
            onClick={() =>
              void act(() => desktop.alter(api.turnNamesOn())).then((fine) => {
                if (fine) say(t.desktop.namesDone)
              })
            }
          >
            {t.desktop.namesOn}
          </Button>
        </>
      )}
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
    </Panel>
  )
}

/** How fast the assistant moves the mouse. */
function Pace({ state }: { state: DesktopState }) {
  const t = useT()
  const { busy, failed, act } = useAct()
  return (
    <div className={css.pace}>
      <h3>{t.desktop.pace}</h3>
      <p className={page.muted}>{t.desktop.paceHint}</p>
      <Segmented
        label={t.desktop.pace}
        value={state.pace}
        options={PACES.map((value) => ({ value, label: t.desktop.paces[value] }))}
        disabled={busy}
        onChange={(pace) => void act(() => desktop.alter(api.setPace(pace)))}
      />
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
    </div>
  )
}

/** What the user can allow for good, so that they are not asked in such programs any more. */
const SETTLED_BY: Partial<Record<DesktopWindow['care'], Always>> = { each: 'buttons', commands: 'commands', system: 'system' }

/** Every window, with what the user can do with it from here. */
function Windows({
  state,
  given,
  chosen,
  onChoose,
}: {
  state: DesktopState
  /** What the assistant may do. Null until that is known. */
  given: Permissions | null
  chosen: DesktopWindow | null
  onChoose: (id: number) => void
}) {
  const t = useT()
  const { busy, failed, act } = useAct()
  const careOf = ({ care }: DesktopWindow) => {
    if (given?.autonomy !== 'full') return t.desktop.cares[care]
    const kind = SETTLED_BY[care]
    return t.desktop.fullCares[kind && given.always.includes(kind) ? 'usual' : care]
  }
  return (
    <>
      <ul className={css.windows}>
        {state.windows.map((window) => (
          <li key={window.id}>
            <button
              type="button"
              aria-pressed={window.id === chosen?.id}
              data-hidden={window.hidden || undefined}
              onClick={() => onChoose(window.id)}
            >
              <Care care={window.care} />
              <span>
                {window.program}
                <small>{window.title}</small>
              </span>
              <em>{window.hidden ? t.desktop.away : careOf(window)}</em>
            </button>
          </li>
        ))}
      </ul>
      {chosen && (
        <div className={page.actions}>
          {DEEDS.map((deed) => (
            <Button
              key={deed}
              disabled={busy}
              aria-label={`${t.desktop.deeds[deed]}: ${chosen.program}`}
              onClick={() => void act(() => desktop.alter(api.useWindow(chosen.id, deed)))}
            >
              {t.desktop.deeds[deed]}
            </Button>
          ))}
        </div>
      )}
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
    </>
  )
}

/** Exactly what a model would be given. It is asked for by hand, and gone as soon as the page is left. */
function Seen({ chosen }: { chosen: DesktopWindow | null }) {
  const t = useT()
  const [view, setView] = useState<DesktopView | null>(null)
  const { busy, failed, act } = useAct()
  const see = (window: number | null) => void act(async () => setView(await api.look(window)))
  return (
    <Panel title={t.desktop.seen}>
      <p className={css.wide}>{t.desktop.seenHint}</p>
      <div className={page.actions}>
        <Button disabled={busy} onClick={() => see(null)}>
          {t.desktop.seeAll}
        </Button>
        {chosen && chosen.care !== 'hidden' && !chosen.hidden && (
          <Button disabled={busy} onClick={() => see(chosen.id)}>
            {t.desktop.see(chosen.program)}
          </Button>
        )}
        {view && (
          <Button quiet onClick={() => setView(null)}>
            {t.desktop.unsee}
          </Button>
        )}
      </div>
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
      {view && (
        <div className={css.view}>
          {view.picture ? (
            <img src={view.picture} alt={t.desktop.picture} />
          ) : (
            <p className={page.muted}>{t.desktop.noPicture}</p>
          )}
          <pre tabIndex={0} aria-label={t.desktop.words}>
            {view.text}
          </pre>
        </div>
      )}
    </Panel>
  )
}

function Programs() {
  const t = useT()
  const [all, setAll] = useState<DesktopProgram[]>([])
  const [wanted, setWanted] = useState('')
  const { busy, failed, act } = useAct()
  useEffect(() => {
    let here = true
    void act(async () => {
      const found = await api.programs()
      if (here) setAll(found)
    })
    return () => {
      here = false
    }
  }, [act])
  const words = plain(wanted).split(/\s+/).filter(Boolean)
  const found = words.length
    ? all.filter(({ name, about, id }) => words.every((word) => plain(`${name} ${about} ${id}`).includes(word)))
    : []
  return (
    <Panel title={t.desktop.programs}>
      <TextField
        type="search"
        value={wanted}
        placeholder={t.desktop.findProgram}
        aria-label={t.desktop.findProgram}
        onChange={(e) => setWanted(e.target.value)}
      />
      <ul className={css.programs}>
        {found.slice(0, 7).map((program) => (
          <li key={program.id}>
            <Care care={program.care} />
            <span>
              {program.name}
              {program.about && <small>{program.about}</small>}
            </span>
            <Button
              quiet
              disabled={busy}
              aria-label={`${t.desktop.open}: ${program.name}`}
              onClick={() =>
                void act(() => desktop.alter(api.openProgram(program.id))).then((fine) => {
                  if (fine) say(t.desktop.opened(program.name))
                })
              }
            >
              {t.desktop.open}
            </Button>
          </li>
        ))}
      </ul>
      {words.length > 0 && all.length > 0 && found.length === 0 && <p className={page.muted}>{t.desktop.noProgram}</p>}
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
    </Panel>
  )
}

/** The screen, the programs and the commands of this computer: what there is, and what the assistant may do with it. */
export function ComputerPage() {
  const t = useT()
  const { value: state, failed } = desktop.useLoaded()
  const { overview, trouble, change, set, dialog } = usePermit()
  const [chosenId, setChosen] = useState<number | null>(null)
  useEffect(() => {
    // Windows come and go. Nobody looks at them while this page is not seen.
    const timer = window.setInterval(() => {
      if (!document.hidden) void desktop.load()
    }, LOOK_AGAIN_MS)
    return () => window.clearInterval(timer)
  }, [])
  const chosen = state?.windows.find((window) => window.id === chosenId) ?? null
  const works = state?.kind === 'x11'
  const full = overview?.permissions.autonomy === 'full'
  const problem = trouble ?? (state ? null : failed)
  return (
    <Page title={t.nav.computer} lead={t.desktop.lead} wide>
      {problem && (
        <p role="alert" className={page.failed}>
          {errorText(t, problem)}
        </p>
      )}
      <div className={page.beside}>
        <div className={page.stack}>
          {state && state.kind !== 'x11' && (
            <Panel>
              <p className={css.wide}>{t.desktop.none[state.kind]}</p>
            </Panel>
          )}
          {works && (
            <Panel title={t.desktop.now}>
              {state.locked && <p className={css.wide}>{t.desktop.locked}</p>}
              {state.used_by && (
                <p role="status" className={css.wide}>
                  {t.desktop.used}
                </p>
              )}
              <ScreenMap state={state} chosen={chosenId} onChoose={setChosen} />
              <p className={page.muted}>{t.desktop.nowHint}</p>
              <Windows state={state} given={overview?.permissions ?? null} chosen={chosen} onChoose={setChosen} />
            </Panel>
          )}
          {works && <Seen chosen={chosen} />}
        </div>
        <div className={page.stack}>
          {overview && (
            <>
              <FullControl overview={overview} permit={change} />
              {works && <LivePanel />}
              <Panel title={t.desktop.rights}>
                <ComputerSwitches given={overview.permissions} set={set} />
                {works && overview.permissions.control && <Pace state={state} />}
              </Panel>
            </>
          )}
          {state && <Needs state={state} />}
          {works && <Programs />}
          <Panel title={t.desktop.limits}>
            <ul className={`${page.list} ${page.solid}`}>
              {t.desktop.limitsList(full).map((line) => (
                <li key={line}>{line}</li>
              ))}
            </ul>
          </Panel>
        </div>
      </div>
      {dialog}
    </Page>
  )
}
