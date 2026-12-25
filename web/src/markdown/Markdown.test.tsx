import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import en from '../i18n/en'
import { useSettings } from '../state/settings'
import { Markdown, safeUrl } from './Markdown'

beforeEach(() => useSettings.getState().update({ language: 'en' }))

const draw = (text: string, writing = false) => render(<Markdown text={text} writing={writing} />).container.firstElementChild!

describe('text from a model', () => {
  it.each([
    ['https://example.com/a?b=1', true],
    ['mailto:a@example.com', true],
    ['javascript:alert(1)', false],
    ['JaVaScRiPt:alert(1)', false],
    ['data:text/html,<script>alert(1)</script>', false],
    ['file:///etc/passwd', false],
    ['/settings', false],
  ])('opens %s: %s', (url, safe) => expect(safeUrl(url) !== null).toBe(safe))

  it('shows an unsafe address instead of linking to it', () => {
    const page = draw('Click [here](javascript:alert(1)) or [there](https://example.com)')
    expect(page).toHaveTextContent('here (javascript:alert(1))')
    const links = screen.getAllByRole('link')
    expect(links).toHaveLength(1)
    expect(links[0]).toHaveAttribute('rel', 'noopener noreferrer')
  })

  it('never loads a picture from elsewhere by itself', () => {
    const page = draw('![A chart](https://tracker.example/p.png?q=secret)')
    expect(page.querySelector('img')).toBeNull()
    expect(screen.getByRole('link')).toHaveTextContent('A chart (tracker.example)')
  })

  it('shows HTML as text, apart from a few harmless tags', () => {
    const page = draw('<img src=x onerror=alert(1)> H<sub>2</sub>O<br>\n\n<script>alert(1)</script>')
    expect(page.querySelector('img, script')).toBeNull()
    expect(page).toHaveTextContent('<img src=x onerror=alert(1)>')
    expect(page).toHaveTextContent('<script>alert(1)</script>')
    expect(page.querySelector('sub')).toHaveTextContent('2')
    expect(page.querySelector('br')).toBeInTheDocument()
  })

  it('has headings below those of the page, tables, tasks and notes', () => {
    const page = draw('# Reja\n\n| a | b |\n|---|--:|\n| 1 | 2 |\n\n- [x] bor\n- [ ] yoʻq\n\nIzoh[^1]\n\n[^1]: Manba')
    expect(screen.getByRole('heading', { level: 3, name: 'Reja' })).toBeInTheDocument()
    expect(screen.getByRole('group', { name: en.chat.table })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'b' })).toHaveStyle({ textAlign: 'right' })
    expect(screen.getByRole('img', { name: en.chat.done })).toBeInTheDocument()
    expect(screen.getByRole('img', { name: en.chat.notDone })).toBeInTheDocument()
    expect(page.querySelectorAll('sup')).toHaveLength(2)
  })

  it('copies code exactly, and colours it once the colours are loaded', async () => {
    const user = userEvent.setup()
    const page = draw('```python\ndef f():\n    return "a"\n```')
    await user.click(screen.getByRole('button', { name: en.chat.copyCode }))
    expect(await navigator.clipboard.readText()).toBe('def f():\n    return "a"')
    await waitFor(() => expect(page.querySelector('.hljs-keyword')).toHaveTextContent('def'), { timeout: 5000 })
  })

  it('keeps a comma together with the formula before it', async () => {
    const page = draw('Agar $x^2$, unda $$y$$, va $z$ boʻlsa')
    await waitFor(() => expect(page.querySelectorAll('.katex-html')).toHaveLength(3), { timeout: 5000 })
    const together = [...page.querySelectorAll('span')].filter((s) => s.className.includes('kept'))
    expect(together).toHaveLength(1)
    expect(together[0]!.lastChild).toHaveTextContent(/^,$/)
    expect(page).toHaveTextContent(/unda.*va.*boʻlsa/)
  })
})

describe('an answer that is being written', () => {
  const isFresh = (element: Element) => element.className.includes('fresh')

  it('lights only the newest words, and has a point where writing goes on', () => {
    const old = 'soʻz '.repeat(120)
    const page = draw(`${old}yangi`, true)
    expect(isFresh(screen.getByText('yangi'))).toBe(true)
    expect([...page.querySelectorAll('span')].filter(isFresh).length).toBeLessThan(120)
    expect(page.querySelector('p > [aria-hidden="true"]')).toBeInTheDocument()
  })

  it('draws finished blocks once', () => {
    const { container, rerender } = render(<Markdown text={'Birinchi\n\nIkkin'} writing />)
    const first = container.querySelector('p')
    act(() => rerender(<Markdown text={'Birinchi\n\nIkkinchi\n\nUchinchi'} writing />))
    expect(container.querySelector('p')).toBe(first)
    expect(container.querySelectorAll('p')).toHaveLength(3)
    act(() => rerender(<Markdown text={'Birinchi\n\nIkkinchi\n\nUchinchi'} />))
    expect([...container.querySelectorAll('span')].filter(isFresh)).toHaveLength(0)
  })
})
