import type { Lesson } from '../../state/teaching'

/** An address of the web, as people write it: "docs.python.org/3" will do. */
const ADDRESS = /^(?:https?:\/\/)?(?:[\p{L}\p{N}_-]+\.)+\p{L}{2,}(?::\d+)?(?:[/?#]\S*)?$/iu

export const isAddress = (text: string) => ADDRESS.test(text.trim())

const VIDEO = /^(?:https?:\/\/)?(?:(?:www|m|music)\.)?(?:youtube\.com\/(?:watch\?|shorts\/|live\/|embed\/)|youtu\.be\/)/i

export const isYouTube = (address: string) => VIDEO.test(address.trim())

/** Whether somebody speaks in it, and whether there is something to see, as far as its name tells. */
export function mediaOf(lesson: Lesson): 'sound' | 'film' | null {
  if ('address' in lesson) return isYouTube(lesson.address) ? 'film' : null
  if (!('file' in lesson)) return null
  const { type, name } = lesson.file
  if (type.startsWith('video/') || /\.(?:mkv|mp4|m4v|mov|avi|webm|wmv|flv|mpe?g|3gp|ts)$/i.test(name)) return 'film'
  if (type.startsWith('audio/') || /\.(?:mp3|m4a|m4b|aac|ogg|oga|opus|flac|wav|wma|amr|aiff?)$/i.test(name)) return 'sound'
  return null
}

const LONGEST_NAME = 70

/** What to call an explanation: its first line, or the beginning of it. */
function nameOf(text: string): string {
  const line = text.split('\n', 1)[0]!.replace(/^#+\s*/, '').trim()
  if (line.length <= LONGEST_NAME) return line.replace(/[.:]$/, '')
  const cut = line.slice(0, LONGEST_NAME)
  return `${cut.slice(0, cut.lastIndexOf(' ') > 30 ? cut.lastIndexOf(' ') : undefined)}…`
}

/** What the user means by what they wrote: addresses, each on its own line, or an explanation. */
export function lessonsIn(text: string): Lesson[] {
  const lines = text.split('\n').map((line) => line.trim()).filter(Boolean)
  if (lines.length === 0) return []
  if (lines.every(isAddress)) return [...new Set(lines)].map((address) => ({ address }))
  return [{ name: nameOf(text.trim()), text: text.trim() }]
}
