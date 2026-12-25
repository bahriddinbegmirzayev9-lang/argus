import type { components } from './schema'

type Schemas = components['schemas']
export type Abilities = Schemas['Abilities']
export type ActiveRun = Schemas['ActiveRun']
export type ActiveWork = Schemas['ActiveWork']
export type AgentTask = Schemas['AgentTask']
export type Attachment = Schemas['Attachment']
export type Autonomy = Schemas['Autonomy']
export type Backup = Schemas['Backup']
export type BackupOverview = Schemas['BackupOverview']
export type BackupPolicy = Schemas['BackupPolicy']
export type Category = Schemas['Category']
export type Character = Schemas['Character']
export type CheckResult = Schemas['CheckResult']
export type CommandPlan = Schemas['CommandPlan']
export type ConflictChoice = Schemas['ConflictChoice']
export type ConflictSearch = Schemas['ConflictSearch']
export type Conversation = Schemas['Conversation']
export type ConversationChange = Schemas['ConversationChange']
export type ConversationPage = Schemas['ConversationPage']
export type CreatorState = Schemas['CreatorState']
export type FolderAccess = Schemas['FolderAccess']
export type FolderChange = Schemas['FolderChange']
export type FolderChoice = Schemas['FolderChoice']
export type FormerMemory = Schemas['FormerMemory']
export type Fragment = Schemas['Fragment']
export type Gap = Schemas['Gap']
export type GivenNote = Schemas['GivenNote']
export type GivenPage = Schemas['GivenPage']
export type HandModel = Schemas['HandModel']
export type HandMove = Schemas['HandMove']
export type HandMouse = Schemas['HandMouse']
export type LiveState = Schemas['LiveState']
export type HandMoves = Schemas['HandMoves']
export type Heard = Schemas['Heard']
export type Layout = Schemas['Layout']
export type LayoutText = Schemas['LayoutText']
export type SpaceItem = LayoutText['items'][number]
export type Body = Schemas['Body']
export type DesktopState = Schemas['DesktopState']
export type DesktopWindow = Schemas['DesktopWindow']
export type DesktopProgram = Schemas['DesktopProgram']
export type DesktopView = Schemas['DesktopView']
export type GivenPassage = Schemas['GivenPassage']
export type GroupCount = Schemas['GroupCount']
export type Importance = Schemas['Importance']
export type ImportPreview = Schemas['ImportPreview']
export type JournalEntry = Schemas['JournalEntry']
export type JournalPage = Schemas['JournalPage']
export type Judged = Schemas['Judged']
export type LearnedOverview = Schemas['LearnedOverview']
export type LibrarySearch = Schemas['LibrarySearch']
export type NoteHit = Schemas['NoteHit']
export type Memory = Schemas['Memory']
export type MemoryChange = Schemas['MemoryChange']
export type MemoryConflict = Schemas['MemoryConflict']
export type MemoryOverview = Schemas['MemoryOverview']
export type MemoryPolicy = Schemas['MemoryPolicy']
export type Message = Schemas['Message']
export type ModelInfo = Schemas['ModelInfo']
export type ModelOverview = Schemas['ModelOverview']
export type NewFolder = Schemas['NewFolder']
export type NewMemory = Schemas['NewMemory']
export type NewMessage = Schemas['NewMessage']
export type NewNote = Schemas['NewNote']
export type NewQuiz = Schemas['NewQuiz']
export type Note = Schemas['Note']
export type NoteChange = Schemas['NoteChange']
export type NoteConflict = Schemas['NoteConflict']
export type NoteCount = Schemas['NoteCount']
export type NoteDecision = Schemas['NoteDecision']
export type NoteKind = Schemas['NoteKind']
export type OpenFolder = Schemas['OpenFolder']
export type OwnLanguage = Schemas['OwnLanguage']
export type Passage = Schemas['Passage']
export type PastStep = Schemas['PastStep']
export type ChangedFile = Schemas['ChangedFile']
export type CodeChange = Schemas['CodeChange']
export type CodeCheck = Schemas['CodeCheck']
export type CodeOverview = Schemas['CodeOverview']
export type CodeTrial = Schemas['CodeTrialOverview']
export type CodeVersion = Schemas['CodeVersion']
export type DiffLine = Schemas['DiffLine']
export type FileDifference = Schemas['FileDifference']
export type Observation = Schemas['Observation']
export type Proposal = Schemas['Proposal']
export type ProposalOverview = Schemas['ProposalOverview']
export type PermissionOverview = Schemas['PermissionOverview']
export type Permissions = Schemas['Permissions']
export type Always = Schemas['Always']
export type Phase = Schemas['Phase']
export type Picture = Schemas['Picture']
export type Place = Schemas['Place']
export type PlanItem = Schemas['PlanItem']
export type PlannedChange = Schemas['PlannedChange']
export type Preview = Schemas['Preview']
export type ProviderCheck = Schemas['ProviderCheck']
export type ProviderInfo = Schemas['ProviderInfo']
export type Quiz = Schemas['Quiz']
export type QuizAnswer = Schemas['QuizAnswer']
export type QuizAttempt = Schemas['QuizAttempt']
export type QuizItem = Schemas['QuizItem']
export type QuizKind = Schemas['QuizKind']
export type QuizSummary = Schemas['QuizSummary']
export type ReadingWishes = Schemas['ReadingWishes']
export type Recalled = Schemas['Recalled']
export type Rule = Schemas['Rule']
export type RuleChange = Schemas['RuleChange']
export type RunEvent = Schemas['RunEvent']
export type SearchResult = Schemas['SearchResult']
export type ServerStatus = Schemas['ServerStatus']
export type Source = Schemas['Source']
export type Skill = Schemas['Skill']
export type SkillDifference = Schemas['SkillDifference']
export type SkillInput = Schemas['SkillInput']
export type SkillText = Schemas['SkillText']
export type SkillVersion = Schemas['SkillVersion']
export type SourceChange = Schemas['SourceChange']
export type SourceHits = Schemas['SourceHits']
export type SourceKind = Schemas['SourceKind']
export type SourceText = Schemas['SourceText']
export type SpeechPolicy = Schemas['SpeechPolicy']
export type Step = Schemas['Step']
export type StepDecision = Schemas['StepDecision']
export type StepDetails = Schemas['StepDetails']
export type StepPage = Schemas['StepPage']
export type StudyWishes = Schemas['StudyWishes']
export type Subject = Schemas['Subject']
export type Summary = Schemas['ConversationSummary']
export type TaskPage = Schemas['TaskPage']
export type Thinking = Schemas['Thinking']
export type ToolInfo = Schemas['ToolInfo']
export type ToolName = Schemas['ToolName']
export type ToolSetting = Schemas['ToolSetting']
export type Topic = Schemas['Topic']
export type VoiceInfo = Schemas['VoiceInfo']
export type VoiceState = Schemas['VoiceState']
export type TopicChange = Schemas['TopicChange']
export type Trial = Schemas['Trial']
export type Usage = Schemas['UsageOverview']
export type Verdict = Schemas['Verdict']
export type Touched = Schemas['Touched']
export type Waiting = Schemas['Waiting']
export type Work = Schemas['Work']

