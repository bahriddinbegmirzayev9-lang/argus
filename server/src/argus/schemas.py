"""The shapes that travel between the server and the interface.

The interface's TypeScript types are generated from these (`npm run api` in `web`), so the two sides
cannot drift apart.
"""

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, RootModel, StringConstraints, model_validator

from .errors import ErrorCode
from .providers.base import FinishReason, Thinking

LONGEST_MESSAGE = 200_000
MOST_ATTACHMENTS = 10
LONGEST_MEMORY = 600
MOST_RULES = 50

type Role = Literal["user", "assistant"]
type MessageStatus = Literal["running", "complete", "stopped", "failed"]
#: preparing: the model writes down what a step is to do. acting: the step goes on. asking: it needs the user's
#: permission.
type Phase = Literal[
    "waiting",
    "loading",
    "retrying",
    "thinking",
    "writing",
    "preparing",
    "acting",
    "asking",
    "paused",
    "learning",
]
Id = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{16}$")]
type ModelId = Annotated[str, StringConstraints(min_length=1, max_length=200)]


class Output(BaseModel):
    """Sent by the server. No field has a default, so every field is always present."""

    model_config = ConfigDict(frozen=True)


class Input(BaseModel):
    """Received from the interface. Unknown fields are refused."""

    model_config = ConfigDict(frozen=True, extra="forbid")


class Fragment(Output):
    """A piece of a text, and whether it is what was looked for."""

    text: str
    hit: bool


# Memory

type Category = Literal["preference", "person", "project", "procedure", "summary", "reference"]
#: high: in every answer. normal: when it fits. low: only when it fits closely.
type Importance = Literal["high", "normal", "low"]
type MemoryStatus = Literal["suggested", "active", "paused"]
type MemoryText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=LONGEST_MEMORY)]
type Cue = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]


class MemoryNote(Output):
    id: str
    text: str


class Memory(MemoryNote):
    category: Category
    importance: Importance
    status: MemoryStatus
    #: Only models on this computer may read it.
    local_only: bool
    #: Words that bring it to mind besides its own. null while they are being looked for.
    cues: list[str] | None
    source: Literal["user", "conversation", "import"]
    conversation: "ConversationLink | None"
    #: The user's words it was learned from.
    quote: str | None
    #: The memory that this suggestion would correct.
    replaces: MemoryNote | None
    #: The text before a conversation corrected it, if that was the last change.
    corrected: str | None
    #: How many former texts there are.
    former: int
    created_at: int
    updated_at: int
    #: When it is deleted by itself.
    expires_at: int | None
    used_at: int | None
    used_count: int


class ConversationLink(Output):
    id: str
    title: str


class NewMemory(Input):
    text: MemoryText
    category: Category
    importance: Importance
    local_only: bool
    expires_at: Annotated[int, Field(gt=0)] | None


class MemoryChange(Input):
    """Only the fields that are sent are changed."""

    text: MemoryText | None = None
    category: Category | None = None
    importance: Importance | None = None
    status: Literal["active", "paused"] | None = None
    local_only: bool | None = None
    #: null keeps it until it is deleted.
    expires_at: Annotated[int, Field(gt=0)] | None = None
    cues: Annotated[list[Cue], Field(max_length=30)] | None = None


class Acceptance(Input):
    #: null takes the suggestion as it is.
    text: MemoryText | None


class FormerMemory(Output):
    """A text that a memory had before."""

    id: int
    text: str
    since: int
    until: int
    changed_by: Literal["user", "conversation"]


class MemoryConflict(Output):
    a: str
    b: str
    #: Empty if the model gave none that would help.
    reason: str
    found_at: int


class ConflictChoice(Input):
    a: Id
    b: Id
    #: The memory that stays. "both" means that they do not contradict each other.
    keep: Literal["a", "b", "both"]


class MemoryPolicy(Input):
    #: ask: suggest what to remember. self: remember it, and say so. off: learn nothing from conversations.
    learn: Literal["ask", "self", "off"]
    #: Whether answers use the memory at all.
    use: bool
    #: How long what is learned from conversations is kept. null means until it is deleted.
    lifetime_days: Literal[30, 90, 365] | None


class MemoryOverview(Output):
    #: Newest first, with suggestions before everything else.
    memories: list[Memory]
    conflicts: list[MemoryConflict]
    policy: MemoryPolicy
    #: Argus is looking for words that fit new memories, or comparing them with the others.
    working: bool


class ConflictSearch(Output):
    conflicts: list[MemoryConflict]
    compared: int
    #: Memories that the model may not read.
    withheld: int


class ImportText(Input):
    text: Annotated[str, StringConstraints(min_length=1, max_length=2_000_000)]


class ImportedMemory(NewMemory):
    """What a file says about a memory. Only Argus's own files say all of it."""

    paused: bool = False
    #: The words that bring it to mind. Without them they are found again.
    cues: Annotated[list[Annotated[str, StringConstraints(max_length=60)]], Field(max_length=100)] = []
    created_at: Annotated[int, Field(gt=0)] | None = None
    updated_at: Annotated[int, Field(gt=0)] | None = None


class ImportCandidate(Output):
    memory: ImportedMemory
    #: known: it is already there. secret: it looks like a password or key.
    state: Literal["new", "known", "secret"]


class ImportPreview(Output):
    candidates: list[ImportCandidate]
    #: Entries that are empty, too long, or in a shape that cannot be read.
    unreadable: int


class ImportChoice(Input):
    memories: Annotated[list[ImportedMemory], Field(min_length=1, max_length=2000)]


# The library: what there is to learn from

type SourceKind = Literal["document", "picture", "audio", "video", "page", "repository", "explanation"]
#: heard: written down from speech. seen: what a model read or saw in a picture. Both can be mistaken.
type Origin = Literal["text", "heard", "seen"]
#: The languages that Argus itself speaks.
type OwnLanguage = Literal["uz", "ru", "en"]
type Task = Literal["read", "study"]
type Stage = Literal["fetching", "reading", "listening", "looking", "storing", "studying", "comparing"]
type WorkState = Literal["waiting", "running", "done", "failed", "stopped"]


class Place(Output):
    """Where in its source something is. What does not apply is null."""

    page: int | None
    heading: str | None
    #: In a repository: the file, and the line at which it begins. On a site: the page, seen from its address.
    path: str | None
    line: int | None
    #: In a recording, in milliseconds.
    start_ms: int | None
    end_ms: int | None


class Passage(Place):
    id: int
    text: str
    origin: Origin
    #: In a recording: places in the text, and the moments at which they are said.
    times: list[tuple[int, int]]


class Picture(Output):
    """A picture, a page that is one, or a moment of a video."""

    id: str
    media_type: str
    width: int
    height: int
    page: int | None
    at_ms: int | None
    #: The passage that says what it shows. null if no model has looked at it.
    passage_id: int | None


