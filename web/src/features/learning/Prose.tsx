import { Fragment, type ReactNode } from 'react'
import css from './Prose.module.css'

export type Range = readonly [from: number, to: number]

const HEADING = /^(#{1,6})[ \t]+(?=\S)/
const ITEM = /^(\s*)[-*+][ \t]+(?=\S)/
const RULE = /^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/
const FENCE = /^\s*(?:```|~~~)/
const ROW = /^\s*\|.*\|\s*$/
/** The line between the names of the columns and the rest. */
const BORDER = /^\s*\|(?:\s*:?-+:?\s*\|)+\s*$/
/** Words that stand out, words of code, and links. */
const INLINE = /(\*\*|__)(?=\S)(.+?)(?<=\S)\1|`([^`\n]+)`|!?\[([^\]\n]*)\]\((?:[^()\s]|\([^()\s]*\))*(?:\s+"[^"\n]*")?\)/g

/** A stretch of the text, with what is marked in it. */
export function cut(text: string, [from, to]: Range, mark: Range | null): ReactNode {
  const start = Math.max(from, mark?.[0] ?? to)
  const end = Math.min(to, mark?.[1] ?? to)
  if (start >= end) return text.slice(from, to)
  return (
    <Fragment key={from}>
      {text.slice(from, start)}
      <mark data-wanted>{text.slice(start, end)}</mark>
      {text.slice(end, to)}
    </Fragment>
  )
}

function inline(text: string, [from, to]: Range, mark: Range | null): ReactNode[] {
  const found: ReactNode[] = []
  let at = from
  for (const match of text.slice(from, to).matchAll(INLINE)) {
    const [whole, , strong, code, link] = match
    const start = from + match.index
    const words = strong ?? code ?? link ?? ''
    const inner = start + whole.indexOf(words)
    const shown = cut(text, [inner, inner + words.length], mark)
    found.push(cut(text, [at, start], mark))
    found.push(strong ? <strong key={start}>{shown}</strong> : code ? <code key={start}>{shown}</code> : shown)
    at = start + whole.length
  }
  return [...found, cut(text, [at, to], mark)]
}

function linesOf(text: string): Range[] {
  const found: Range[] = []
  let at = 0
  for (const line of text.split('\n')) {
    found.push([at, at + line.length])
    at += line.length + 1
  }
  return found
}

function cellsOf(text: string, [from, to]: Range): Range[] {
  const line = text.slice(from, to)
  const cells: Range[] = []
  let at = line.indexOf('|') + 1
  for (let i = at; i < line.length; i++) {
    if (line[i] !== '|' || line[i - 1] === '\\') continue
    const cell = line.slice(at, i)
    const left = from + at + cell.length - cell.trimStart().length
    cells.push([left, left + cell.trim().length])
    at = i + 1
  }
  return cells
}

function Table({ text, rows, mark }: { text: string; rows: readonly Range[]; mark: Range | null }) {
  const headed = rows.length > 1 && BORDER.test(text.slice(...rows[1]!))
  const names = headed ? cellsOf(text, rows[0]!) : []
  return (
    <div className={css.table}>
      <table>
        {names.some(([from, to]) => to > from) && (
          <thead>
            <tr>
              {names.map((cell) => (
                <th key={cell[0]}>{inline(text, cell, mark)}</th>
              ))}
            </tr>
          </thead>
        )}
        <tbody>
          {rows.slice(headed ? 2 : 0).map((row) => (
            <tr key={row[0]}>
              {cellsOf(text, row).map((cell) => (
                <td key={cell[0]}>{inline(text, cell, mark)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/**
 * A text as people like to read it. The signs of Markdown in it are there for models. Every piece knows where it
 * comes from, so that a quote is marked at its place, whatever signs stand in between.
 */
export function Prose({ text, mark = null }: { text: string; mark?: Range | null }) {
  const lines = linesOf(text)
  const is = (number: number, kind: RegExp) => number < lines.length && kind.test(text.slice(...lines[number]!))
  const found: ReactNode[] = []
  for (let i = 0; i < lines.length; i++) {
    const [from, to] = lines[i]!
    const line = text.slice(from, to)
    if (FENCE.test(line)) {
      let last = i + 1
      while (last < lines.length && !is(last, FENCE)) last++
      // It can be cut off, if it goes on in the next passage.
      if (last > i + 1) found.push(<pre key={from}>{cut(text, [lines[i + 1]![0], lines[last - 1]![1]], mark)}</pre>)
      i = last
      continue
    }
    if (is(i, ROW) && is(i + 1, ROW)) {
      let last = i + 1
      while (is(last + 1, ROW)) last++
      found.push(<Table key={from} text={text} rows={lines.slice(i, last + 1)} mark={mark} />)
      i = last
      continue
    }
    if (RULE.test(line)) {
      found.push(<hr key={from} />)
      continue
    }
    const signs = HEADING.exec(line)
    const item = ITEM.exec(line)
    if (signs) {
      found.push(
        <span key={from} role="heading" aria-level={Math.min(6, signs[1]!.length + 2)} className={css.heading}>
          {inline(text, [from + signs[0].length, to], mark)}
        </span>,
      )
    } else if (item) {
      found.push(<Fragment key={from}>{[`${item[1]}•  `, ...inline(text, [from + item[0].length, to], mark)]}</Fragment>)
    } else {
      found.push(<Fragment key={from}>{inline(text, [from, to], mark)}</Fragment>)
    }
    if (i < lines.length - 1) found.push('\n')
  }
  return found
}

/** The words of a quote without those signs. */
export const bare = (text: string) =>
  text.replace(INLINE, (_whole, _signs, strong, code, link) => String(strong ?? code ?? link)).replace(/^(?:#{1,6}|[-*+])[ \t]+(?=\S)/gm, '')
