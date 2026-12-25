import sqlite3
import stat
from functools import partial
from pathlib import Path

import pytest

from argus import db as module
from argus.chat import store
from argus.db import Database, DatabaseTooNew
from argus.knowledge import finding, sources


def opened(path: Path) -> Database:
    database = Database(path)
    database.open()
    return database


def test_a_failure_undoes_everything(tmp_path: Path) -> None:
    database = opened(tmp_path / "zehn.db")

    def work(db: sqlite3.Connection) -> None:
        db.execute("INSERT INTO conversations (id, title, created_at, updated_at) VALUES ('a', 't', 1, 1)")
        raise RuntimeError

    with pytest.raises(RuntimeError):
        database.run_now(work)
    assert database.run_now(lambda db: db.execute("SELECT count(*) FROM conversations").fetchone()[0]) == 0
    database.close()


def test_only_the_owner_can_read_it(tmp_path: Path) -> None:
    opened(tmp_path / "data" / "zehn.db").close()
    assert stat.S_IMODE((tmp_path / "data" / "zehn.db").stat().st_mode) == 0o600
    assert stat.S_IMODE((tmp_path / "data").stat().st_mode) == 0o700


def test_a_newer_database_is_refused_and_untouched(tmp_path: Path) -> None:
    database = opened(tmp_path / "zehn.db")
    database.close()
    with sqlite3.connect(tmp_path / "zehn.db") as raw:
        raw.execute("PRAGMA user_version = 999")
    raw.close()
    with pytest.raises(DatabaseTooNew):
        opened(tmp_path / "zehn.db")


