import type { Conversation } from '../../api/client'
import type { Dictionary } from '../../i18n'
import type { Formats } from '../../i18n/formats'

/** A name that every file system accepts. */
export function fileName(title: string): string {
  const safe = title
    // eslint-disable-next-line no-control-regex
    .replace(/[\u0000-\u001f<>:"/\\|?*]+/g, ' ')
    .replace(/\s+/g, ' ')
    // A dot at the beginning would hide the file.
    .replace(/^[. ]+|[. ]+$/g, '')
    .slice(0, 80)
    .trim()
  return `${safe || 'Argus'}.md`
}

/** The version of the conversation that is on screen, as a document. */
export function toMarkdown(conversation: Conversation, t: Dictionary, f: Formats): string {
  const parts = conversation.messages.map((message) => {
    const when = f.complete(message.created_at)
    const question = message.role === 'user'
    const head = question ? `## ${t.chat.you} (${when})` : `## ${t.chat.answer} (${message.model}, ${when})`
    const files = message.attachments.map((file) => `- ${file.name}`).join('\n')
    return [head, files, message.content].filter(Boolean).join('\n\n')
  })
  return `${[`# ${conversation.title}`, ...parts].join('\n\n')}\n`
}
