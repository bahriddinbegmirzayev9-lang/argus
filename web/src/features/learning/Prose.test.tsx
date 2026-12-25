import { render, screen, within } from '@testing-library/react'
import { bare, Prose } from './Prose'
import { findWords } from './quote'

/** What is marked in the text, piece by piece. */
const marked = (container: HTMLElement) => [...container.querySelectorAll('mark')].map((mark) => mark.textContent)

const LESSON = `# Suv

Suv **100 gradusda** qaynaydi, muz esa \`0\` da eriydi. Batafsil: [maqola](https://a.uz/suv_(modda)).

- birinchi
  * ichkaridagi

| Modda | Harorat |
|---|:-:|
| **Suv** | 100 |
| Spirt \\| etanol | 78 |

---
\`\`\`python
# bu izoh
x = 2 ** 3
\`\`\`
Oxirgi satr`

describe('a text from a source', () => {
  it('is shown without the signs of Markdown', () => {
    const { container } = render(<Prose text={LESSON} />)
    expect(screen.getByRole('heading', { name: 'Suv' })).toBeInTheDocument()
    expect(screen.getByText('100 gradusda').tagName).toBe('STRONG')
    expect(screen.getByText('0').tagName).toBe('CODE')
    expect(container).toHaveTextContent('Batafsil: maqola.')
    expect(container).toHaveTextContent('• birinchi • ichkaridagi')
    const [head, water, spirit] = within(screen.getByRole('table')).getAllByRole('row')
    expect(within(head!).getAllByRole('columnheader').map((cell) => cell.textContent)).toEqual(['Modda', 'Harorat'])
    expect(within(water!).getAllByRole('cell').map((cell) => cell.textContent)).toEqual(['Suv', '100'])
    expect(within(spirit!).getAllByRole('cell').map((cell) => cell.textContent)).toEqual(['Spirt \\| etanol', '78'])
    expect(screen.getByRole('separator')).toBeInTheDocument()
    // Code keeps every sign.
    expect(container.querySelector('pre')).toHaveTextContent('# bu izoh x = 2 ** 3')
    expect(container.textContent.endsWith('Oxirgi satr')).toBe(true)
  })

  it('leaves alone what only looks like a sign', () => {
    const text = '2 * 3 * 4 = 24, a_b_c, #teg, [1], 5 | 6\n-5 daraja\nf(x) = x ** 2 va y ** 2'
    const { container } = render(<Prose text={text} />)
    expect(container.textContent).toBe(text)
  })

  it('marks a quote at its place, whatever signs stand in it', () => {
    const quote = 'Suv **100 gradusda** qaynaydi, muz esa `0` da eriydi.'
    const { container } = render(<Prose text={LESSON} mark={findWords(LESSON, quote)} />)
    expect(marked(container).join('')).toBe('Suv 100 gradusda qaynaydi, muz esa 0 da eriydi.')
  })

  it('marks a quote within one word that stands out, and over several rows of a table', () => {
    const { container, rerender } = render(<Prose text={LESSON} mark={findWords(LESSON, '100')} />)
    expect(marked(container)).toEqual(['100'])
    expect(screen.getByText('100', { selector: 'mark' }).parentElement!.tagName).toBe('STRONG')
    rerender(<Prose text={LESSON} mark={findWords(LESSON, '| **Suv** | 100 |\n| Spirt')} />)
    expect(marked(container)).toEqual(['Suv', '100', 'Spirt'])
  })

  it('finds a quote however its lines are broken', () => {
    expect(findWords('Suv 100\n  gradusda qaynaydi', '100 gradusda')).toEqual([4, 18])
    expect(findWords('a+b (c)', 'b (c)')).toEqual([2, 7])
    expect(findWords('Suv', 'Muz')).toBeNull()
    for (const sign of '-/\\^$.*+?()[]{}|&#~!@%=<>,:;"\'`_ʻ—') {
      expect(findWords(`Suv: bor${sign}yoʻgʻi 3 foiz`, `bor${sign}yoʻgʻi`), sign).toEqual([5, 15])
    }
    expect(findWords('Suv', '  ')).toBeNull()
  })

  it('has code that was cut off in the middle', () => {
    const { container } = render(<Prose text={'```\nx = 1'} />)
    expect(container.querySelector('pre')).toHaveTextContent('x = 1')
    expect(render(<Prose text={'```'} />).container.textContent).toBe('')
  })

  it('gives the words of a quote alone', () => {
    expect(bare('## Suv\n- **Muz** `0` da [eriydi](https://a.uz)')).toBe('Suv\nMuz 0 da eriydi')
    expect(bare('5 - 3 = 2')).toBe('5 - 3 = 2')
  })
})
