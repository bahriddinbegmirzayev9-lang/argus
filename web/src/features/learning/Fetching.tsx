import { IconButton } from '../../design/controls'
import css from './Abilities.module.css'
import strip from './Coverage.module.css'

/** How far something is that comes from the internet, and a way to stop it. `progress` is null while nobody knows. */
export function Fetching({ label, progress, stop, onStop }: { label: string; progress: number | null; stop: string; onStop: () => void }) {
  const percent = progress === null ? undefined : Math.floor(progress * 100)
  return (
    <div className={css.fetching}>
      <span className={strip.strip} role="progressbar" aria-label={label} aria-valuenow={percent}>
        <i
          className={strip.progress}
          data-unknown={progress === null || undefined}
          style={progress === null ? undefined : { width: `${progress * 100}%` }}
        />
      </span>
      <span className="reading">{percent !== undefined && `${percent}%`}</span>
      <IconButton icon="stop" label={stop} onClick={onStop} />
    </div>
  )
}
