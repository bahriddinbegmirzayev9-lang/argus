"""What an answer is given besides the conversation: memories, and what the library says about the question.

It is chosen once, before an answer begins, and saved with it. For later questions the same material is put in the
same place again, so the model still has what it relied on, and providers can reuse their work on it.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime

from .. import choices
from ..common import Connection, now_ms
from ..knowledge import finding, notes, sources
from ..memory import store as memory
from ..memory.recall import Fitting, gist, recall
from ..providers.base import Model
from ..schemas import GivenNote, GivenPassage, MemoryNote, Message, Place, Recalled
from ..search import questions, stems
from .context import estimate_tokens
from .prompt import written_date

#: How many answers back something may lie and still count as known. Beyond that it may have been left out.
_STILL_KNOWN = 6
MOST_PASSAGES = 8
MOST_NOTES = 8
#: Passages that contradict the ones that fit. They matter, but must not take over the answer.
_MOST_OPPOSED = 3

type Near = Mapping[int, float]


def may_use_memory(db: Connection, conversation_id: str) -> bool:
    row = db.execute("SELECT uses_memory FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
    return bool(row and row["uses_memory"]) and choices.read(db, memory.USUAL_POLICY).use


def always(db: Connection, model: Model) -> list[str]:
    """The notes for every answer that this model may read."""
    found = recall([k for k in memory.active(db) if k.importance == "high" and (model.local or not k.local_only)], "")
    room = min(1500, model.context // 8)
    kept: list[str] = []
    for item in found:
        room -= estimate_tokens(item.kept.text) + 4
        if room < 0:
            break
        kept.append(item.kept.text)
    return kept


def holds_private(db: Connection, message_ids: Sequence[str]) -> bool:
    """Whether answers were given something that only models on this computer may read."""
    marks = ",".join("?" * len(message_ids))
    row = db.execute(
        f"""SELECT EXISTS (
          SELECT 1 FROM message_memories g JOIN memories m ON m.id = g.memory_id
          WHERE g.message_id IN ({marks}) AND m.local_only
          UNION ALL
          SELECT 1 FROM message_passages g JOIN passages p ON p.id = g.passage_id JOIN sources s ON s.id = p.source_id
          WHERE g.message_id IN ({marks}) AND s.local_only
          UNION ALL
          SELECT 1 FROM message_notes g JOIN notes n ON n.id = g.note_id LEFT JOIN sources s ON s.id = n.source_id
          WHERE g.message_id IN ({marks}) AND (n.local_only OR s.local_only))""",  # noqa: S608 - only question marks
        [*message_ids] * 3,
    ).fetchone()
    return bool(row[0])


def pick_memories(db: Connection, question: str, model: Model) -> tuple[list[Fitting], int]:
    """The notes that fit a question, without those for every answer. And how many this model may not read."""
    fitting = [item for item in recall(memory.active(db), question) if not item.always]
    allowed = [item for item in fitting if model.local or not item.kept.local_only]
    return allowed, len(fitting) - len(allowed)


# From the library


@dataclass(slots=True)
class Picked:
    """What the library says about a question, best first."""

    passages: list[finding.Found] = field(default_factory=list)
    learned: list[notes.FoundNote] = field(default_factory=list)
    #: How many of them this model may not read.
    withheld: int = 0


def pick(db: Connection, question: str, model: Model, near: Near | None = None) -> Picked:
    """If a message asks several things, each is also looked up alone, or one would hide the other.

    `near` are passages that mean something similar to the question (see `knowledge.vectors`).
    """
    texts = (question, *questions(question))
    learned: dict[str, notes.FoundNote] = {}
    for text in texts:
        for one in notes.find(db, gist(text)):
            if one.note.id not in learned or learned[one.note.id].strength < one.strength:
                learned[one.note.id] = one
    # A note is often in the user's language and its source in another one. It leads to the words of the source.
    # For this it does not matter whether the user has approved it already.
    led = dict(near or {})
    drafts = [one for text in texts for one in notes.find(db, gist(text), status="draft")]
    for one in (*learned.values(), *drafts):
        if one.note.passage_id is not None:
            led[one.note.passage_id] = max(one.strength, led.get(one.note.passage_id, 0.0))
    best: dict[int, finding.Found] = {}
    for text in texts:
        for item in finding.find(db, gist(text), near=led):
            if item.passage_id not in best or best[item.passage_id].strength < item.strength:
                best[item.passage_id] = item

    picked = Picked()
    room = min(4000, model.context // 5)
    for item in sorted(best.values(), key=lambda item: -item.strength)[:MOST_PASSAGES]:
        if item.local_only and not model.local:
            picked.withheld += 1
            continue
        room -= estimate_tokens(item.text) + 30
        if room < 0 and picked.passages:
            break
        picked.passages.append(item)
    room = max(room, 0) + min(1000, model.context // 20)
    given = {item.passage_id for item in picked.passages}
    for one in sorted(learned.values(), key=lambda one: -one.strength)[:MOST_NOTES]:
        if one.note.local_only and not model.local:
            picked.withheld += one.note.passage_id is None  # Otherwise its passage was counted already.
            continue
        if one.note.passage_id in given and not one.note.edited:
            continue  # The passage says the same, in full.
        room -= estimate_tokens(one.note.text) + estimate_tokens(one.note.quote or "") + 30
        if room < 0:
            break
        picked.learned.append(one)
    return picked


@dataclass(slots=True)
class Numbers:
    """The numbers that passages, notes and web pages have in a conversation. What was given once keeps its number."""

    passages: dict[int, int] = field(default_factory=dict)
    notes: dict[str, int] = field(default_factory=dict)
    #: By their addresses.
    pages: dict[str, int] = field(default_factory=dict)

    @classmethod
    def so_far(cls, path: Sequence[Message]) -> "Numbers":
        given = [message.recalled for message in path if message.recalled is not None]
        return cls(
            {item.passage_id: item.number for one in given for item in one.passages},
            {item.id: item.number for one in given for item in one.notes},
            {item.address: item.number for one in given for item in one.pages},
        )

    def _next(self) -> int:
        return max((*self.passages.values(), *self.notes.values(), *self.pages.values()), default=0) + 1

    def of_passage(self, passage_id: int) -> int:
        return self.passages.setdefault(passage_id, self._next())

    def of_note(self, note_id: str, passage_id: int | None) -> int:
        if passage_id in self.passages:
            return self.passages[passage_id]
        return self.notes.setdefault(note_id, self._next())

    def of_page(self, address: str) -> int:
        return self.pages.setdefault(address, self._next())


def choose(
    db: Connection, path: Sequence[Message], model: Model, *, use_memory: bool, near: Near | None = None
) -> Recalled | None:
    """Decides what the last message of the path, an answer that has not begun yet, is given, and saves it."""
    *before, question, answer = path
    if question.role != "user" or not question.content.strip():
        return None
    recent_ids = {message.id for message in [m for m in before if m.role == "assistant"][-_STILL_KNOWN:]}
    recent = [message.recalled for message in before if message.recalled is not None and message.id in recent_ids]
    numbers = Numbers.so_far(before)
    known_memories = {item.id for given in recent for item in given.memories}
    known_passages = {item.passage_id for given in recent for item in given.passages}
    known_notes = {item.id for given in recent for item in given.notes}

    memories: list[Fitting] = []
    withheld = 0
    if use_memory:
        fitting, withheld = pick_memories(db, question.content, model)
        memories = [item for item in fitting if item.kept.id not in known_memories]
    picked = pick(db, question.content, model, near)
    withheld += picked.withheld
    passages = [
        given_passage(item, numbers.of_passage(item.passage_id))
        for item in picked.passages
        if item.passage_id not in known_passages
    ]
    learned = [
        given_note(item, numbers.of_note(item.note.id, item.note.passage_id))
        for item in picked.learned
        if item.note.id not in known_notes
    ]
    _add_opposed(db, model, numbers, passages, learned, known_passages, known_notes)
    if not memories and not passages and not learned and not withheld:
        return None
    memory.mark_used(db, answer.id, [item.kept.id for item in memories])
    sources.mark_used(db, answer.id, [(item.passage_id, item.number) for item in passages])
    notes.mark_used(db, answer.id, {item.id: item.number for item in learned})
    db.execute("UPDATE messages SET withheld = ? WHERE id = ?", (withheld, answer.id))
    return Recalled(
        memories=[MemoryNote(id=item.kept.id, text=item.kept.text) for item in memories],
        passages=sorted(passages, key=lambda item: item.number),
        notes=sorted(learned, key=lambda item: item.number),
        pages=[],
        contradictions=notes.contradictions(notes.open_conflicts(db), passages, learned),
        withheld=withheld,
    )


def look_up(db: Connection, question: str, model: Model, near: Near | None = None) -> tuple[str, set[int]]:
    """What the library says about a question, as text for the model, and the passages in it. Nothing is saved."""
    picked = pick(db, question, model, near)
    numbers = Numbers()
    passages = [given_passage(item, numbers.of_passage(item.passage_id)) for item in picked.passages]
    learned = [given_note(item, numbers.of_note(item.note.id, item.note.passage_id)) for item in picked.learned]
    _add_opposed(db, model, numbers, passages, learned, (), ())
    given = Recalled(
        memories=[],
        passages=passages,
        notes=learned,
        pages=[],
        contradictions=notes.contradictions(notes.open_conflicts(db), passages, learned),
        withheld=0,
    )
    return _library(db, given, model), {item.passage_id for item in passages}


def look_further(
    db: Connection, answer_id: str, question: str, model: Model, numbers: Numbers, near: Near | None = None
) -> tuple[str, int]:
    """What the library says about something that the assistant wants to know while it works on an answer.

    It is saved with the answer, like what the answer was given at first. Also returns how much was withheld.
    """
    picked = pick(db, question, model, near)
    there = {
        row[0] for row in db.execute("SELECT passage_id FROM message_passages WHERE message_id = ?", (answer_id,))
    }
    noted = {row[0] for row in db.execute("SELECT note_id FROM message_notes WHERE message_id = ?", (answer_id,))}
    passages = [given_passage(item, numbers.of_passage(item.passage_id)) for item in picked.passages]
    learned = [given_note(item, numbers.of_note(item.note.id, item.note.passage_id)) for item in picked.learned]
    _add_opposed(db, model, numbers, passages, learned, there, noted)
    sources.mark_used(
        db,
        answer_id,
        [(item.passage_id, item.number) for item in passages if item.passage_id not in there],
        found=True,
    )
    notes.mark_used(db, answer_id, {item.id: item.number for item in learned if item.id not in noted}, found=True)
    given = Recalled(
        memories=[],
        passages=passages,
        notes=learned,
        pages=[],
        contradictions=notes.contradictions(notes.open_conflicts(db), passages, learned),
        withheld=0,
    )
    return _library(db, given, model), picked.withheld


def _add_opposed(
    db: Connection,
    model: Model,
    numbers: Numbers,
    passages: list[GivenPassage],
    learned: list[GivenNote],
    known_passages: Iterable[int],
    known_notes: Iterable[str],
) -> None:
    """If another source contradicts what was found, the model gets its words too, so that it can say so."""
    here = {item.passage_id for item in passages} | set(known_passages)
    noted = {item.id for item in learned} | set(known_notes)
    added = 0
    for one, other in notes.open_conflicts(db):
        for side, opposite in ((one, other), (other, one)):
            involved = side.passage_id in here or side.note_id in noted
            if not involved or added >= _MOST_OPPOSED:
                continue
            if opposite.passage_id is not None and opposite.passage_id not in here:
                found = finding.passage(db, opposite.passage_id)
                if found is not None and (model.local or not found.local_only):
                    here.add(found.passage_id)
                    passages.append(given_passage(found, numbers.of_passage(found.passage_id)))
                    added += 1
            elif opposite.passage_id is None and opposite.note_id not in noted:
                note = notes.found_note(db, opposite.note_id)
                if note is not None and (model.local or not note.note.local_only):
                    noted.add(opposite.note_id)
                    learned.append(given_note(note, numbers.of_note(opposite.note_id, None)))
                    added += 1


def _place(item: Place | finding.Found) -> dict[str, object]:
    return {name: getattr(item, name) for name in Place.model_fields}


def given_passage(item: finding.Found, number: int) -> GivenPassage:
    return GivenPassage(
        number=number,
        passage_id=item.passage_id,
        source_id=item.source_id,
        source=item.source,
        kind=item.kind,
        origin=item.origin,
        text=item.text,
        **_place(item),  # type: ignore[arg-type]
    )


def given_note(item: notes.FoundNote, number: int) -> GivenNote:
    return GivenNote(
        number=number,
        id=item.note.id,
        text=item.note.text,
        kind=item.note.kind,
        quote=item.note.quote,
        passage_id=item.note.passage_id,
        source_id=item.note.source_id,
        source=item.source,
        **_place(item.note),  # type: ignore[arg-type]
    )


# As text for the model


def blocks(db: Connection, path: Sequence[Message], model: Model, *, use_memory: bool) -> dict[str, str]:
    """The material for each question of the path, by the question's id. Only what this model may read now."""
    found: dict[str, str] = {}
    unread = sources.unread(db, private=model.local)
    for answer in path:
        if answer.role != "assistant" or answer.parent_id is None:
            continue
        parts = []
        if (given_first := _without_found(db, answer)) is not None:
            if use_memory and (remembered := _memories(db, given_first.memories, model)):
                parts.append(f'<memory id="{answer.id}">\n{remembered}\n</memory id="{answer.id}">')
            if given := _library(db, given_first, model):
                parts.append(f'<sources id="{answer.id}">\n{given}\n</sources id="{answer.id}">')
        if parts:
            found[answer.parent_id] = "\n\n".join(parts)
    for question in path:
        if question.role == "user" and unread and (names := _asked_about(question.content, unread)):
            listed = ", ".join(f'"{name}"' for name in names)
            note = f"[In the library, but not read yet or not readable, so you do not know what it says: {listed}]"
            found[question.id] = f"{found[question.id]}\n\n{note}" if question.id in found else note
    return found


