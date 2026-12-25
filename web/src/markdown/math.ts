import type { Literal } from 'mdast'
import type { CompileContext, Extension as MdastExtension } from 'mdast-util-from-markdown'
import type { Code, Construct, Effects, Extension, State, Token, TokenizeContext } from 'micromark-util-types'

/**
 * Formulas in Markdown, in every form models use: `\( \)` and `$ $` inside a line, `\[ \]` and `$$ $$`
 * for formulas on their own. Written here because the usual package knows only the dollar forms.
 */
export interface MathNode extends Literal {
  type: 'math'
  display: boolean
  /** The end has not been written yet. */
  open: boolean
}

declare module 'mdast' {
  interface PhrasingContentMap {
    math: MathNode
  }
  interface RootContentMap {
    math: MathNode
  }
}
declare module 'micromark-util-types' {
  interface TokenTypeMap {
    math: 'math'
    mathBlock: 'mathBlock'
    mathMark: 'mathMark'
    mathData: 'mathData'
  }
}

const DOLLAR = 36
const PAREN_OPEN = 40
const PAREN_CLOSE = 41
const BRACKET_OPEN = 91
const BACKSLASH = 92
const BRACKET_CLOSE = 93

const isEol = (code: Code) => code !== null && code < -2
const isSpace = (code: Code) => code === -2 || code === -1 || code === 32
const isDigit = (code: Code) => code !== null && code >= 48 && code <= 57
const isWord = (code: Code) =>
  isDigit(code) || (code !== null && ((code >= 65 && code <= 90) || (code >= 97 && code <= 122) || code > 191))

/** Longest formula inside a paragraph. */
const LONGEST_INLINE = 2000

/** `$ ` stands for one dollar with a space after it. */
type Kind = '\\)' | '\\]' | '$$' | '$' | '$ '

/**
 * Tells whether a formula that begins here can end. Known in advance, because reading on in vain from
 * every opening would freeze the page on a text full of them.
 */
function endings(text: string): (kind: Kind, from: number) => boolean {
  const places = (pattern: RegExp) => Array.from(text.matchAll(pattern), (match) => match.index)
  const ends: Record<Kind, number[]> = {
    '\\)': places(/\\\)/g),
    '\\]': places(/\\\]/g),
    $$: places(/\$\$/g),
    $: places(/(?<=\S)\$(?!\d)/g),
    '$ ': places(/(?<=[ \t])\$(?!\d)/g),
  }
  const paragraphs = places(/\n[ \t>]*\n/g)
  const lines = places(/\n/g)
  const next = (list: number[], from: number) => {
    let low = 0
    let high = list.length
    while (low < high) {
      const middle = (low + high) >> 1
      if (list[middle]! < from) low = middle + 1
      else high = middle
    }
    return list[low] ?? Infinity
  }
  return (kind, from) => {
    const limit = Math.min(from + LONGEST_INLINE, next(kind === '$' || kind === '$ ' ? lines : paragraphs, from))
    return next(ends[kind], from) < limit
  }
}

