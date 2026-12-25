/**
 * Text without the differences in spelling that a search should forgive: apostrophes, accents, the two
 * alphabets of Uzbek, x and h, ё and е. The server's `simplify` in search.py does the same, letter by letter.
 */

const APOSTROPHES = new Set("'`´ʹʻʼʽˈ‘’‛′＇")
const LATIN = new Map([
  ...[...'абвгджзийклмнопрстуфхыэўқғҳx'].map((letter, i) => [letter, 'abvgdjziyklmnoprstufhieoqghh'[i]!] as const),
  ['ч', 'ch'], ['ш', 'sh'], ['щ', 'sh'], ['ю', 'yu'], ['я', 'ya'], ['ъ', ''], ['ь', ''], ['ß', 'ss'],
])
/** After one of these, and at the start of a word, е and ё begin with a "y". */
const OPEN = new Set('аеёиоуыэюяўъьй')
/** Uzbek words that have ё after another consonant: дунё, дарё, бунёд. */
const WITH_YO = ['дун', 'дар', 'бун']
const LETTER = /[\p{L}\p{N}]/u

function simple(letter: string): string {
  if (APOSTROPHES.has(letter)) return ''
  const latin = LATIN.get(letter)
  if (latin !== undefined) return latin
  // An accent that stands alone, as in the small form of the Turkish İ.
  if (/\p{M}/u.test(letter)) return ''
  const base = letter.normalize('NFD')[0]!
  return base < '\u0080' ? base : letter
}

export function plain(text: string): string {
  const letters = [...text.normalize('NFC').toLowerCase()]
  let result = ''
  let before = ' '
  letters.forEach((letter, i) => {
    const opens = OPEN.has(before) || !LETTER.test(before)
    if (letter === 'е') result += opens ? 'ye' : 'e'
    else if (letter === 'ё') result += opens || WITH_YO.includes(letters.slice(Math.max(0, i - 3), i).join('')) ? 'ye' : 'e'
    else if (letter === 'о' || letter === 'o') result += before === 'й' || before === 'y' ? 'e' : 'o'
    else if (letter === 'ц') result += OPEN.has(before) ? 'ts' : 's'
    else result += simple(letter)
    before = letter
  })
  return result
}

/** Whether every word of the query starts a word of the text. The text must be plain already. */
export function finds(plainText: string, query: string): boolean {
  const text = ` ${plainText.replace(/[^\p{L}\p{N}]+/gu, ' ')}`
  return (plain(query).match(/[\p{L}\p{N}]+/gu) ?? []).every((word) => text.includes(` ${word}`))
}
