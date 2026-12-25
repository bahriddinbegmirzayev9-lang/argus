import { useMemo } from 'react'
import { useNavigate, type NavigateFunction } from 'react-router'
import { playTestSound } from '../audio/testSound'
import { draftOf, NEW, writeDraft } from '../chat/drafts'
import { open, send } from '../chat/talk'
import type { IconName } from '../design/Icon'
import { startHands, stopHands } from '../hands/tracker'
import { DICTIONARIES, useT, type Dictionary } from '../i18n'
import { ASSISTANT_STATES, useAssistant } from '../state/assistant'
import { useVoice } from '../state/voice'
import { toggleTalking } from '../voice/talking'
import { useHands } from '../state/hands'
import { LANGUAGES, QUALITY_CHOICES, useSettings } from '../state/settings'
import { stopEverything } from './control'
import { destinations, pathOf } from './destinations'
import { useReducedMotion } from './hooks'
import { useUi } from './ui'

export interface Command {
  id: string
  label: string
  icon: IconName
  /** The same command in every language, so any of them finds it. */
  search: string
  run: () => void
}

/** Lower case, without accents and without the many forms of apostrophe Uzbek uses. */
export const normalize = (text: string) =>
  text
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[ʻʼ'‘’`´]/g, '')
    .replace(/[“”"«»:,.]/g, ' ')
    .trim()

/** Every word must match. Matches in the visible label, and at word starts, come first. */
export function matchCommands(commands: readonly Command[], query: string): Command[] {
  const words = normalize(query).split(/\s+/).filter(Boolean)
  if (words.length === 0) return [...commands]
  const score = (c: Command) => {
    const label = ` ${normalize(c.label)}`
    const all = ` ${normalize(c.search)}`
    let total = 0
    for (const w of words) {
      if (label.includes(` ${w}`)) total += 4
      else if (all.includes(` ${w}`)) total += 3
      else if (w.length > 2 && all.includes(w)) total += 1
      else return 0
    }
    return total
  }
  return commands
    .map((command, i) => ({ command, i, s: score(command) }))
    .filter((r) => r.s > 0)
    .sort((a, b) => b.s - a.s || a.i - b.i)
    .map((r) => r.command)
}

/** Starts a conversation with this text, from anywhere. If that fails, the text waits in the message field. */
export async function ask(text: string, navigate: NavigateFunction): Promise<void> {
  try {
    await open(null)
    void navigate(`/c/${await send({ text, attachments: [] })}`)
  } catch {
    const waiting = draftOf(NEW).text
    writeDraft(NEW, waiting ? `${text}\n\n${waiting}` : text)
    void navigate('/')
  }
}

const everyLanguage = (pick: (d: Dictionary) => string) => LANGUAGES.map((l) => pick(DICTIONARIES[l])).join(' ')

export function useCommands(): Command[] {
  const t = useT()
  const navigate = useNavigate()
  const { highContrast, update } = useSettings()
  const reduced = useReducedMotion()
  const state = useAssistant((s) => s.state)
  const preview = useAssistant((s) => s.preview)
  const watching = useHands((s) => s.phase !== 'off')
  const listening = useVoice((s) => s.mode !== 'off')

  return useMemo(() => {
    const make = (
      id: string,
      icon: IconName,
      pick: (d: Dictionary) => string,
      run: () => void,
    ): Command => ({ id, icon, label: pick(t), search: everyLanguage(pick), run })

    const { setPreview } = useAssistant.getState()
    const showPreview = (s: (typeof ASSISTANT_STATES)[number] | null) => {
      setPreview(s)
      void navigate('/')
    }
    return [
      make('new', 'new', (l) => l.shell.newChat, () => void navigate('/')),
      ...destinations().map((d) =>
        make(`go-${d.id}`, d.id, (l) => l.commands.go(l.nav[d.id]), () => void navigate(d.path)),
      ),
      make('talk', 'voice', (l) => (listening ? l.voice.off : l.voice.talk), () => toggleTalking(() => void navigate('/'))),
      watching
        ? make('camera', 'camera', (l) => l.hands.off, stopHands)
        : make('camera', 'camera', (l) => l.hands.on, () => {
            void navigate(pathOf('gesture'))
            void startHands()
          }),
      make('sound', 'play', (l) => l.commands.testSound, () => void playTestSound()),
      ...(state !== 'idle' ? [make('stop', 'stop', (l) => l.commands.stop, stopEverything)] : []),
      ...LANGUAGES.map((lang) =>
        make(`lang-${lang}`, 'conversations', (l) => l.commands.language(DICTIONARIES[lang].languageName),
          () => update({ language: lang })),
      ),
      ...QUALITY_CHOICES.map((q) =>
        make(`quality-${q}`, 'spatial', (l) => l.commands.quality(l.settings.qualities[q]),
          () => update({ quality: q })),
      ),
      make('contrast', 'settings', (l) => (highContrast ? l.commands.contrastOff : l.commands.contrastOn),
        () => update({ highContrast: !highContrast })),
      make('motion', 'settings', (l) => (reduced ? l.commands.motionFull : l.commands.motionReduce),
        () => update({ motion: reduced ? 'full' : 'reduced' })),
      make('shortcuts', 'all', (l) => l.commands.shortcuts, () => useUi.getState().open('shortcuts')),
      ...(preview ? [make('preview-end', 'close', (l) => l.commands.endPreview, () => setPreview(null))] : []),
      ...ASSISTANT_STATES.map((s) =>
        make(`preview-${s}`, 'home', (l) => l.commands.preview(l.states[s]), () => showPreview(s)),
      ),
    ]
  }, [t, navigate, highContrast, reduced, state, preview, watching, listening, update])
}