/** `\[note\]` is also how Markdown writes plain brackets, so a formula must look like one. */
const LOOKS_LIKE_MATH = /[\\^_=+<>/*|]/
/** Small models write `$ \pi r^2 $`. With spaces it is a formula only if it can hardly be anything else. */
const SURELY_MATH = /\\[a-zA-Z]|[\^_=]/

/** `\( \)`, `\[ \]`, `$ $` and `$$ $$` within a paragraph. */
const inline = (canEnd: ReturnType<typeof endings>) => function (
  this: TokenizeContext, effects: Effects, ok: State, nok: State,
): State {
  // eslint-disable-next-line @typescript-eslint/no-this-alias
  const self = this
  const before = self.previous
  let size = 0
  /** The code that ends the formula: a dollar, or the bracket after a backslash. */
  let closer = DOLLAR
  let last: Code = null
  let spaced = false
  let whole!: Token
  let mark!: Token

  return function start(code) {
    whole = effects.enter('math')
    effects.enter('mathMark')
    effects.consume(code)
    size = 1
    return code === DOLLAR ? dollars : bracket
  }

  function bracket(code: Code): State | undefined {
    if (code !== PAREN_OPEN && code !== BRACKET_OPEN) return nok(code)
    closer = code === PAREN_OPEN ? PAREN_CLOSE : BRACKET_CLOSE
    size = 2
    if (!canEnd(code === PAREN_OPEN ? '\\)' : '\\]', self.now().offset + 1)) return nok(code)
    effects.consume(code)
    effects.exit('mathMark')
    return between
  }

  function dollars(code: Code): State | undefined {
    if (code === DOLLAR && size === 1) {
      size = 2
      effects.consume(code)
      return dollars
    }
    // One dollar is also money. This is nearly Pandoc's rule: a space after the first only if there is one
    // before the last, no digit after the last. A letter before the first means a currency such as US$.
    if (code === DOLLAR || (size === 1 && (code === null || isEol(code) || isWord(before)))) return nok(code)
    spaced = size === 1 && isSpace(code)
    if (!canEnd(size === 2 ? '$$' : spaced ? '$ ' : '$', self.now().offset)) return nok(code)
    effects.exit('mathMark')
    return between(code)
  }

  function between(code: Code): State | undefined {
    if (code === null) return nok(code)
    if (isEol(code)) {
      if (closer === DOLLAR && size === 1) return nok(code)
      effects.enter('lineEnding')
      effects.consume(code)
      effects.exit('lineEnding')
      last = code
      return between
    }
    if (code === BACKSLASH || (code === DOLLAR && closer === DOLLAR)) {
      mark = effects.enter('mathMark')
      effects.consume(code)
      return code === DOLLAR ? dollar : backslash
    }
    effects.enter('mathData')
    return data(code)
  }

  function data(code: Code): State | undefined {
    if (code === null || isEol(code) || code === BACKSLASH || (code === DOLLAR && closer === DOLLAR)) {
      effects.exit('mathData')
      return between(code)
    }
    effects.consume(code)
    last = code
    return data
  }

  /** What follows a backslash belongs to it, so `\\)` and `\$` do not end the formula. */
  function backslash(code: Code): State | undefined {
    if (closer !== DOLLAR && code === closer) return finish(code)
    mark.type = 'mathData'
    if (code === null || isEol(code)) return data(code)
    effects.consume(code)
    last = code
    return data
  }

  function dollar(code: Code): State | undefined {
    if (size === 2 && code === DOLLAR) return finish(code)
    if (size === 1 && last !== null && isSpace(last) === spaced && !isDigit(code)) {
      effects.exit('mathMark')
      effects.exit('math')
      return spaced && !SURELY_MATH.test(self.sliceSerialize(whole)) ? nok(code) : ok(code)
    }
    mark.type = 'mathData'
    return data(code)
  }

  function finish(code: Code): State {
    effects.consume(code)
    effects.exit('mathMark')
    effects.exit('math')
    const bracketed = closer === BRACKET_CLOSE
    return bracketed && !LOOKS_LIKE_MATH.test(self.sliceSerialize(whole).slice(2, -2)) ? nok : ok
  }
}

/** The end of a line, if the next line still belongs to the same list item or quotation. */
const sameContainer: Construct = {
  partial: true,
  tokenize(effects, ok, nok) {
    return (code) => {
      if (code === null) return nok(code)
      effects.enter('lineEnding')
      effects.consume(code)
      effects.exit('lineEnding')
      return (next) => (this.parser.lazy[this.now().line] ? nok(next) : ok(next))
    }
  },
}

const OPENING = /^[\s>]*(?:(?:[-*+]|\d{1,9}[.)])\s+)*(\$\$|\\\[)/
const FENCE = /^[\s>]*(?:`{3}|~{3})/

/**
 * Lines on which a formula of its own begins. Whether it also ends must be known before the parser gets
 * there: a stray `\[` would otherwise swallow the rest of the answer.
 */
export function formulaLines(text: string, writing: boolean): Set<number> {
  const found = new Set<number>()
  if (!text.includes('$$') && !text.includes('\\[')) return found
  const lines = text.split(/\r\n|\n|\r/)
  for (let i = 0; i < lines.length; i++) {
    const opening = OPENING.exec(lines[i]!)
    if (!opening) continue
    const end = opening[1] === '$$' ? '$$' : '\\]'
    const inner: string[] = []
    let blank = false
    for (let k = i; k < lines.length; k++) {
      const line = k === i ? lines[i]!.slice(opening[0].length) : lines[k]!
      const at = line.indexOf(end)
      if (at >= 0) {
        inner.push(line.slice(0, at))
        // Text after the end makes it part of a sentence.
        const alone = line.slice(at + 2).trim() === ''
        if (alone && (end === '$$' || k > i || LOOKS_LIKE_MATH.test(inner.join(' ')))) {
          found.add(i + 1)
          i = k
        }
        break
      }
      if (k > i && FENCE.test(line)) break
      blank ||= k > i && line.trim() === '' && k < lines.length - 1
      inner.push(line)
      if (k === lines.length - 1 && writing && !blank) {
        found.add(i + 1)
        i = k
      }
    }
  }
  return found
}

/** A formula on its own lines. */
const block = (lines: Set<number>): Construct => ({
  name: 'mathBlock',
  concrete: true,
  tokenize(effects, ok, nok) {
    // eslint-disable-next-line @typescript-eslint/no-this-alias
    const self = this
    let dollars = false
    let mark!: Token

    return function start(code) {
      if (!lines.has(self.now().line)) return nok(code)
      dollars = code === DOLLAR
      effects.enter('mathBlock')
      effects.enter('mathMark')
      effects.consume(code)
      return open
    }

    function open(code: Code): State | undefined {
      if (code !== (dollars ? DOLLAR : BRACKET_OPEN)) return nok(code)
      effects.consume(code)
      effects.exit('mathMark')
      return self.interrupt ? ok : between
    }

    function between(code: Code): State | undefined {
      if (code === null) return finish(code)
      if (isEol(code)) return effects.check(sameContainer, nextLine, finish)(code)
      if (code === BACKSLASH || (dollars && code === DOLLAR)) {
        mark = effects.enter('mathMark')
        effects.consume(code)
        return code === DOLLAR ? dollar : backslash
      }
      effects.enter('mathData')
      return data(code)
    }

    function nextLine(code: Code): State {
      effects.enter('lineEnding')
      effects.consume(code)
      effects.exit('lineEnding')
      return between
    }

    function data(code: Code): State | undefined {
      if (code === null || isEol(code) || code === BACKSLASH || (dollars && code === DOLLAR)) {
        effects.exit('mathData')
        return between(code)
      }
      effects.consume(code)
      return data
    }

    function backslash(code: Code): State | undefined {
      if (!dollars && code === BRACKET_CLOSE) return close(code)
      mark.type = 'mathData'
      if (code === null || isEol(code)) return data(code)
      effects.consume(code)
      return data
    }

    function dollar(code: Code): State | undefined {
      if (code === DOLLAR) return close(code)
      mark.type = 'mathData'
      return data(code)
    }

    function close(code: Code): State {
      effects.consume(code)
      effects.exit('mathMark')
      return after
    }

    function after(code: Code): State | undefined {
      if (!isSpace(code)) return finish(code)
      effects.enter('whitespace')
      return rest(code)
    }

    function rest(code: Code): State | undefined {
      if (!isSpace(code)) {
        effects.exit('whitespace')
        return finish(code)
      }
      effects.consume(code)
      return rest
    }

    function finish(code: Code): State | undefined {
      effects.exit('mathBlock')
      return ok(code)
    }
  },
})

export const mathSyntax = (text: string, writing: boolean): Extension => {
  const alone = block(formulaLines(text, writing))
  const within: Construct = { name: 'math', tokenize: inline(endings(text)) }
  return {
    text: { [DOLLAR]: within, [BACKSLASH]: within },
    flow: { [DOLLAR]: alone, [BACKSLASH]: alone },
  }
}

function enterMath(this: CompileContext, token: Token) {
  this.enter({ type: 'math', value: '', display: false, open: false }, token)
}

function exitMath(this: CompileContext, token: Token) {
  const node = this.stack.at(-1) as MathNode
  const source = this.sliceSerialize(token).trimEnd()
  const opening = source.startsWith('$$') || source.startsWith('\\') ? 2 : 1
  const ending = { '$$': '$$', '\\[': '\\]', '\\(': '\\)' }[source.slice(0, 2)] ?? '$'
  const closed = source.length >= opening * 2 && source.endsWith(ending)
  node.value = source.slice(opening, closed ? -opening : undefined).trim()
  node.display = ending === '$$' || ending === '\\]'
  node.open = !closed
  this.exit(token)
}

export const mathNodes: MdastExtension = {
  enter: { math: enterMath, mathBlock: enterMath },
  exit: { math: exitMath, mathBlock: exitMath },
}
