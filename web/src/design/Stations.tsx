import type { ReactNode } from 'react'
import css from './Stations.module.css'

/** One way in three stations, and how far something has come on it. */
export function Stations({ children }: { children: ReactNode }) {
  return <ol className={css.stations}>{children}</ol>
}

export function Station({ name, state, done, children }: { name: string; state: string; done: boolean; children?: ReactNode }) {
  return (
    <li data-done={done || undefined}>
      <h3>{name}</h3>
      <p>{state}</p>
      {children}
    </li>
  )
}