class Gap(Output):
    """A part of a source that Argus does not know, and why."""

    what: Literal["page", "time", "file", "picture", "text"]
    why: Literal[
        "no_text",
        "damaged",
        "unclear",
        "not_seen",
        "binary",
        "generated",
        "foreign",
        "too_large",
        "too_many",
        "too_long",
        "unreachable",
    ]
    count: int
    #: From and to: numbers of pages, or milliseconds.
    ranges: list[tuple[int, int]]
    #: The first few files, or pages of a site.
    names: list[str]


class Work(Output):
    """What is being done for a source, or was done last."""

    task: Task
    state: WorkState
    #: While it goes on.
    stage: Stage | None
    #: From 0 to 1. null if nobody can know.
    progress: float | None
    error: ErrorCode | None
    detail: str
    #: The model that did it, if there was one.
    model: str | None
    #: Since when it has been in this state.
    since: int


class NoteCount(Output):
    """Each statement is counted once."""

    draft: int
    approved: int
    paused: int
    #: Those that the source no longer says, unless the user has put them aside.
    outdated: int


class CheckResult(Output):
    """How many questions about a source Argus answered rightly, the last time it was asked."""

    right: int
    asked: int
    at: int


class Source(Output):
    id: str
    kind: SourceKind
    name: str
    author: str | None
    address: str | None
    #: Which state of it was read: a commit, or a date.
    version: str | None
    media_type: str
    size: int
    language: str | None
    pages: int | None
    duration_ms: int | None
    files: int | None
    text_chars: int
    #: Less than `text_chars` if it was too long to be read to the end.
    kept_chars: int
    passages: int
    #: How many of them a model has looked through for what is worth learning.
    studied: int
    pictures: int
    gaps: list[Gap]
    #: Whether answers may use it.
    enabled: bool
    #: Only models on this computer may read it.
    local_only: bool
    subject_id: str | None
    #: The file itself is kept, and can be read again.
    original: bool
    #: Its sound is kept, and can be played.
    sound: bool
    created_at: int
    #: null if Argus has never read it, and so knows nothing of it.
    read_at: int | None
    #: How many answers were given a passage of it.
    used_count: int
    notes: NoteCount
    reading: Work
    study: Work | None
    check: CheckResult | None


class SourceText(Output):
    source: Source
    #: In order. Together they are the whole text.
    passages: list[Passage]
    pictures: list[Picture]


type SourceName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]


class SourceChange(Input):
    """Only the fields that are sent are changed."""

    name: SourceName | None = None
    enabled: bool | None = None
    local_only: bool | None = None
    #: null takes it out of its subject.
    subject_id: Id | None = None


class ReadingWishes(Input):
    """How something new is to be read."""

    #: Only models on this computer may read it.
    local_only: bool
    #: The language that is spoken in a recording. null means that Argus has to find out.
    spoken: OwnLanguage | None = None
    #: Whether a model looks at pictures, pages that are pictures, and moments of videos.
    look: bool = True
    #: Of a site: also the pages below this address that it leads to.
    follow: bool = False
    #: Whether a model picks out what is worth learning, as soon as it has been read.
    study: bool = False
    #: The model for both. null means the usual one.
    model: ModelId | None = None
    #: The language in which it writes down what is worth learning.
    language: OwnLanguage = "uz"


class NewLink(ReadingWishes):
    address: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class NewExplanation(ReadingWishes):
    """Something that the user explains in their own words, or an example."""

    name: SourceName
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=LONGEST_MESSAGE)]


class StudyWishes(Input):
    #: null means the usual one.
    model: ModelId | None
    language: OwnLanguage
    #: Begin again with everything, not only with what is new since the last time.
    all: bool


class ActiveWork(Output):
    source_id: str
    work: Work


class PassageHit(Place):
    passage_id: int
    fragments: list[Fragment]
    #: Found by what it means, not by the words that were typed.
    by_meaning: bool


class SourceHits(Output):
    source_id: str
    #: The name, with what was found in it.
    name: list[Fragment]
    hits: list[PassageHit]


class NoteHit(Output):
    note: "Note"
    #: Its text, with what was found in it.
    fragments: list[Fragment]


class LibrarySearch(Output):
    #: Best first.
    sources: list[SourceHits]
    notes: list[NoteHit]
    #: Whether passages were also looked for by their meaning.
    by_meaning: bool


class GivenPassage(Place):
    """A passage that a model was given for an answer."""

    #: As in "[3]".
    number: int
    passage_id: int
    source_id: str
    source: str
    kind: SourceKind
    origin: Origin
    text: str


class GivenNote(Place):
    """Something learned and approved that a model was given for an answer."""

    number: int
    id: str
    text: str
    kind: "NoteKind"
    quote: str | None
    passage_id: int | None
    #: null for the user's own words.
    source_id: str | None
    source: str | None


# What was learned

type NoteKind = Literal["fact", "definition", "procedure", "example", "correction"]
#: Only what is approved counts as known.
type NoteStatus = Literal["draft", "approved", "paused"]
type NoteText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1200)]
type TopicName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Note(Place):
    """One statement, with the words of the source that it rests on."""

    id: str
    topic_id: str
    #: null for what the user says themselves.
    source_id: str | None
    passage_id: int | None
    kind: NoteKind
    text: str
    #: The words of the source. For a correction: what was wrong.
    quote: str | None
    status: NoteStatus
    #: The source was read again and no longer says this.
    outdated: bool
    edited: bool
    local_only: bool
    #: How many other sources say the same.
    agree: int
    created_at: int
    updated_at: int


class NoteChange(Input):
    """Only the fields that are sent are changed."""

    text: NoteText | None = None
    kind: NoteKind | None = None
    status: Literal["approved", "paused"] | None = None
    topic_id: Id | None = None


class NewNote(Input):
    """Something the user knows better than a source, or adds to them."""

    text: NoteText
    kind: NoteKind
    #: What it corrects, word for word.
    quote: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None
    topic_id: Id | None
    #: The name of a new topic, if there is none that fits.
    topic: TopicName | None
    #: Where that topic belongs. null makes a subject of the same name.
    subject_id: Id | None = None
    #: The note that it corrects. That one is no longer used.
    corrects: Id | None
    local_only: bool


class NoteChoice(Input):
    ids: Annotated[list[Id], Field(min_length=1, max_length=2000)]


class NoteConflict(Output):
    """Two sources that cannot both be right."""

    a: Note
    b: Note
    reason: str
    found_at: int


class NoteDecision(Input):
    a: Id
    b: Id
    #: Which one is right. The other is no longer used. "both" means that they do not contradict each other.
    keep: Literal["a", "b", "both"]


class Topic(Output):
    id: str
    subject_id: str
    name: str
    notes: NoteCount
    #: The sources that say something about it.
    source_ids: list[str]


class Subject(Output):
    id: str
    name: str
    topics: list[Topic]


class LearnedOverview(Output):
    subjects: list[Subject]
    conflicts: list[NoteConflict]
    #: How many statements have not been compared with the other sources yet.
    uncompared: int


