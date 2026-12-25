import type {
  Abilities, ActiveRun, Backup, BackupOverview, Body, Conversation, CreatorState, Layout, HandModel, Heard, JournalEntry, JournalPage, LearnedOverview, Memory, MemoryOverview,
  AgentTask, Message, ModelOverview, Note, NoteCount, Passage, PermissionOverview, Preview, Quiz, QuizItem, Rule, RunEvent, Source, Step, Topic,
  CodeChange, CodeOverview, DesktopState, DesktopWindow, Permissions, ProposalOverview, ServerStatus, Skill, SkillVersion, StepPage,
  TaskPage, VoiceInfo, VoiceState, Waiting, Work,
} from '../api/client'

/** A stand-in for the Argus server. For tests only: the application never uses it. */

let counter = 0
const newId = () => (++counter).toString(16).padStart(16, '0')

export const message = (values: Partial<Message>): Message => ({
  id: newId(),
  parent_id: null,
  role: 'user',
  content: '',
  reasoning: '',
  status: 'complete',
  error: null,
  finish: null,
  provider: null,
  model: null,
  thinking: null,
  tokens: null,
  reasoning_ms: null,
  omitted: 0,
  trimmed: false,
  created_at: 1_000,
  finished_at: 2_000,
  attachments: [],
  versions: [],
  recalled: null,
  learned: [],
  halted: null,
  absent: [],
  plan: [],
  steps: [],
  ...values,
})

export const answer = (values: Partial<Message>) =>
  message({ role: 'assistant', provider: 'fake', model: 'small', finish: 'stop', ...values })

/** Something that the assistant did, and that worked. */
export const stepOf = (values: Partial<Step> = {}): Step => ({
  id: newId(),
  tool: 'clock',
  status: 'done',
  effect: 'look',
  about: '',
  at: 0,
  reasons: [],
  decision: null,
  touched: [],
  checked: null,
  error: null,
  undo: null,
  preview: null,
  began_at: 1_000,
  ended_at: 2_000,
  ...values,
})

export const previewOf = (values: Partial<Preview> = {}): Preview => ({
  address: null,
  paths: [],
  lines: [],
  hidden: 0,
  code: null,
  program: null,
  picture: null,
  for_task: false,
  always: [],
  ...values,
})

/** What stands in the list of tasks for an answer that did more than writing. */
export const taskOf = (question: string, values: Partial<AgentTask> = {}): AgentTask => ({
  id: newId(),
  conversation: { id: newId(), title: 'A conversation' },
  question,
  model: 'fake/small',
  status: 'complete',
  phase: null,
  error: null,
  halted: null,
  plan: [],
  steps: 1,
  failed: 0,
  current: null,
  changes: [],
  checked: 0,
  confirmed: 0,
  began_at: 1_000,
  ended_at: 4_000,
  ...values,
})

export const waitingOf = (step: Step, title = 'A conversation'): Waiting => ({
  run_id: newId(),
  conversation: { id: newId(), title },
  model: 'fake/small',
  step,
})

/** What the assistant may do. The screen, programs and commands are off until the user turns them on. */
export const given = (values: Partial<Permissions> = {}): Permissions => ({
  acting: true,
  autonomy: 'free',
  web: true,
  screen: false,
  control: false,
  commands: false,
  tools: {},
  always: [],
  ...values,
})

export const windowOf = (program: string, values: Partial<DesktopWindow> = {}): DesktopWindow => ({
  id: 7,
  title: `${program} window`,
  program,
  active: false,
  hidden: false,
  care: 'usual',
  x: 100,
  y: 80,
  width: 600,
  height: 400,
  ...values,
})

/** The screen of a computer where everything that is needed is there. */
export const desktopWith = (values: Partial<DesktopState> = {}): DesktopState => ({
  kind: 'x11',
  desktop: 'KDE',
  locked: false,
  width: 1920,
  height: 1080,
  names: 'on',
  missing: [],
  windows: [],
  used_by: null,
  pace: 'usual',
  ...values,
})

