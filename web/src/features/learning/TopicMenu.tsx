import { useState } from 'react'
import { api, type LearnedOverview } from '../../api/client'
import { Confirm } from '../../design/Confirm'
import { Button, Choice, Dialog, IconButton, Popover } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { useAct } from '../../state/useAct'
import page from '../page.module.css'
import css from './Learning.module.css'
import { NameForm } from './SourceMenu'
import { LONGEST_TOPIC, TopicSelect } from './TopicSelect'
import type { Alter } from './useNotes'

/** Moves everything into another topic, and this one is gone. */
function MergeForm({
  id,
  name,
  count,
  alter,
  onDone,
}: {
  id: string
  name: string
  count: number
  alter: Alter
  onDone: (into: string) => void
}) {
  const t = useT()
  const [into, setInto] = useState<string | null>(null)
  const { busy, failed, act } = useAct()
  return (
    <form
      className={css.subject}
      onSubmit={(e) => {
        e.preventDefault()
        if (into && !busy) void act(() => alter(api.changeTopic(id, { into }))).then((done) => done && onDone(into))
      }}
    >
      <p>{t.learning.mergeText(name, count)}</p>
      <TopicSelect data-focus empty value={into} without={id} onChange={setInto} />
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
      <Button type="submit" disabled={busy || !into}>
        {t.learning.add}
      </Button>
    </form>
  )
}

/** What can be done with a topic, or with a whole subject. */
export function TopicMenu({
  kind,
  id,
  name,
  count,
  alter,
  onGone,
}: {
  kind: 'topic' | 'subject'
  id: string
  name: string
  /** How many statements would go with it. */
  count: number
  alter: Alter
  /** Told where its statements are now, or null if they were deleted. */
  onGone: (into: string | null) => void
}) {
  const t = useT()
  const [asking, setAsking] = useState<'rename' | 'merge' | 'remove' | null>(null)
  const done = () => setAsking(null)
  const change = (work: Promise<LearnedOverview>) => alter(work)
  return (
    <>
      <Popover
        label={t.history.actions}
        button={(opens) => <IconButton icon="more" label={`${t.history.actions}: ${name}`} {...opens} />}
      >
        {(close) => {
          const then = (what: typeof asking) => () => {
            close()
            setAsking(what)
          }
          return (
            <>
              <Choice icon="edit" onClick={then('rename')}>
                {t.learning.renameTopic}
              </Choice>
              {kind === 'topic' && (
                <Choice icon="enter" onClick={then('merge')}>
                  {t.learning.mergeTopic}
                </Choice>
              )}
              <Choice icon="trash" danger onClick={then('remove')}>
                {t.learning.removeTopic}
              </Choice>
            </>
          )
        }}
      </Popover>
      <Dialog open={asking === 'rename'} onClose={done} title={t.learning.renameTopic}>
        <NameForm
          label={t.learning.name}
          name={name}
          longest={LONGEST_TOPIC}
          onSave={(wanted) =>
            change(kind === 'topic' ? api.changeTopic(id, { name: wanted }) : api.renameSubject(id, wanted)).then(done)
          }
        />
      </Dialog>
      <Dialog open={asking === 'merge'} onClose={done} title={t.learning.mergeTopic}>
        <MergeForm
          id={id}
          name={name}
          count={count}
          alter={alter}
          onDone={(into) => {
            done()
            onGone(into)
          }}
        />
      </Dialog>
      <Confirm
        open={asking === 'remove'}
        title={t.learning.removeTopicTitle(name)}
        action={t.learning.removeTopic}
        onClose={done}
        onConfirm={async () => {
          await change(kind === 'topic' ? api.removeTopic(id) : api.removeSubject(id))
          onGone(null)
        }}
      >
        <p>{t.learning.removeTopicText(count)}</p>
        <p>{t.memory.inBackups}</p>
      </Confirm>
    </>
  )
}
