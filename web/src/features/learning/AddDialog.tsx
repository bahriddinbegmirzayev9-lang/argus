import { useId, useState, type ReactNode } from 'react'
import type { ReadingWishes } from '../../api/client'
import { Chosen, Dialog, Switch, TextField } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { useT } from '../../i18n'
import { useAbilities } from '../../state/abilities'
import { nextModel, useServer } from '../../state/server'
import { useSettings } from '../../state/settings'
import { teach, type Lesson } from '../../state/teaching'
import page from '../page.module.css'
import css from './Learning.module.css'
import { isYouTube, mediaOf } from './understand'

const LONGEST_NAME = 160
const SHOWN = 6

const isPicture = (lesson: Lesson) => 'file' in lesson && lesson.file.type.startsWith('image/')
const isRepository = (lesson: Lesson) => 'address' in lesson && /^(?:https?:\/\/)?(?:www\.)?github\.com\//i.test(lesson.address)

type Spoken = NonNullable<ReadingWishes['spoken']> | 'any'

function Wish({ name, hint, children }: { name: string; hint: string; children: (id: string) => ReactNode }) {
  const id = useId()
  return (
    <div>
      <div>
        <span id={id}>{name}</span>
        <small>{hint}</small>
      </div>
      {children(id)}
    </div>
  )
}

const OnOff = ({ on, onChange, ...rest }: { name: string; hint: string; on: boolean; onChange: (on: boolean) => void }) => (
  <Wish {...rest}>{(id) => <Switch labelledBy={id} checked={on} onChange={onChange} />}</Wish>
)

function Form({ lessons, onDecided }: { lessons: readonly Lesson[]; onDecided: () => void }) {
  const t = useT()
  const id = useId()
  const { language, model: chosen, study, look, update } = useSettings()
  const models = useServer((s) => s.models)
  const { value: able } = useAbilities()
  const [follow, setFollow] = useState(false)
  const [spoken, setSpoken] = useState<Spoken>('any')
  const [first] = lessons
  const explanation = first && 'text' in first ? first : null
  const [name, setName] = useState(explanation?.name ?? '')

  const all = models?.providers.flatMap((provider) => provider.models) ?? []
  const model = nextModel(models, chosen)
  const ownModel = all.some((one) => one.local)
  const media = lessons.map(mediaOf)
  const films = media.includes('film')
  const speech = media.some(Boolean)
  // A picture that nobody looks at is nothing. For files that only contain some, the user decides.
  const pictured = lessons.some((lesson, i) => media[i] === 'film' || ('file' in lesson && !isPicture(lesson) && media[i] === null))
  const onlyPictures = lessons.every(isPicture)
  const seen = onlyPictures || lessons.some(isPicture) || (pictured && look)
  const eyes = all.some((one) => one.vision)
  const ownEyes = all.some((one) => one.vision && one.local)
  const site = lessons.some((lesson) => 'address' in lesson && !isRepository(lesson) && !isYouTube(lesson.address))
  const tube = lessons.some((lesson) => 'address' in lesson && isYouTube(lesson.address))
  // Videos of the web often bring their own captions.
  const deaf = able?.speech.length === 0 && lessons.some((lesson, i) => 'file' in lesson && media[i] !== null)

  const begin = (local_only: boolean) => {
    const wishes: ReadingWishes = {
      local_only,
      look: look || !pictured,
      follow: site && follow,
      spoken: speech && spoken !== 'any' ? spoken : null,
      study,
      model: model?.id ?? null,
      language,
    }
    void teach(explanation ? [{ ...explanation, name: name.trim() || explanation.name }] : lessons, wishes)
    onDecided()
  }
  return (
    // No answer has the focus at first: Enter opened this, and pressed twice it must not decide anything.
    <div className={css.add} tabIndex={-1} data-focus>
      {explanation ? (
        <div className={css.named}>
          <label htmlFor={id}>{t.learning.name}</label>
          <TextField id={id} maxLength={LONGEST_NAME} value={name} onChange={(e) => setName(e.target.value)} />
        </div>
      ) : (
        <ul>
          {lessons.slice(0, SHOWN).map((lesson, i) => (
            <li key={i}>{'file' in lesson ? lesson.file.name : 'address' in lesson ? lesson.address : lesson.name}</li>
          ))}
          {lessons.length > SHOWN && <li>…</li>}
        </ul>
      )}
      <div className={css.wishes}>
        <OnOff name={t.learning.study} hint={t.learning.studyHint} on={study} onChange={(on) => update({ study: on })} />
        {pictured && eyes && (
          <OnOff
            name={t.learning.look}
            hint={films ? t.learning.lookVideoHint : t.learning.lookHint}
            on={look}
            onChange={(on) => update({ look: on })}
          />
        )}
        {site && <OnOff name={t.learning.follow} hint={t.learning.followHint} on={follow} onChange={setFollow} />}
        {speech && !deaf && (
          <Wish name={t.learning.spoken} hint={t.learning.spokenHint}>
            {() => (
              <Chosen<Spoken>
                label={t.learning.spoken}
                value={spoken}
                names={{ any: t.learning.spokenAny, uz: 'Oʻzbekcha', ru: 'Русский', en: 'English' }}
                onChange={setSpoken}
              />
            )}
          </Wish>
        )}
      </div>
      {deaf && <p className={page.failed}>{t.learning.deaf}</p>}
      {tube && <p className={page.muted}>{t.learning.videoNote}</p>}
      <h3>{t.learning.who}</h3>
      <div className={css.who}>
        <button type="button" disabled={onlyPictures && !eyes} onClick={() => begin(false)}>
          <Icon name="cloud" />
          <strong>{t.learning.everyModel}</strong>
          <span>
            {t.learning.everyModelHint} {study && model && t.learning.worker(model.label)}{' '}
            {seen && !eyes && t.learning.blind}
          </span>
        </button>
        <button type="button" disabled={onlyPictures && !ownEyes} onClick={() => begin(true)}>
          <Icon name="computer" />
          <strong>{t.learning.localModels}</strong>
          <span>
            {t.learning.localModelsHint} {study && !onlyPictures && (ownModel ? t.learning.localWorker : t.learning.noWorker)}{' '}
            {seen && !ownEyes && t.learning.ownBlind}
          </span>
        </button>
      </div>
    </div>
  )
}

/**
 * Asks how something new is to be learned. Who may read it has no usual answer, because what was sent over the
 * internet cannot be taken back: the choice itself begins it.
 */
export function AddDialog({
  lessons,
  onBegun,
  onClose,
}: {
  lessons: readonly Lesson[]
  onBegun: () => void
  onClose: () => void
}) {
  const t = useT()
  const [first] = lessons
  const title = !first
    ? ''
    : 'file' in first
      ? t.learning.newFiles(lessons.length)
      : 'address' in first
        ? t.learning.newLinks(lessons.length)
        : t.learning.newText
  return (
    <Dialog open={lessons.length > 0} onClose={onClose} title={title}>
      <Form
        lessons={lessons}
        onDecided={() => {
          onBegun()
          onClose()
        }}
      />
    </Dialog>
  )
}