/** As on the first day: it works alone and asks when it matters, in its own folder only. */
export const permissionsWith = (values: Partial<PermissionOverview> = {}): PermissionOverview => ({
  permissions: given(),
  tools: [
    { name: 'plan', effect: 'none', missing: null },
    { name: 'read_file', effect: 'look', missing: null },
    { name: 'delete_files', effect: 'delete', missing: null },
    { name: 'run_python', effect: 'run', missing: null },
    { name: 'search_web', effect: 'web', missing: null },
  ],
  folders: [{ path: '/home/someone/argus/data/work', label: 'zehn', access: 'change', local_only: false, own: true, present: true }],
  search: 'wikipedia',
  full: 'no',
  ...values,
})

export const statusWith = (values: Partial<ServerStatus> = {}): ServerStatus => ({
  name: 'Argus',
  version: '0.2.0',
  started_at: 1_000,
  database_bytes: 1024,
  file_bytes: 1024,
  conversations: 0,
  env_exposed: false,
  env_path: '/home/someone/argus/.env',
  trial: null,
  ...values,
})

export const codeWith = (values: Partial<CodeOverview> = {}): CodeOverview => ({
  missing: [],
  can_restart: true,
  trial: null,
  changes: [],
  versions: [],
  current: null,
  ...values,
})

export const changeWith = (values: Partial<CodeChange> = {}): CodeChange => ({
  id: 'c0de000000000001',
  wish: 'Show the date next to every conversation',
  status: 'open',
  conversation_id: 'aa00000000000001',
  working: false,
  files: [
    { path: 'web/src/features/conversations/Row.tsx', mark: 'f1', change: 'changed', part: 'interface', close: false, signs: [], added: 2, removed: 1 },
  ],
  mark: 'm1',
  checks: null,
  checking: null,
  on_trial: false,
  outdated: false,
  trouble: null,
  said: '',
  version: null,
  created_at: 1_000,
  updated_at: 2_000,
  ...values,
})

export const conversation = (messages: Message[], values: Partial<Conversation> = {}): Conversation => ({
  id: newId(),
  title: 'A conversation',
  title_by: 'auto',
  pinned: false,
  archived: false,
  group: null,
  created_at: 1_000,
  updated_at: 2_000,
  running: messages.at(-1)?.status === 'running',
  uses_memory: true,
  memories: 0,
  preview: '',
  messages,
  change_id: null,
  ...values,
})

export const memory = (text: string, values: Partial<Memory> = {}): Memory => ({
  id: newId(),
  text,
  category: 'person',
  importance: 'normal',
  status: 'active',
  local_only: false,
  cues: [],
  source: 'user',
  conversation: null,
  quote: null,
  replaces: null,
  corrected: null,
  former: 0,
  created_at: Date.now() - 86_400_000,
  updated_at: Date.now() - 86_400_000,
  expires_at: null,
  used_at: null,
  used_count: 0,
  ...values,
})

export const overview = (memories: Memory[], values: Partial<MemoryOverview> = {}): MemoryOverview => ({
  memories,
  conflicts: [],
  policy: { learn: 'ask', use: true, lifetime_days: null },
  working: false,
  ...values,
})

export const work = (values: Partial<Work> = {}): Work => ({
  task: 'read',
  state: 'done',
  stage: null,
  progress: null,
  error: null,
  detail: '',
  model: null,
  since: 1_000,
  ...values,
})

export const noteCount = (values: Partial<NoteCount> = {}): NoteCount => ({ draft: 0, approved: 0, paused: 0, outdated: 0, ...values })

/** Something in the library that was read, but not studied. */
export const sourceOf = (name: string, values: Partial<Source> = {}): Source => ({
  id: newId(),
  kind: 'document',
  name,
  author: null,
  address: null,
  version: null,
  media_type: 'text/plain',
  size: 2048,
  language: 'uz',
  pages: null,
  duration_ms: null,
  files: null,
  text_chars: 2000,
  kept_chars: 2000,
  passages: 3,
  studied: 0,
  pictures: 0,
  gaps: [],
  enabled: true,
  local_only: false,
  subject_id: null,
  original: true,
  sound: false,
  created_at: 1_000,
  read_at: 2_000,
  used_count: 0,
  notes: noteCount(),
  reading: work(),
  study: null,
  check: null,
  ...values,
})

