/**
 * Characters that take no room or turn the reading direction. They can make an address or a name look like another.
 * Written as ranges of numbers, because in a pattern nobody could see them either.
 */
const INVISIBLE: readonly (readonly [number, number])[] = [
  [0xad, 0xad], [0x34f, 0x34f], [0x61c, 0x61c], [0x115f, 0x1160], [0x17b4, 0x17b5], [0x180e, 0x180e], [0x200b, 0x200f],
  [0x2028, 0x202e], [0x2060, 0x206f], [0x3164, 0x3164], [0xfe00, 0xfe0f], [0xfeff, 0xfeff], [0xffa0, 0xffa0],
  [0xfff9, 0xfffb], [0xe0000, 0xe007f],
]

const isInvisible = (char: string): boolean => {
  const code = char.codePointAt(0)!
  // Tabs and line breaks belong to every text. Other control characters do not.
  if (code < 0x20) return char !== '\n' && char !== '\t' && char !== '\r'
  return INVISIBLE.some(([first, last]) => code >= first && code <= last)
}

export const hides = (text: string): boolean => [...text].some(isInvisible)

/** The same text with such characters written out, so that nobody is misled. */
export const shown = (text: string): string =>
  hides(text)
    ? [...text]
        .map((char) => (isInvisible(char) ? `[U+${char.codePointAt(0)!.toString(16).toUpperCase().padStart(4, '0')}]` : char))
        .join('')
    : text