class NewSubject(Input):
    name: TopicName


class NewTopic(Input):
    subject_id: Id
    name: TopicName


class TopicChange(Input):
    """Only the fields that are sent are changed."""

    name: TopicName | None = None
    subject_id: Id | None = None
    #: Moves everything into another topic, and this one is gone.
    into: Id | None = None


# Quizzes

type QuizKind = Literal["choice", "short", "exercise"]
type Verdict = Literal["right", "partly", "wrong"]


class QuizItem(Output):
    id: str
    kind: QuizKind
    question: str
    options: list[str]
    #: null until it has been answered.
    answer: str | None
    #: What a good solution contains. null until it has been answered.
    criteria: list[str] | None
    #: The words of the source that contain the answer. null until it has been answered.
    quote: str | None
    source_id: str | None
    place: Place | None
    passage_id: int | None


class QuizAnswer(Output):
    item_id: str
    answer: str
    verdict: Verdict
    remark: str
    #: For each criterion of an exercise, whether it was met.
    met: list[bool]
    #: Whether Argus found the passage that the question was made from.
    found: bool | None


class QuizAttempt(Output):
    id: str
    taker: Literal["user", "zehn"]
    model: str | None
    started_at: int
    finished_at: int | None
    answers: list[QuizAnswer]


class QuizSummary(Output):
    id: str
    name: str
    source_id: str | None
    topic_id: str | None
    language: OwnLanguage
    model: str
    items: int
    created_at: int
    #: The latest finished attempt of each.
    user: CheckResult | None
    zehn: CheckResult | None


class Quiz(QuizSummary):
    questions: list[QuizItem]
    #: The latest of each taker, also if it is not finished.
    attempts: list[QuizAttempt]


class NewQuiz(Input):
    #: One of the two: what it is about.
    source_id: Id | None
    topic_id: Id | None
    count: Annotated[int, Field(ge=3, le=20)]
    kinds: Annotated[list[QuizKind], Field(min_length=1, max_length=3)]
    language: OwnLanguage
    model: ModelId | None

    @model_validator(mode="after")
    def _about_one_thing(self) -> Self:
        if (self.source_id is None) == (self.topic_id is None):
            raise ValueError("either a source or a topic")
        return self


class QuizTaker(Input):
    """Which model answers for Argus. null means the usual one."""

    model: ModelId | None


class NewAnswer(Input):
    item_id: Id
    answer: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20_000)]
    #: Judges what cannot be compared letter by letter. null means the usual one.
    model: ModelId | None


class Judged(Output):
    """The user's answer with its verdict, and the question with everything that was hidden before."""

    answer: QuizAnswer
    question: QuizItem
    finished: bool


# What Argus can read with


class SpeechModel(Output):
    id: str
    label: str
    languages: list[OwnLanguage]
    size: int


class SpeechPolicy(Input):
    """The speech model for each language. null means the usual one."""

    uz: ModelId | None
    ru: ModelId | None
    en: ModelId | None


type VoiceId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9+/_-]{2,60}$")]


class Installation(Output):
    model: str
    progress: float | None
    error: ErrorCode | None


class VoiceInfo(Output):
    id: str
    language: OwnLanguage
    #: The name of the speaker, if it has one.
    name: str | None
    sounds: Literal["woman", "man"]
    #: Learned from a person. The others are put together by rules and sound like a machine.
    natural: bool
    installed: bool
    #: What has to be fetched for it, in bytes, and from where. null if it came with the system.
    size: int | None
    source: str | None
    license: str | None
    #: While it is being fetched, and if that has failed.
    installation: Installation | None


class VoiceState(Output):
    """What there is to talk with, on this computer."""

    #: Whether programs can be kept apart. Without that, nothing listens and nothing speaks.
    apart: bool
    #: The model that writes down each language, or null if there is none.
    hears: dict[OwnLanguage, str | None]
    #: The first one of a language that is installed is the usual one.
    voices: list[VoiceInfo]


class Heard(Output):
    #: Empty if nobody has spoken, or if it could not be understood.
    text: str
    language: OwnLanguage | None
    ms: int


class Say(Input):
    #: Without any, the voice only gets ready.
    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
    voice: VoiceId
    speed: Annotated[float, Field(ge=0.5, le=2)] = 1


class MeaningModel(Output):
    """A model that turns texts into numbers which say what they are about."""

    id: str
    #: Where it comes from, and how large it is.
    origin: str
    size: int
    installed: bool


class Abilities(Output):
    """What this computer has for learning from different kinds of sources."""

    #: Untrusted files are read apart from everything else.
    apart: bool
    #: ffmpeg, for recordings and videos.
    media: bool
    #: Poppler, for pages that are pictures.
    scans: bool
    #: yt-dlp, for videos on YouTube.
    videos: bool
    speech: list[SpeechModel]
    speech_policy: SpeechPolicy
    #: What is used for each language now.
    speech_now: dict[OwnLanguage, str | None]
    #: Models that can look at pictures.
    sight: list[ModelId]
    meaning: MeaningModel | None
    #: How many passages can be found by their meaning, and how many there are.
    meant: int
    passages: int
    installation: Installation | None


class GivenPage(Output):
    """A page on the web that the model was given."""

    number: int
    address: str
    title: str
    text: str
    at: int


class Recalled(Output):
    """What a model was given for an answer besides the conversation, or has looked up for it."""

    memories: list[MemoryNote]
    passages: list[GivenPassage]
    notes: list[GivenNote]
    pages: list[GivenPage]
    #: Numbers of statements that contradict each other, as far as the user has not decided about them.
    contradictions: list[tuple[int, int]]
    #: What would have helped too, but may only be read by models on this computer.
    withheld: int


class Question(Input):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    model: ModelId | None


class TrialMemory(MemoryNote):
    #: In every answer, whatever the question.
    always: bool
    #: Which words of the question it was found by.
    found_by: list[str]


class TrialPassage(GivenPassage):
    fragments: list[Fragment]


class Trial(Output):
    """What a question would bring to mind."""

    memories: list[TrialMemory]
    passages: list[TrialPassage]
    notes: list[GivenNote]
    withheld: int
    model: str
    local: bool


# The assistant's character, and the creator's rules


class Character(Input):
    tone: Literal["natural", "warm", "formal", "playful"]
    length: Literal["short", "fitting", "thorough"]
    #: same: that of the message.
    language: Literal["same", "uz", "ru", "en"]
    #: What to call the user. Empty means nothing in particular.
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]
    #: Uzbek "sen" or "siz", Russian "ты" or "вы".
    manner: Literal["fitting", "familiar", "polite"]
    instructions: Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)]


type RuleText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Rule(Output):
    id: str
    text: str
    enabled: bool
    created_at: int
    updated_at: int


class NewRule(Input):
    text: RuleText


class RuleChange(Input):
    text: RuleText | None = None
    enabled: bool | None = None