def _without_found(db: Connection, answer: Message) -> Recalled | None:
    """What an answer was given before it began. What was looked up later stands in its steps."""
    given = answer.recalled
    if given is None or not answer.steps:
        return given

    def found(table: str, column: str) -> set[object]:
        # The names are written in this program, never taken from outside.
        rows = db.execute(f"SELECT {column} FROM {table} WHERE message_id = ? AND found", (answer.id,))  # noqa: S608
        return {row[0] for row in rows}

    memories, passages = found("message_memories", "memory_id"), found("message_passages", "passage_id")
    learned = found("message_notes", "note_id")
    return given.model_copy(
        update={
            "memories": [item for item in given.memories if item.id not in memories],
            "passages": [item for item in given.passages if item.passage_id not in passages],
            "notes": [item for item in given.notes if item.id not in learned],
        }
    )


def _asked_about(question: str, names: Sequence[str]) -> list[str]:
    """Those sources that a question seems to be about."""
    asked = set(stems(question))
    return [name for name in names if asked & set(finding.name_stems(name))][:5]


def _memories(db: Connection, remembered: Sequence[MemoryNote], model: Model) -> str:
    lines = []
    for item in remembered:
        row = db.execute(
            "SELECT text, updated_at FROM memories WHERE id = ? AND status = 'active' AND (NOT local_only OR ?) "
            "AND (expires_at IS NULL OR expires_at > ?)",
            (item.id, model.local, now_ms()),
        ).fetchone()
        if row is not None:
            noted = written_date(datetime.fromtimestamp(row["updated_at"] / 1000).astimezone())
            lines.append(f"- {' '.join(row['text'].split())} (noted {noted})")
    return "\n".join(lines)


