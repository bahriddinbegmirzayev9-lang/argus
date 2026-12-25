import { create } from 'zustand'
import { persist } from 'zustand/middleware'
import { api } from '../api/client'
import type { Area, Gesture, ReaderOptions, StillGesture } from '../hands/reader'
import { resource } from './resource'

/** What a gesture can do. Nothing here changes data, so a gesture that was misread does no harm. */
export const HAND_ACTIONS = ['none', 'commands', 'stop', 'listen', 'next', 'previous', 'back', 'home', 'camera_off'] as const
export type HandAction = (typeof HAND_ACTIONS)[number]

export const GESTURES = ['palm', 'fist', 'raise', 'swipe_left', 'swipe_right'] as const satisfies readonly Gesture[]

export interface HandSettings extends ReaderOptions {
  deviceId: string | null
  /** Whether the hand moves a pointer and presses things. Without it, only gestures count. */
  mouse: boolean
  /** Whether that is the real pointer, which works in every program. Otherwise the hand stays in this page. */
  everywhere: boolean
  /** How sure the model has to be that it sees a hand. */
  confidence: number
  /** Whether the face is followed as well, while the camera is on. */
  face: boolean
  /** In a spoken conversation, only what was said while looking at the screen counts. */
  onlyLooking: boolean
  actions: Record<Gesture, HandAction>
}

export const RANGES = {
  reach: [0.6, 2],
  calm: [0, 1],
  still: [0, 0.02],
  pinch: [0.2, 0.5],
  grab: [0.25, 0.7],
  dwell: [300, 1500],
  swipe: [0.12, 0.4],
  confidence: [0.3, 0.9],
} as const satisfies Partial<Record<keyof HandSettings, readonly [number, number]>>

export const USUAL_AREA: Area = { left: 0.22, top: 0.16, right: 0.78, bottom: 0.66 }

const usual = (): HandSettings => ({
  deviceId: null,
  mouse: true,
  everywhere: true,
  area: USUAL_AREA,
  reach: 1,
  calm: 0.6,
  still: 0.003,
  pinch: 0.32,
  grab: 0.45,
  dwell: 650,
  swipe: 0.2,
  confidence: 0.6,
  face: false,
  onlyLooking: false,
  actions: { palm: 'commands', fist: 'stop', raise: 'listen', swipe_left: 'next', swipe_right: 'previous' },
})

/** An area has to be large enough to aim in. */
export const isUsable = ({ left, top, right, bottom }: Area) =>
  [left, top, right, bottom].every(Number.isFinite) && right - left >= 0.12 && bottom - top >= 0.12 && right - left <= 2 && bottom - top <= 2

/** Stored data may be old or hand-edited, so each field is checked on its own. */
export function sanitizeHands(stored: unknown): HandSettings {
  const d = usual()
  if (typeof stored !== 'object' || stored === null) return d
  const s = stored as Partial<Record<keyof HandSettings, unknown>>
  const number = (name: keyof typeof RANGES) => {
    const value = s[name]
    const [least, most] = RANGES[name]
    return typeof value === 'number' && value >= least && value <= most ? value : d[name]
  }
  const actions = (typeof s.actions === 'object' && s.actions !== null ? s.actions : {}) as Partial<Record<Gesture, unknown>>
  const area = s.area as Area | null | undefined
  return {
    deviceId: typeof s.deviceId === 'string' ? s.deviceId : null,
    mouse: typeof s.mouse === 'boolean' ? s.mouse : d.mouse,
    everywhere: typeof s.everywhere === 'boolean' ? s.everywhere : d.everywhere,
    area: area && isUsable(area) ? { left: area.left, top: area.top, right: area.right, bottom: area.bottom } : d.area,
    reach: number('reach'),
    calm: number('calm'),
    still: number('still'),
    pinch: number('pinch'),
    grab: number('grab'),
    dwell: number('dwell'),
    swipe: number('swipe'),
    confidence: number('confidence'),
    face: s.face === true,
    onlyLooking: s.onlyLooking === true,
    actions: Object.fromEntries(
      GESTURES.map((gesture) => [gesture, HAND_ACTIONS.find((one) => one === actions[gesture]) ?? d.actions[gesture]]),
    ) as Record<Gesture, HandAction>,
  }
}

interface HandSettingsStore extends HandSettings {
  update: (values: Partial<HandSettings>) => void
  reset: () => void
}

export const useHandSettings = create<HandSettingsStore>()(
  persist(
    (set) => ({
      ...usual(),
      update: (values) => set(values),
      // The camera and the area belong to this place, not to somebody's taste.
      reset: () => set(({ deviceId, area }) => ({ ...usual(), deviceId, area })),
    }),
    {
      name: 'zehn.hands',
      version: 2,
      // How far two fingers are apart is measured in another way since then.
      migrate: (stored, version) => (version < 2 ? { ...(stored as object), pinch: undefined } : stored),
      merge: (stored, current) => ({ ...current, ...sanitizeHands(stored) }),
    },
  ),
)

/** Why hands cannot be followed. */
export type HandTrouble =
  | 'camera_denied'
  | 'camera_missing'
  | 'camera_busy'
  | 'camera_lost'
  | 'camera_unsupported'
  | 'model_missing'
  | 'hands_failed'

interface Hands {
  phase: 'off' | 'asking' | 'loading' | 'on'
  failed: HandTrouble | null
  /** How many are seen. This and what follows change a few times a second at most. */
  hands: number
  held: StillGesture | null
  /** The gesture that did something last, and when. */
  done: { gesture: Gesture; at: number } | null
  /** The user points at dots, and nothing on the page is pressed meanwhile. */
  calibrating: boolean
  /** Pictures a second, and how old a picture is once it is understood, in milliseconds. */
  speed: { pictures: number; delay: number } | null
  /** Whether it has turned out that this computer does not let the hand move its real pointer. */
  onlyHere: boolean
}

export const useHands = create<Hands>()(() => ({
  phase: 'off', failed: null, hands: 0, held: null, done: null, calibrating: false, speed: null, onlyHere: false,
}))

/** Whether a hand, once it is seen, moves the pointer of the whole computer. */
export const movesRealMouse = () => {
  const { mouse, everywhere } = useHandSettings.getState()
  return mouse && everywhere && !useHands.getState().onlyHere
}

/** The file that finds hands. It is only fetched when the user asks for it. */
export const handModel = resource(api.handModel)