class RuleOrder(Input):
    ids: Annotated[list[Id], Field(max_length=MOST_RULES)]


type Actor = Literal["creator", "user", "assistant", "zehn"]
type Action = Literal[
    "mode_on",
    "mode_off",
    "mode_refused",
    "passphrase_set",
    "passphrase_removed",
    "rule_added",
    "rule_changed",
    "rule_on",
    "rule_off",
    "rule_deleted",
    "rules_ordered",
    "character_changed",
    "memory_added",
    "memory_changed",
    "memory_corrected",
    "memory_learned",
    "memory_deleted",
    "memories_deleted",
    "memories_imported",
    "memories_exported",
    "memory_policy_changed",
    "source_added",
    "source_changed",
    "source_updated",
    "source_deleted",
    "notes_suggested",
    "model_installed",
    "notes_approved",
    "note_added",
    "note_changed",
    "notes_deleted",
    "conflict_settled",
    "topic_added",
    "topic_changed",
    "topic_deleted",
    "backup_made",
    "backup_restored",
    "backup_deleted",
    "backups_changed",
    "everything_exported",
    "permissions_changed",
    "folder_opened",
    "folder_changed",
    "folder_closed",
    "step_allowed",
    "step_refused",
    "files_changed",
    "files_restored",
    "skill_proposed",
    "skill_added",
    "skill_changed",
    "skill_on",
    "skill_off",
    "skill_draft_dropped",
    "skill_deleted",
    "proposal_made",
    "proposal_accepted",
    "proposal_declined",
    "code_begun",
    "code_installed",
    "code_undone",
    "code_dropped",
]


class FieldChange(Output):
    field: str
    before: str | None
    after: str | None


class JournalEntry(Output):
    id: str
    at: int
    actor: Actor
    action: Action
    #: What it was about. Of a memory only that there was one: the journal must not keep what was forgotten.
    subject: str | None
    details: list[FieldChange]
    #: The creator's own words that led to it.
    command: str | None
    undoable: bool
    #: Whether a later entry took it back.
    undone: bool


class JournalPage(Output):
    entries: list[JournalEntry]
    next: str | None


class CreatorState(Output):
    #: Whether the page that asks is in Creator Mode, and until when if nothing happens.
    until: int | None
    #: A passphrase is needed to turn it on.
    locked: bool
    character: Character
    rules: list[Rule]


type Passphrase = Annotated[str, StringConstraints(min_length=1, max_length=200)]


class ModeRequest(Input):
    passphrase: Passphrase | None


class ModeOn(Output):
    #: Sent back in the header `x-argus-creator` with every change.
    token: str
    until: int


class PassphraseChange(Input):
    #: null removes it.
    passphrase: Annotated[str, StringConstraints(min_length=8, max_length=200)] | None


class Command(Input):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    model: ModelId | None


type PlanKind = Literal[
    "add_rule",
    "change_rule",
    "rule_on",
    "rule_off",
    "delete_rule",
    "set_tone",
    "set_length",
    "set_language",
    "set_address",
    "set_manner",
    "set_instructions",
    "add_memory",
    "change_memory",
    "delete_memory",
    "set_learning",
    "set_memory_use",
    "make_backup",
]


class PlannedChange(Output):
    kind: PlanKind
    before: str | None
    after: str | None
    #: It cannot be undone afterwards.
    final: bool


type Obstacle = Literal["security", "permissions", "skills", "code", "unclear"]


class CommandPlan(Output):
    """What a command would change. Nothing happens until the creator agrees."""

    id: str
    changes: list[PlannedChange]
    #: Why a command, or a part of it, leads to nothing. permissions, skills and code have a place of their own.
    cannot: Obstacle | None
    model: str


class PlanChoice(Input):
    #: The places of the changes to carry out.
    changes: Annotated[list[Annotated[int, Field(ge=0, le=50)]], Field(min_length=1, max_length=50)]


# Backups


class Backup(Output):
    id: str
    made_at: int
    reason: Literal["daily", "manual", "update", "restore"]
    #: Bytes that only this backup needs. Pictures are shared with the original.
    bytes: int
    conversations: int
    memories: int
    sources: int


class BackupPolicy(Input):
    daily: bool


class BackupOverview(Output):
    #: Newest first.
    backups: list[Backup]
    policy: BackupPolicy
    #: How many daily ones are kept.
    kept: int
    folder: str


# What the assistant does itself

type ToolName = Literal[
    "plan",
    "calculate",
    "clock",
    "search_library",
    "search_memory",
    "search_conversations",
    "read_conversation",
    "list_files",
    "find_files",
    "read_file",
    "write_file",
    "edit_file",
    "move_files",
    "delete_files",
    "run_python",
    "search_web",
    "open_page",
    "add_source",
    "use_skill",
    "propose_skill",
    "check_code",
    "look_at_screen",
    "point_out",
    "open_app",
    "use_window",
    "click",
    "drag",
    "type_text",
    "press_keys",
    "run_command",
]
#: none: it only helps to think. look: it reads what is on this computer. web: it asks for something on the
#: internet. make: it adds something new. change: it changes what is there. delete: it removes something.
#: run: it runs a program, apart from everything else. screen: it looks at what is on the screen. open: it opens a
#: program, or brings a window to the front. control: it uses a program with the mouse and the keyboard. command: it
#: runs a command with the user's own rights.
type Effect = Literal[
    "none", "look", "web", "make", "change", "delete", "run", "screen", "open", "control", "command"
]
type StepStatus = Literal["waiting", "asking", "running", "done", "failed", "refused", "stopped"]
#: Why something is not simply done.
type Reason = Literal[
    "level",
    "tool",
    "deletes",
    "address",
    "many_pages",
    "secret",
    "private",
    "not_own",
    "influenced",
    "repeated",
    "said",
    # A step that was asked for together with this one has not worked.
    "before",
    # What is on the screen goes to a model that does not run here.
    "screen",
    # The mouse and the keyboard are used.
    "control",
    # The program can reach other people, or run commands.
    "others",
    # A button that cannot be taken back, or nobody knows what is there.
    "weighty",
    "command",
    # A command that may send something to the internet.
    "network",
    # A command that deletes for good.
    "erases",
    # A command that installs or ends programs, or changes the settings of the system.
    "system",
    # A command that the system runs with all rights, once the user has typed their password.
    "admin",
    # A command that tests the security of a network or a computer.
    "attack",
]
type Decision = Literal["once", "task", "no"]
#: advise: only look things up, and say what could be done. assist: ask before every step that does something.
#: free: work alone, and ask before anything sensitive. alone: work alone, and leave out anything sensitive.
#: full: like free, and also use programs and look at the screen without asking.
type Autonomy = Literal["advise", "assist", "free", "alone", "full"]
type ToolSetting = Literal["allow", "ask", "never"]
#: Kinds of things that the user can allow for good, so that they are not asked about any more. commands: to run them.
#: files: to change and delete them, which can be undone. erase: to delete for good. internet: to open addresses that
#: nobody has named, and to send something with a command. buttons: to press those that send, buy, delete or confirm.
#: system: to install and end programs and to change settings, also with all rights.
type Always = Literal["commands", "files", "erase", "internet", "buttons", "system"]
type FolderAccess = Literal["read", "add", "change"]
type FileChangeKind = Literal["made", "changed", "moved", "deleted"]
type PlanState = Literal["open", "doing", "done", "dropped"]
#: Why the work on an answer was brought to an end: too many steps, too much time, or the same step again and again.
type Halt = Literal["steps", "time", "repeated", "circling"]


