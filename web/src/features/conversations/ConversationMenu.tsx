import { useEffect, useState, type SyntheticEvent } from 'react'
import { useNavigate } from 'react-router'
import { api, codeOf, type ConversationChange, type ErrorCode, type Summary } from '../../api/client'
import { say } from '../../app/ui'
import { changeConversation, removeConversation, useLibrary } from '../../chat/library'
import { Confirm } from '../../design/Confirm'
import { Button, Check, Choice, Dialog, IconButton, Popover } from '../../design/controls'
import { Icon, type IconName } from '../../design/Icon'
import { errorText, useT } from '../../i18n'
import { useFormats } from '../../i18n/formats'
import { nextModel, noteFailure, useServer } from '../../state/server'
import { useSettings } from '../../state/settings'
import { during } from '../../state/work'
import { memoryPath } from '../memory/path'
import css from './ConversationMenu.module.css'
import { fileName, toMarkdown } from './markdownFile'

const LONGEST_TITLE = 120
const LONGEST_GROUP = 60

type Question = 'rename' | 'move' | 'remove'

function saveFile(name: string, text: string) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob([text], { type: 'text/markdown' }))
  link.download = name
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(link.href), 10_000)
}

function Rename({ title, onSave }: { title: string; onSave: (title: string) => void }) {
  const t = useT()
  const [text, setText] = useState(title)
  const save = (e: SyntheticEvent) => {
    e.preventDefault()
    if (text.trim()) onSave(text.trim())
  }
  return (
    <form className={css.form} onSubmit={save}>
      <input
        className={css.input}
        aria-label={t.history.name}
        data-focus
        maxLength={LONGEST_TITLE}
        value={text}
        onFocus={(e) => e.currentTarget.select()}
        onChange={(e) => setText(e.target.value)}
      />
      <Button type="submit" disabled={!text.trim()}>
        {t.history.save}
      </Button>
    </form>
  )
}

function Move({ group, onSave }: { group: string | null; onSave: (group: string | null) => void }) {
  const t = useT()
  const [groups, setGroups] = useState(useLibrary.getState().groups)
  const [text, setText] = useState('')
  useEffect(() => {
    let current = true
    api.groups().then(
      (now) => current && setGroups(now),
      () => undefined, // The groups that are already known stay.
    )
    return () => {
      current = false
    }
  }, [])
  return (
    <div className={css.move}>
      {[null, ...groups.map((g) => g.name)].map((name) => (
        <Choice key={name ?? ''} aria-pressed={name === group} icon={name ? 'group' : 'conversations'} onClick={() => onSave(name)}>
          <span className={css.groupName}>{name ?? t.history.noGroup}</span>
          {name === group && <Icon name="check" size={18} />}
        </Choice>
      ))}
      <form
        className={css.form}
        onSubmit={(e) => {
          e.preventDefault()
          if (text.trim()) onSave(text.trim())
        }}
      >
        <input
          className={css.input}
          aria-label={t.history.groupName}
          placeholder={t.history.groupName}
          data-focus
          maxLength={LONGEST_GROUP}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <Button type="submit" disabled={!text.trim()}>
          {t.history.save}
        </Button>
      </form>
    </div>
  )
}

/** Everything that can be done with a conversation as a whole. */
export function ConversationMenu({ conversation, onRemoved }: { conversation: Summary; onRemoved?: () => void }) {
  const t = useT()
  const f = useFormats()
  const navigate = useNavigate()
  const [asking, setAsking] = useState<Question | null>(null)
  const [failed, setFailed] = useState<ErrorCode | null>(null)
  const [forget, setForget] = useState(false)
  const { id, title, pinned, archived, group } = conversation

  const ask = (question: Question | null) => {
    setFailed(null)
    setAsking(question)
  }
  /** In a dialog a failure is shown there, otherwise as a message of the page. */
  const change = async (wanted: ConversationChange) => {
    try {
      await changeConversation(id, wanted)
      setAsking(null)
    } catch (error) {
      if (asking) setFailed(codeOf(error))
      else say(errorText(t, codeOf(error)))
    }
  }
  /** Has a model write down what the conversation was about. */
  const remember = async () => {
    say(t.recall.keeping)
    try {
      const model = nextModel(useServer.getState().models, useSettings.getState().model)?.id ?? null
      const memory = await during('learning', api.remember(id, model))
      say(t.recall.kept, { label: t.recall.show, run: () => void navigate(memoryPath(memory.id)) })
    } catch (error) {
      say(errorText(t, noteFailure(codeOf(error))))
    }
  }
  const save = async () => {
    try {
      saveFile(fileName(title), toMarkdown(await api.conversation(id), t, f))
    } catch (error) {
      say(errorText(t, codeOf(error)))
    }
  }

  const problem = failed && (
    <p role="alert" className={css.failed}>
      {errorText(t, failed)}
    </p>
  )
  return (
    <>
      <Popover
        label={t.history.actions}
        button={(opens) => <IconButton icon="more" label={`${t.history.actions}: ${title}`} {...opens} />}
      >
        {(close) => {
          const item = (icon: IconName, label: string, run: () => void, danger?: boolean) => (
            <Choice
              icon={icon}
              danger={danger}
              onClick={() => {
                close()
                run()
              }}
            >
              {label}
            </Choice>
          )
          return (
            <>
              {item('edit', t.history.rename, () => ask('rename'))}
              {item('pin', pinned ? t.history.unpin : t.history.pin, () => void change({ pinned: !pinned }))}
              {item('group', t.history.move, () => ask('move'))}
              {conversation.uses_memory && item('memory', t.recall.keep, () => void remember())}
              {item('download', t.history.export, () => void save())}
              {item('archive', archived ? t.history.fromArchive : t.history.toArchive, () => void change({ archived: !archived }))}
              {item('trash', t.history.remove, () => ask('remove'), true)}
            </>
          )
        }}
      </Popover>
      <Dialog open={asking === 'rename'} onClose={() => ask(null)} title={t.history.rename}>
        <Rename title={title} onSave={(name) => void change({ title: name })} />
        {problem}
      </Dialog>
      <Dialog open={asking === 'move'} onClose={() => ask(null)} title={t.history.move}>
        <Move group={group} onSave={(name) => void change({ group: name })} />
        {problem}
      </Dialog>
      <Confirm
        open={asking === 'remove'}
        title={t.history.removeTitle}
        action={t.history.remove}
        onClose={() => {
          setForget(false)
          ask(null)
        }}
        onConfirm={() => removeConversation(id, forget).then(onRemoved)}
      >
        <p>{t.history.removeText(title)}</p>
        {conversation.memories > 0 && (
          <Check checked={forget} onChange={setForget}>
            {t.history.removeLearned(conversation.memories)}
          </Check>
        )}
      </Confirm>
    </>
  )
}
