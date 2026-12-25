import { useState } from 'react'
import { api, type Rule, type RuleChange } from '../../api/client'
import { say } from '../../app/ui'
import { Button, IconButton, Switch, TextBox } from '../../design/controls'
import { errorText, useT } from '../../i18n'
import { asCreator, takeBack } from '../../state/creator'
import { useJournal } from '../../state/journal'
import { useAct } from '../../state/useAct'
import page from '../page.module.css'
import { Panel } from '../Page'
import css from './Creator.module.css'

const LONGEST_RULE = 500

function Words({ rule, onSave, onClose }: { rule: Rule; onSave: (text: string) => void; onClose: () => void }) {
  const t = useT()
  const [text, setText] = useState(rule.text)
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        if (text.trim()) onSave(text.trim())
      }}
    >
      <TextBox
        autoFocus
        sentence
        aria-label={t.creator.kinds.change_rule}
        maxLength={LONGEST_RULE}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key !== 'Escape') return
          e.stopPropagation()
          onClose()
        }}
      />
      <div className={page.actions}>
        <Button type="submit" icon="check" disabled={!text.trim()}>
          {t.history.save}
        </Button>
        <Button quiet onClick={onClose}>
          {t.chat.cancel}
        </Button>
      </div>
    </form>
  )
}

/** The rules, in the order in which they count. */
export function Rules({ rules, on }: { rules: readonly Rule[]; on: boolean }) {
  const t = useT()
  const { busy, failed, act } = useAct()
  const [editing, setEditing] = useState<string | null>(null)
  const [text, setText] = useState('')

  const change = (id: string, wanted: RuleChange) => act(() => asCreator(api.changeRule(id, wanted)))
  const move = (from: number, to: number) => {
    const ids = rules.map((rule) => rule.id)
    ids.splice(to, 0, ...ids.splice(from, 1))
    void act(() => asCreator(api.orderRules(ids)))
  }
  const remove = (rule: Rule) =>
    act(async () => {
      await asCreator(api.removeRule(rule.id))
      const entry = useJournal.getState().entries?.[0]
      const undo = entry?.action === 'rule_deleted' && entry.undoable && entry.subject === rule.text
      say(t.creator.removed, undo ? { label: t.creator.undo, run: () => void act(() => takeBack(entry)) } : undefined)
    })
  const add = () =>
    act(async () => {
      await asCreator(api.addRule(text.trim()))
      setText('')
    })

  return (
    <Panel title={t.creator.rules}>
      <p className={page.muted}>{rules.length > 0 ? t.creator.rulesHint : t.creator.rulesNone}</p>
      <ol className={css.rules}>
        {rules.map((rule, i) => (
          <li key={rule.id} data-off={!rule.enabled || undefined}>
            <span className="reading">{i + 1}</span>
            {on && editing === rule.id ? (
              <Words
                rule={rule}
                onClose={() => setEditing(null)}
                onSave={(words) => void change(rule.id, { text: words }).then((done) => done && setEditing(null))}
              />
            ) : (
              <>
                <p>{rule.text}</p>
                {on && (
                  <div className={css.tools}>
                    <IconButton
                      icon="down"
                      className={css.up}
                      label={t.creator.moveUp}
                      disabled={busy || i === 0}
                      onClick={() => move(i, i - 1)}
                    />
                    <IconButton
                      icon="down"
                      label={t.creator.moveDown}
                      disabled={busy || i === rules.length - 1}
                      onClick={() => move(i, i + 1)}
                    />
                    <IconButton icon="edit" label={t.chat.edit} onClick={() => setEditing(rule.id)} />
                    <IconButton icon="trash" label={t.creator.remove} disabled={busy} onClick={() => void remove(rule)} />
                  </div>
                )}
                <Switch
                  label={t.creator.ruleInUse(rule.text)}
                  checked={rule.enabled}
                  disabled={!on}
                  onChange={(enabled) => void change(rule.id, { enabled })}
                />
              </>
            )}
          </li>
        ))}
      </ol>
      {on && (
        <form
          className={css.command}
          onSubmit={(e) => {
            e.preventDefault()
            if (text.trim() && !busy) void add()
          }}
        >
          <TextBox
            sentence
            rows={1}
            aria-label={t.creator.newRule}
            placeholder={t.creator.newRulePlaceholder}
            maxLength={LONGEST_RULE}
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
          <Button type="submit" icon="plus" disabled={busy || !text.trim()}>
            {t.creator.addRule}
          </Button>
        </form>
      )}
      {failed && (
        <p role="alert" className={page.failed}>
          {errorText(t, failed)}
        </p>
      )}
    </Panel>
  )
}
