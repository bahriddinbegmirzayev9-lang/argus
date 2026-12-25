import { useEffect, useState } from 'react'
import { api, codeOf, type Attachment, type ErrorCode } from '../../api/client'
import type { DraftFile } from '../../chat/drafts'
import { Dialog, IconButton } from '../../design/controls'
import { Icon } from '../../design/Icon'
import { errorText, useT, type Dictionary } from '../../i18n'
import { useFormats, type Formats } from '../../i18n/formats'
import css from './Attachments.module.css'

function about(file: Attachment, t: Dictionary, f: Formats): string {
  const length = file.pages !== null ? t.chat.pages(file.pages) : t.chat.characters(f.number(file.text_chars ?? 0))
  return file.text_cut ? `${length}, ${t.chat.beginning}` : length
}

/** A document as models see it: only its text. */
function DocumentText({ file }: { file: Attachment }) {
  const t = useT()
  const [text, setText] = useState<string | null>(null)
  const [failed, setFailed] = useState<ErrorCode | null>(null)
  useEffect(() => {
    const leaving = new AbortController()
    api.fileText(file.id, leaving.signal).then(setText, (error: unknown) => {
      if (!leaving.signal.aborted) setFailed(codeOf(error))
    })
    return () => leaving.abort()
  }, [file.id])
  return (
    <div className={css.document}>
      <p>{failed ? errorText(t, failed) : t.chat.fileText}</p>
      <pre tabIndex={0}>{text}</pre>
    </div>
  )
}

/** The files of a message. A click shows them in full. */
export function Attachments({ files }: { files: readonly Attachment[] }) {
  const t = useT()
  const f = useFormats()
  const [open, setOpen] = useState<Attachment | null>(null)
  if (files.length === 0) return null
  return (
    <>
      <ul className={css.files}>
        {files.map((file) => (
          <li key={file.id}>
            {file.kind === 'image' ? (
              <button type="button" className={css.picture} onClick={() => setOpen(file)}>
                <img src={api.fileUrl(file.id)} alt={file.name} width={file.width ?? 1} height={file.height ?? 1} loading="lazy" />
              </button>
            ) : (
              <button type="button" className={css.file} onClick={() => setOpen(file)}>
                <Icon name="file" />
                <span className={css.name}>
                  {file.name}
                  <small>{about(file, t, f)}</small>
                </span>
              </button>
            )}
          </li>
        ))}
      </ul>
      <Dialog open={open !== null} onClose={() => setOpen(null)} title={open?.name ?? ''} wide>
        {open?.kind === 'image' && <img className={css.full} src={api.fileUrl(open.id)} alt={open.name} />}
        {open?.kind === 'document' && <DocumentText file={open} />}
      </Dialog>
    </>
  )
}

/** The files of a message that is still being written. */
export function DraftFiles({ files, onRemove }: { files: readonly DraftFile[]; onRemove: (file: DraftFile) => void }) {
  const t = useT()
  const f = useFormats()
  if (files.length === 0) return null
  return (
    <ul className={css.files}>
      {files.map((file) => (
        <li key={file.key} className={css.file} data-failed={file.error !== null || undefined}>
          {file.attachment?.kind === 'image' ? (
            <img className={css.thumb} src={api.fileUrl(file.attachment.id)} alt="" />
          ) : (
            <Icon name={file.error ? 'warning' : 'file'} />
          )}
          <span className={css.name}>
            {file.name}
            <small role="status">
              {file.error
                ? errorText(t, file.error)
                : !file.attachment
                  ? t.chat.reading
                  : file.attachment.kind === 'image'
                    ? f.size(file.attachment.size)
                    : about(file.attachment, t, f)}
            </small>
          </span>
          <IconButton icon="close" label={t.chat.remove(file.name)} onClick={() => onRemove(file)} />
        </li>
      ))}
    </ul>
  )
}
