import { expect, test } from 'vitest'
import source from '../../public/microphone.js?raw'
import { DICTIONARIES } from '../i18n'
import { sayFormula } from './maths'
import { Speakable } from './speakable'
import { PAUSES, PIECE_MS, Turns, type Heard } from './turns'
import { afterName, isEcho, languageOf, orderIn } from './words'

const PIECE = 320
/** 20 ms of a tone, so loud. (dB) */
const piece = (db: number) =>
  Int16Array.from({ length: PIECE }, (_, i) => Math.round(Math.SQRT2 * 10 ** (db / 20) * 32767 * Math.sin(i * 0.7)))
const QUIET = piece(-62)
const VOICE = piece(-26)

/** Speech is never even: between the syllables it is quiet for a moment. */
const speech = (ms: number) => Array.from({ length: ms / 400 }, () => [[VOICE, 320], [piece(-50), 80]] as const).flat()

function play(turns: Turns, sounds: readonly (readonly [Int16Array, ms: number])[], over = false): Heard[] {
  return sounds.flatMap(([sound, ms]) => Array.from({ length: ms / PIECE_MS }, () => turns.hear(sound, over)).filter((one) => one !== null))
}

test('a turn ends with a pause, and holds what was said before it was noticed', () => {
  const turns = new Turns()
  const events = play(turns, [[QUIET, 1000], [VOICE, 1500], [QUIET, 600], [VOICE, 800], [QUIET, 1200]])
  expect(events.map((event) => event.type)).toEqual(['began', 'sure', 'said'])
  const said = events.at(-1)!
  if (said.type !== 'said') throw new Error()
  expect(said.over).toBe(true)
  // Everything from a little before the first sound to a little after the last one.
  const ms = (said.sound.length / PIECE) * PIECE_MS
  expect(ms).toBeGreaterThan(1500 + 600 + 800 + 250)
  expect(ms).toBeLessThan(1500 + 600 + 800 + 700)
})

test('a knock is not speech, and a pause can be shorter', () => {
  const turns = new Turns(PAUSES.short)
  expect(play(turns, [[QUIET, 500], [VOICE, 100], [QUIET, 700]]).map((e) => e.type)).toEqual(['began', 'nothing'])
  expect(play(turns, [[VOICE, 700], [QUIET, 580]]).map((e) => e.type)).toEqual(['began', 'sure'])
  expect(play(turns, [[QUIET, 60]]).map((e) => e.type)).toEqual(['said'])
})

test('a loud room is learned, and speech is still heard above it', () => {
  const turns = new Turns()
  const fan = piece(-44)
  play(turns, [[fan, 20_000]])
  turns.forget()
  expect(play(turns, [[fan, 5000]])).toEqual([])
  expect(play(turns, [[VOICE, 1000], [fan, 1200]]).map((e) => e.type)).toEqual(['began', 'sure', 'said'])
})

test('what is long is cut at a quiet place, and goes on', () => {
  const turns = new Turns()
  const events = play(turns, [[QUIET, 400], ...speech(24_000), [QUIET, 200], ...speech(6000), [QUIET, 1000]])
  const said = events.filter((event) => event.type === 'said')
  expect(said.map((event) => event.over)).toEqual([false, true])
  const length = said.reduce((sum, event) => sum + event.sound.length, 0) / PIECE * PIECE_MS
  expect(length).toBeGreaterThan(30_000)
  expect(said[0]!.sound.length / 16_000).toBeCloseTo(24.5, 0)
})

test('while Argus speaks, its own voice in the microphone is no interruption', () => {
  const turns = new Turns()
  const echo = piece(-46)
  play(turns, [[QUIET, 1000]])
  expect(play(turns, [[echo, 200], [QUIET, 60], [echo, 4000]], true)).toEqual([])
  expect(play(turns, [[VOICE, 600]], true).map((e) => e.type)).toEqual(['began', 'sure'])
})

test.each([
  ['Argus, bugun havo qanday?', 'Bugun havo qanday?'],
  ['hey Argos what time is it', 'What time is it'],
  ['Аргус, включи свет', 'Включи свет'],
  ['Salom, Argus!', ''],
  ['Bugun Argus bilan gaplashdim', null],
  ['Zebra', null],
  ['', null],
])('the name in %j', (heard, meant) => {
  expect(afterName(heard)).toBe(meant)
})

test('orders are only orders if nothing else is said', () => {
  expect(['Toʻxta!', "to'xta", 'Стоп.', 'Stop'].map(orderIn)).toEqual(['stop', 'stop', 'stop', 'stop'])
  expect(['Xayr.', 'До свидания', 'Goodbye!'].map(orderIn)).toEqual(['goodbye', 'goodbye', 'goodbye'])
  expect(orderIn('Musiqani toʻxtat va eshikni yop')).toBeNull()
})

test('its own words are known again, even if they were not all heard rightly', () => {
  const said = ['Bugun Toshkentda havo ochiq, harorat oʻn besh daraja.', 'Kechqurun biroz sovuqroq boʻladi.']
  expect(isEcho('bugun toshkenda havo ochiq harorat on besh', said)).toBe(true)
  expect(isEcho('kechqurun biroz sovuq', said)).toBe(true)
  expect(isEcho('Ertaga-chi, ertaga yomgʻir yogʻadimi?', said)).toBe(false)
  expect(isEcho('toʻxta', said)).toBe(false)
})

