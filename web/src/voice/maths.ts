import type { Language } from '../state/settings'

/** Simple formulas in words. What is more than a line of school mathematics is better looked at than heard. */

type Words = Record<'=' | '+' | '-' | 'times' | 'over' | 'root' | 'about' | 'less' | 'more' | 'atMost' | 'atLeast' | 'not' | '2' | '3' | '°' | '%', string> & {
  power: (n: string) => string
}

const WORDS: Record<Language, Words> = {
  uz: {
    '=': 'teng', '+': 'plyus', '-': 'minus', times: 'karra', over: 'boʻlingan', root: 'ildiz ostida', about: 'taxminan', less: 'kichik',
    more: 'katta', atMost: 'kichik yoki teng', atLeast: 'katta yoki teng', not: 'teng emas', '2': 'kvadrat', '3': 'kub', '°': 'daraja', '%': 'foiz',
    power: (n) => `${n} darajada`,
  },
  ru: {
    '=': 'равно', '+': 'плюс', '-': 'минус', times: 'умножить на', over: 'делить на', root: 'корень из', about: 'примерно', less: 'меньше',
    more: 'больше', atMost: 'меньше или равно', atLeast: 'больше или равно', not: 'не равно', '2': 'в квадрате', '3': 'в кубе', '°': 'градусов', '%': 'процентов',
    power: (n) => `в степени ${n}`,
  },
  en: {
    '=': 'equals', '+': 'plus', '-': 'minus', times: 'times', over: 'over', root: 'the square root of', about: 'is about', less: 'is less than',
    more: 'is more than', atMost: 'is at most', atLeast: 'is at least', not: 'does not equal', '2': 'squared', '3': 'cubed', '°': 'degrees', '%': 'percent',
    power: (n) => `to the power of ${n}`,
  },
}
const GREEK = 'alpha|beta|gamma|delta|epsilon|theta|lambda|mu|pi|rho|sigma|tau|phi|omega|Delta|Sigma|Omega'
const LONGEST = 90

/** Null if it cannot be said simply. */
export function sayFormula(source: string, language: Language): string | null {
  const w = WORDS[language]
  const group = String.raw`\{([^{}]*)\}`
  let text = ` ${source} `
    .replace(/\\(?:left|right|,|;|!|quad|qquad|displaystyle)(?![a-z])/g, ' ')
    .replace(new RegExp(String.raw`\\(?:text|mathrm|operatorname|mathbf)${group}`, 'g'), ' $1 ')
    .replace(/\^\s*\{?\s*\\circ\s*\}?/g, ` ${w['°']} `)
  // From the inside out, as far as it goes.
  for (let i = 0; i < 4; i++) {
    text = text
      .replace(new RegExp(String.raw`\\[dt]?frac${group}${group}`, 'g'), ` ($1 ${w.over} $2) `)
      .replace(new RegExp(String.raw`\\sqrt${group}`, 'g'), ` ${w.root} $1 `)
      .replace(new RegExp(String.raw`\^(?:${group}|(\w))`, 'g'), (_, many?: string, one?: string) => {
        const power = (many ?? one ?? '').trim()
        return ` ${power === '2' || power === '3' ? w[power] : w.power(power)} `
      })
      .replace(new RegExp(String.raw`_(?:${group}|(\w))`, 'g'), ' $1$2 ')
  }
  text = text
    .replace(/²/g, ` ${w['2']} `).replace(/³/g, ` ${w['3']} `)
    .replace(/\\(?:cdot|times|ast)(?![a-z])|[·×*]/g, ` ${w.times} `)
    .replace(/\\div(?![a-z])|[/÷:]/g, ` ${w.over} `)
    .replace(/\\approx(?![a-z])|≈/g, ` ${w.about} `)
    .replace(/\\(?:leq?)(?![a-z])|≤/g, ` ${w.atMost} `)
    .replace(/\\(?:geq?)(?![a-z])|≥/g, ` ${w.atLeast} `)
    .replace(/\\(?:neq?)(?![a-z])|≠/g, ` ${w.not} `)
    .replace(/</g, ` ${w.less} `).replace(/>/g, ` ${w.more} `)
    .replace(/=/g, ` ${w['=']} `).replace(/\+/g, ` ${w['+']} `).replace(/[-−]/g, ` ${w['-']} `)
    .replace(/\\?%/g, ` ${w['%']} `)
    .replace(new RegExp(String.raw`\\(${GREEK})(?![a-z])`, 'g'), ' $1 ').replace(/π/g, ' pi ')
    .replace(/[{}()[\]]/g, ' ').replace(/\s+/g, ' ').trim()
  return text === '' || text.length > LONGEST || /[\\^_&]/.test(text) ? null : text
}
