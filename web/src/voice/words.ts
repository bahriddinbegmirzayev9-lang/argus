import { PRODUCT } from '../app/product'
import { plain } from '../i18n/plain'
import type { Language } from '../state/settings'

/** What is understood without a model: its own name, "stop", and Zehn's own voice coming back. */

const wordsOf = (text: string) => plain(text).match(/[\p{L}\p{N}]+/gu) ?? []
const phrases = (...list: string[]) => new Set(list.map((one) => wordsOf(one).join(' ')))

const STOP = phrases(
  'toʻxta', 'toʻxtat', 'boʻldi', 'bas', 'bas qil', 'jim', 'jim boʻl', 'yetarli',
  'стоп', 'стой', 'хватит', 'тихо', 'помолчи', 'замолчи', 'довольно', 'достаточно',
  'stop', 'stop it', 'enough', 'quiet', 'be quiet', 'that is enough',
)
const GOODBYE = phrases(
  'xayr', 'suhbatni tugat', 'suhbatni tugatamiz', 'mikrofonni oʻchir',
  'пока', 'до свидания', 'закончим разговор', 'выключи микрофон',
  'goodbye', 'bye', 'bye bye', 'end the conversation', 'turn off the microphone',
)

export type Order = 'stop' | 'goodbye'

/** Only if nothing else was said. "Stop" in a sentence means something else. */
export function orderIn(text: string): Order | null {
  const said = wordsOf(text).join(' ')
  return STOP.has(said) ? 'stop' : GOODBYE.has(said) ? 'goodbye' : null
}

const NAME = plain(PRODUCT.name)
/** How the recognisers write the name, which none of them has learned. */
const SPELLINGS = new Set([NAME, 'zen', 'zeyn', 'zein', 'zain', 'zane', 'zehin', 'zehni', 'dzen', 'dzehn', 'zeh', 'zehnn', 'sehn', 'zexn'])
const CALLS = new Set(['hey', 'ey', 'hoy', 'hay', 'salom', 'hi', 'ok', 'okey', 'okay', 'privet', 'alo', 'hello'])

/** The rest of what was said, if it began with the name. Null if it was not meant for Zehn. */
export function afterName(text: string): string | null {
  const parts = text.trim().split(/\s+/)
  const at = CALLS.has(wordsOf(parts[0] ?? '')[0] ?? '') ? 1 : 0
  const name = wordsOf(parts[at] ?? '').join('')
  if (!SPELLINGS.has(name)) return null
  const rest = parts.slice(at + 1).join(' ').replace(/^[\s,.!?:;–—-]+/, '')
  return rest.charAt(0).toUpperCase() + rest.slice(1)
}

/** Whether something is what Zehn has just said itself. The recogniser does not hear every word rightly. */
export function isEcho(heard: string, said: readonly string[]): boolean {
  const words = wordsOf(heard)
  if (words.length === 0) return true
  const own = new Set(said.flatMap(wordsOf))
  const begins = new Set([...own].filter((word) => word.length > 4).map((word) => word.slice(0, 4)))
  const known = words.filter((word) => own.has(word) || (word.length > 4 && begins.has(word.slice(0, 4)))).length
  return known / words.length >= (words.length < 4 ? 1 : 0.6)
}

const FREQUENT: Record<'uz' | 'en', ReadonlySet<string>> = {
  uz: phrases('va', 'bu', 'uchun', 'bilan', 'ham', 'yoki', 'emas', 'kerak', 'mumkin', 'men', 'siz', 'sen', 'ular', 'boʻladi', 'boʻlsa', 'agar',
    'yoʻq', 'ha', 'lekin', 'shu', 'esa', 'edi', 'bor', 'qanday', 'nima', 'salom', 'keyin', 'juda', 'har', 'bir', 'deb', 'haqida', 'rahmat'),
  en: phrases('the', 'and', 'is', 'of', 'to', 'in', 'it', 'you', 'that', 'for', 'are', 'this', 'with', 'not', 'be', 'on', 'have', 'i', 'can',
    'what', 'hello', 'yes', 'no', 'your', 'was', 'or', 'as', 'an', 'if', 'will', 'here'),
}

/** The language in which a text is best read out. A foreign word in it does not change that. */
export function languageOf(text: string, otherwise: Language): Language {
  const cyrillic = text.match(/\p{Script=Cyrillic}/gu)?.length ?? 0
  const latin = text.match(/\p{Script=Latin}/gu)?.length ?? 0
  if (cyrillic + latin === 0) return otherwise
  if (cyrillic > latin) return /[ўқғҳ]/i.test(text) ? 'uz' : 'ru'
  const words = wordsOf(text)
  const count = (language: 'uz' | 'en') => words.filter((word) => FREQUENT[language].has(word)).length
  const uz = count('uz') + (text.match(/[og][ʻ‘'`’](?=\p{L})/giu)?.length ?? 0)
  const en = count('en')
  if (uz !== en) return uz > en ? 'uz' : 'en'
  return otherwise === 'ru' ? 'en' : otherwise
}