/** The server's codes, and one of our own for when it does not answer at all. */
export type ErrorCode = Schemas['ErrorCode'] | 'offline'

export class ApiError extends Error {
  readonly code: ErrorCode
  readonly detail: string
  constructor(code: ErrorCode, detail = '') {
    super(detail ? `${code}: ${detail}` : code)
    this.code = code
    this.detail = detail
  }
}

/** Any failure as a code that can be shown. */
export const codeOf = (error: unknown): ErrorCode => (error instanceof ApiError ? error.code : 'internal')

async function readFailure(response: Response): Promise<ApiError> {
  try {
    const { error } = (await response.json()) as Schemas['ErrorAnswer']
    return new ApiError(error.code, error.detail)
  } catch {
    // In development, Vite answers for the server while it is not running, but not in our format.
    return new ApiError(response.status >= 500 ? 'offline' : 'internal', `HTTP ${response.status}`)
  }
}

/** Proves that this page is in Creator Mode. It is kept nowhere else, so reloading the page ends the mode. */
let creatorToken: string | null = null
export const setCreatorToken = (token: string | null) => void (creatorToken = token)

async function call(path: string, init: RequestInit = {}): Promise<Response> {
  let response: Response
  try {
    // The first header proves that the request comes from this page: other sites cannot send it.
    const proof = { 'x-argus': '1', ...(creatorToken && { 'x-argus-creator': creatorToken }) }
    response = await fetch(`/api/${path}`, { ...init, headers: { ...proof, ...init.headers } })
  } catch (error) {
    if (init.signal?.aborted) throw error
    throw new ApiError('offline')
  }
  if (!response.ok) throw await readFailure(response)
  return response
}

