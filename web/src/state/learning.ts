import { hasExtras } from '../app/extras'
import { create } from 'zustand'
import { api, codeOf, type ActiveWork, type Source, type Work } from '../api/client'
import { resource } from './resource'
import { noteFailure } from './server'

/** Everything there is to learn from, and how far each of it has come. */
export const sources = resource(api.sources)
/** What was learned, by subject and topic, and where it contradicts itself. */
export const learned = resource(api.learned)

/** Something in the library that was finished while the user was elsewhere. */
export interface News {
  /** Of the source or the quiz. */
  id: string
  what: 'read' | 'studied' | 'failed' | 'quiz'
  name: string
}

interface Learning {
  /** What the server reads and studies now, and what waits for its turn. */
  works: ActiveWork[]
  news: News[]
}

export const useLearning = create<Learning>()(() => ({ works: [], news: [] }))

export const tell = (item: News) =>
  useLearning.setState(({ news }) => ({ news: [item, ...news.filter((other) => other.id !== item.id)].slice(0, 3) }))

/** The user has seen these. */
export const seenNews = (which: (item: News) => boolean) => {
  const { news } = useLearning.getState()
  if (news.some(which)) useLearning.setState({ news: news.filter((item) => !which(item)) })
}

export const isOpen = (work: Work | null | undefined): work is Work => work?.state === 'waiting' || work?.state === 'running'

/** What goes on for a source, or null. The list is only read again when something ends, so progress comes from elsewhere. */
export const workOf = (source: Source, works: readonly ActiveWork[]): Work | null =>
  works.find((one) => one.source_id === source.id)?.work ?? [source.reading, source.study].find(isOpen) ?? null

function announce(ids: ReadonlySet<string>) {
  for (const { id, name, reading, study } of sources.use.getState().value ?? []) {
    if (!ids.has(id)) continue
    const { task, state } = study && study.since >= reading.since ? study : reading
    // What the user stopped is no news.
    if (state === 'stopped') continue
    tell({ id, name, what: state === 'failed' ? 'failed' : task === 'study' ? 'studied' : 'read' })
  }
}

const POLL_MS = 1500
let timer = 0
/** Raised with every request, so a slow answer to an old one is ignored. */
let asked = 0

/** Asks what the server does for the library, and goes on asking while there is something. */
export async function watchWork(): Promise<void> {
  if (!hasExtras()) return
  window.clearTimeout(timer)
  const mine = ++asked
  let works: ActiveWork[]
  try {
    works = await api.work()
  } catch (error) {
    // When the server is back, this begins again.
    noteFailure(codeOf(error))
    return
  }
  if (mine !== asked) return
  const before = useLearning.getState().works
  useLearning.setState({ works })
  const busy = new Set(works.map((one) => one.source_id))
  const ended = before.some((one) => !works.some((now) => now.source_id === one.source_id && now.work.task === one.work.task))
  // Something short can be over before it was ever seen here.
  const missed = sources.use.getState().value?.some((source) => !busy.has(source.id) && [source.reading, source.study].some(isOpen))
  if (ended || missed) {
    await Promise.all([sources.load(), learned.load()])
    announce(new Set(before.map((one) => one.source_id).filter((id) => !busy.has(id))))
  }
  if (mine === asked && works.length > 0) timer = window.setTimeout(() => void watchWork(), POLL_MS)
}

export const stopWatching = () => window.clearTimeout(timer)
