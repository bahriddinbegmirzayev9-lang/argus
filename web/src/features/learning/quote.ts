/** Exactly the signs that mean something there: with the "u" flag, any other one must not be escaped. */
const plain = (word: string) => word.replace(/[.*+?^${}()|[\]\\/]/g, '\\$&')

/** Where these words stand in a text, however its lines are broken. */
export function findWords(text: string, words: string): readonly [from: number, to: number] | null {
  const wanted = words.trim()
  if (!wanted) return null
  const found = new RegExp(wanted.split(/\s+/).map(plain).join('\\s+'), 'u').exec(text)
  return found && [found.index, found.index + found[0].length]
}
