/**
 * Finds out from the loudness when somebody begins to speak and when they have finished. What is quiet in one room is
 * loud in another, so it learns how loud the room is. Whether it was really speech is decided by the server.
 */
export const PIECE_MS = 20
export const RATE = 16_000

/** How long a silence ends a turn. (ms) */
export const PAUSES = { short: 600, usual: 900, long: 1600 } as const
export type Pause = keyof typeof PAUSES

/** Quieter than this is never taken for speech. (dB below the loudest possible) */
const QUIETEST = -52
/** Speech is at least so much louder than the room when it begins, and while it goes on. */
const BEGINS = 11
const GOES_ON = 6
/** Of the last pieces, so many have to be loud. */
const LOUD = { of: 6, usual: 4 } as const
/** While Argus speaks, it has to be clearer that somebody else does. */
const LOUD_OVER = { of: 15, usual: 11 } as const
const OVER = 7
/** So long it only listens to how loud its own voice arrives. (Pieces) */
const OWN_FIRST = 25
/** What was said before it was noticed. */
const BEFORE_MS = 400
/** A click or a knock is shorter than this. */
const SHORTEST_MS = 240
/** The recogniser looks at 30 seconds at once. */
const LONGEST_MS = 27_000

export type Heard =
  /** Somebody has begun to speak. */
  | { type: 'began' }
  /** They speak long enough that it is no cough. */
  | { type: 'sure' }
  /** It was only a noise. */
  | { type: 'nothing' }
  /** What was said. If it is not over, the rest comes with the next one. */
  | { type: 'said'; sound: Int16Array<ArrayBuffer>; over: boolean }

export function loudness(piece: Int16Array): number {
  let sum = 0
  for (const v of piece) sum += v * v
  return sum === 0 ? -100 : Math.max(-100, 10 * Math.log10(sum / piece.length / 32768 ** 2))
}

export class Turns {
  private room = -60
  /** How loud Argus's own voice arrives here, although the browser takes most of it away. */
  private own = -100
  /** For how long it has spoken since this began, in pieces. */
  private spoken = 0
  private recent: { piece: Int16Array; db: number }[] = []
  /** The loudness of the last two seconds. */
  private lately: number[] = []
  private said: Int16Array[] | null = null
  private loud = 0
  private quiet = 0
  private sure = false

  constructor(private pause: number = PAUSES.usual) {}

  waitFor(pause: number) {
    this.pause = pause
  }

  get speaking() {
    return this.said !== null
  }

  /** The next 20 ms. `over` tells that Argus is speaking itself at this moment. */
  hear(piece: Int16Array, over = false): Heard | null {
    const db = loudness(piece)
    this.notice(db, over)
    if (this.said) return this.goOn(piece, db)
    this.recent.push({ piece, db })
    const past = this.recent.length > BEFORE_MS / PIECE_MS ? this.recent.shift() : undefined
    const least = Math.max(QUIETEST, this.room + BEGINS, over ? this.own + OVER : -100)
    const { of, usual } = over ? LOUD_OVER : LOUD
    const begins = this.recent.slice(-of).filter((one) => one.db > least).length >= usual
    if (over) {
      // At first it has to find out how loud its own voice is. Later it learns from what is a little in the past.
      // Otherwise it would take whoever interrupts for itself, before it has noticed them.
      this.learnOwn(++this.spoken < OWN_FIRST ? db : (past?.db ?? this.own))
      if (this.spoken < OWN_FIRST) return null
    } else {
      this.own -= 0.02
      this.learn(db)
    }
    if (!begins) return null
    this.said = this.recent.map((one) => one.piece)
    this.recent = []
    this.loud = usual
    this.quiet = 0
    this.sure = false
    return { type: 'began' }
  }

  private goOn(piece: Int16Array, db: number): Heard | null {
    const said = this.said!
    said.push(piece)
    if (db > Math.max(QUIETEST - 4, this.room + GOES_ON)) {
      this.loud++
      this.quiet = 0
    } else {
      this.quiet++
      this.learn(db)
    }
    if (this.quiet * PIECE_MS >= this.pause) {
      const enough = this.loud * PIECE_MS >= SHORTEST_MS
      // The silence at the end is only needed to know that it is over.
      const kept = said.slice(0, said.length - this.quiet + Math.ceil(200 / PIECE_MS))
      this.forget()
      return enough ? { type: 'said', sound: joined(kept), over: true } : { type: 'nothing' }
    }
    if (said.length * PIECE_MS >= LONGEST_MS) {
      const cut = quietest(said)
      this.said = said.slice(cut)
      return { type: 'said', sound: joined(said.slice(0, cut)), over: false }
    }
    if (!this.sure && this.loud * PIECE_MS >= SHORTEST_MS * 2) {
      this.sure = true
      return { type: 'sure' }
    }
    return null
  }

  private learn(db: number) {
    this.room = Math.max(-80, db < this.room ? this.room + (db - this.room) * 0.2 : this.room + Math.min(0.08, db - this.room))
  }

  /** It rises quickly and falls slowly, because a voice has pauses. */
  private learnOwn(db: number) {
    this.own = db > this.own ? this.own + (db - this.own) * 0.3 : this.own - 0.06
  }

  /** Speech has pauses, at least short ones. What goes on evenly, such as a fan, belongs to the room. */
  private notice(db: number, over: boolean) {
    if (over) return void (this.lately = [])
    this.lately.push(db)
    if (this.lately.length <= 2000 / PIECE_MS) return
    this.lately.shift()
    const least = Math.min(...this.lately)
    if (least > this.room + 3) this.room += (least - this.room) * 0.05
  }

  /** Whatever was being said does not count any more. */
  forget() {
    this.said = null
    this.recent = []
  }
}

/** Where to cut something long: at its quietest place in the last five seconds, so that no word is cut in two. */
function quietest(said: readonly Int16Array[]): number {
  let best = said.length
  let least = Infinity
  for (let i = said.length - 5000 / PIECE_MS; i < said.length - 10; i++) {
    const around = said.slice(i, i + 5).reduce((sum, piece) => sum + loudness(piece), 0)
    if (around < least) [least, best] = [around, i + 2]
  }
  return best
}

function joined(pieces: readonly Int16Array[]): Int16Array<ArrayBuffer> {
  const all = new Int16Array(pieces.reduce((sum, piece) => sum + piece.length, 0))
  let at = 0
  for (const piece of pieces) {
    all.set(piece, at)
    at += piece.length
  }
  return all
}
