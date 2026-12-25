import type { GivenNote, GivenPassage, Place, Source } from '../../api/client'
import { pathOf } from '../../app/destinations'
import type { Dictionary } from '../../i18n'
import { clock } from '../../i18n/formats'
import { isYouTube } from './understand'

const withSearch = (path: string, search: Record<string, string | number | null | undefined>) => {
  const given = Object.entries(search).filter(([, value]) => value !== null && value !== undefined)
  return given.length ? `${path}?${new URLSearchParams(given.map(([k, v]) => [k, String(v)]))}` : path
}

export const KNOWN = `${pathOf('learning')}/known`
export const TESTS = `${pathOf('learning')}/tests`

/** A source, opened at a passage or at the words that a statement rests on. */
export const sourcePath = (id: string, at: { p?: number | null; n?: string } = {}) =>
  withSearch(`${pathOf('learning')}/sources/${id}`, at)

/** What was learned about a topic, or one statement. */
export const knownPath = (at: { t?: string; n?: string } = {}) => withSearch(KNOWN, at)

export const testPath = (id: string) => `${TESTS}/${id}`

/** Where a statement stands: in its source, or among the user's own words. */
export const notePath = ({ id, source_id }: { id: string; source_id: string | null }) =>
  source_id === null ? knownPath({ n: id }) : sourcePath(source_id, { n: id })

export const givenPath = (given: GivenPassage | GivenNote) =>
  'id' in given ? notePath(given) : sourcePath(given.source_id, { p: given.passage_id })

/** Where in its source something stands. `beside` is what is shown of its text: the heading may be in there already. */
export function placeOf(t: Dictionary, { page, heading, path, line, start_ms }: Place, beside = ''): string {
  return [
    path !== null && (line === null ? path : `${path}:${line}`),
    page !== null && t.recall.page(page),
    start_ms !== null && clock(start_ms),
    heading !== null && !beside.includes(heading) && heading,
  ]
    .filter(Boolean)
    .join(', ')
}

/** A recording on the web, opened at one moment. */
export function momentOnWeb(address: string, ms: number): string {
  const seconds = Math.floor(ms / 1000)
  if (!isYouTube(address)) return `${address}#t=${seconds}`
  const url = new URL(address)
  url.searchParams.set('t', `${seconds}s`)
  return url.href
}

/** The same place where the source comes from, if that can be opened. */
export function placeOnWeb({ kind, address, version }: Source, { path, line, start_ms }: Place): string | null {
  if (address === null) return null
  if (start_ms !== null) return momentOnWeb(address, start_ms)
  if (path === null) return address
  if (kind === 'page') return URL.parse(path, address)?.href ?? null
  if (kind !== 'repository' || version === null) return null
  const file = path.split('/').map(encodeURIComponent).join('/')
  return `${address}/blob/${version}/${file}${line === null ? '' : `#L${line}`}`
}