const get = async <T>(path: string, signal?: AbortSignal) => (await (await call(path, { signal })).json()) as T

async function change<T>(method: 'POST' | 'PUT' | 'PATCH' | 'DELETE', path: string, body?: unknown): Promise<T> {
  const json = body === undefined ? {} : { body: JSON.stringify(body), headers: { 'content-type': 'application/json' } }
  const response = await call(path, { method, ...json })
  return (response.status === 204 ? undefined : await response.json()) as T
}

/** Sends a file as it is. Its name goes into a header, where only plain letters are allowed. */
async function upload<T>(method: 'POST' | 'PUT', path: string, file: File, signal?: AbortSignal): Promise<T> {
  const headers = { 'content-type': 'application/octet-stream', 'x-file-name': encodeURIComponent(file.name) }
  return (await (await call(path, { method, body: file, headers, signal })).json()) as T
}

const query = (values: Record<string, string | boolean | null | undefined>) => {
  const given = Object.entries(values).filter(([, v]) => v !== undefined && v !== null && v !== false)
  return given.length ? `?${new URLSearchParams(given.map(([k, v]) => [k, String(v)]))}` : ''
}

/** Wishes are said in full: "no" is not the same as nothing said. */
const wishesQuery = (wishes: ReadingWishes) =>
  `?${new URLSearchParams(Object.entries(wishes).flatMap(([k, v]) => (v == null ? [] : [[k, String(v)]])))}`

