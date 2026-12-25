import { useSettings, type Language } from '../state/settings'
import type { Dictionary } from './en'

const dayOf = (ms: number) => new Date(ms).setHours(0, 0, 0, 0)
const two = (n: number) => String(n).padStart(2, '0')

type Write = (ms: number) => string
type Dates = Record<'time' | 'clock' | 'thisYear' | 'otherYear' | 'date' | 'fullDate' | 'complete', Write>

function dates(language: Language): Dates {
  const with_ = (options: Intl.DateTimeFormatOptions): Write => {
    const format = new Intl.DateTimeFormat(language, options)
    return (ms) => format.format(ms)
  }
  return {
    time: with_({ hour: '2-digit', minute: '2-digit' }),
    clock: with_({ hour: '2-digit', minute: '2-digit', second: '2-digit' }),
    thisYear: with_({ day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }),
    otherYear: with_({ day: 'numeric', month: 'short', year: 'numeric' }),
    date: with_({ day: 'numeric', month: 'long' }),
    fullDate: with_({ day: 'numeric', month: 'long', year: 'numeric' }),
    complete: with_({ dateStyle: 'long', timeStyle: 'short' }),
  }
}

const MONTHS = [
  'yanvar', 'fevral', 'mart', 'aprel', 'may', 'iyun', 'iyul', 'avgust', 'sentabr', 'oktabr', 'noyabr', 'dekabr',
]

/** Chrome says that it knows Uzbek, but then writes "M12 22" for the 22nd of December. */
function uzbekDates(): Dates {
  const with_ = (write: (d: Date, day: number, month: string) => string): Write => (ms) => {
    const d = new Date(ms)
    return write(d, d.getDate(), MONTHS[d.getMonth()]!)
  }
  const time = (d: Date) => `${two(d.getHours())}:${two(d.getMinutes())}`
  // June and July begin alike, so short names stay whole.
  const short = (month: string) => (month.length > 4 ? month.slice(0, 3) : month)
  return {
    time: with_(time),
    clock: with_((d) => `${time(d)}:${two(d.getSeconds())}`),
    thisYear: with_((d, day, month) => `${day}-${short(month)}, ${time(d)}`),
    otherYear: with_((d, day, month) => `${day}-${short(month)}, ${d.getFullYear()}`),
    date: with_((_, day, month) => `${day}-${month}`),
    fullDate: with_((d, day, month) => `${d.getFullYear()}-yil ${day}-${month}`),
    complete: with_((d, day, month) => `${d.getFullYear()}-yil ${day}-${month}, ${time(d)}`),
  }
}

const SIZES: Record<Language, readonly string[]> = {
  en: ['B', 'KB', 'MB', 'GB'],
  uz: ['B', 'KB', 'MB', 'GB'],
  ru: ['Б', 'КБ', 'МБ', 'ГБ'],
}
const THOUSANDS: Record<Language, readonly [string, string]> = {
  en: ['K', 'M'],
  uz: [' ming', ' mln'],
  ru: [' тыс.', ' млн'],
}

export function make(language: Language) {
  // Uzbek writes numbers as Russian does: 1 234 567,8.
  const digits = language === 'uz' ? 'ru' : language
  const numbers = new Intl.NumberFormat(digits)
  const short = new Intl.NumberFormat(digits, { maximumFractionDigits: 1 })
  const { time, clock, thisYear, otherYear, date, fullDate, complete } = language === 'uz' ? uzbekDates() : dates(language)
  const sameYear = (ms: number) => new Date(ms).getFullYear() === new Date().getFullYear()
  return {
    number: (n: number) => numbers.format(n),
    /** 8.2K, 1M. */
    compact(n: number) {
      if (n < 1000) return numbers.format(n)
      const [thousand, million] = THOUSANDS[language]
      return n < 999_950 ? short.format(n / 1000) + thousand : short.format(n / 1_000_000) + million
    },
    size(bytes: number) {
      const step = Math.min(3, Math.floor(Math.log(Math.max(1, bytes)) / Math.log(1024)))
      return `${short.format(bytes / 1024 ** step)}\u00a0${SIZES[language][step]}`
    },
    time,
    clock,
    /** Only the time for today, otherwise the day too. */
    moment: (ms: number) => (isToday(ms) ? time : sameYear(ms) ? thisYear : otherYear)(ms),
    /** The whole date and the time, for text that is read later. */
    complete,
    day(ms: number, t: Dictionary) {
      const days = Math.round((dayOf(Date.now()) - dayOf(ms)) / 86_400_000)
      return days === 0 ? t.history.today : days === 1 ? t.history.yesterday : (sameYear(ms) ? date : fullDate)(ms)
    },
  }
}

export type Formats = ReturnType<typeof make>
const made = new Map<Language, Formats>()

export function useFormats(): Formats {
  const language = useSettings((s) => s.language)
  let formats = made.get(language)
  // Building these takes a while, so each language is built once.
  if (!formats) made.set(language, (formats = make(language)))
  return formats
}

export const sameDay = (a: number, b: number) => dayOf(a) === dayOf(b)
export const isToday = (ms: number) => sameDay(ms, Date.now())

/** A moment of a recording: 5:12, or 1:05:12. */
export function clock(ms: number): string {
  const s = Math.floor(ms / 1000)
  const minutes = Math.floor(s / 60) % 60
  const hours = Math.floor(s / 3600)
  return `${hours ? `${hours}:${two(minutes)}` : minutes}:${two(s % 60)}`
}

/** 12 s, or 3 min 5 s. */
export function spent(t: Dictionary, ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000))
  return s < 60 ? t.chat.seconds(s) : t.chat.minutes(Math.floor(s / 60), s % 60)
}
