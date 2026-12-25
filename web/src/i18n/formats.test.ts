import en from './en'
import { make } from './formats'

const at = (...parts: [number, number, number, number, number, number?]) => new Date(...parts).getTime()
/** Browsers and Node use different kinds of spaces. */
const plain = (text: string) => text.replace(/[\u00a0\u202f\u2009]/g, ' ')

describe('dates and numbers', () => {
  beforeEach(() => vi.useFakeTimers({ now: at(2026, 11, 22, 22, 45), toFake: ['Date'] }))
  afterEach(() => void vi.useRealTimers())

  it('writes Uzbek itself, because Chrome only seems to know it', () => {
    const f = make('uz')
    expect(f.moment(at(2026, 11, 22, 9, 5))).toBe('09:05')
    expect(f.moment(at(2026, 11, 3, 9, 5))).toBe('3-dek, 09:05')
    expect(f.moment(at(2026, 5, 3, 9, 5))).toBe('3-iyun, 09:05')
    expect(f.moment(at(2025, 6, 3, 9, 5))).toBe('3-iyul, 2025')
    expect(f.clock(at(2026, 11, 22, 9, 5, 7))).toBe('09:05:07')
    expect(f.complete(at(2025, 8, 1, 18, 30))).toBe('2025-yil 1-sentabr, 18:30')
    expect(f.day(at(2026, 0, 9, 1, 1), en)).toBe('9-yanvar')
    expect(plain(f.number(1_217_166))).toBe('1 217 166')
    expect(plain(f.compact(8_192))).toBe('8,2 ming')
    expect(plain(f.compact(1_000_000))).toBe('1 mln')
    expect(plain(f.size(4_300))).toBe('4,2 KB')
  })

  it('follows the habits of the other languages', () => {
    const english = make('en')
    const russian = make('ru')
    expect(english.compact(131_072)).toBe('131.1K')
    expect(english.compact(999_990)).toBe('1M')
    expect(english.compact(950)).toBe('950')
    expect(plain(english.size(3_700_000))).toBe('3.5 MB')
    expect(plain(russian.size(500))).toBe('500 Б')
    expect(plain(russian.compact(8_192))).toBe('8,2 тыс.')
    expect(russian.day(at(2026, 4, 9, 1, 1), en)).toBe('9 мая')
    expect(english.day(at(2026, 11, 22, 1, 1), en)).toBe(en.history.today)
    expect(english.day(at(2026, 11, 21, 23, 59), en)).toBe(en.history.yesterday)
  })
})