class PlanItem(Output):
    text: str
    state: PlanState


class Touched(Output):
    """Something that a step was about."""

    kind: Literal["file", "folder", "page", "source", "conversation", "memory", "skill", "program"]
    name: str
    #: Of a page: its address. Of a file: where it is.
    address: str | None
    id: str | None
    change: FileChangeKind | None


class DiffLine(Output):
    kind: Literal["same", "gone", "new"]
    text: str


class Preview(Output):
    """Exactly what a step would do, for the user to decide about. What does not apply is null or empty."""

    #: The whole address of a page, or the words that a search engine would be sent.
    address: str | None
    #: Files, and where they would go.
    paths: list[tuple[str, str | None]]
    lines: list[DiffLine]
    #: How many more lines there are.
    hidden: int
    code: str | None
    #: Whether the same can be allowed for the rest of the work on this answer.
    for_task: bool
    #: The program that would be used, and what its window is called.
    program: str | None = None
    #: Whether there is a picture to look at, under the address of the step: what would be sent, or the place that
    #: would be clicked. Another picture has another mark.
    picture: str | None = None
    #: What would have to be allowed for good, so that the like is not asked about any more. Empty if nothing does it.
    always: list[Always] = []


class Step(Output):
    id: str
    #: said: the user added something while the work went on. null: the model named a tool that does not exist.
    tool: ToolName | Literal["said"] | None
    status: StepStatus
    effect: Effect
    #: The argument that says most.
    about: str
    #: Where in the answer it happened, as the interface counts characters.
    at: int
    reasons: list[Reason]
    decision: Decision | None
    touched: list[Touched]
    #: Whether its effect was found to be there afterwards. null if there was nothing to check.
    checked: bool | None
    error: ErrorCode | None
    #: What it did can be taken back, or was.
    undo: Literal["possible", "done"] | None
    #: While it waits for the user.
    preview: Preview | None
    began_at: int
    ended_at: int | None


class StepDetails(Output):
    """A step in full."""

    step: Step
    conversation: "ConversationLink"
    model: str
    #: JSON.
    arguments: str
    #: What the model was told.
    result: str


class StepPage(Output):
    """Newest first."""

    steps: list["PastStep"]
    next: str | None


class PastStep(Output):
    step: Step
    conversation: "ConversationLink"


class StepDecision(Input):
    decision: Decision
    #: What to do instead. The assistant reads it.
    words: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""


class Waiting(Output):
    """A step that waits for the user."""

    run_id: str
    conversation: "ConversationLink"
    model: str
    step: Step


class Words(Input):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=LONGEST_MESSAGE)]


class AgentTask(Output):
    """An answer for which the assistant did more than write."""

    #: That of the answer.
    id: str
    conversation: "ConversationLink"
    question: str
    model: str
    status: MessageStatus
    #: While it goes on.
    phase: Phase | None
    error: ErrorCode | None
    halted: Halt | None
    plan: list[PlanItem]
    #: How many steps there were, and how many of them failed or were refused.
    steps: int
    failed: int
    #: The step that goes on, or waits for the user.
    current: Step | None
    #: What is different on this computer since.
    changes: list[Touched]
    #: How many effects were checked, and how many of them were found to be there.
    checked: int
    confirmed: int
    began_at: int
    ended_at: int | None


class TaskPage(Output):
    tasks: list[AgentTask]
    next: str | None


class Permissions(Input):
    #: Whether the assistant may do anything besides writing answers.
    acting: bool
    autonomy: Autonomy
    #: Whether it may ask for anything on the internet itself.
    web: bool
    #: Whether it may look at the screen, and at the windows on it.
    screen: bool
    #: Whether it may open programs, and use them with the mouse and the keyboard. For that it has to look, too.
    control: bool
    #: Whether it may run commands.
    commands: bool
    #: Tools for which something else counts than what is usual.
    tools: dict[ToolName, ToolSetting]
    #: What the user has allowed for good. It only counts with full control.
    always: list[Always]


type Missing = Literal["off", "web_off", "no_sandbox", "screen_off", "control_off", "commands_off", "no_desktop"]


class ToolInfo(Output):
    name: ToolName
    #: The strongest that it can have.
    effect: Effect
    #: Why it is not there at the moment.
    missing: Missing | None


class OpenFolder(Output):
    path: str
    #: What models call it.
    label: str
    access: FolderAccess
    local_only: bool
    #: Argus's own folder. It is always there.
    own: bool
    #: Whether it is there at the moment. A drive may not be connected.
    present: bool


class FolderChange(Input):
    access: FolderAccess
    #: Only models on this computer may read what is in it.
    local_only: bool


class NewFolder(FolderChange):
    path: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class FolderChoice(Output):
    """A folder of this computer, for the user to look for one."""

    path: str
    parent: str | None
    folders: list[str]
    #: Whether it can be opened for the assistant.
    allowed: bool


class PermissionOverview(Output):
    permissions: Permissions
    tools: list[ToolInfo]
    folders: list[OpenFolder]
    #: Where words are searched for on the web.
    search: Literal["wikipedia", "own"]
    #: Whether everything has been given that can be given, together with the user's home folder.
    full: Literal["no", "partly", "yes"]


# The desktop of this computer


#: How carefully the assistant may use a program. usual: with the user's word, once for a task. each: with their word
#: for each step. look: it may only be seen. hidden: not even that. With full control, most that could only be seen
#: can be used. commands: whatever is typed there is treated as a command. system: changes there are asked about.
type Care = Literal["usual", "each", "commands", "system", "look", "hidden"]


#: How fast the assistant moves the mouse. slow: so that everybody can follow it.
type Pace = Literal["quick", "usual", "slow"]


class MousePace(Input):
    pace: Pace = "usual"


class DesktopWindow(Output):
    id: int
    title: str
    program: str
    active: bool
    #: Minimised, or on another desktop.
    hidden: bool
    care: Care
    #: Where it is, in points of the screen.
    x: int
    y: int
    width: int
    height: int


