-- The Learning Center: sources of every kind instead of documents only, what is learned from them, and tests.

ALTER TABLE documents RENAME TO sources;
ALTER TABLE passages RENAME COLUMN document_id TO source_id;
-- Passages keep their id when a source is read again, so two of them can briefly have the same position.
DROP INDEX passages_of;
CREATE INDEX passages_of ON passages (source_id, position);

CREATE TABLE subjects (
  id          TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  created_at  INTEGER NOT NULL
) STRICT;

CREATE TABLE topics (
  id          TEXT PRIMARY KEY,
  subject_id  TEXT NOT NULL REFERENCES subjects (id) ON DELETE CASCADE,
  name        TEXT NOT NULL,
  created_at  INTEGER NOT NULL
) STRICT;
CREATE INDEX topics_subject ON topics (subject_id);

ALTER TABLE sources ADD COLUMN kind TEXT NOT NULL DEFAULT 'document' CHECK (kind IN
  ('document', 'picture', 'audio', 'video', 'page', 'repository', 'explanation'));
ALTER TABLE sources ADD COLUMN subject_id TEXT REFERENCES subjects (id) ON DELETE SET NULL;
ALTER TABLE sources ADD COLUMN author TEXT;
-- Where it was fetched from. `digest` is that of the file, or of this address.
ALTER TABLE sources ADD COLUMN address TEXT;
-- Which state of it was read: a commit, or when a page was last changed.
ALTER TABLE sources ADD COLUMN version TEXT;
-- The language that is spoken or written in it: uz, ru, en, or another code.
ALTER TABLE sources ADD COLUMN language TEXT;
ALTER TABLE sources ADD COLUMN duration_ms INTEGER;
ALTER TABLE sources ADD COLUMN files INTEGER;
-- The name of the original in the folder of this source, as long as it is kept.
ALTER TABLE sources ADD COLUMN original TEXT;
-- JSON: which parts could not be read, and why.
ALTER TABLE sources ADD COLUMN gaps TEXT NOT NULL DEFAULT '[]';
-- NULL until it has been read. Nothing may claim to know what it says before that.
ALTER TABLE sources ADD COLUMN read_at INTEGER;
UPDATE sources SET read_at = created_at;
CREATE INDEX sources_subject ON sources (subject_id);

-- In a repository: the file, and the line at which the passage begins.
ALTER TABLE passages ADD COLUMN path TEXT;
ALTER TABLE passages ADD COLUMN line INTEGER;
-- In a recording, in milliseconds. `times` is JSON: pairs of a place in the text and the moment it is said.
ALTER TABLE passages ADD COLUMN start_ms INTEGER;
ALTER TABLE passages ADD COLUMN end_ms INTEGER;
ALTER TABLE passages ADD COLUMN times TEXT;
-- 'heard' was written down from speech, and 'seen' is what a model read or saw in a picture. Both can be mistaken.
ALTER TABLE passages ADD COLUMN origin TEXT NOT NULL DEFAULT 'text' CHECK (origin IN ('text', 'heard', 'seen'));
-- Whether a model has looked through it for what is worth learning.
ALTER TABLE passages ADD COLUMN studied INTEGER NOT NULL DEFAULT 0 CHECK (studied IN (0, 1));

-- Pictures, pages that are pictures, and moments of videos. The files are in the folder of the source.
CREATE TABLE pictures (
  id          TEXT PRIMARY KEY,
  source_id   TEXT NOT NULL REFERENCES sources (id) ON DELETE CASCADE,
  position    INTEGER NOT NULL,
  media_type  TEXT NOT NULL,
  width       INTEGER NOT NULL,
  height      INTEGER NOT NULL,
  page        INTEGER,
  at_ms       INTEGER,
  -- What it shows, in words.
  passage_id  INTEGER REFERENCES passages (id) ON DELETE SET NULL
) STRICT;
CREATE INDEX pictures_of ON pictures (source_id, position);
CREATE INDEX pictures_passage ON pictures (passage_id);

-- The meaning of a passage as numbers, to find it with other words or in another language.
CREATE TABLE passage_vectors (
  passage_id  INTEGER PRIMARY KEY REFERENCES passages (id) ON DELETE CASCADE,
  model       TEXT NOT NULL,
  vector      BLOB NOT NULL
) STRICT;