export const api = {
  voice: () => get<VoiceState>('voice'),
  /** Samples of 16 bits, 16,000 a second. Without any, the server only gets ready. */
  hear: async (sound: Int16Array<ArrayBuffer>, language: string | null, signal?: AbortSignal) => {
    const headers = { 'content-type': 'application/octet-stream' }
    const answer = await call(`voice/hear${query({ language })}`, { method: 'POST', body: sound, headers, signal })
    return (await answer.json()) as Heard
  },
  say: async (wanted: Schemas['Say'], signal?: AbortSignal) => {
    const headers = { 'content-type': 'application/json' }
    return (await call('voice/say', { method: 'POST', body: JSON.stringify(wanted), headers, signal })).arrayBuffer()
  },
  /** By the last part of its id. It comes in the background, and how far it is stands with the voice. */
  installVoice: (name: string) => change<VoiceState>('POST', `voice/natural/${name}`),
  removeVoice: (name: string) => change<VoiceState>('DELETE', `voice/natural/${name}`),
  conversations: (filter: { archived?: boolean; group?: string | null; after?: string | null } = {}) =>
    get<ConversationPage>(`conversations${query(filter)}`),
  groups: () => get<GroupCount[]>('groups'),
  conversation: (id: string, signal?: AbortSignal) => get<Conversation>(`conversations/${id}`, signal),
  change: (id: string, wanted: ConversationChange) => change<Summary>('PATCH', `conversations/${id}`, wanted),
  /** With `forget`, what was remembered from it is deleted too. */
  remove: (id: string, forget = false) => change<undefined>('DELETE', `conversations/${id}${query({ forget })}`),
  showVersion: (id: string, message_id: string) =>
    change<Conversation>('POST', `conversations/${id}/version`, { message_id }),
  search: (q: string, signal?: AbortSignal) => get<SearchResult[]>(`search${query({ q })}`, signal),

  send: (message: NewMessage) => change<Conversation>('POST', 'messages', message),
  again: (id: string, choice: Pick<NewMessage, 'model' | 'thinking'>) =>
    change<Conversation>('POST', `messages/${id}/again`, choice),

  /** The file that finds hands in the camera's pictures. The pictures never leave the page. */
  handModel: (): Promise<HandModel> => get<HandModel>('hands/model'),
  installHandModel: () => change<HandModel>('POST', 'hands/model'),
  removeHandModel: () => change<HandModel>('DELETE', 'hands/model'),
  handModelFile: async () => (await call('hands/model/file')).arrayBuffer(),
  faceModel: (): Promise<HandModel> => get<HandModel>('faces/model'),
  installFaceModel: () => change<HandModel>('POST', 'faces/model'),
  removeFaceModel: () => change<HandModel>('DELETE', 'faces/model'),
  faceModelFile: async () => (await call('faces/model/file')).arrayBuffer(),

  /** The windows and programs of this computer. */
  desktop: () => get<DesktopState>('desktop'),
  /** Lets programs say what their buttons are called. The desktop remembers it. */
  turnNamesOn: () => change<undefined>('POST', 'desktop/names'),
  setPace: (pace: DesktopState['pace']) => change<undefined>('PUT', 'desktop/pace', { pace }),
  programs: () => get<DesktopProgram[]>('desktop/programs'),
  openProgram: (id: string) => change<undefined>('POST', `desktop/programs/${encodeURIComponent(id)}/open`),
  /** What the user's hand does goes to the real mouse. `on` is false once the user has clicked on the sign. */
  /** Lets Argus watch the screen for as long as this goes on. It ends with `signal`, or when the server ends it. */
  watchScreen: async (
    language: Schemas['LiveWish']['language'],
    signal: AbortSignal,
    onState: (state: LiveState) => void,
  ) => {
    const response = await call('desktop/live', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ language }),
      signal,
    })
    for await (const line of readLines(response.body!)) if (line) onState(JSON.parse(line) as LiveState)
  },
  moveMouse: (language: Schemas['HandMoves']['language'], moves: HandMove[]) => change<HandMouse>('POST', 'desktop/hand', { language, moves }),
  letMouseGo: () => change<undefined>('DELETE', 'desktop/hand'),
  useWindow: (id: number, deed: Schemas['WindowDeed']['do']) => change<undefined>('POST', `desktop/windows/${id}`, { do: deed }),
  /** What a model would be given that may look at this window, or at the whole screen. */
  look: (window: number | null) => change<DesktopView>('POST', 'desktop/look', { window }),
  /** What a step would send, or where it would click. Only while the user decides about it. */
  stepPictureUrl: (id: string, mark: string) => `/api/steps/${id}/picture?${mark}`,

  /** Arrangements of the spatial workspace, and three-dimensional objects for it. */
  layouts: () => get<Layout[]>('layouts'),
  addLayout: (text: LayoutText) => change<Layout>('POST', 'layouts', text),
  changeLayout: (id: string, text: LayoutText) => change<Layout>('PUT', `layouts/${id}`, text),
  removeLayout: (id: string) => change<undefined>('DELETE', `layouts/${id}`),
  bodies: () => get<Body[]>('bodies'),
  addBody: (file: File) => upload<Body>('POST', 'bodies', file),
  removeBody: (id: string) => change<undefined>('DELETE', `bodies/${id}`),
  bodyFile: async (id: string, signal?: AbortSignal) => (await call(`bodies/${id}/file`, { signal })).arrayBuffer(),

  runs: () => get<ActiveRun[]>('runs'),
  stop: (id: string) => change<boolean>('POST', `runs/${id}/stop`),
  /** Without the library, reading and studying go on. */
  stopAll: (library: boolean) => change<number>('POST', `stop?library=${library}`),

  /** After the step that goes on. False if the answer was already finished. */
  pause: (id: string) => change<boolean>('POST', `runs/${id}/pause`),
  resume: (id: string) => change<boolean>('POST', `runs/${id}/resume`),
  /** Something that the assistant is to know while it works. */
  tell: (id: string, text: string) => change<Step>('POST', `runs/${id}/tell`, { text }),
  waiting: () => get<Waiting[]>('waiting'),
  decide: (stepId: string, decision: StepDecision) => change<undefined>('POST', `steps/${stepId}/decide`, decision),
  steps: (everything: boolean, before: string | null = null) => get<StepPage>(`steps${query({ everything, before })}`),
  step: (id: string, signal?: AbortSignal) => get<StepDetails>(`steps/${id}`, signal),
  undoStep: (id: string) => change<Step>('POST', `steps/${id}/undo`),
  /** Everything that an answer has changed, the latest first. */
  undoTask: (id: string) => change<Step[]>('POST', `tasks/${id}/undo`),
  stepFileUrl: (id: string, number: number) => `/api/steps/${id}/file?number=${number}`,
  tasks: (before: string | null = null) => get<TaskPage>(`tasks${query({ before })}`),

  proposals: () => get<ProposalOverview>('proposals'),
  propose: (observation: string, model: string | null, language: Schemas['ProposalRequest']['language']) =>
    change<Proposal>('POST', 'proposals', { observation, model, language }),
  /** It is as it should be, so nothing is proposed. */
  settle: (observation: string) => change<undefined>('POST', 'proposals/settle', { observation }),
  acceptProposal: (id: string, text: string) => change<Proposal>('POST', `proposals/${id}/accept`, { text }),
  declineProposal: (id: string) => change<undefined>('POST', `proposals/${id}/decline`),

  /** The program itself: what is being changed in it, and its versions. */
  code: () => get<CodeOverview>('code'),
  /** Makes a copy, and a conversation in which the assistant changes it. */
  beginChange: (wish: string, model: string | null) => change<Conversation>('POST', 'code', { wish, model }),
  fileDifference: (id: string, path: string, signal?: AbortSignal) =>
    get<FileDifference>(`code/${id}/file${query({ path })}`, signal),
  checkChange: (id: string) => change<CodeChange>('POST', `code/${id}/check`),
  refreshChange: (id: string) => change<CodeChange>('POST', `code/${id}/refresh`),
  /** Only what was seen: `mark` stands for exactly these files. */
  installChange: (id: string, mark: string) => change<undefined>('POST', `code/${id}/install`, { mark }),
  dropChange: (id: string) => change<undefined>('DELETE', `code/${id}`),
  goBackTo: (version: number) => change<undefined>('POST', `code/versions/${version}`),
  keepVersion: () => change<undefined>('POST', 'code/keep'),
  rejectVersion: () => change<undefined>('POST', 'code/reject'),

  skills: () => get<Skill[]>('skills'),
  addSkill: (text: SkillText) => change<Skill>('POST', 'skills', text),
  /** A new version. The one in use stays in use. */
  changeSkill: (id: string, text: SkillText) => change<Skill>('PUT', `skills/${id}`, text),
  testSkill: (id: string, number: number, model: string | null) =>
    change<Skill>('POST', `skills/${id}/versions/${number}/test`, { model }),
  /** Only the version that was seen: a draft may have been written anew since. */
  turnSkillOn: (id: string, { number, made_at }: Pick<SkillVersion, 'number' | 'made_at'>) =>
    change<Skill>('POST', `skills/${id}/on`, { number, made_at }),
  turnSkillOff: (id: string) => change<Skill>('POST', `skills/${id}/off`),
  /** Null if nothing is left of the skill. */
  dropDraft: (id: string) => change<Skill | null>('DELETE', `skills/${id}/draft`),
  removeSkill: (id: string) => change<undefined>('DELETE', `skills/${id}`),
  skillChanges: (id: string, number: number, since: number, signal?: AbortSignal) =>
    get<SkillDifference[]>(`skills/${id}/versions/${number}/changes?since=${since}`, signal),
  skillUses: (id: string, before: string | null = null, signal?: AbortSignal) =>
    get<StepPage>(`skills/${id}/uses${query({ before })}`, signal),

  permissions: () => get<PermissionOverview>('permissions'),
  setPermissions: (wanted: Permissions) => change<PermissionOverview>('PUT', 'permissions', wanted),
  giveFullControl: () => change<PermissionOverview>('POST', 'permissions/full'),
  takeFullControlBack: () => change<PermissionOverview>('DELETE', 'permissions/full'),
  chooseFolder: (path: string | null, signal?: AbortSignal) => get<FolderChoice>(`folders/choose${query({ path })}`, signal),
  openFolder: (folder: NewFolder) => change<PermissionOverview>('POST', 'folders', folder),
  changeFolder: (path: string, wanted: FolderChange) => change<PermissionOverview>('PATCH', `folders${query({ path })}`, wanted),
  closeFolder: (path: string) => change<PermissionOverview>('DELETE', `folders${query({ path })}`),

  addFile: (file: File, signal?: AbortSignal) => upload<Attachment>('POST', 'files', file, signal),
  removeFile: (id: string) => change<undefined>('DELETE', `files/${id}`),
  fileUrl: (id: string) => `/api/files/${id}`,
  fileText: async (id: string, signal?: AbortSignal) => (await call(`files/${id}`, { signal })).text(),

  memories: () => get<MemoryOverview>('memories'),
  addMemory: (memory: NewMemory) => change<Memory>('POST', 'memories', memory),
  changeMemory: (id: string, wanted: MemoryChange) => change<Memory>('PATCH', `memories/${id}`, wanted),
  removeMemory: (id: string) => change<undefined>('DELETE', `memories/${id}`),
  removeMemories: () => change<number>('DELETE', 'memories'),
  /** Takes back what a message taught. Returns the memory as it was before, or null if there was none. */
  unlearn: (id: string) => change<Memory | null>('DELETE', `memories/${id}/learned`),
  /** Puts a suggestion to use, in other words if `text` is given. */
  acceptMemory: (id: string, text: string | null) => change<Memory>('POST', `memories/${id}/accept`, { text }),
  memoryHistory: (id: string) => get<FormerMemory[]>(`memories/${id}/history`),
  bringMemoryBack: (id: string, former: number) => change<Memory>('POST', `memories/${id}/history/${former}`),
  setMemoryPolicy: (policy: MemoryPolicy) => change<MemoryPolicy>('PUT', 'memories/policy', policy),
  compareMemories: (model: string | null) => change<ConflictSearch>('POST', 'memories/compare', { model }),
  settleConflict: (choice: ConflictChoice) => change<undefined>('POST', 'memories/conflicts', choice),
  previewImport: (text: string) => change<ImportPreview>('POST', 'memories/import/preview', { text }),
  importMemories: (memories: ImportPreview['candidates'][number]['memory'][]) => change<number>('POST', 'memories/import', { memories }),
  memoriesUrl: '/api/memories/export',
  remember: (id: string, model: string | null) => change<Memory>('POST', `conversations/${id}/remember`, { model }),
  recall: (text: string, model: string | null) => change<Trial>('POST', 'recall', { text, model }),

  sources: () => get<Source[]>('sources'),
  source: (id: string, signal?: AbortSignal) => get<SourceText>(`sources/${id}`, signal),
  addSourceFile: (file: File, wishes: ReadingWishes) => upload<Source>('POST', `sources/file${wishesQuery(wishes)}`, file),
  addSourceLink: (address: string, wishes: ReadingWishes) => change<Source>('POST', 'sources/link', { address, ...wishes }),
  addSourceText: (name: string, text: string, wishes: ReadingWishes) =>
    change<Source>('POST', 'sources/text', { name, text, ...wishes }),
  changeSource: (id: string, wanted: SourceChange) => change<Source>('PATCH', `sources/${id}`, wanted),
  /** A new version of it. What was learned from the old one stays as far as it still stands there. */
  replaceSource: (id: string, file: File) => upload<Source>('PUT', `sources/${id}/file`, file),
  removeSource: (id: string) => change<undefined>('DELETE', `sources/${id}`),
  /** Without wishes it is read as the last time. */
  readSource: (id: string, wishes?: ReadingWishes) => change<Source>('POST', `sources/${id}/read`, wishes),
  studySource: (id: string, wishes: StudyWishes) => change<Source>('POST', `sources/${id}/study`, wishes),
  stopSource: (id: string) => change<Source>('POST', `sources/${id}/stop`),
  work: () => get<ActiveWork[]>('work'),
  searchLibrary: (q: string, signal?: AbortSignal) => get<LibrarySearch>(`sources/search${query({ q })}`, signal),
  originalUrl: (id: string) => `/api/sources/${id}/original`,
  soundUrl: (id: string) => `/api/sources/${id}/sound`,
  pictureUrl: (id: string, picture: string) => `/api/sources/${id}/pictures/${picture}`,
  pageUrl: (id: string, page: number) => `/api/sources/${id}/pages/${page}`,

  /** What this computer can read, and with which models. */
  abilities: () => get<Abilities>('abilities'),
  chooseSpeech: (policy: SpeechPolicy) => change<Abilities>('PUT', 'abilities/speech', policy),
  /** Fetches several hundred megabytes from the internet. */
  installMeaning: () => change<Abilities>('POST', 'abilities/meaning'),
  stopInstalling: () => change<Abilities>('DELETE', 'abilities/meaning'),

  learned: () => get<LearnedOverview>('learned'),
  /** `waiting` leaves only what the user has to decide about. */
  notes: (about: { source_id?: string; topic_id?: string; waiting?: boolean }, signal?: AbortSignal) =>
    get<Note[]>(`notes${query(about)}`, signal),
  note: (id: string, signal?: AbortSignal) => get<Note>(`notes/${id}`, signal),
  addNote: (note: NewNote) => change<Note>('POST', 'notes', note),
  changeNote: (id: string, wanted: NoteChange) => change<Note>('PATCH', `notes/${id}`, wanted),
  approveNotes: (ids: string[]) => change<number>('POST', 'notes/approve', { ids }),
  removeNotes: (ids: string[]) => change<number>('POST', 'notes/delete', { ids }),
  settleNotes: (decision: NoteDecision) => change<LearnedOverview>('POST', 'notes/settle', decision),
  compareNotes: () => change<LearnedOverview>('POST', 'notes/compare'),
  addSubject: (name: string) => change<LearnedOverview>('POST', 'subjects', { name }),
  renameSubject: (id: string, name: string) => change<LearnedOverview>('PATCH', `subjects/${id}`, { name }),
  removeSubject: (id: string) => change<LearnedOverview>('DELETE', `subjects/${id}`),
  addTopic: (subject_id: string, name: string) => change<LearnedOverview>('POST', 'topics', { subject_id, name }),
  changeTopic: (id: string, wanted: TopicChange) => change<LearnedOverview>('PATCH', `topics/${id}`, wanted),
  removeTopic: (id: string) => change<LearnedOverview>('DELETE', `topics/${id}`),

  quizzes: () => get<QuizSummary[]>('quizzes'),
  quiz: (id: string, signal?: AbortSignal) => get<Quiz>(`quizzes/${id}`, signal),
  /** Takes as long as a model needs to write the questions. */
  composeQuiz: (wanted: NewQuiz) => change<Quiz>('POST', 'quizzes', wanted),
  removeQuiz: (id: string) => change<undefined>('DELETE', `quizzes/${id}`),
  answerQuiz: (id: string, item_id: string, answer: string, model: string | null) =>
    change<Judged>('POST', `quizzes/${id}/answers`, { item_id, answer, model }),
  /** The user begins from the start. */
  quizAgain: (id: string) => change<Quiz>('POST', `quizzes/${id}/again`),
  /** Argus answers the questions. Each answer can be seen as soon as it is there. */
  examine: (id: string, model: string | null) => change<Quiz>('POST', `quizzes/${id}/take`, { model }),

  creator: () => get<CreatorState>('creator'),
  creatorOn: (passphrase: string | null) => change<{ token: string; until: number }>('POST', 'creator/on', { passphrase }),
  creatorOff: () => change<undefined>('POST', 'creator/off'),
  setPassphrase: (passphrase: string | null) => change<undefined>('PUT', 'creator/passphrase', { passphrase }),
  setCharacter: (character: Character) => change<Character>('PUT', 'creator/character', character),
  addRule: (text: string) => change<Rule>('POST', 'creator/rules', { text }),
  changeRule: (id: string, wanted: RuleChange) => change<Rule>('PATCH', `creator/rules/${id}`, wanted),
  removeRule: (id: string) => change<undefined>('DELETE', `creator/rules/${id}`),
  orderRules: (ids: string[]) => change<Rule[]>('PUT', 'creator/rules/order', { ids }),
  /** What a command in plain words would change. */
  plan: (text: string, model: string | null) => change<CommandPlan>('POST', 'creator/plan', { text, model }),
  carryOut: (id: string, changes: number[]) => change<number>('POST', `creator/plan/${id}`, { changes }),
  journal: (after: string | null = null) => get<JournalPage>(`journal${query({ after })}`),
  undo: (id: string) => change<JournalEntry>('POST', `journal/${id}/undo`),

  backups: () => get<BackupOverview>('backups'),
  makeBackup: () => change<Backup>('POST', 'backups'),
  setBackupPolicy: (policy: BackupPolicy) => change<BackupPolicy>('PUT', 'backups/policy', policy),
  removeBackup: (id: string) => change<undefined>('DELETE', `backups/${id}`),
  restore: (id: string) => change<undefined>('POST', `backups/${id}/restore`),
  everythingUrl: '/api/export',

  models: (refresh = false) => get<ModelOverview>(`models${query({ refresh })}`),
  checkProvider: (id: string) => change<ProviderCheck>('POST', `providers/${encodeURIComponent(id)}/check`),
  usage: () => get<Usage>('usage'),
  status: () => get<ServerStatus>('status'),
}

