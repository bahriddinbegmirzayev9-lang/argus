import type { Nodes, PhrasingContent } from 'mdast'
import { GrowingText, type Block } from '../markdown/parse'
import type { Language } from '../state/settings'
import { sayFormula } from './maths'

/** What is said in place of something that has to be looked at. */
export interface Instead {
  code: string
  table: string
  formula: string
}

const EMOJI = /(?:\p{Extended_Pictographic}|\p{Regional_Indicator}|\p{Emoji_Modifier}|\u{FE0F}|\u{200D}|\u{20E3})+/gu
/** The numbers of sources. */
const CITED = /\s?\[\d+(?:\s?[,–-]\s?\d+)*\](?!\()/g
const ADDRESS = /\bhttps?:\/\/(?:www\.)?([^\s/?#]+)[^\s]*/gi
const END = /(?<=[.!?…]["»”’')\]]*)\s+(?=["«“‘(]?[\p{Lu}\p{N}])/u
/** A full stop after one of these ends no sentence. */
const SHORTENED = /(?:^|[\s(])(?:\p{L}|\d+|mas|va h\.k|va b|yaʼni|т\. ?[едкп]|см|рис|стр|др|e\.g|i\.e|etc|mr|mrs|ms|dr|prof|vs|no)\.$/iu
/** Longer sentences are said in parts, so that nobody waits for all of it. */
const LONGEST = 240

function sentencesOf(text: string): string[] {
  const parts: string[] = []
  for (const piece of text.split(END)) {
    const last = parts.at(-1)
    if (last !== undefined && SHORTENED.test(last)) parts[parts.length - 1] = `${last} ${piece}`
    else parts.push(piece)
  }
  return parts.flatMap(inParts).filter((part) => /[\p{L}\p{N}]/u.test(part))
}

function inParts(sentence: string): string[] {
  const parts = []
  let rest = sentence.trim()
  while (rest.length > LONGEST) {
    const room = rest.slice(0, LONGEST)
    const cut = Math.max(...[', ', '; ', ': ', ' — ', ' – '].map((mark) => room.lastIndexOf(mark) + mark.length - 1))
    const at = cut > 60 ? cut : room.lastIndexOf(' ') > 0 ? room.lastIndexOf(' ') : LONGEST
    parts.push(rest.slice(0, at).trim())
    rest = rest.slice(at).trim()
  }
  return [...parts, rest]
}

function words(nodes: readonly PhrasingContent[], language: Language, instead: Instead): string {
  return nodes
    .map((node): string => {
      switch (node.type) {
        case 'text':
          return node.value.replace(CITED, '').replace(ADDRESS, '$1').replace(EMOJI, ' ')
        case 'inlineCode':
          return node.value
        case 'math':
          return ` ${sayFormula(node.value, language) ?? instead.formula} `
        case 'break':
          return ' '
        case 'emphasis':
        case 'strong':
        case 'delete':
        case 'link':
        case 'linkReference':
          return words(node.children, language, instead)
        default:
          return ''
      }
    })
    .join('')
}

function said(node: Nodes, language: Language, instead: Instead): string[] {
  switch (node.type) {
    case 'paragraph':
    case 'heading':
      return sentencesOf(words(node.children, language, instead).replace(/\s+/g, ' ').replace(/\s+([.,!?;:])/g, '$1').trim())
    case 'list':
      return node.children.flatMap((item, i) => {
        const inside = said(item, language, instead)
        return node.ordered && inside[0] ? [`${(node.start ?? 1) + i}: ${inside[0]}`, ...inside.slice(1)] : inside
      })
    case 'listItem':
    case 'blockquote':
      return node.children.flatMap((child) => said(child, language, instead))
    case 'code':
      return [instead.code]
    case 'table':
      return [instead.table]
    case 'math':
      return [sayFormula(node.value, language) ?? instead.formula]
    default:
      return []
  }
}

/** An answer as sentences to be said. It may still grow. */
export class Speakable {
  private growing = new GrowingText()
  private known = new WeakMap<Block, string[]>()
  private given = 0

  constructor(
    private language: Language,
    private instead: Instead,
  ) {}

  /** What has not been given yet. While it is being written, the end is left out, because it may go on. */
  next(text: string, writing: boolean): string[] {
    const { blocks } = this.growing.read(text, writing)
    const all = blocks.flatMap((block, i) => {
      const whole = !writing || i < blocks.length - 1
      const found = (whole && this.known.get(block)) || said(block.node, this.language, this.instead)
      if (whole) this.known.set(block, found)
      return whole ? found : block.node.type === 'code' || block.node.type === 'table' ? [] : found.slice(0, -1)
    })
    const fresh = all.slice(this.given)
    this.given = Math.max(this.given, all.length)
    return fresh
  }
}