const NOWHERE = { page: null, heading: null, path: null, line: null, start_ms: null, end_ms: null }

export const passage = (id: number, text: string, values: Partial<Passage> = {}): Passage => ({
  ...NOWHERE,
  id,
  text,
  origin: 'text',
  times: [],
  ...values,
})

export const note = (text: string, values: Partial<Note> = {}): Note => ({
  ...NOWHERE,
  id: newId(),
  topic_id: 'topic',
  source_id: null,
  passage_id: null,
  kind: 'fact',
  text,
  quote: null,
  status: 'approved',
  outdated: false,
  edited: false,
  local_only: false,
  agree: 0,
  created_at: 1_000,
  updated_at: 1_000,
  ...values,
})

/** One subject with these topics. */
export const learnedOf = (topics: Partial<Topic>[], values: Partial<LearnedOverview> = {}): LearnedOverview => ({
  subjects:
    topics.length === 0
      ? []
      : [
          {
            id: 'subject',
            name: 'Fizika',
            topics: topics.map((topic) => ({ id: newId(), subject_id: 'subject', name: 'Mavzu', notes: noteCount(), source_ids: [], ...topic })),
          },
        ],
  conflicts: [],
  uncompared: 0,
  ...values,
})

export const question = (text: string, values: Partial<QuizItem> = {}): QuizItem => ({
  id: newId(),
  kind: 'choice',
  question: text,
  options: ['100', '90', '80', '70'],
  answer: null,
  criteria: null,
  quote: null,
  source_id: null,
  place: null,
  passage_id: null,
  ...values,
})

export const quizOf = (name: string, questions: QuizItem[], values: Partial<Quiz> = {}): Quiz => ({
  id: newId(),
  name,
  source_id: null,
  topic_id: null,
  language: 'uz',
  model: 'Small',
  items: questions.length,
  created_at: 1_000,
  user: null,
  zehn: null,
  questions,
  attempts: [],
  ...values,
})

export const rule = (text: string, values: Partial<Rule> = {}): Rule => ({
  id: newId(),
  text,
  enabled: true,
  created_at: 1_000,
  updated_at: 1_000,
  ...values,
})

export const creatorState = (values: Partial<CreatorState> = {}): CreatorState => ({
  until: null,
  locked: false,
  character: { tone: 'natural', length: 'fitting', language: 'same', address: '', manner: 'fitting', instructions: '' },
  rules: [],
  ...values,
})

/** A guide that has passed its only test. */
export const skillVersion = (values: Partial<SkillVersion> = {}): SkillVersion => ({
  number: 1,
  name: 'Weekly report',
  purpose: 'When a report about the week is wanted',
  guide: 'Three parts: done, open, risks.',
  program: null,
  inputs: [],
  tests: [{ given: 'Write up my week', expect: 'It has three parts' }],
  local_only: false,
  makes_files: false,
  author: 'creator',
  reason: '',
  conversation: null,
  influenced: false,
  made_at: 1_000,
  tested_at: 2_000,
  results: [{ passed: true, got: 'Done, open, risks', why: 'All three are there', model: 'Small', took_ms: 900 }],
  passed: true,
  was_on: false,
  needs: [],
  missing: [],
  ...values,
})

/** The newest version first, as the server gives them. */
export const skillOf = (versions: SkillVersion[], values: Partial<Skill> = {}): Skill => ({
  id: newId(),
  active: null,
  versions,
  used: 0,
  failed: 0,
  last_used_at: null,
  ...values,
})

export const entry = (action: JournalEntry['action'], values: Partial<JournalEntry> = {}): JournalEntry => ({
  id: newId(),
  at: Date.now(),
  actor: 'creator',
  action,
  subject: null,
  details: [],
  command: null,
  undoable: false,
  undone: false,
  ...values,
})

export const backup = (values: Partial<Backup> = {}): Backup => ({
  id: newId(),
  made_at: 1_766_000_000_000,
  reason: 'daily',
  bytes: 4096,
  conversations: 3,
  memories: 5,
  sources: 2,
  ...values,
})

