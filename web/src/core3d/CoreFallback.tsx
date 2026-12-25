import css from './CoreStage.module.css'
import { rosettePath } from './star'

const inner = rosettePath(10, 54, 46)
const outer = rosettePath(10, 72, 78, Math.PI / 10)

/** The same star pattern without WebGL. It fills its place and still takes the colour of the state. */
export function CoreFallback() {
  return (
    <svg className={css.flat} viewBox="-100 -100 200 200" fill="none" strokeLinejoin="round" aria-hidden="true">
      <defs>
        <radialGradient id="core-light">
          <stop offset="0" stopColor="#fff" />
          <stop offset="0.25" stopColor="var(--light)" />
          <stop offset="1" stopColor="var(--light)" stopOpacity="0" />
        </radialGradient>
      </defs>
      <circle r="44" fill="url(#core-light)" opacity="0.8" />
      <path className={css.slow} d={inner} stroke="#cfd8ee" />
      <path className={css.slower} d={outer} stroke="#7f8aa3" />
      <circle className={css.scale} r="92" stroke="#4b5468" strokeWidth="5" strokeDasharray="0.5 4.32" />
    </svg>
  )
}
