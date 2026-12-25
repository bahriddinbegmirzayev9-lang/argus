"""Searching the library: with words that somebody types, and with a question in plain words.

A question is answered from passages that share its rare words, and from those that mean something similar, if
there is a model that can tell. Every function runs inside one transaction of `Database.run`.
"""

import re
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ..common import Connection
from ..schemas import Origin, PassageHit, SourceHits, SourceKind
from ..search import Rarity, any_of, around, met, stems, ways, weight
from .sources import place

#: How much of what a question asks about a passage has to contain. Measured, see `tests/test_relevance.py`.
ENOUGH = 0.4
_CANDIDATES = 80
_MOST_STEMS = 24
#: What the user explained in their own words comes before what others wrote.
_OWN_WORDS = 0.15
_COLUMNS = "SELECT p.*, s.name, s.kind, s.local_only"


# With words


def search(db: Connection, query: str, near: Mapping[int, float] | None = None) -> list[SourceHits]:
    """Sources whose name or text contains every word, best matches first, and then those that mean the same."""
    hits: dict[str, list[PassageHit]] = {}
    typed = ways(query)

    def add(row: sqlite3.Row, starts: Sequence[str], *, by_meaning: bool) -> None:
        found = hits.setdefault(row["source_id"], [])
        if len(found) < 5 and all(hit.passage_id != row["id"] for hit in found):
            found.append(
                PassageHit(
                    passage_id=row["id"],
                    fragments=around(row["text"], starts),
                    by_meaning=by_meaning,
                    **place(row),  # type: ignore[arg-type]
                )
            )

    for expression, starts in typed:
        for row in db.execute(
            "SELECT p.* FROM passage_search s JOIN passages p ON p.id = s.rowid "
            "WHERE passage_search MATCH ? ORDER BY bm25(passage_search) LIMIT 200",
            (expression,),
        ):
            add(row, starts, by_meaning=False)
    for passage_id in sorted(near or {}, key=lambda key: -(near or {})[key])[:20]:
        row = db.execute("SELECT * FROM passages WHERE id = ?", (passage_id,)).fetchone()
        if row is not None:
            add(row, typed[-1].starts if typed else (), by_meaning=True)
    results = []
    for row in db.execute("SELECT id, name FROM sources ORDER BY created_at DESC, seq DESC"):
        names = [around(row["name"], starts, whole=True) for _, starts in typed]
        name = next((parts for parts in names if any(part.hit for part in parts)), None)
        if name is None and row["id"] in hits:
            name = around(row["name"], (), whole=True)
        if name is not None:
            results.append(SourceHits(source_id=row["id"], name=name, hits=hits.get(row["id"], [])))
    order = {source_id: number for number, source_id in enumerate(hits)}
    return sorted(results, key=lambda result: order.get(result.source_id, len(order)))


# With a question


@dataclass(frozen=True, slots=True)
class Found:
    passage_id: int
    source_id: str
    source: str
    kind: SourceKind
    local_only: bool
    text: str
    origin: Origin
    page: int | None
    heading: str | None
    path: str | None
    line: int | None
    start_ms: int | None
    end_ms: int | None
    strength: float
    found_by: tuple[str, ...]


def name_stems(name: str) -> tuple[str, ...]:
    """What the name of a source is about, without the ending of a file."""
    return stems(re.sub(r"\.\w{1,5}$|[_\-.]+", " ", name))


def rarity_of(db: Connection, table: str, everything: int, asked: Sequence[str]) -> Rarity:
    """How much each of these words says in a collection. `table` is the name of its search index."""
    query = f"SELECT count(*) FROM {table} WHERE {table} MATCH ?"  # noqa: S608
    return Rarity(everything, {stem: db.execute(query, (any_of([stem]),)).fetchone()[0] for stem in asked})


def find(
    db: Connection,
    question: Sequence[str],
    limit: int = 12,
    *,
    near: Mapping[int, float] | None = None,
    within: str | None = None,
) -> list[Found]:
    """Passages that say something about what was asked, best first. `question` is what `stems` made of it.

    `near` are passages that mean something similar, each with how strong this is on the same scale. `within` is
    the only source that counts, if there is one.
    """
    near = near or {}
    asked = question[:_MOST_STEMS]
    expression = any_of(asked)
    everything = db.execute("SELECT count(*) FROM passages").fetchone()[0]
    if not everything or (expression is None and not near):
        return []
    rows: dict[int, sqlite3.Row] = {}
    conditions = "s.enabled AND (? IS NULL OR s.id = ?)"
    if expression:
        for row in db.execute(
            f"{_COLUMNS} FROM passage_search i JOIN passages p ON p.id = i.rowid "
            "JOIN sources s ON s.id = p.source_id "
            f"WHERE passage_search MATCH ? AND {conditions} ORDER BY bm25(passage_search) LIMIT ?",
            (expression, within, within, _CANDIDATES),
        ):
            rows[row["id"]] = row
    for passage_id in near:
        if passage_id not in rows:
            row = db.execute(
                f"{_COLUMNS} FROM passages p JOIN sources s ON s.id = p.source_id WHERE p.id = ? AND {conditions}",
                (passage_id, within, within),
            ).fetchone()
            if row is not None:
                rows[passage_id] = row
    rarity = rarity_of(db, "passage_search", everything, asked)
    whole = sum(rarity(stem) for stem in asked) or 1.0
    names = {row["source_id"]: name_stems(row["name"]) for row in rows.values()}
    found: list[Found] = []
    for passage_id, row in rows.items():
        text = f"{row['heading'] or ''}\n{row['path'] or ''}\n{row['text']}"
        hits = met(asked, frozenset((*stems(text), *names[row["source_id"]])))
        by_words = sum(like * rarity(stem) * weight(stem) for stem, like in hits.items()) / whole
        strength = together(by_words, near.get(passage_id, 0.0))
        if strength >= ENOUGH:
            own = _OWN_WORDS if row["kind"] == "explanation" else 0
            found.append(_found(row, strength + own, tuple(hits)))
    return sorted(found, key=lambda item: -item.strength)[:limit]


def _found(row: sqlite3.Row, strength: float, found_by: tuple[str, ...]) -> Found:
    return Found(
        passage_id=row["id"],
        source_id=row["source_id"],
        source=row["name"],
        kind=row["kind"],
        local_only=bool(row["local_only"]),
        text=row["text"].strip(),
        origin=row["origin"],
        strength=strength,
        found_by=found_by,
        **place(row),  # type: ignore[arg-type]
    )


def passage(db: Connection, passage_id: int) -> Found | None:
    """One passage, if answers may use its source."""
    row = db.execute(
        f"{_COLUMNS} FROM passages p JOIN sources s ON s.id = p.source_id WHERE p.id = ? AND s.enabled",
        (passage_id,),
    ).fetchone()
    return _found(row, 0.0, ()) if row else None


def together(by_words: float, by_meaning: float) -> float:
    """What is found in both ways is better than what is found in one of them."""
    return max(by_words, by_meaning) + 0.25 * min(by_words, by_meaning)