export const backupsWith = (...backups: Backup[]): BackupOverview => ({
  backups,
  policy: { daily: true },
  kept: 7,
  folder: '/home/someone/argus/data/backups',
})

export const MODELS: ModelOverview = {
  usual: 'fake/small',
  providers: [
    {
      id: 'fake',
      label: 'Fake',
      error: null,
      detail: '',
      models: [
        {
          id: 'fake/small', provider: 'fake', label: 'Small', origin: 'small', context: 8000, thinking: ['off', 'on'],
          default_thinking: 'off', vision: false, tools: true, local: true, size: null, exceeds_memory: false,
        },
        {
          id: 'fake/seeing', provider: 'fake', label: 'Seeing', origin: 'seeing', context: 8000, thinking: ['off'],
          default_thinking: 'off', vision: true, tools: true, local: false, size: null, exceeds_memory: false,
        },
      ],
    },
  ],
}

/** A computer that has everything but a model for finding by meaning, which it could fetch. */
export const abilitiesWith = (values: Partial<Abilities> = {}): Abilities => ({
  apart: true,
  media: true,
  scans: true,
  videos: true,
  speech: [
    { id: 'uz-small', label: 'Whisper small, Uzbek', languages: ['uz'], size: 970_000_000 },
    { id: 'uz-medium', label: 'Whisper medium, Uzbek', languages: ['uz'], size: 1_532_000_000 },
    { id: 'small', label: 'Whisper small', languages: ['ru', 'en'], size: 486_000_000 },
  ],
  speech_policy: { uz: null, ru: null, en: null },
  speech_now: { uz: 'uz-small', ru: 'small', en: 'small' },
  sight: ['fake/seeing'],
  meaning: { id: 'embeddinggemma:300m', origin: 'ollama.com', size: 621_875_501, installed: false },
  meant: 0,
  passages: 1200,
  installation: null,
  ...values,
})

export const voiceOf = (id: string, language: VoiceInfo['language'], values: Partial<VoiceInfo> = {}): VoiceInfo => ({
  id, language, name: null, sounds: 'man', natural: false, installed: true, size: null, source: null, license: null, installation: null, ...values,
})

/** A computer that understands two languages, and has a simple voice for each of them. */
export const voiceWith = (values: Partial<VoiceState> = {}): VoiceState => ({
  apart: true,
  hears: { uz: 'uz-small', ru: null, en: 'small' },
  voices: [voiceOf('simple/en-us', 'en'), voiceOf('simple/uz', 'uz')],
  ...values,
})

/** The open connections of one running answer. */
export class RunStream {
  private readonly followers = new Set<ReadableStreamDefaultController<Uint8Array>>()
  /** How often a page connected. */
  connections = 0
  first: RunEvent | null = null

  connect(): Response {
    this.connections++
    let mine: ReadableStreamDefaultController<Uint8Array>
    const body = new ReadableStream<Uint8Array>({
      start: (controller) => {
        mine = controller
        this.followers.add(controller)
        if (this.first) controller.enqueue(line(this.first))
      },
      cancel: () => void this.followers.delete(mine),
    })
    return new Response(body)
  }

  get open() {
    return this.followers.size
  }

  send(event: RunEvent) {
    this.followers.forEach((follower) => follower.enqueue(line(event)))
  }

  /** The empty line that shows that the connection is alive. */
  signOfLife() {
    this.followers.forEach((follower) => follower.enqueue(new TextEncoder().encode('\n')))
  }

  /** Cuts the text at an awkward place, as a network does. */
  sendInPieces(event: RunEvent) {
    const bytes = line(event)
    for (let i = 0; i < bytes.length; i += 5) this.followers.forEach((f) => f.enqueue(bytes.slice(i, i + 5)))
  }

  close() {
    this.followers.forEach((follower) => follower.close())
    this.followers.clear()
  }

  breakOff() {
    this.followers.forEach((follower) => follower.error(new TypeError('network error')))
    this.followers.clear()
  }
}

const line = (event: RunEvent) => new TextEncoder().encode(`${JSON.stringify(event)}\n`)

export const json = (value: unknown, status = 200) =>
  new Response(value === undefined ? null : JSON.stringify(value), { status })
