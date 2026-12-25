import { fromMarkdown } from 'mdast-util-from-markdown'
import type { Nodes, Parent } from 'mdast'
import { formulaLines, type MathNode } from './math'
import { GrowingText, parse } from './parse'

/** A tree without positions, as short text. */
const outline = (node: Nodes): string => {
  if (node.type === 'math') return `${node.display ? 'M' : 'm'}(${node.value}${node.open ? '…' : ''})`
  if ('children' in node) return `${node.type}[${(node as Parent).children.map(outline).join(' ')}]`
  return 'value' in node ? JSON.stringify(node.value) : node.type
}
const shape = (text: string, writing = false) => parse(text, writing).children.map(outline).join(' ')

describe('formulas', () => {
  it.each([
    ['Take \\(x^2\\) now', 'paragraph["Take " m(x^2) " now"]'],
    ['Take $x^2$ now', 'paragraph["Take " m(x^2) " now"]'],
    ['the $n$th, $k$-means', 'paragraph["the " m(n) "th, " m(k) "-means"]'],
    ['So $$a=b$$ holds', 'paragraph["So " M(a=b) " holds"]'],
    ['So $ S = \\pi r^2 $ holds', 'paragraph["So " m(S = \\pi r^2) " holds"]'],
    ['So \\[a=b\\] holds', 'paragraph["So " M(a=b) " holds"]'],
    ['\\(a \\\\) b\\)', 'paragraph[m(a \\\\) b)]'],
    ['\\(a\nb\\)', 'paragraph[m(a\nb)]'],
    ['\\(a_1 * b_1 * c\\)', 'paragraph[m(a_1 * b_1 * c)]'],
  ])('reads %j inside a line', (text, expected) => expect(shape(text)).toBe(expected))

  it.each([
    ['$$\nx = 1\n$$', 'M(x = 1)'],
    ['\\[\nx\n= 1\n- 2\n\\]', 'M(x\n= 1\n- 2)'],
    ['Here:\n\\[ x = 1 \\]\nand', 'paragraph["Here:"] M(x = 1) paragraph["and"]'],
    ['1. One\n   $$\n   a\n   $$\n2. Two', 'list[listItem[paragraph["One"] M(a)] listItem[paragraph["Two"]]]'],
    ['> $$\n> a\n> $$', 'blockquote[M(a)]'],
    ['$$\n\na\n\n$$\nb', 'M(a) paragraph["b"]'],
  ])('reads %j on its own lines', (text, expected) => expect(shape(text)).toContain(expected))

  it.each([
    ['It costs $5 to $10.'],
    ['US$20 and HK$30'],
    ['$ 5 and 6 $'],
    ['It costs $ 5, not $ 10, and $ x $ is a sign.'],
    ['A note \\[see below\\] and a box \\[ \\].'],
    ['\\[1\\]'],
    ['Price: \\$5 and \\$6'],
    ['`$x$` and `\\(y\\)`'],
    ['```\n$$\nx\n$$\n```'],
    ['An open \\(x and more'],
    ['A box:\n\\[ x \\]\nticked'],
  ])('leaves %j alone', (text) => expect(shape(text)).not.toMatch(/[mM]\(/))

  it('does not let a stray mark swallow the rest', () => {
    expect(shape('\\[ ] milk\n\n- a\n- b')).toBe(
      'paragraph["[ ] milk"] list[listItem[paragraph["a"]] listItem[paragraph["b"]]]',
    )
    expect(shape('$$\nx\n\n# Title')).toContain('heading["Title"]')
  })

  it('shows a formula as unfinished only while the answer is written', () => {
    expect(shape('Then\n\\[\nx = \\frac{1', true)).toBe('paragraph["Then"] M(x = \\frac{1…)')
    expect(shape('Then\n\\[\nx = \\frac{1', false)).not.toContain('M(')
  })

  it('gives up quickly on many openings without an end', () => {
    const texts = [Array.from({ length: 4000 }, () => '\\[ a \\( b $c').join('\n'), '$a '.repeat(15_000)]
    const took = (read: (text: string) => unknown) => {
      const began = performance.now()
      texts.forEach(read)
      return performance.now() - began
    }
    // Measured against the library alone, so a busy computer does not matter. Reading on to the end of the
    // text for every opening would take a hundred times as long.
    expect(took(parse)).toBeLessThan(20 * took(fromMarkdown))
    expect(formulaLines('\\[ x\n'.repeat(3), false).size).toBe(0)
  })
})

describe('growing text', () => {
  const ANSWER = [
    '# Title', '', 'A paragraph with **bold**, `code` and \\(x\\).', 'It goes on.', '',
    '1. one', '', '2. two', '   - inner', '', '   more', '', 'Setext', '---', '',
    '| a | b |', '|---|---|', '| 1 | 2 |', '', '```py', 'x = 1', '', '# not a title', '```', '',
    '> quote', '> - list', 'lazy', '', '$$', 'a = b', '- c', '$$', '', '***', '', '- [x] done', '- [ ] open', '', 'End',
  ].join('\n')

  it('ends with the same result as reading everything at once', () => {
    for (const step of [1, 2, 3, 7, 40]) {
      const growing = new GrowingText()
      for (let end = step; end < ANSWER.length; end += step) growing.read(ANSWER.slice(0, end), true)
      const { blocks } = growing.read(ANSWER, false)
      expect(blocks.map((b) => outline(b.node)).join(' ')).toBe(shape(ANSWER))
    }
  })

  it('keeps finished blocks, and never renames a block', () => {
    const growing = new GrowingText()
    const first = growing.read('One\n\nTwo\n\nThr', true).blocks
    const second = growing.read('One\n\nTwo\n\nThree more', true).blocks
    expect(second[0]).toBe(first[0])
    expect(second.map((b) => b.start)).toEqual(first.map((b) => b.start))
  })

  it('starts again when the text is replaced', () => {
    const growing = new GrowingText()
    growing.read('One\n\nTwo\n\nThree', true)
    expect(growing.read('Else', false).blocks.map((b) => outline(b.node))).toEqual(['paragraph["Else"]'])
  })

  it('finds definitions wherever they are', () => {
    const { blocks, references } = new GrowingText().read('See [it][a] and[^1].\n\n[a]: https://a.uz\n[^1]: Note', false)
    expect(outline(blocks[0]!.node)).toContain('linkReference["it"]')
    expect(references.links.get('a')?.url).toBe('https://a.uz')
    expect(references.notes.has('1')).toBe(true)
  })

  it('stays fast for a very long answer', () => {
    const long = Array.from({ length: 700 }, (_, i) => `Paragraph ${i} with **some** text and \`code\`.\n\n`).join('')
    const growing = new GrowingText()
    const took: number[] = []
    for (let end = 0; end < long.length; end += 60) {
      const began = performance.now()
      growing.read(long.slice(0, end), true)
      took.push(performance.now() - began)
    }
    // A piece at the end costs about as much as one at the beginning, on a busy computer too.
    const usual = (some: number[]) => some.sort((a, b) => a - b)[Math.floor(some.length / 2)]!
    const [early, late] = [usual(took.slice(40, 120)), usual(took.slice(-80))]
    expect(late).toBeLessThan(early * 3)
  })

  it('knows the parts of a formula node', () => {
    const [node] = parse('$$x$$').children as MathNode[]
    expect(node).toMatchObject({ type: 'math', value: 'x', display: true, open: false })
  })
})
