import { useMemo, useState, type Ref } from 'react'
import { api, type Note, type Passage, type Picture, type Source, type Work } from '../../api/client'
import { Dialog, IconButton, Select } from '../../design/controls'
import { useT } from '../../i18n'
import { clock, useFormats } from '../../i18n/formats'
import { safeUrl } from '../../markdown/Markdown'
import { SPEEDS, useSettings } from '../../state/settings'
import { changeSpeed, pause, play, useSound } from '../../state/sound'
import page from '../page.module.css'
import css from './Player.module.css'
import { momentOnWeb } from './places'
import { handOfTime, Scale } from './Scale'

/** A picture of a recording, with the moment at which it appears. */
interface Still {
  id: string
  at: number
}

const stillsOf = (pictures: readonly Picture[]): Still[] =>
  pictures.flatMap(({ id, at_ms }) => (at_ms === null ? [] : [{ id, at: at_ms }])).sort((a, b) => a.at - b.at)

/** What is said at a moment: where the stretch begins that is lit in the text. */
export function saidAt(passages: readonly Passage[], ms: number): number | null {
  let found: number | null = null
  for (const { times } of passages) {
    for (const [, at] of times) {
      if (at <= ms) found = Math.max(found ?? 0, at)
    }
  }
  return found
}

/** Plays and pauses, and says where it stands. What is only on the web is opened there, at the same moment. */
export function Controls({ source }: { source: Source }) {
  const t = useT()
  const { ms, playing } = useSound()
  const address = source.address && safeUrl(source.address)
  const words = t.learning.player
  return (
    <>
      {source.sound && (
        <IconButton
          className={css.play}
          quiet={false}
          icon={playing ? 'pause' : 'play'}
          label={playing ? words.pause : words.play}
          onClick={playing ? pause : play}
        />
      )}
      <span className={`${css.time} reading`}>
        {clock(ms)} <i>/ {clock(source.duration_ms ?? 0)}</i>
      </span>
      {!source.sound && address && (
        <a className={page.link} href={momentOnWeb(address, ms)} target="_blank" rel="noreferrer">
          {words.onWeb(clock(ms))}
        </a>
      )}
    </>
  )
}

function Speed() {
  const t = useT()
  const f = useFormats()
  const speed = useSettings((s) => s.speed)
  return (
    <Select aria-label={t.learning.player.speed} value={speed} onChange={(e) => changeSpeed(Number(e.target.value))}>
      {SPEEDS.map((one) => (
        <option key={one} value={one}>
          {f.number(one)}×
        </option>
      ))}
    </Select>
  )
}

/** The picture that can be seen at this moment. In its large view, the recording goes on and can be leafed through. */
function Stills({ source, stills, onSeek }: { source: Source; stills: readonly Still[]; onSeek: (ms: number) => void }) {
  const t = useT()
  const ms = useSound((s) => s.ms)
  const [open, setOpen] = useState(false)
  const at = Math.max(0, stills.findLastIndex((still) => still.at <= ms))
  const [before, now, after] = [stills[at - 1], stills[at], stills[at + 1]]
  if (!now) return null
  const words = t.learning.player
  const leaf = (to: Still | undefined) => to && onSeek(to.at)
  // The next one is loaded before it is needed.
  const shown = [now, after].map(
    (still) =>
      still && <img key={still.id} src={api.pictureUrl(source.id, still.id)} alt={still === now ? words.still : ''} hidden={still !== now} />,
  )
  return (
    <>
      <button type="button" className={css.still} title={words.larger} onClick={() => setOpen(true)}>
        {shown}
      </button>
      <Dialog open={open} onClose={() => setOpen(false)} title={source.name} wide>
        <div
          className={css.large}
          onKeyDown={(e) => {
            if (e.target instanceof HTMLSelectElement) return
            if (e.key === 'ArrowLeft') leaf(before)
            if (e.key === 'ArrowRight') leaf(after)
          }}
        >
          {shown}
          <div className={css.controls}>
            <Controls source={source} />
            {source.sound && <Speed />}
            <span className={css.leaf}>
              <IconButton icon="chevron" label={words.previous} aria-disabled={!before} onClick={() => leaf(before)} />
              <span className="reading">
                {at + 1} <i>/ {stills.length}</i>
              </span>
              <IconButton icon="chevron" label={words.next} data-focus aria-disabled={!after} onClick={() => leaf(after)} />
            </span>
          </div>
        </div>
      </Dialog>
    </>
  )
}

/** A recording: what can be seen and heard at this moment, and the whole of it on one line. */
export function Player({
  source,
  pictures,
  work,
  places,
  notes,
  ref,
  onSeek,
}: {
  source: Source
  pictures: readonly Picture[]
  work: Work | null
  places: ReadonlyMap<number, number>
  notes: readonly Note[]
  ref: Ref<HTMLElement>
  onSeek: (ms: number) => void
}) {
  const t = useT()
  const { ms, playing, lost } = useSound()
  const stills = useMemo(() => stillsOf(pictures), [pictures])
  return (
    <section
      ref={ref}
      className={css.player}
      data-stills={stills.length > 0 || undefined}
      data-playing={playing || undefined}
      aria-label={source.name}
    >
      <Stills source={source} stills={stills} onSeek={onSeek} />
      <div>
        <div className={css.controls}>
          <Controls source={source} />
          {source.sound && <Speed />}
        </div>
        <Scale source={source} work={work} places={places} notes={notes} hand={handOfTime(ms, source.duration_ms ?? 1, onSeek)} />
        {lost && (
          <p role="alert" className={page.failed}>
            {t.learning.player.lost}
          </p>
        )}
      </div>
    </section>
  )
}

/** Goes along with the text while the player itself is out of view. */
export function SmallPlayer({ source }: { source: Source }) {
  const begun = useSound((s) => s.playing || s.ms > 0)
  return (
    begun && (
      <div className={`${css.small} glass`}>
        <Controls source={source} />
      </div>
    )
  )
}