-- What there is to do for the sources, and what became of it.
CREATE TABLE work (
  seq          INTEGER PRIMARY KEY,
  id           TEXT NOT NULL UNIQUE,
  source_id    TEXT NOT NULL REFERENCES sources (id) ON DELETE CASCADE,
  task         TEXT NOT NULL CHECK (task IN ('read', 'study')),
  state        TEXT NOT NULL CHECK (state IN ('waiting', 'running', 'done', 'failed', 'stopped')),
  -- JSON: how it was asked for, such as the language or the model.
  wishes       TEXT NOT NULL,
  error        TEXT,
  detail       TEXT NOT NULL DEFAULT '',
  created_at   INTEGER NOT NULL,
  started_at   INTEGER,
  finished_at  INTEGER
) STRICT;
CREATE INDEX work_of ON work (source_id, task, seq);
CREATE INDEX work_open ON work (state) WHERE state IN ('waiting', 'running');
INSERT INTO work (id, source_id, task, state, wishes, created_at, started_at, finished_at)
  SELECT lower(hex(randomblob(8))), id, 'read', 'done', '{}', created_at, created_at, created_at FROM sources;

-- What was learned: one statement each, with the words of the source that it rests on.
CREATE TABLE notes (
  seq         INTEGER PRIMARY KEY,
  id          TEXT NOT NULL UNIQUE,
  topic_id    TEXT NOT NULL REFERENCES topics (id) ON DELETE CASCADE,
  -- NULL for what the user says themselves.
  source_id   TEXT REFERENCES sources (id) ON DELETE CASCADE,
  passage_id  INTEGER REFERENCES passages (id) ON DELETE SET NULL,
  kind        TEXT NOT NULL CHECK (kind IN ('fact', 'definition', 'procedure', 'example', 'correction')),
  text        TEXT NOT NULL,
  -- The words of the source. For a correction: what was wrong.
  quote       TEXT,
  -- Only what the user approved counts as known.
  status      TEXT NOT NULL CHECK (status IN ('draft', 'approved', 'paused')),
  -- The source was read again and no longer says this.
  outdated    INTEGER NOT NULL DEFAULT 0 CHECK (outdated IN (0, 1)),
  -- What it has been compared with since its text last changed: 0 nothing, 1 what any model may see, 2 everything.
  compared    INTEGER NOT NULL DEFAULT 0 CHECK (compared IN (0, 1, 2)),
  local_only  INTEGER NOT NULL DEFAULT 0 CHECK (local_only IN (0, 1)),
  edited      INTEGER NOT NULL DEFAULT 0 CHECK (edited IN (0, 1)),
  created_at  INTEGER NOT NULL,
  updated_at  INTEGER NOT NULL
) STRICT;
CREATE INDEX notes_topic ON notes (topic_id);
CREATE INDEX notes_source ON notes (source_id);
CREATE INDEX notes_passage ON notes (passage_id);

CREATE VIRTUAL TABLE note_search USING fts5 (text, tokenize = 'unicode61 remove_diacritics 0');
INSERT INTO note_search (note_search, rank) VALUES ('secure-delete', 1);
CREATE TRIGGER notes_unindex AFTER DELETE ON notes BEGIN
  DELETE FROM note_search WHERE rowid = OLD.seq;
END;

-- The meaning of a statement as numbers, as for passages.
CREATE TABLE note_vectors (
  note_id  TEXT NOT NULL PRIMARY KEY REFERENCES notes (id) ON DELETE CASCADE,
  model    TEXT NOT NULL,
  vector   BLOB NOT NULL
) STRICT;
CREATE TRIGGER notes_mean_something_else AFTER UPDATE OF text ON notes BEGIN
  DELETE FROM note_vectors WHERE note_id = OLD.id;
END;

-- Two sources about the same thing: they agree, or cannot both be right. The smaller id is always `a`.
CREATE TABLE note_relations (
  a         TEXT NOT NULL REFERENCES notes (id) ON DELETE CASCADE,
  b         TEXT NOT NULL REFERENCES notes (id) ON DELETE CASCADE,
  relation  TEXT NOT NULL CHECK (relation IN ('agree', 'conflict')),
  reason    TEXT NOT NULL,
  found_at  INTEGER NOT NULL,
  -- The user has decided about this conflict.
  settled   INTEGER NOT NULL DEFAULT 0 CHECK (settled IN (0, 1)),
  PRIMARY KEY (a, b),
  CHECK (a < b)
) STRICT;
CREATE INDEX note_relations_b ON note_relations (b);

