// The server's tests read the same file, so both sides find the same things.
import spellings from '../../../server/tests/spellings.json'
import { finds, plain } from './plain'

it.each(spellings.same)('takes %s and its other spellings for the same word', (...words) => {
  expect(new Set(words.map(plain)).size).toBe(1)
})

it('writes every word as the server does', () => {
  expect(Object.fromEntries(Object.keys(spellings.simple).map((word) => [word, plain(word)]))).toEqual(spellings.simple)
})

it('finds texts in which every word of the query begins a word', () => {
  const text = plain('Ertalab soat 7 dan 9 gacha ish qilmayman, bolalarni bogʻchaga olib boraman.')
  for (const query of ['', 'ertalab', "bog'cha", 'боғча bola', '7 ish', '?!']) expect(finds(text, query)).toBe(true)
  for (const query of ['kechqurun', 'talab', 'ertalab kechki']) expect(finds(text, query)).toBe(false)
})
