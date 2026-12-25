import type { ReactNode, Ref } from 'react'
import css from './page.module.css'

export function Page({
  title,
  lead,
  wide,
  scroller,
  children,
}: {
  title: string
  lead: string
  /** Room for a second column. */
  wide?: boolean
  /** The element that scrolls. */
  scroller?: Ref<HTMLDivElement>
  children: ReactNode
}) {
  return (
    <div ref={scroller} className={css.scroll}>
      <div className={css.page} data-wide={wide || undefined}>
        <header className={css.head}>
          <h1 tabIndex={-1}>{title}</h1>
          <p>{lead}</p>
        </header>
        {children}
      </div>
    </div>
  )
}

export function Panel({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <section className={`${css.panel} glass`}>
      {title && <h2>{title}</h2>}
      {children}
    </section>
  )
}
