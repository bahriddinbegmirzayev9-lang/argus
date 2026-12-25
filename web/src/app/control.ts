import { stopTestSound } from '../audio/testSound'
import { stopModels } from '../chat/activity'
import { stopHands } from '../hands/tracker'
import { useAssistant } from '../state/assistant'
import { stopSpeaking } from '../voice/speaker'
import { endVoice } from '../voice/talking'

/**
 * Halts everything the assistant is doing. New subsystems must register here.
 *
 * Without `library`, books and recordings are still read: that can take an hour, and a key pressed in passing
 * should not end it. Without `camera`, a hand that gave the sign can go on.
 */
export function stopEverything({ library = true, camera = true } = {}) {
  if (camera) stopHands()
  endVoice()
  stopSpeaking()
  stopTestSound()
  void stopModels(library)
  const { dispatch, setPreview } = useAssistant.getState()
  setPreview(null)
  dispatch({ type: 'STOP' })
}
