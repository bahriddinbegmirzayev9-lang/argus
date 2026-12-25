import { useRef } from 'react'
import { Button } from '../../design/controls'
import { useT } from '../../i18n'
import { bring, useTeaching } from '../../state/teaching'
import { MessageField } from '../talk/MessageField'
import css from './Learning.module.css'
import { lessonsIn } from './understand'

/** The longest explanation the server accepts. */
const LONGEST_TEXT = 200_000

/** Where the user brings something new: files, addresses, or an explanation in their own words. */
export function Teach() {
  const t = useT()
  const text = useTeaching((s) => s.text)
  const picker = useRef<HTMLInputElement>(null)
  const write = (value: string) => useTeaching.setState({ text: value })
  const add = () => {
    const lessons = lessonsIn(text)
    if (lessons.length > 0) bring(lessons, () => write(''))
  }
  return (
    <form
      className={`${css.teach} glass`}
      onSubmit={(e) => {
        e.preventDefault()
        add()
      }}
    >
      <MessageField
        aria-label={t.learning.teach}
        placeholder={t.learning.teachHint}
        maxLength={LONGEST_TEXT}
        value={text}
        onChange={(e) => write(e.target.value)}
        onSubmit={add}
      />
      <div>
        <Button quiet icon="attach" onClick={() => picker.current?.click()}>
          {t.learning.chooseFiles}
        </Button>
        <input
          ref={picker}
          type="file"
          multiple
          hidden
          aria-label={t.learning.chooseFiles}
          onChange={(e) => {
            const files = [...(e.target.files ?? [])]
            e.target.value = ''
            if (files.length > 0) bring(files.map((file) => ({ file })))
          }}
        />
        <Button type="submit" icon="plus" disabled={!text.trim()}>
          {t.learning.add}
        </Button>
      </div>
    </form>
  )
}
