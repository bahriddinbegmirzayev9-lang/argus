import { useId, useState } from 'react'
import { api, type Step, type StepDecision } from '../../api/client'
import { Button, TextField } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT } from '../../i18n'
import { useAct } from '../../state/useAct'
import css from './Approval.module.css'
import { ForGood } from './ForGood'
import { stepName } from './Steps'
import { useArmed } from './useArmed'
import { hides, shown } from './visible'

/** What the text in a question is, where it is not a program. */
const CODE: Partial<Record<string, 'sent' | 'text' | 'keys' | 'command'>> = {
  look_at_screen: 'sent',
  type_text: 'text',
  press_keys: 'keys',
  run_command: 'command',
}

/** A step that only the user can allow, with everything that it would do. */
export function Approval({ step, onDecided }: { step: Step; onDecided?: () => void }) {
  const t = useT()
  const id = useId()
  const [words, setWords] = useState('')
  const [forGood, setForGood] = useState(false)
  const armed = useArmed()
  const { busy, failed, act } = useAct()
  const { preview } = step
  if (!preview) return null
  const decide = (decision: StepDecision['decision']) => {
    if (!armed || busy) return
    void act(() => api.decide(step.id, { decision, words: decision === 'no' ? words.trim() : '' })).then((fine) => {
      if (fine) onDecided?.()
    })
  }
  const all = [preview.program, preview.address, preview.code, ...preview.paths.flat(), ...preview.lines.map((line) => line.text)]
  const waits = { 'aria-disabled': !armed || busy || undefined }
  return (
    <section className={css.approval} role="group" aria-labelledby={id}>
      <h3 id={id}>
        {t.approval.title}: <em>{stepName(t, step)}</em>
      </h3>
      {step.reasons.map((reason) => (
        <p key={reason} className={css.reason}>
          {t.approval.reasons[reason]}
        </p>
      ))}
      {preview.program && (
        <p className={css.program}>
          <Icon name="computer" size={18} />
          {shown(preview.program)}
        </p>
      )}
      {preview.picture && (
        <img
          key={preview.picture}
          className={css.picture}
          src={api.stepPictureUrl(step.id, preview.picture)}
          alt={step.tool === 'look_at_screen' ? t.approval.sent : step.tool === 'drag' ? t.approval.way : t.approval.place}
        />
      )}
      {preview.address && <p className={css.exact}>{shown(preview.address)}</p>}
      {preview.paths.length > 0 && (
        <ul className={css.paths}>
          {preview.paths.map(([from, to], i) => (
            <li key={i}>
              {shown(from)}
              {to && <> → {shown(to)}</>}
            </li>
          ))}
        </ul>
      )}
      {preview.lines.length > 0 && (
        <pre className={css.lines} tabIndex={0} aria-label={t.approval.lines}>
          {preview.lines.map((line, i) => (
            <span key={i} data-kind={line.kind}>
              {{ same: '  ', gone: '− ', new: '+ ' }[line.kind]}
              {shown(line.text)}
              {'\n'}
            </span>
          ))}
        </pre>
      )}
      {preview.hidden > 0 && <p className={css.reason}>{t.approval.hidden(preview.hidden)}</p>}
      {preview.code && (
        <pre className={css.lines} tabIndex={0} aria-label={CODE[step.tool ?? ''] ? t.approval[CODE[step.tool ?? '']!] : t.approval.code}>
          {shown(preview.code)}
        </pre>
      )}
      {all.some((text) => text && hides(text)) && <p className={css.warning}>{t.approval.invisible}</p>}
      {forGood ? (
        <ForGood step={step} onBack={() => setForGood(false)} onDecided={onDecided} />
      ) : (
        <>
          <TextField
            value={words}
            maxLength={1000}
            placeholder={t.approval.words}
            aria-label={t.approval.words}
            onChange={(e) => setWords(e.target.value)}
            onKeyDown={(e) => {
              // Words belong to a "no". Enter must never allow anything.
              if (e.key === 'Enter' && words.trim()) decide('no')
            }}
          />
          <div className={css.choices}>
            <Button {...waits} onClick={() => decide('no')}>
              {t.approval.no}
            </Button>
            {words.trim() === '' && (
              <>
                <Button {...waits} onClick={() => decide('once')}>
                  {t.approval.once}
                </Button>
                {preview.for_task && (
                  <Button {...waits} onClick={() => decide('task')}>
                    {t.approval.task}
                  </Button>
                )}
                {preview.always.length > 0 && (
                  <Button {...waits} onClick={() => armed && !busy && setForGood(true)}>
                    {t.approval.forGood.offer}
                  </Button>
                )}
              </>
            )}
          </div>
        </>
      )}
      {failed && (
        <p role="alert" className={css.warning}>
          {errorText(t, failed)}
        </p>
      )}
    </section>
  )
}