class DesktopState(Output):
    #: Only with X11 can one program see and use another one.
    kind: Literal["x11", "wayland", "none"]
    #: Such as "KDE". Empty if it does not say.
    desktop: str
    locked: bool
    #: The size of the screen. 0 if there is none that can be used.
    width: int
    height: int
    #: Whether programs tell what their buttons are called. missing: what is needed for that is not installed.
    names: Literal["on", "off", "missing"]
    #: Packages that are missing.
    missing: list[str]
    #: From the one in front to the lowest.
    windows: list[DesktopWindow]
    #: The answer that has the mouse now.
    used_by: str | None
    pace: Pace


class DesktopProgram(Output):
    id: str
    name: str
    about: str
    care: Care


class WindowDeed(Input):
    do: Literal["show", "close", "minimize", "maximize"]


class HandMove(Input):
    """What the user's hand has done in front of the camera."""

    #: aim: it points somewhere. press, release: thumb and index finger meet, and part. cancel: the hand is gone.
    #: grab, pull, drop: thumb and middle finger take hold of what lies there, move it along, and let go of it.
    does: Literal["aim", "press", "release", "cancel", "grab", "pull", "drop"]
    #: Where, in parts of the screen. For pull: how far since the last time.
    x: Annotated[float, Field(ge=-5, le=5, allow_inf_nan=False)] = 0
    y: Annotated[float, Field(ge=-5, le=5, allow_inf_nan=False)] = 0
    #: For aim: from 0, thumb and index finger are apart, to 1, they are about to meet.
    closing: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)] = 0


class HandMoves(Input):
    #: For the sign on the screen.
    language: Literal["en", "uz", "ru"]
    moves: Annotated[list[HandMove], Field(max_length=200)]


class HandMouse(Output):
    #: Whether the hand still has the mouse. Not after the user has clicked on the sign.
    on: bool


class LiveWish(Input):
    """The user lets the assistant watch their screen from now on."""

    #: For the sign on the screen.
    language: Literal["en", "uz", "ru"]


#: sign: the user has clicked on the sign. rest: they have not said anything for long. taken: another page has it now.
#: permission: it may not look at the screen any more. lost: the display does not answer.
type LiveEnd = Literal["sign", "rest", "locked", "permission", "taken", "lost"]


class LiveState(Output):
    """What it sees at this moment."""

    on: bool
    ended: LiveEnd | None
    #: What the user has in front of them: a program, and what its window is called.
    program: str | None
    title: str | None
    #: Something lies above it that only the user may see.
    hidden: bool


class DesktopLook(Input):
    #: null: the whole screen.
    window: int | None


class DesktopView(Output):
    """What a model is given."""

    text: str
    #: As an address with everything in it. null if there is none.
    picture: str | None


# Conversations


class Attachment(Output):
    id: str
    name: str
    kind: Literal["image", "document"]
    media_type: str
    size: int
    width: int | None
    height: int | None
    pages: int | None
    #: Characters of text found in a document, and whether only its beginning was kept.
    text_chars: int | None
    text_cut: bool


class TokenCount(Output):
    """What an answer took, added up over all its requests."""

    input: int | None
    output: int | None
    reasoning: int | None
    cached: int | None
    #: How much of the model's context the conversation took up after it.
    context: int | None


class Message(Output):
    id: str
    parent_id: str | None
    role: Role
    content: str
    reasoning: str
    status: MessageStatus
    error: ErrorCode | None
    finish: FinishReason | None
    #: Why the work on it was brought to an end.
    halted: Halt | None
    #: On an answer: files that it names although nobody has made them.
    absent: list[str]
    provider: str | None
    model: str | None
    thinking: Thinking | None
    tokens: TokenCount | None
    reasoning_ms: int | None
    #: Earlier messages that did not fit into the model's context.
    omitted: int
    #: The attached documents were shortened to fit.
    trimmed: bool
    created_at: int
    finished_at: int | None
    attachments: list[Attachment]
    #: This message and the other versions of it, oldest first.
    versions: list[str]
    #: On an answer: what the model was given besides the conversation. null if that was nothing.
    recalled: Recalled | None
    #: On a question: what was learned from it, or is suggested.
    learned: list[Memory]
    #: On an answer: how the assistant wanted to go about it, and what it did.
    plan: list[PlanItem]
    steps: list[Step]


class ConversationSummary(Output):
    id: str
    title: str
    title_by: Literal["auto", "model", "user"]
    pinned: bool
    archived: bool
    group: str | None
    created_at: int
    updated_at: int
    running: bool
    #: Whether its answers use the memory, and Argus learns from it.
    uses_memory: bool
    #: How many memories came from it.
    memories: int
    preview: str


class Conversation(ConversationSummary):
    #: The version on screen, from the first message to the last.
    messages: list[Message]
    #: The change to the program itself that it is about.
    change_id: Id | None


class ConversationPage(Output):
    conversations: list[ConversationSummary]
    next: str | None


class GroupCount(Output):
    name: str
    count: int


type Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
type GroupName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class ConversationChange(Input):
    """Only the fields that are sent are changed."""

    title: Title | None = None
    pinned: bool | None = None
    archived: bool | None = None
    #: null takes the conversation out of its group.
    group: GroupName | None = None
    uses_memory: bool | None = None


class ByModel(Input):
    """Work for a model. null means the usual one."""

    model: ModelId | None


class ModelChoice(Input):
    #: null means the usual model.
    model: ModelId | None
    #: null means the model's usual level.
    thinking: Thinking | None


class NewMessage(ModelChoice):
    #: null starts a new conversation.
    conversation_id: Id | None
    #: The message this one follows, or null at the start.
    parent_id: Id | None
    text: Annotated[str, StringConstraints(max_length=LONGEST_MESSAGE)]
    attachments: Annotated[list[Id], Field(max_length=MOST_ATTACHMENTS)]
    #: Counts for a new conversation. An existing one keeps its own setting.
    uses_memory: bool
    #: The user has said it aloud, and will hear the answer.
    spoken: bool = False


class VersionChoice(Input):
    message_id: Id


# Search


class SearchHit(Output):
    message_id: str
    role: Role
    created_at: int
    fragments: list[Fragment]


class SearchResult(Output):
    conversation: ConversationSummary
    title: list[Fragment]
    hits: list[SearchHit]


# What happens while an answer is written


class SnapshotEvent(Output):
    """Always the first event: everything so far. Later events add to it."""

    type: Literal["snapshot"]
    message: Message
    phase: Phase
    #: When this phase began, in milliseconds since 1970.
    since: int


class PhaseEvent(Output):
    type: Literal["phase"]
    phase: Phase
    since: int


class RetryEvent(Output):
    type: Literal["retry"]
    attempt: int
    attempts: int
    delay_ms: int
    code: ErrorCode


class ReasoningEvent(Output):
    type: Literal["reasoning"]
    text: str


class TextEvent(Output):
    type: Literal["text"]
    text: str


class RecalledEvent(Output):
    """Comes before the first word, and again whenever the assistant has looked something up."""

    type: Literal["recalled"]
    recalled: Recalled


class StepEvent(Output):
    """A step that is new, or has changed."""

    type: Literal["step"]
    step: Step


