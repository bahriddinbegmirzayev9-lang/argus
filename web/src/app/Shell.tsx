import { AnimatePresence, motion, MotionConfig } from 'motion/react'
import { Component, useEffect, useRef, type ReactNode } from 'react'
import { useLocation, useOutlet } from 'react-router'
import { startPresence } from '../chat/presence'
import { startTalking } from '../voice/talking'
import { useTalk } from '../chat/talk'
import { BEHAVIOURS } from '../core3d/behaviours'
import { CoreStage } from '../core3d/CoreStage'
import { useT } from '../i18n'
import { TrialBar } from '../features/creator/code/Trial'
import { selectShown, useAssistant } from '../state/assistant'
import { useRestarts } from '../state/code'
import { useCreatorUntil } from '../state/creator'
import { connect } from '../state/server'
import { useSettings } from '../state/settings'
import { useProposals } from '../state/skills'
import { useTelemetry } from '../state/telemetry'
import { isConversation, sectionOf } from './destinations'
import { HandLayer } from './HandLayer'
import { useMediaQuery, useReducedMotion, useShortcuts } from './hooks'
import { Rail, TabBar } from './Navigation'
import { Overlays } from './Overlays'
import { PRODUCT } from './product'
import css from './Shell.module.css'
import { Crashed } from './Crashed'
import { Notices, Strip } from './Strip'

/** Applies settings and the current light to the document. */
function useDocument(title: string) {
  const { language, textSize, highContrast } = useSettings()
  const reduced = useReducedMotion()
  const shown = useAssistant(selectShown)
  const tier = useTelemetry((s) => s.tier)
  useEffect(() => {
    const root = document.documentElement
    root.lang = language
    // No browser knows the words of Uzbek. All of them would be underlined as mistakes.
    root.setAttribute('spellcheck', String(language !== 'uz'))
    root.style.fontSize = `${textSize}%`
    root.dataset.contrast = highContrast ? 'high' : 'normal'
    root.dataset.motion = reduced ? 'reduced' : 'full'
    if (tier) root.dataset.tier = tier
    root.style.setProperty('--light', BEHAVIOURS[shown].light)
  }, [language, textSize, highContrast, reduced, tier, shown])
  useEffect(() => {
    document.title = title === PRODUCT.name ? title : `${title} · ${PRODUCT.name}`
  }, [title])
}

class SectionBoundary extends Component<{ fallback: ReactNode; children: ReactNode }, { failed: boolean }> {
  override state = { failed: false }
  static getDerivedStateFromError = () => ({ failed: true })
  override render() {
    return this.state.failed ? this.props.fallback : this.props.children
  }
}

/** A file dropped beside the page would otherwise replace it. */
function useDropGuard() {
  useEffect(() => {
    const guard = (e: DragEvent) => {
      if (e.defaultPrevented || !e.dataTransfer?.types.includes('Files')) return
      e.preventDefault()
      e.dataTransfer.dropEffect = 'none'
    }
    window.addEventListener('dragover', guard)
    window.addEventListener('drop', guard)
    return () => {
      window.removeEventListener('dragover', guard)
      window.removeEventListener('drop', guard)
    }
  }, [])
}

export function Shell() {
  const t = useT()
  const { pathname } = useLocation()
  const outlet = useOutlet()
  const reduced = useReducedMotion()
  const phone = useMediaQuery('(max-width: 760px)')
  const wide = useMediaQuery('(min-width: 1180px)')
  const talking = useTalk((s) => s.id !== null)
  const subject = useTalk((s) => s.conversation?.title)
  const section = sectionOf(pathname)
  // The start page and conversations are one place, so moving between them is not a change of page.
  const talk = pathname === '/' || isConversation(pathname)
  const conversing = talk && (talking || isConversation(pathname))
  const creating = useCreatorUntil() !== null
  useDocument(conversing ? (subject ?? t.nav.conversations) : section && !talk ? t.nav[section] : PRODUCT.name)
  useShortcuts()
  useDropGuard()
  useProposals()
  useRestarts()

  useEffect(() => {
    void connect()
    // In the meantime, a key may have been added in another window.
    const returned = () => void connect()
    window.addEventListener('focus', returned)
    const disconnect = startPresence()
    const silence = startTalking()
    return () => {
      window.removeEventListener('focus', returned)
      silence()
      disconnect()
    }
  }, [])

  // Move focus to the new section's heading, but not on first load. A conversation moves it to its field.
  const left = useRef({ pathname, section })
  useEffect(() => {
    const from = left.current
    left.current = { pathname, section }
    if (talk || from.pathname === pathname) return
    const heading = () => {
      // A link that is still there keeps the focus. One that is gone has left it nowhere.
      if (from.section === section && document.activeElement !== document.body) return
      // A new page starts at its top, unless the address names a part of it. The focus must not change that.
      document.querySelector<HTMLElement>('main h1')?.focus({ preventScroll: true })
    }
    const id = window.setTimeout(heading, 220)
    return () => window.clearTimeout(id)
  }, [pathname, section, talk])

  return (
    <MotionConfig reducedMotion={reduced ? 'always' : 'never'}>
      <a href="#content" className={css.skip}>
        {t.shell.skip}
      </a>
      <CoreStage view={section === 'spatial' || conversing ? 'beside' : talk ? 'home' : 'away'} reducedMotion={reduced} />
      <div className={css.shell} data-phone={phone} data-creator={creating || undefined}>
        {!phone && <Rail canExpand={wide} />}
        <Strip phone={phone} conversing={conversing} />
        <Notices start={talk && !conversing} />
        <TrialBar />
        <main id="content" tabIndex={-1} className={css.main}>
          <AnimatePresence mode="wait" initial={false}>
            <motion.div
              // Within a section, the page itself decides what changes.
              key={talk ? 'talk' : (section ?? pathname)}
              className={css.page}
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, transition: { duration: 0.1 } }}
              transition={{ duration: 0.32, ease: [0.2, 0, 0.1, 1] }}
            >
              <SectionBoundary fallback={<Crashed />}>{outlet}</SectionBoundary>
            </motion.div>
          </AnimatePresence>
        </main>
        {/* In a conversation the room belongs to the text. Its header leads back. */}
        {phone && !conversing && <TabBar />}
      </div>
      <Overlays />
      <HandLayer />
    </MotionConfig>
  )
}