def test_updates_make_a_copy_first(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = module.migrations()
    database = opened(tmp_path / "zehn.db")
    database.run_now(
        lambda db: db.execute(
            "INSERT INTO conversations (id, title, created_at, updated_at) VALUES ('a', 'kept', 1, 1)"
        )
    )
    database.close()
    version = first[-1][0]
    monkeypatch.setattr(module, "migrations", lambda: [*first, (version + 1, "CREATE TABLE extra (x) STRICT")])
    # STRICT tables need a type, so this update fails: nothing may change, and the copy must exist.
    with pytest.raises(sqlite3.Error):
        opened(tmp_path / "zehn.db")
    monkeypatch.setattr(module, "migrations", lambda: [*first, (version + 1, "CREATE TABLE extra (x INT) STRICT;")])
    database = opened(tmp_path / "zehn.db")
    assert database.run_now(lambda db: db.execute("SELECT title FROM conversations").fetchone()[0]) == "kept"
    assert database.run_now(lambda db: db.execute("PRAGMA user_version").fetchone()[0]) == version + 1
    database.close()
    copies = list((tmp_path / "backups").iterdir())
    assert len(copies) == 2
    assert all(stat.S_IMODE((copy / "zehn.db").stat().st_mode) == 0o600 for copy in copies)
    assert all(stat.S_IMODE(copy.stat().st_mode) == 0o700 for copy in copies)


OLD = """
INSERT INTO conversations (id, title, created_at, updated_at, leaf_id) VALUES ('c1', 'Тошкент сафари', 1, 2, 'a1');
INSERT INTO messages (id, conversation_id, parent_id, role, content, status, created_at)
  VALUES ('q1', 'c1', NULL, 'user', 'Қаерга борсам бўлади?', 'complete', 1);
INSERT INTO messages (id, conversation_id, parent_id, role, content, status, created_at, provider, model)
  VALUES ('a1', 'c1', 'q1', 'assistant', 'Чорсу бозорига.', 'complete', 2, 'deepseek', 'deepseek-flash');
INSERT INTO usage (at, conversation_id, provider, model, purpose, input_tokens, output_tokens, duration_ms)
  VALUES (2, 'c1', 'deepseek', 'deepseek-flash', 'chat', 11, 7, 900);
"""


def test_an_older_database_keeps_everything_and_is_searched_anew(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    everything = module.migrations()
    monkeypatch.setattr(module, "migrations", lambda: everything[:1])
    opened(tmp_path / "zehn.db").close()
    with sqlite3.connect(tmp_path / "zehn.db") as raw:
        raw.executescript(OLD)
    raw.close()
    monkeypatch.setattr(module, "migrations", lambda: everything)
    database = opened(tmp_path / "zehn.db")
    conversation = database.run_now(lambda db: store.conversation(db, "c1"))
    assert [message.content for message in conversation.messages] == ["Қаерга борсам бўлади?", "Чорсу бозорига."]
    assert conversation.uses_memory
    # What was written in Cyrillic is now found with Latin letters too.
    for query in ("Чорсу", "chorsu", "Toshkent"):
        assert [found.conversation.id for found in database.run_now(partial(store.search, query=query))] == ["c1"]
    [used] = database.run_now(lambda db: store.usage_since(db, 0)).models
    assert (used.input, used.output) == (11, 7)
    assert database.run_now(lambda db: db.execute("PRAGMA foreign_key_check").fetchall()) == []
    database.close()


DOCUMENTS = """
INSERT INTO documents
  (id, name, media_type, size, pages, text_chars, kept_chars, digest, enabled, local_only, created_at)
  VALUES ('d1', 'ijara.pdf', 'application/pdf', 900, 2, 40, 40, 'abc', 0, 1, 5);
INSERT INTO passages (id, document_id, position, text, page, heading)
  VALUES (7, 'd1', 0, 'Oylik ijara haqi 4 500 000 soʻm.', 1, 'Toʻlov'), (8, 'd1', 1, 'Muddat bir yil.', 2, NULL);
INSERT INTO passage_search (rowid, text) VALUES (7, 'oylik ijara haqi 4 500 000 som'), (8, 'muddat bir yil');
INSERT INTO message_passages (message_id, passage_id, number) VALUES ('a1', 7, 1);
"""


def test_documents_become_sources(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    everything = module.migrations()
    monkeypatch.setattr(module, "migrations", lambda: everything[:2])
    opened(tmp_path / "zehn.db").close()
    with sqlite3.connect(tmp_path / "zehn.db") as raw:
        raw.executescript(OLD + DOCUMENTS)
    raw.close()
    monkeypatch.setattr(module, "migrations", lambda: everything)
    database = opened(tmp_path / "zehn.db")
    [source] = database.run_now(sources.sources)
    assert (source.name, source.kind, source.pages, source.passages) == ("ijara.pdf", "document", 2, 2)
    assert (source.enabled, source.local_only, source.original, source.used_count) == (False, True, False, 1)
    assert (source.reading.state, source.read_at) == ("done", 5)
    [first, _] = database.run_now(partial(sources.read, source_id="d1")).passages
    assert (first.id, first.page, first.heading, first.origin) == (7, 1, "Toʻlov", "text")
    # Answers still know what they were given, and it is still found.
    answer = database.run_now(lambda db: store.conversation(db, "c1")).messages[1]
    assert answer.recalled and [item.passage_id for item in answer.recalled.passages] == [7]
    assert [found.source_id for found in database.run_now(partial(finding.search, query="ijara haqi"))] == ["d1"]
    assert database.run_now(lambda db: db.execute("PRAGMA foreign_key_check").fetchall()) == []
    database.close()


STEPS = """
INSERT INTO steps (id, message_id, turn, text_at, reasoning_at, call_id, tool, arguments, about, effect, status,
  began_at) VALUES ('s1', 'a1', 0, 0, 0, 'c1', 'write_file', '{}', 'work/a.txt', 'make', 'done', 5);
INSERT INTO file_changes (id, step_id, at, kind, path, size) VALUES
  ('f1', 's1', 5, 'made', '/work/a.txt', 3), ('f2', NULL, 6, 'made', '/work/b.txt', 3);
"""


def test_steps_keep_what_belongs_to_them(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The kinds of effects are a rule of the table, which is made anew for a new kind."""
    everything = module.migrations()
    for number, more in ((1, OLD), (7, STEPS)):
        monkeypatch.setattr(module, "migrations", lambda number=number: everything[:number])
        opened(tmp_path / "zehn.db").close()
        with sqlite3.connect(tmp_path / "zehn.db") as raw:
            raw.executescript(more)
        raw.close()
    monkeypatch.setattr(module, "migrations", lambda: everything)
    database = opened(tmp_path / "zehn.db")

    def look(db: sqlite3.Connection) -> list[tuple[str, str | None]]:
        db.execute("UPDATE steps SET effect = 'control' WHERE id = 's1'")
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        return [tuple(row) for row in db.execute("SELECT id, step_id FROM file_changes ORDER BY id")]

    assert database.run_now(look) == [("f1", "s1"), ("f2", None)]
    # The link still works in both directions.
    database.run_now(lambda db: db.execute("DELETE FROM steps"))
    assert database.run_now(lambda db: db.execute("SELECT count(step_id) FROM file_changes").fetchone()[0]) == 0
    database.close()
