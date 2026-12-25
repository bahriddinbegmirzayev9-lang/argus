import type { FootnoteDefinition, ListItem, Nodes, Paragraph, Parent, Table, Text } from 'mdast'
import { createElement, Fragment, memo, useState, type ReactNode } from 'react'
import { Icon } from '../design/Icon'
import { useT, type Dictionary } from '../i18n'
import { CodeBlock } from './CodeBlock'
import { Formula } from './Formula'
import css from './markdown.module.css'
import { GrowingText, type Block, type References } from './parse'

/** Text this close to the end, in characters, arrives as light. */
const FRESH = 360

/** Lets the numbers of sources in a text, such as [2], open their source. */
export interface Cite {
  /** The id of the popover that shows a source. */
  panel: string
  /** What the number stands for, or null if there is no such source. */
  label: (n: number) => string | null
  show: (n: number, button: HTMLElement) => void
}

interface Context {
  t: Dictionary
  cite: Cite | undefined
  references: References
  /** Add to a position in the tree to get the position in the whole text. */
  base: number
  /** Words after this position are new. Infinity when nothing is being written. */
  freshFrom: number
  /** The last thing written, which the point of light follows. */
  last: Nodes | null
}

/** Only addresses that open a page or a letter. Anything else, such as `javascript:`, is not a link. */
export function safeUrl(url: string): string | null {
  try {
    const parsed = new URL(url)
    return ['http:', 'https:', 'mailto:'].includes(parsed.protocol) ? parsed.href : null
  } catch {
    return null
  }
}

const host = (url: string) => new URL(url).host

function Link({ url, children }: { url: string; children: ReactNode }) {
  const href = safeUrl(url)
  // An address that cannot be opened is still shown: hiding it could mislead.
  if (!href) return <>{children} <span className={css.raw}>({url})</span></>
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" title={href}>
      {children}
    </a>
  )
}

/** Loading a remote picture would tell its server what was asked, so it opens only on a click. */
function RemotePicture({ url, alt, t }: { url: string; alt: string; t: Dictionary }) {
  const href = safeUrl(url)
  return (
    <span className={css.picture}>
      <Icon name="image" size={16} />
      {href ? <Link url={href}>{alt || t.chat.picture} ({host(href)})</Link> : alt || t.chat.picture}
    </span>
  )
}

const CLOSING = /^[,.;:!?%)\]»”…]+/
const CITED = /\[(\d{1,3}(?:, ?\d{1,3})*)\]/g

/** Text in which the numbers of known sources can be opened. */
function cited(text: string, { cite }: Context): ReactNode {
  if (!cite || !text.includes('[')) return text
  const drawn: ReactNode[] = []
  let from = 0
  for (const match of text.matchAll(CITED)) {
    const numbers = match[1]!.split(',').map(Number)
    if (numbers.some((n) => cite.label(n) === null)) continue
    // The word before and the mark after stay on the line of the numbers.
    const before = text.slice(from, match.index)
    const word = /\S{0,24}\s?$/.exec(before)![0]
    const end = match.index + match[0].length
    const mark = CLOSING.exec(text.slice(end))?.[0] ?? ''
    drawn.push(
      before.slice(0, before.length - word.length),
      <span key={match.index} className={css.kept}>
        {word.trimEnd()}
        {numbers.map((n) => (
          <button
            key={n}
            type="button"
            className={css.cite}
            aria-label={cite.label(n)!}
            title={cite.label(n)!}
            popoverTarget={cite.panel}
            popoverTargetAction="show"
            onClick={(e) => {
              // One panel serves all numbers, so the browser does not open and close it here.
              e.preventDefault()
              cite.show(n, e.currentTarget)
            }}
          >
            {n}
          </button>
        ))}
        {mark}
      </span>,
    )
    from = end + mark.length
  }
  return from === 0 ? text : [...drawn, text.slice(from)]
}

