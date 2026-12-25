import { useEffect, useRef } from 'react'
import { levels } from '../../audio/levels'
import { IconButton } from '../../design/controls'
import { useT } from '../../i18n'
import { useAssistant } from '../../state/assistant'
import { useSettings } from '../../state/settings'
import { useSaying, useVoice } from '../../state/voice'
import { useTalk } from '../../chat/talk'
import { endVoice, mute } from '../../voice/talking'
import css from './VoiceStrip.module.css'

/** Which parts of the spectrum the five lines show. Speech is mostly in the lower half. */
const PARTS = [3, 7, 11, 16, 21]

/** Moves with what the microphone hears, or with Argus's voice. */
function Lines({ on }: { on: boolean }) {
  const host = useRef<HTMLSpanElement>(null)
  useEffect(() => {
    if (!on) return
    const lines = [...(host.current?.children ?? [])] as HTMLElement[]
    let id = 0
    const draw = () => {
      id = requestAnimationFrame(draw)
      const { bins } = levels.read()
      lines.forEach((line, i) => (line.style.transform = `scaleY(${Math.max(0.14, bins[PARTS[i]!] ?? 0)})`))
    }
    id = requestAnimationFrame(draw)
    return () => {
      cancelAnimationFrame(id)
      lines.forEach((line) => (line.style.transform = ''))
    }
  }, [on])
  return (
    <span ref={host} className={css.lines} data-on={on || undefined} aria-hidden="true">
      {PARTS.map((part) => (
        <i key={part} />
      ))}
    </span>
  )
}

/** While the microphone is on: what it is doing, and how to turn it off. */
export function VoiceStrip() {
  const t = useT()
  const { mode, phase, muted, heard, ignored } = useVoice()
  const interrupting = useSettings((s) => s.interrupting)
  const saying = useSaying((s) => s.about !== null)
  const working = useTalk((s) => s.live !== null)
  const state = useAssistant((s) => s.state)
  if (mode !== 'talk' && mode !== 'dictate') return null
  const talking = mode === 'talk'
  const now =
    muted ? t.voice.muted
    : phase !== 'waiting' ? t.voice.phases[phase]
    : ignored === 'name' ? t.voice.notNamed
    : ignored === 'nothing' ? t.voice.nothing
    : !talking ? t.voice.dictating
    : saying || working ? (interrupting ? t.voice.during : t.states[state])
    : t.voice.phases.waiting
  return (
    <div className={css.strip} role="group" aria-label={talking ? t.voice.conversation : t.voice.dictate}>
      <Lines on={!muted || saying} />
      <p>
        <span role="status">{now}</span>
        {talking && heard && <q title={`${t.voice.heard}: ${heard}`}>{heard}</q>}
      </p>
      <IconButton icon={muted ? 'micOff' : 'mic'} label={muted ? t.voice.unmute : t.voice.mute} onClick={() => mute(!muted)} />
      <IconButton icon="close" label={talking ? t.voice.end : t.voice.endDictation} onClick={endVoice} />
    </div>
  )
}