/** Whole lines of a stream, however it was cut on the way. */
export async function* readLines(stream: ReadableStream<Uint8Array<ArrayBuffer>>): AsyncGenerator<string> {
  const reader = stream.pipeThrough(new TextDecoderStream()).getReader()
  let rest = ''
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) return
      const lines = (rest + value).split('\n')
      rest = lines.pop()!
      yield* lines
    }
  } finally {
    await reader.cancel().catch(() => undefined)
  }
}

const RECONNECT_MS = [200, 500, 1000, 2000, 4000]
/** The server sends at least an empty line every five seconds. Nothing at all means a broken connection. */
const SILENCE_MS = 12_000

const pause = (ms: number, signal: AbortSignal) =>
  new Promise<void>((resolve) => {
    const id = setTimeout(resolve, ms)
    signal.addEventListener('abort', () => (clearTimeout(id), resolve()), { once: true })
  })

/**
 * Follows an answer until it is finished. The server keeps writing without us, so after a broken
 * connection we simply ask again, and the first event brings everything written in the meantime.
 *
 * Ends quietly when `signal` is aborted. Throws `not_found` if the server no longer knows the answer.
 */
export async function follow(
  id: string,
  signal: AbortSignal,
  onEvent: (event: RunEvent) => void,
  onConnection?: (connected: boolean) => void,
): Promise<void> {
  for (let failures = 0; !signal.aborted; failures++) {
    let finished = false
    const silence = new AbortController()
    const giveUp = () => window.setTimeout(() => silence.abort(), SILENCE_MS)
    let timer = giveUp()
    try {
      const response = await call(`runs/${id}/events`, { signal: AbortSignal.any([signal, silence.signal]) })
      onConnection?.(true)
      for await (const line of readLines(response.body!)) {
        if (signal.aborted) return
        window.clearTimeout(timer)
        timer = giveUp()
        failures = 0
        if (!line) continue
        const event = JSON.parse(line) as RunEvent
        finished ||= event.type === 'done'
        onEvent(event)
      }
    } catch (error) {
      if (signal.aborted) return
      if (error instanceof ApiError && error.code !== 'offline') throw error
    } finally {
      window.clearTimeout(timer)
    }
    if (finished || signal.aborted) return
    onConnection?.(false)
    await pause(RECONNECT_MS[Math.min(failures, RECONNECT_MS.length - 1)]!, signal)
  }
}