/** The text of a node, without its first `skip` characters. */
function words(node: Text, context: Context, skip = 0): ReactNode {
  const value = node.value.slice(skip)
  const at = context.base + (node.position?.start.offset ?? 0) + skip
  if (at + value.length <= context.freshFrom) return cited(value, context)
  const settled = Math.max(0, context.freshFrom - at)
  const cut = settled === 0 ? 0 : value.indexOf(' ', settled) + 1 || value.length
  let offset = at + cut
  return [
    cited(value.slice(0, cut), context),
    ...(value.slice(cut).match(/(?:\[[\d, ]+\]|\S)+\s*|\s+/g) ?? []).map((word) => {
      const key = offset
      offset += word.length
      return <span key={key} className={css.fresh}>{cited(word, context)}</span>
    }),
  ]
}

const OPENING_TAG = /^<(sub|sup|kbd|u|s|b|i|em|strong|mark|small)>$/i

/** Models write a few harmless tags. Those get their meaning; every other tag is shown as text. */
function inlineHtml(nodes: readonly Nodes[], i: number, context: Context): [ReactNode, number] {
  const node = nodes[i]!
  const source = 'value' in node ? node.value : ''
  if (/^<br\s*\/?>$/i.test(source)) return [<br key={i} />, i]
  const tag = OPENING_TAG.exec(source)?.[1]?.toLowerCase()
  if (tag) {
    const end = nodes.findIndex((n, k) => k > i && n.type === 'html' && n.value.toLowerCase() === `</${tag}>`)
    if (end > 0) return [createElement(tag, { key: i }, siblings(nodes.slice(i + 1, end), context)), end]
  }
  return [<span key={i} className={css.raw}>{source}</span>, i]
}

function siblings(nodes: readonly Nodes[], context: Context): ReactNode[] {
  const drawn: ReactNode[] = []
  for (let i = 0; i < nodes.length; i++) {
    const node = nodes[i]!
    const next = nodes[i + 1]
    const key = node.position?.start.offset ?? i
    const mark = node.type === 'math' && !node.display && next?.type === 'text' ? CLOSING.exec(next.value)?.[0] : undefined
    if (node.type === 'html') {
      const [element, end] = inlineHtml(nodes, i, context)
      drawn.push(element)
      i = end
    } else if (mark && next?.type === 'text') {
      // Browsers may break a line between a formula and the comma after it, so the two share a box.
      drawn.push(
        <Fragment key={key}>
          <span className={css.kept}>
            {draw(node, context)}
            {mark}
          </span>
          {words(next, context, mark.length)}
          {next === context.last && <Point />}
        </Fragment>,
      )
      i++
    } else {
      drawn.push(<One key={key} node={node} context={context} />)
    }
  }
  return drawn
}

const inside = (node: Parent, context: Context) => siblings(node.children, context)

/** The text of a compact list item, which has no paragraph around it. */
const Compact = ({ node, context }: { node: Paragraph; context: Context }) => <>{inside(node, context)}</>

function Item({ node, context }: { node: ListItem; context: Context }) {
  const { t } = context
  return (
    <li data-task={typeof node.checked === 'boolean' || undefined}>
      {typeof node.checked === 'boolean' && (
        <span className={css.task} data-done={node.checked} role="img" aria-label={node.checked ? t.chat.done : t.chat.notDone} />
      )}
      {node.children.map((child, i) =>
        child.type === 'paragraph' && !node.spread ? (
          <Compact key={i} node={child} context={context} />
        ) : (
          <One key={i} node={child} context={context} />
        ),
      )}
      {node === context.last && <Point />}
    </li>
  )
}