class PlanEvent(Output):
    type: Literal["plan"]
    plan: list[PlanItem]


class DoneEvent(Output):
    """The answer is saved. A title, and what was learned from the question, may still follow."""

    type: Literal["done"]
    message: Message


class TitleEvent(Output):
    type: Literal["title"]
    title: str


class LearnedEvent(Output):
    type: Literal["learned"]
    #: Memories by the question they come from. Earlier questions may be among them.
    learned: dict[str, list[Memory]]


type AnyRunEvent = (
    SnapshotEvent
    | PhaseEvent
    | RetryEvent
    | RecalledEvent
    | StepEvent
    | PlanEvent
    | ReasoningEvent
    | TextEvent
    | DoneEvent
    | TitleEvent
    | LearnedEvent
)


class RunEvent(RootModel[Annotated[AnyRunEvent, Field(discriminator="type")]]):
    """One line of `/api/runs/{id}/events`."""


class ActiveRun(Output):
    #: Also the id of the message being written.
    id: str
    conversation_id: str
    title: str
    model: str
    phase: Phase
    started_at: int
    plan: list[PlanItem]
    #: The step that goes on, or waits for the user.
    step: Step | None


# Models and usage


class ModelInfo(Output):
    id: str
    provider: str
    label: str
    #: What it is called where it comes from.
    origin: str
    context: int
    thinking: list[Thinking]
    default_thinking: Thinking
    vision: bool
    tools: bool
    local: bool
    size: int | None
    exceeds_memory: bool


class ProviderInfo(Output):
    id: str
    label: str
    error: ErrorCode | None
    detail: str
    models: list[ModelInfo]


class ModelOverview(Output):
    providers: list[ProviderInfo]
    #: Used when the user has not chosen a model. null if there is none.
    usual: str | None


class BalanceInfo(Output):
    currency: str
    total: str


class ProviderCheck(Output):
    provider: ProviderInfo
    balance: list[BalanceInfo] | None


class ModelUsage(Output):
    provider: str
    model: str
    requests: int
    failed: int
    input: int
    output: int
    reasoning: int
    cached: int
    #: Requests for which the provider reported no counts, for example because they were stopped.
    uncounted: int


class RecentFailure(Output):
    at: int
    provider: str
    model: str
    code: ErrorCode
    conversation_id: str | None


class UsageOverview(Output):
    since: int
    models: list[ModelUsage]
    #: The latest ten, newest first.
    failures: list[RecentFailure]


# Hands in front of the camera


class HandModel(Output):
    """The file that finds hands in a picture. The page uses it. No picture ever comes to the server."""

    name: str
    #: The site that it is fetched from.
    source: str
    size: int
    installed: bool


# The spatial workspace


class _Placed(Input):
    """Where something is, in pixels of the area that it was arranged in."""

    id: Annotated[str, Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")]
    x: Annotated[int, Field(ge=-20_000, le=20_000)]
    y: Annotated[int, Field(ge=-20_000, le=20_000)]
    w: Annotated[int, Field(ge=1, le=20_000)]
    h: Annotated[int, Field(ge=1, le=20_000)]


class CoreItem(_Placed):
    """The assistant itself, in the middle of everything unless it is moved."""

    kind: Literal["core"]


class TalkItem(_Placed):
    kind: Literal["talk"]
    conversation_id: Annotated[str | None, Field(max_length=40)]


class NowItem(_Placed):
    """What the assistant does at the moment, and what it asks."""

    kind: Literal["now"]


class NoteItem(_Placed):
    kind: Literal["note"]
    text: Annotated[str, Field(max_length=20_000)]


class SourceItem(_Placed):
    """Something from the library to read."""

    kind: Literal["source"]
    source_id: Annotated[str | None, Field(max_length=40)]


type Shape = Literal["cube", "prism", "pyramid", "cylinder", "cone", "sphere", "torus", "dodecahedron"]


class BodyItem(_Placed):
    """A three-dimensional object: one that everybody knows from school, or a file of the user's."""

    kind: Literal["body"]
    shape: Shape
    body_id: Annotated[str | None, Field(max_length=40)]
    #: How it is turned, in radians, and how large it is drawn.
    yaw: Annotated[float, Field(allow_inf_nan=False)]
    pitch: Annotated[float, Field(allow_inf_nan=False)]
    roll: Annotated[float, Field(allow_inf_nan=False)]
    zoom: Annotated[float, Field(ge=0.05, le=20, allow_inf_nan=False)]


type SpaceItem = Annotated[
    CoreItem | TalkItem | NowItem | NoteItem | SourceItem | BodyItem, Field(discriminator="kind")
]


class LayoutText(Input):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    #: The size of the area. In another one, everything is moved so that it fits.
    width: Annotated[int, Field(ge=1, le=20_000)]
    height: Annotated[int, Field(ge=1, le=20_000)]
    #: What lies above comes later.
    items: Annotated[list[SpaceItem], Field(max_length=16)]

    @model_validator(mode="after")
    def once(self) -> Self:
        kinds = [item.kind for item in self.items]
        if len({item.id for item in self.items}) < len(kinds) or any(kinds.count(k) > 1 for k in ("core", "talk")):
            raise ValueError("there is one core, and one conversation at a time")
        return self


class Layout(Output):
    id: str
    name: str
    width: int
    height: int
    items: list[SpaceItem]
    created_at: int
    updated_at: int


type BodyKind = Literal["stl", "obj", "glb"]


class Body(Output):
    id: str
    name: str
    kind: BodyKind
    size: int
    created_at: int


# The server itself


class ServerStatus(Output):
    name: str
    version: str
    started_at: int
    database_bytes: int
    file_bytes: int
    conversations: int
    #: `.env` can be read by other users of this computer.
    env_exposed: bool
    env_path: str
    #: Another version of the program is on trial.
    trial: "CodeTrialOverview | None"


class ErrorInfo(Output):
    code: ErrorCode
    detail: str


class ErrorAnswer(Output):
    error: ErrorInfo


# Skills


class SkillInput(Output):
    """Something that the program of a skill is given."""

    name: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,30}$")]
    kind: Literal["text", "number", "yes_no", "file"]
    about: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
    required: bool


class SkillTest(Output):
    #: Of a program: its inputs as a JSON object, a file as {"name": "a.csv", "text": "…"}. Of a guide: what
    #: somebody asks.
    given: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]
    #: Of a program: lines that have to be in its output. Of a guide: what has to be true of the answer.
    expect: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4_000)]


class SkillResult(Output):
    """What came of a test."""

    passed: bool
    got: str
    why: str
    #: Which model has followed the guide. null for programs.
    model: str | None
    took_ms: int


type SkillName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60, pattern=r'^[^\n"]+$')
]


