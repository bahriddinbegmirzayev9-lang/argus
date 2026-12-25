import { describeMicError } from '../audio/microphone'
import { logBinEdges, rmsToLevel } from '../audio/levels'
import { INITIAL, transition, useAssistant, type AssistantEvent, type Snapshot } from './assistant'
import { detectLanguage, sanitize } from './settings'

const run = (...events: AssistantEvent[]) =>
  events.reduce<Snapshot>((s, e) => {
    const next = transition(s, e)
    if (!next) throw new Error(`${e.type} refused in ${s.state}`)
    return next
  }, INITIAL)

describe('assistant state machine', () => {
  it('walks through a full task', () => {
    const s = run({ type: 'INPUT' }, { type: 'THINK' }, { type: 'PLAN' }, { type: 'EXECUTE' })
    expect(s).toMatchObject({ state: 'executing', progress: 0 })
    expect(transition(s, { type: 'PROGRESS', value: 4 })?.progress).toBe(1)
    expect(transition(s, { type: 'PROGRESS', value: NaN })).toBeNull()
    expect(transition(s, { type: 'FINISH' })).toEqual(INITIAL)
  })

  it('returns to the paused work, with its progress, once permission is granted', () => {
    const paused = run(
      { type: 'INPUT' },
      { type: 'EXECUTE' },
      { type: 'PROGRESS', value: 0.4 },
      { type: 'REQUEST_PERMISSION' },
    )
    expect(paused.state).toBe('awaiting_permission')
    expect(transition(paused, { type: 'GRANT' })).toMatchObject({ state: 'executing', progress: 0.4 })
    expect(transition(paused, { type: 'DENY' })).toEqual(INITIAL)
  })

  it('cannot leave a permission request by finishing or executing', () => {
    const asking = run({ type: 'REQUEST_PERMISSION' })
    expect(transition(asking, { type: 'FINISH' })).toBeNull()
    expect(transition(asking, { type: 'EXECUTE' })).toBeNull()
  })

  it('refuses events that make no sense', () => {
    expect(transition(INITIAL, { type: 'EXECUTE' })).toBeNull()
    expect(transition(INITIAL, { type: 'GRANT' })).toBeNull()
    expect(transition(INITIAL, { type: 'STOP' })).toBeNull()
  })

  it('can be stopped or fail from anywhere', () => {
    for (const s of [run({ type: 'LISTEN' }), run({ type: 'INPUT' }), run({ type: 'REQUEST_PERMISSION' })]) {
      expect(transition(s, { type: 'STOP' })).toEqual(INITIAL)
      expect(transition(s, { type: 'FAIL', detail: 'mic_failed' })).toMatchObject({
        state: 'error',
        detail: 'mic_failed',
      })
    }
  })

  it('logs real changes and lets them replace a preview', () => {
    useAssistant.getState().setPreview('thinking')
    expect(useAssistant.getState().log).toHaveLength(0)
    expect(useAssistant.getState().dispatch({ type: 'LISTEN' })).toBe(true)
    expect(useAssistant.getState()).toMatchObject({ state: 'listening', preview: null })
    expect(useAssistant.getState().log[0]).toMatchObject({ from: 'idle', to: 'listening' })
    useAssistant.getState().dispatch({ type: 'STOP' })
  })
})

describe('settings', () => {
  it('detects a supported language', () => {
    expect(detectLanguage(['uz-UZ', 'en'])).toBe('uz')
    expect(detectLanguage(['de', 'ru-RU'])).toBe('ru')
    expect(detectLanguage(['de'])).toBe('en')
  })

  it('repairs damaged stored values field by field', () => {
    const s = sanitize({ language: 'xx', quality: 'high', textSize: 9000, highContrast: 'yes' })
    expect(s).toMatchObject({ quality: 'high', textSize: 100, highContrast: false })
    expect(['en', 'uz', 'ru']).toContain(s.language)
    expect(sanitize(null).quality).toBe('auto')
  })
})

describe('audio', () => {
  it('maps loudness to 0..1', () => {
    expect(rmsToLevel(0)).toBe(0)
    expect(rmsToLevel(NaN)).toBe(0)
    expect(rmsToLevel(1)).toBe(1)
    expect(rmsToLevel(0.02)).toBeGreaterThan(0.3)
    expect(rmsToLevel(0.02)).toBeLessThan(0.7)
  })

  it('spaces spectrum bins upwards within range', () => {
    const edges = logBinEdges(48000, 1024)
    expect(edges).toHaveLength(33)
    for (let i = 1; i < edges.length; i++) expect(edges[i]!).toBeGreaterThanOrEqual(edges[i - 1]!)
    expect(edges.at(-1)!).toBeLessThanOrEqual(512)
  })

  it('explains microphone errors', () => {
    expect(describeMicError(new DOMException('', 'NotAllowedError'))).toBe('mic_denied')
    expect(describeMicError(new DOMException('', 'NotFoundError'))).toBe('mic_missing')
    expect(describeMicError('odd')).toBe('mic_failed')
  })
})
