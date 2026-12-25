import type { Gap, Note, NoteCount, Source, SourceKind, Work } from '../../api/client'
import type { IconName } from '../../design/Icon'
import type { Dictionary } from '../../i18n'
import { clock, type Formats } from '../../i18n/formats'
import { plain } from '../../i18n/plain'
import { isFilm, isLoss, keptShare } from './parts'
import { bare } from './Prose'

export const KIND_ICONS: Record<SourceKind, IconName> = {
  document: 'file',
  picture: 'image',
  audio: 'voice',
  video: 'film',
  page: 'web',
  repository: 'code',
  explanation: 'words',
}

/** What people call these kinds of files. */
const FORMATS: Partial<Record<string, string>> = {
  'application/pdf': 'PDF',
  'application/epub+zip': 'EPUB',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': 'Word',
  'application/vnd.openxmlformats-officedocument.presentationml.presentation': 'PowerPoint',
  'application/vnd.oasis.opendocument.text': 'OpenDocument',
}

/** docs.python.org */
export const hostOf = (address: string) => URL.parse(address)?.host.replace(/^www\./, '') ?? address

/** What a source is, and how much there is of it. */
export function factsOf(t: Dictionary, f: Formats, source: Source): string[] {
  const { kind, address, pages, files, duration_ms } = source
  return [
    FORMATS[source.media_type] ?? t.learning.kinds[kind],
    address !== null && kind !== 'explanation' && hostOf(address),
    pages !== null && t.chat.pages(pages),
    files !== null && (kind === 'page' ? t.chat.pages(files) : t.learning.files(files)),
    duration_ms !== null && clock(duration_ms),
    address === null && kind !== 'explanation' && f.size(source.size),
    source.local_only && t.learning.onlyHere,
  ].filter((fact) => fact !== false)
}

export const allNotes = ({ draft, approved, paused, outdated }: NoteCount) => draft + approved + paused + outdated
/** What the user has not decided about, or has to look at again. */
export const waitingNotes = ({ draft, outdated }: NoteCount) => draft + outdated

/** What Argus made of it. */
export function learnedOf(t: Dictionary, { notes, check, studied }: Source): string {
  const count = allNotes(notes)
  const waiting = waitingNotes(notes)
  return [
    count > 0 || studied > 0 ? t.learning.count(count) : t.learning.unstudied,
    waiting > 0 && t.learning.waitingCount(waiting),
    check && t.learning.score(check.right, check.asked),
  ]
    .filter(Boolean)
    .join(', ')
}

/** 4–6, 9 */
function rangesOf({ what, ranges }: Gap): string {
  const show = what === 'time' ? clock : String
  const shown = ranges.slice(0, 5).map(([a, b]) => (a === b ? show(a) : `${show(a)}–${show(b)}`))
  return ranges.length > shown.length ? `${shown.join(', ')}, …` : shown.join(', ')
}

/** "3 pages (4–6): nothing readable there". */
export function gapText(t: Dictionary, gap: Gap): string {
  const what = isFilm(gap) ? t.learning.gapFilm : t.learning.gapOf[gap.what](gap.count)
  const where = gap.what === 'page' || gap.what === 'time' ? rangesOf(gap) : gap.names.slice(0, 3).join(', ')
  return `${what}${where && ` (${where}${gap.names.length > 3 ? ', …' : ''})`}: ${t.learning.gapWhy[gap.why]}`
}

/** Everything about a source that Argus does not know. */
export const gapsOf = (t: Dictionary, source: Source): string[] => [
  ...source.gaps.map((gap) => gapText(t, gap)),
  ...(keptShare(source) < 1 ? [t.learning.cut(Math.max(1, Math.floor(keptShare(source) * 100)))] : []),
]

export const hasLoss = (source: Source) => keptShare(source) < 1 || source.gaps.some(isLoss)

/** "Reading, 45 %". */
export const stageText = (t: Dictionary, { state, stage, progress }: Work): string =>
  [
    t.learning.stages[state === 'waiting' ? 'waiting' : (stage ?? 'reading')],
    state === 'running' && progress !== null && `${Math.floor(progress * 100)}%`,
  ]
    .filter(Boolean)
    .join(', ')

/** The words that a statement rests on, unless it only repeats them. */
export function quoteOf({ kind, quote, text }: Note): string | null {
  if (!quote) return null
  const words = bare(quote)
  return kind === 'correction' || plain(words).trim() !== plain(text).trim() ? words : null
}
