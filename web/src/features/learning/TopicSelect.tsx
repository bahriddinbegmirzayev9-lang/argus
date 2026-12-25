import { api } from '../../api/client'
import { Select } from '../../design/controls'
import { useT } from '../../i18n'
import { learned } from '../../state/learning'

export const LONGEST_TOPIC = 100
const NEW = 'new'

/** Makes a topic, or finds the one that has this name already. */
export async function topicNamed(subject_id: string, name: string): Promise<string | null> {
  const { subjects } = await api.addTopic(subject_id, name)
  const topics = subjects.find((subject) => subject.id === subject_id)?.topics ?? []
  const plain = name.trim().toLowerCase()
  return (topics.find((topic) => topic.name.toLowerCase() === plain) ?? topics.at(-1))?.id ?? null
}

/** One of the topics, by subject, or a new one. */
export function TopicSelect({
  value,
  disabled,
  without,
  empty,
  onChange,
  onNew,
  ...rest
}: {
  /** Null while a new one is being named. */
  value: string | null
  disabled?: boolean
  /** A topic that cannot be chosen. */
  without?: string
  /** Nothing is chosen at first. */
  empty?: boolean
  onChange: (topic_id: string) => void
  onNew?: () => void
  'data-focus'?: boolean
}) {
  const t = useT()
  const subjects = learned.use((s) => s.value?.subjects) ?? []
  return (
    <Select
      aria-label={t.learning.topic}
      value={value ?? (empty ? '' : NEW)}
      disabled={disabled}
      onChange={(e) => (e.target.value === NEW ? onNew?.() : onChange(e.target.value))}
      {...rest}
    >
      {empty && value === null && <option value="">{t.learning.topic}</option>}
      {subjects.map((subject) => {
        const topics = subject.topics.filter((topic) => topic.id !== without)
        return (
          topics.length > 0 && (
            <optgroup key={subject.id} label={subject.name}>
              {topics.map((topic) => (
                <option key={topic.id} value={topic.id}>
                  {topic.name}
                </option>
              ))}
            </optgroup>
          )
        )
      })}
      {onNew && <option value={NEW}>{t.learning.newTopic}</option>}
    </Select>
  )
}