-- What was learned and was given to a model for an answer. The passage behind it has the number.
CREATE TABLE message_notes (
  message_id  TEXT NOT NULL REFERENCES messages (id) ON DELETE CASCADE,
  note_id     TEXT NOT NULL REFERENCES notes (id) ON DELETE CASCADE,
  number      INTEGER NOT NULL,
  PRIMARY KEY (message_id, note_id)
) STRICT;
CREATE INDEX message_notes_note ON message_notes (note_id);

CREATE TABLE quizzes (
  seq         INTEGER PRIMARY KEY,
  id          TEXT NOT NULL UNIQUE,
  name        TEXT NOT NULL,
  -- What it is about: a source, or a topic.
  source_id   TEXT REFERENCES sources (id) ON DELETE CASCADE,
  topic_id    TEXT REFERENCES topics (id) ON DELETE CASCADE,
  language    TEXT NOT NULL,
  model       TEXT NOT NULL,
  -- Whether a question was made from something that only models on this computer may read.
  local_only  INTEGER NOT NULL DEFAULT 0 CHECK (local_only IN (0, 1)),
  created_at  INTEGER NOT NULL,
  CHECK ((source_id IS NULL) != (topic_id IS NULL))
) STRICT;
CREATE INDEX quizzes_source ON quizzes (source_id);
CREATE INDEX quizzes_topic ON quizzes (topic_id);

CREATE TABLE quiz_items (
  id           TEXT PRIMARY KEY,
  quiz_id      TEXT NOT NULL REFERENCES quizzes (id) ON DELETE CASCADE,
  position     INTEGER NOT NULL,
  kind         TEXT NOT NULL CHECK (kind IN ('choice', 'short', 'exercise')),
  question     TEXT NOT NULL,
  -- JSON: the answers to choose from.
  options      TEXT NOT NULL DEFAULT '[]',
  -- The right answer. For a choice it is one of the options, word for word.
  answer       TEXT NOT NULL,
  -- JSON: what a good solution of an exercise contains.
  criteria     TEXT NOT NULL DEFAULT '[]',
  -- The words of the source that contain the answer, and where they stand.
  quote        TEXT NOT NULL,
  passage_id   INTEGER REFERENCES passages (id) ON DELETE SET NULL
) STRICT;
CREATE INDEX quiz_items_of ON quiz_items (quiz_id, position);
CREATE INDEX quiz_items_passage ON quiz_items (passage_id);

-- Taken by the user, or by Zehn, which has to find the answers like in a conversation.
CREATE TABLE quiz_attempts (
  id           TEXT PRIMARY KEY,
  quiz_id      TEXT NOT NULL REFERENCES quizzes (id) ON DELETE CASCADE,
  taker        TEXT NOT NULL CHECK (taker IN ('user', 'zehn')),
  model        TEXT,
  started_at   INTEGER NOT NULL,
  finished_at  INTEGER
) STRICT;
CREATE INDEX quiz_attempts_of ON quiz_attempts (quiz_id, started_at);

CREATE TABLE quiz_answers (
  attempt_id  TEXT NOT NULL REFERENCES quiz_attempts (id) ON DELETE CASCADE,
  item_id     TEXT NOT NULL REFERENCES quiz_items (id) ON DELETE CASCADE,
  answer      TEXT NOT NULL,
  verdict     TEXT NOT NULL CHECK (verdict IN ('right', 'partly', 'wrong')),
  remark      TEXT NOT NULL DEFAULT '',
  -- JSON: which criteria of an exercise were met.
  met         TEXT NOT NULL DEFAULT '[]',
  -- For Zehn: whether it found the passage that the question was made from.
  found       INTEGER CHECK (found IN (0, 1)),
  at          INTEGER NOT NULL,
  PRIMARY KEY (attempt_id, item_id)
) STRICT;
CREATE INDEX quiz_answers_item ON quiz_answers (item_id);