class SkillText(Input):
    """Everything that makes up a version."""

    name: SkillName
    #: When it should be used.
    purpose: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
    guide: Annotated[str, StringConstraints(strip_whitespace=True, max_length=30_000)]
    #: Python with a function "run". null: it is only a guide.
    program: Annotated[str, StringConstraints(min_length=1, max_length=100_000)] | None
    inputs: Annotated[list[SkillInput], Field(max_length=10)]
    tests: Annotated[list[SkillTest], Field(max_length=10)]
    local_only: bool
    makes_files: bool

    @model_validator(mode="after")
    def _complete(self) -> Self:
        if self.program is None and not self.guide:
            raise ValueError("a skill needs a guide or a program")
        if self.program is None and (self.inputs or self.makes_files):
            raise ValueError("only programs have inputs and make files")
        if len({one.name for one in self.inputs}) != len(self.inputs):
            raise ValueError("every input needs a name of its own")
        return self


class SkillVersion(Output):
    number: int
    name: str
    purpose: str
    guide: str
    program: str | None
    inputs: list[SkillInput]
    tests: list[SkillTest]
    local_only: bool
    makes_files: bool
    author: Literal["creator", "assistant"]
    #: Why the assistant proposes it, and where.
    reason: str
    conversation: ConversationLink | None
    #: Whether it had read something from the web by then, which may have told it what to propose.
    influenced: bool
    made_at: int
    tested_at: int | None
    results: list[SkillResult]
    #: Whether it was tested, and all tests passed.
    passed: bool
    was_on: bool
    #: What the program uses besides Python itself, and what of that is not there.
    needs: list[str]
    missing: list[str]


type SkillField = Literal["name", "purpose", "guide", "program", "inputs", "tests", "local_only", "makes_files"]


class SkillDifference(Output):
    """How a part of a version differs from the same part of another one."""

    field: SkillField
    lines: list[DiffLine]
    hidden: int


class Skill(Output):
    id: str
    #: The version in use, if it is on.
    active: int | None
    #: Newest first.
    versions: list[SkillVersion]
    used: int
    failed: int
    last_used_at: int | None


class SkillChoice(Input):
    number: int
    #: When the version was made that the creator has seen. A draft may have been written anew since.
    made_at: int


class SkillTrial(Input):
    model: ModelId | None


# What the assistant proposes to change about itself

type ProposalKind = Literal["rule", "skill", "code", "nothing"]
#: failed: a tool failed. refused: the user said no. skill: a skill failed. absent: an answer named files that nobody
#: has made.
type ObservationKind = Literal["failed", "refused", "skill", "absent"]


class ObservedCase(Output):
    conversation: ConversationLink
    at: int
    about: str


class Observation(Output):
    """Something that keeps going wrong. It was counted, and no model was asked."""

    id: str
    kind: ObservationKind
    tool: ToolName | None
    error: ErrorCode | None
    skill: str | None
    skill_id: str | None
    #: In how many answers.
    times: int
    first_at: int
    last_at: int
    #: The latest ones. None in a proposal.
    cases: list[ObservedCase]


class Proposal(Output):
    id: str
    #: nothing: the model sees nothing that should change.
    kind: ProposalKind
    text: str
    reason: str
    observation: Observation
    model: str
    made_at: int


class ProposalOverview(Output):
    observations: list[Observation]
    #: Those that nobody has decided about.
    proposals: list[Proposal]


type ObservationId = Annotated[str, StringConstraints(min_length=1, max_length=200)]


class ProposalRequest(Input):
    observation: ObservationId
    model: ModelId | None
    #: What the proposal is written in.
    language: OwnLanguage


class Settled(Input):
    observation: ObservationId


class ProposalChoice(Input):
    #: As the creator wants it to be.
    text: RuleText


# Changes to the program itself

type CodePart = Literal["server", "interface", "texts", "tests"]
#: What stands out in new lines: they start programs or run text as code, reach the internet, change files, or have to
#: do with keys.
type CodeSign = Literal["programs", "internet", "files", "secrets"]
type CheckName = Literal["style", "types", "server_tests", "web_tests", "build"]
type CodeNeed = Literal["sandbox", "python_tools", "node", "node_modules"]
#: open: it is worked on. installed: it is, or was, in use. dropped: it was thrown away.
type CodeStatus = Literal["open", "installed", "dropped"]
#: Why another version did not stay: it could not be put in place, did not start, broke down, nobody said that it
#: works, somebody said that it does not, the computer was switched off, or somebody went back without the page.
type CodeTrouble = Literal[
    "not_possible",
    "not_started",
    "crashed",
    "not_confirmed",
    "not_wanted",
    "interrupted",
    "by_hand",
]


class CodeCheck(Output):
    name: CheckName
    passed: bool
    seconds: float
    #: How many tests have passed.
    tests: int | None
    #: What is wrong. Empty if it passed.
    output: str


class ChangedFile(Output):
    path: str
    #: Stands for what is in it.
    mark: str
    change: Literal["made", "changed", "deleted"]
    part: CodePart
    #: It holds the program together, or is close to the key, the user's files or the internet.
    close: bool
    signs: list[CodeSign]
    added: int
    removed: int


class FileDifference(Output):
    lines: list[DiffLine]
    #: How many more there are.
    hidden: int


class CodeChange(Output):
    """A change to the program, made on a copy of it."""

    id: str
    #: The creator's words.
    wish: str
    status: CodeStatus
    #: Where it is worked on. null if that conversation was deleted.
    conversation_id: str | None
    #: An answer about it is being written.
    working: bool
    files: list[ChangedFile]
    #: Stands for exactly these files. What is installed has to be what the creator has seen.
    mark: str
    #: The results of the last check, if nothing has changed since.
    checks: list[CodeCheck] | None
    #: The results so far, while it is checked.
    checking: list[CodeCheck] | None
    #: It is in use, and nobody has said yet that it works.
    on_trial: bool
    #: The program itself has changed since the copy was made.
    outdated: bool
    #: Why it did not stay when it was installed, and what the server said last.
    trouble: CodeTrouble | None
    said: str
    version: int | None
    created_at: int
    updated_at: int


class CodeVersion(Output):
    number: int
    #: Empty if it did not come from a change made here.
    title: str
    at: int
    change_id: str | None
    #: Whether it has been in use without trouble. A version of a change that nobody has confirmed has not.
    stayed: bool


class CodeTrialOverview(Output):
    """Another version of the program runs, and nobody has said yet that it works."""

    number: int
    title: str
    #: Then the version before comes back.
    until: int


class CodeOverview(Output):
    #: What is missing on this computer to check changes.
    missing: list[CodeNeed]
    #: Whether the server can start itself again.
    can_restart: bool
    trial: CodeTrialOverview | None
    #: Those that are open come first, and then the latest.
    changes: list[CodeChange]
    versions: list[CodeVersion]
    #: The version that is in use. null if the files were changed in another way since.
    current: int | None


class NewCodeChange(Input):
    wish: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=4000)]
    model: ModelId | None


class CodeToInstall(Input):
    #: Of the files that the creator has seen.
    mark: Annotated[str, StringConstraints(max_length=64)]