def clock(ms: int) -> str:
    seconds = ms // 1000
    hours, minutes, seconds = seconds // 3600, seconds // 60 % 60, seconds % 60
    return f"{hours}:{minutes:02}:{seconds:02}" if hours else f"{minutes}:{seconds:02}"


_ORIGIN = {"text": "", "heard": "written down from speech", "seen": "described from a picture"}


def where(item: Place) -> str:
    """The place in a source, in words."""
    parts = [
        f"page {item.page}" if item.page else "",
        item.path or "",
        f"line {item.line}" if item.line else "",
        f"at {clock(item.start_ms)}" if item.start_ms is not None else "",
        item.heading or "",
    ]
    return ", ".join(part for part in parts if part)


def _library(db: Connection, given: Recalled, model: Model) -> str:
    parts: dict[int, str] = {}
    allowed = sources.readable(db, private=model.local)
    for item in given.passages:
        about = allowed.get(item.source_id)
        if about is None:
            continue
        notes_on_it = [_ORIGIN[item.origin], "this source could only be read in part" if about.partly else ""]
        head = ", ".join(part for part in (item.source, where(item)) if part)
        remarks = "; ".join(part for part in notes_on_it if part)
        parts[item.number] = f"[{item.number}] {head}{f' ({remarks})' if remarks else ''}\n{item.text}"
    for note in given.notes:
        if note.source_id is not None and note.source_id not in allowed:
            continue
        if note.source_id is None:
            text = f"The user's own words: {note.text}"
            text += f"\nThey say this instead of: {note.quote}" if note.kind == "correction" and note.quote else ""
        else:
            head = ", ".join(part for part in (note.source or "", where(note)) if part)
            text = f"Learned from {head}, and approved by the user: {note.text}"
        if note.number in parts:
            parts[note.number] += f"\n{text}"
        else:
            parts[note.number] = f"[{note.number}] {text}"
    against = [
        f"[{a}] and [{b}] contradict each other. Tell the user so, with what each of them says."
        for a, b in given.contradictions
        if a in parts and b in parts
    ]
    return "\n\n".join([*(parts[number] for number in sorted(parts)), *against])
