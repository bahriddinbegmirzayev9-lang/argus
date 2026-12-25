import type { Definition, FootnoteDefinition, Nodes, Root, RootContent } from 'mdast'
import { fromMarkdown } from 'mdast-util-from-markdown'
import { gfmFromMarkdown } from 'mdast-util-gfm'
import { gfm } from 'micromark-extension-gfm'
import { mathNodes, mathSyntax } from './math'

// One tilde usually means "about" in answers, not struck-out text.
const GFM_SYNTAX = gfm({ singleTilde: false })
const GFM_NODES = gfmFromMarkdown()
// Models mean code only when they fence it. HTML blocks become text, so nothing in them is hidden or run.
const PLAIN = { disable: { null: ['codeIndented', 'htmlFlow'] } }

export function parse(text: string, writing = false): Root {
  return fromMarkdown(text, {
    extensions: [GFM_SYNTAX, PLAIN, mathSyntax(text, writing)],
    mdastExtensions: [GFM_NODES, mathNodes],
  })
}

/** A top-level part of an answer: a paragraph, a list, a table and so on. */
export interface Block {
  /** Where its lines begin in the whole text. It never changes, so it also identifies the block. */
  start: number
  /** Where the piece of text begins that the positions in `node` refer to. */
  base: number
  node: RootContent
}

export interface References {
  links: ReadonlyMap<string, Definition>
  notes: ReadonlyMap<string, FootnoteDefinition>
}

export interface Parsed {
  blocks: readonly Block[]
  references: References
}

const NONE: References = { links: new Map(), notes: new Map() }

/** Definitions may stand anywhere and change text that came before them. */
const HAS_DEFINITIONS = /^ {0,3}\[[^\]\n]+\]:/m

const lineStart = (text: string, at: number) => text.lastIndexOf('\n', at - 1) + 1

function read(text: string, offset: number, writing: boolean): Block[] {
  const piece = text.slice(offset)
  return parse(piece, writing).children.map((node) => ({
    start: offset + lineStart(piece, node.position!.start.offset!),
    base: offset,
    node,
  }))
}

/**
 * Parses a text that grows. Markdown never goes back to a block once the next one has begun, so finished
 * blocks are kept as they are and only the end is read again. Long answers would otherwise get slower
 * with every word.
 */
export class GrowingText {
  private text = ''
  private writing = false
  /** Finished blocks, and where the first unfinished one begins. */
  private done: readonly Block[] = []
  private offset = 0
  /** End of the last complete line that was looked at. */
  private seen = 0
  private result: Parsed = { blocks: [], references: NONE }

  read(text: string, writing: boolean): Parsed {
    if (text === this.text && writing === this.writing) return this.result
    if (!text.startsWith(this.text)) this.forget()
    this.text = text
    this.writing = writing
    this.result = HAS_DEFINITIONS.test(text) ? this.whole() : this.grow()
    return this.result
  }

  private forget() {
    this.done = []
    this.offset = this.seen = 0
  }

  private grow(): Parsed {
    // Only complete lines count: "2" may still become "2." and continue the list before it.
    const complete = this.text.lastIndexOf('\n') + 1
    if (complete > this.seen) {
      this.seen = complete
      const blocks = read(this.text.slice(0, complete), this.offset, true)
      if (blocks.length > 1) {
        this.done = [...this.done, ...blocks.slice(0, -1)]
        this.offset = blocks.at(-1)!.start
      }
    }
    return { blocks: [...this.done, ...read(this.text, this.offset, this.writing)], references: NONE }
  }

  private whole(): Parsed {
    this.forget()
    const links = new Map<string, Definition>()
    const notes = new Map<string, FootnoteDefinition>()
    const collect = (node: Nodes) => {
      if (node.type === 'definition' && !links.has(node.identifier)) links.set(node.identifier, node)
      if (node.type === 'footnoteDefinition' && !notes.has(node.identifier)) notes.set(node.identifier, node)
      if ('children' in node) node.children.forEach(collect)
    }
    const blocks = read(this.text, 0, this.writing)
    blocks.forEach((block) => collect(block.node))
    return { blocks, references: { links, notes } }
  }
}