test('the language of a text is found out from its words', () => {
  expect(languageOf('Bu juda yaxshi savol, lekin javob oddiy emas.', 'ru')).toBe('uz')
  expect(languageOf('The answer is not simple.', 'uz')).toBe('en')
  expect(languageOf('Это хороший вопрос про Python.', 'uz')).toBe('ru')
  expect(languageOf('Бу жуда яхши савол, қандай жавоб бераман?', 'ru')).toBe('uz')
  expect(languageOf('Python 3.13', 'uz')).toBe('uz')
  expect(languageOf('42', 'en')).toBe('en')
})

test.each([
  ['uz', String.raw`S = \pi r^2`, 'S teng pi r kvadrat'],
  ['ru', String.raw`\frac{a}{b} \approx 5`, 'a делить на b примерно 5'],
  ['en', String.raw`\sqrt{x} \le 90^\circ`, 'the square root of x is at most 90 degrees'],
  ['uz', String.raw`2 \cdot 3 = 6`, '2 karra 3 teng 6'],
  ['en', String.raw`\int_0^1 f(x)\,dx`, null],
  ['en', String.raw`\begin{pmatrix} a & b \end{pmatrix}`, null],
] as const)('a formula in words (%s): %s', (language, source, said) => {
  expect(sayFormula(source, language)).toBe(said)
})

const ANSWER = `## Aylananing yuzi

Yuzi $S = \\pi r^2$ ga teng [1]. Masalan, r = 5 sm boʻlsa, **78,5** chiqadi 🙂.

1. Radiusni oʻlchang.
2. Uni kvadratga koʻtaring, v.h.

\`\`\`python
print(3.14 * 5 ** 2)
\`\`\`

| a | b |
|---|---|
| 1 | 2 |

Batafsil: [Vikipediya](https://uz.wikipedia.org/x), https://example.com/a/b?c=1`

test('an answer is said without its signs, and what cannot be said is named', () => {
  const speakable = new Speakable('uz', DICTIONARIES.uz.voice.instead)
  expect(speakable.next(ANSWER, false)).toEqual([
    'Aylananing yuzi',
    'Yuzi S teng pi r kvadrat ga teng.',
    'Masalan, r = 5 sm boʻlsa, 78,5 chiqadi.',
    '1: Radiusni oʻlchang.',
    '2: Uni kvadratga koʻtaring, v.h.',
    'Kod ekranda.',
    'Jadval ekranda.',
    'Batafsil: Vikipediya, example.com',
  ])
})

test('while it is being written, every sentence is given once, and only when it is whole', () => {
  const speakable = new Speakable('uz', DICTIONARIES.uz.voice.instead)
  const given: string[] = []
  for (let end = 1; end <= ANSWER.length; end += 3) {
    const fresh = speakable.next(ANSWER.slice(0, end), true)
    for (const sentence of fresh) expect(sentence).toMatch(/[.!?)]$|^\d|yuzi$/)
    given.push(...fresh)
  }
  given.push(...speakable.next(ANSWER, false))
  expect(given).toEqual(new Speakable('uz', DICTIONARIES.uz.voice.instead).next(ANSWER, false))
})

test('a long sentence is said in parts', () => {
  const long = `Birinchidan, ${'bu juda uzun gap, '.repeat(30)}shunday.`
  const parts = new Speakable('uz', DICTIONARIES.uz.voice.instead).next(long, false)
  expect(parts.length).toBeGreaterThan(2)
  expect(parts.every((part) => part.length <= 240)).toBe(true)
  expect(parts.join(' ')).toBe(long)
})

test.each([48_000, 44_100, 16_000])('the helper makes 16,000 samples a second out of %d', (rate) => {
  const pieces: Int16Array[] = []
  let Helper = class {
    port = { postMessage: (data: ArrayBuffer) => pieces.push(new Int16Array(data)) }
    process(sound: Float32Array[][]) {
      return sound.length > 0
    }
  }
  const scope = {
    AudioWorkletProcessor: Helper,
    sampleRate: rate,
    registerProcessor: (...[, made]: [string, typeof Helper]) => void (Helper = made),
  }
  new Function(...Object.keys(scope), source)(...Object.values(scope))
  const helper = new Helper()
  // One second of 440 Hz.
  const tone = Float32Array.from({ length: rate }, (_, i) => 0.5 * Math.sin((2 * Math.PI * 440 * i) / rate))
  for (let at = 0; at < rate; at += 128) helper.process([[tone.slice(at, at + 128)]])
  helper.process([])
  const all = pieces.flatMap((one) => [...one])
  expect(pieces.length).toBeGreaterThanOrEqual(49)
  expect(pieces.length).toBeLessThanOrEqual(50)
  const crossings = all.filter((v, i) => i > 0 && v >= 0 && all[i - 1]! < 0).length
  expect(crossings / (all.length / 16_000)).toBeCloseTo(440, -1)
  expect(Math.max(...all)).toBeGreaterThan(16_000)
})
