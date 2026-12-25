import { stage } from '../core3d/stage'
import { useFace } from '../state/face'
import { createAttention, looksHere, type SeenFace } from './look'

/** The interface shows it this often. (ms) */
const TELL_MS = 250

/** What follows from the faces in each picture: whether somebody looks at the screen, and where the core turns. */
export function createNotice() {
  const attention = createAttention()
  let told = -Infinity
  return (faces: readonly SeenFace[], at: number) => {
    const nearest = faces.reduce<SeenFace | null>((best, one) => (best && best.size >= one.size ? best : one), null)
    const looking = attention(nearest !== null && looksHere(nearest), at)
    // The camera sees the user from the front, so what is left for it is right for them.
    stage.head = nearest && { x: 1 - 2 * nearest.at.x, y: 1 - 2 * nearest.at.y }
    const before = useFace.getState()
    if (at - told < TELL_MS && before.looking === looking && before.faces === faces.length) return
    told = at
    useFace.setState({ faces: faces.length, looking, gaze: nearest?.gaze ?? null, lookedAt: looking ? Date.now() : before.lookedAt })
  }
}

/** `broken` if faces could not be found any more, although the user wants it. */
export function forgetFaces(broken = false) {
  stage.head = null
  useFace.setState({ ...useFace.getInitialState(), broken })
}