export const failure = (code: string, status = 400) => json({ error: { code, detail: '' } }, status)

type Handler = (request: { path: string; body: unknown; init: RequestInit }) => Response | Promise<Response>

/** Replaces `fetch`. Handlers are found by method and by the start of the path. */
export function fakeServer(handlers: Record<string, Handler> = {}) {
  const calls: { method: string; path: string; body: unknown; headers: Record<string, string> }[] = []
  const all: Record<string, Handler> = {
    'GET models': () => json(MODELS),
    'GET runs': () => json([] satisfies ActiveRun[]),
    'GET conversations': () => json({ conversations: [], next: null }),
    'GET groups': () => json([]),
    'GET usage': () => json({ since: 0, models: [], failures: [] }),
    'GET memories': () => json(overview([])),
    'GET abilities': () => json(abilitiesWith()),
    'GET sources': () => json([]),
    'GET learned': () => json(learnedOf([])),
    'GET notes': () => json([]),
    'GET quizzes': () => json([]),
    'GET work': () => json([]),
    'GET creator': () => json(creatorState()),
    'GET journal': () => json({ entries: [], next: null } satisfies JournalPage),
    'GET backups': () => json(backupsWith()),
    'GET permissions': () => json(permissionsWith()),
    'GET waiting': () => json([] satisfies Waiting[]),
    'GET desktop/programs': () => json([]),
    'GET desktop': () => json(desktopWith()),
    'GET faces/model/file': () => json({ error: { code: 'not_found', detail: '' } }, 404),
    'GET faces/model': () => json({ name: 'face_landmarker.task', source: 'storage.googleapis.com', size: 3_758_596, installed: false } satisfies HandModel),
    'GET hands/model/file': () => json({ error: { code: 'not_found', detail: '' } }, 404),
    'GET hands/model': () => json({ name: 'hand_landmarker.task', source: 'storage.googleapis.com', size: 7_819_105, installed: false } satisfies HandModel),
    'GET voice': () => json(voiceWith()),
    'POST voice/hear': () => json({ text: '', language: null, ms: 1 } satisfies Heard),
    'GET layouts': () => json([] satisfies Layout[]),
    'GET bodies': () => json([] satisfies Body[]),
    'GET skills': () => json([] satisfies Skill[]),
    'GET proposals': () => json({ observations: [], proposals: [] } satisfies ProposalOverview),
    'GET code': () => json(codeWith()),
    'GET status': () => json(statusWith()),
    'GET steps': () => json({ steps: [], next: null } satisfies StepPage),
    'GET tasks': () => json({ tasks: [], next: null } satisfies TaskPage),
    ...handlers,
  }
  vi.stubGlobal('fetch', async (url: string, init: RequestInit = {}) => {
    const method = init.method ?? 'GET'
    const path = url.replace('/api/', '')
    const body = typeof init.body === 'string' ? (JSON.parse(init.body) as unknown) : init.body
    calls.push({ method, path, body, headers: (init.headers ?? {}) as Record<string, string> })
    const key = Object.keys(all)
      .filter((k) => `${method} ${path}`.startsWith(k))
      .sort((a, b) => b.length - a.length)[0]
    if (!key) return failure('not_found', 404)
    const response = await all[key]!({ path, body, init })
    if (init.signal?.aborted) throw new DOMException('aborted', 'AbortError')
    // As a browser does: leaving ends the reading.
    if (init.signal && response.body) {
      const { signal } = init
      const reader = response.body.getReader()
      const stream = new ReadableStream<Uint8Array>({
        start: (controller) =>
          signal.addEventListener('abort', () => {
            void reader.cancel().catch(() => undefined)
            controller.error(new DOMException('aborted', 'AbortError'))
          }),
        pull: async (controller) => {
          const { done, value } = await reader.read()
          if (signal.aborted) return
          if (done) controller.close()
          else controller.enqueue(value)
        },
        cancel: () => reader.cancel(),
      })
      return new Response(stream, { status: response.status })
    }
    return response
  })
  return { calls, on: (key: string, handler: Handler) => void (all[key] = handler) }
}