function Grid({ node, context }: { node: Table; context: Context }) {
  const [head, ...body] = node.children
  const row = (cells: readonly Parent[], cell: 'th' | 'td') =>
    cells.map((c, i) => {
      const align = node.align?.[i] ?? undefined
      const props = cell === 'th' ? { scope: 'col', style: { textAlign: align } } : { style: { textAlign: align } }
      return createElement(cell, { key: i, ...props }, inside(c, context))
    })
  return (
    <div className={css.table} tabIndex={0} role="group" aria-label={context.t.chat.table}>
      <table>
        <thead>
          <tr>{head && row(head.children, 'th')}</tr>
        </thead>
        <tbody>
          {body.map((line, i) => (
            <tr key={i}>{row(line.children, 'td')}</tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

const noteNumber = (references: References, id: string) => [...references.notes.keys()].indexOf(id) + 1

function One({ node, context }: { node: Nodes; context: Context }): ReactNode {
  const drawn = draw(node, context)
  // Code puts the point at the end of its last line.
  return node === context.last && node.type !== 'code' ? <>{drawn}<Point /></> : drawn
}

/** Where the answer is being written. */
const Point = () => <span className={css.point} aria-hidden="true" />

function draw(node: Nodes, context: Context): ReactNode {
  const { t, references } = context
  switch (node.type) {
    case 'text':
      return words(node, context)
    case 'paragraph':
      return <p>{inside(node, context)}</p>
    case 'heading':
      // The page has its own title, and each message a hidden heading above these.
      return createElement(`h${Math.min(6, node.depth + 2)}`, { 'data-level': Math.min(4, node.depth) }, inside(node, context))
    case 'strong':
      return <strong>{inside(node, context)}</strong>
    case 'emphasis':
      return <em>{inside(node, context)}</em>
    case 'delete':
      return <del>{inside(node, context)}</del>
    case 'inlineCode':
      return <code className={css.inline}>{node.value}</code>
    case 'break':
      return <br />
    case 'thematicBreak':
      return <hr />
    case 'blockquote':
      return <blockquote>{inside(node, context)}</blockquote>
    case 'list':
      return createElement(
        node.ordered ? 'ol' : 'ul',
        { start: node.ordered && node.start !== 1 ? node.start : undefined, 'data-loose': node.spread || undefined },
        node.children.map((item, i) => <Item key={i} node={item} context={context} />),
      )
    case 'table':
      return <Grid node={node} context={context} />
    case 'code': {
      const writing = node === context.last
      return (
        <CodeBlock code={node.value} language={node.lang?.toLowerCase() ?? null} writing={writing}>
          {writing && <Point />}
        </CodeBlock>
      )
    }
    case 'math':
      return <Formula tex={node.value} display={node.display} open={node.open} />
    case 'link':
      return <Link url={node.url}>{inside(node, context)}</Link>
    case 'linkReference':
      return <Link url={references.links.get(node.identifier)?.url ?? ''}>{inside(node, context)}</Link>
    case 'image':
      return <RemotePicture url={node.url} alt={node.alt ?? ''} t={t} />
    case 'imageReference':
      return <RemotePicture url={references.links.get(node.identifier)?.url ?? ''} alt={node.alt ?? ''} t={t} />
    case 'footnoteReference':
      return <sup>{noteNumber(references, node.identifier)}</sup>
    case 'footnoteDefinition':
      return <Note node={node} context={context} />
    case 'html':
      return <span className={css.raw}>{node.value}</span>
    case 'definition':
      return null
    default:
      return 'children' in node ? inside(node as Parent, context) : null
  }
}

const Note = ({ node, context }: { node: FootnoteDefinition; context: Context }) => (
  <div className={css.note}>
    <sup>{noteNumber(context.references, node.identifier)}</sup>
    <div>{inside(node, context)}</div>
  </div>
)

/** Finished blocks keep their identity, so while an answer grows only its end is drawn again. */
const Piece = memo(function Piece({
  block,
  references,
  freshFrom,
  last,
  t,
  cite,
}: {
  block: Block
  references: References
  freshFrom: number
  last: Nodes | null
  t: Dictionary
  cite: Cite | undefined
}) {
  return <One node={block.node} context={{ t, cite, references, base: block.base, freshFrom, last }} />
})

/** The deepest last part of a block: the place where writing goes on. */
function lastOf(node: Nodes): Nodes {
  const child = 'children' in node ? (node.children as Nodes[]).at(-1) : undefined
  // Cells of a table that is not complete yet are filled in from the left, so the point stays outside.
  return child && node.type !== 'table' ? lastOf(child) : node
}

export function Markdown({ text, writing = false, cite }: { text: string; writing?: boolean; cite?: Cite }) {
  const t = useT()
  const [source] = useState(() => new GrowingText())
  const { blocks, references } = source.read(text, writing)
  const end = blocks.at(-1)
  return (
    <div className={css.markdown}>
      {blocks.map((block) => {
        const active = writing && block === end
        return (
          <Piece
            key={block.start}
            block={block}
            references={references}
            t={t}
            cite={cite}
            freshFrom={active ? text.length - FRESH : Infinity}
            last={active ? lastOf(block.node) : null}
          />
        )
      })}
    </div>
  )
}
