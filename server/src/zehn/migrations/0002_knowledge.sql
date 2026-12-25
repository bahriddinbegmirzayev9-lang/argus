-- What the assistant knows about the user, what it can look up in their documents, and how it should behave.

CREATE TABLE memories (
  seq              INTEGER PRIMARY KEY,
  id               TEXT NOT NULL UNIQUE,
  text             TEXT NOT NULL,
  category         TEXT NOT NULL CHECK (category IN
                     ('preference', 'person', 'project', 'procedure', 'summary', 'reference')),
  -- high: in every answer. normal: when it fits. low: only when it fits closely.
  importance       TEXT NOT NULL CHECK (importance IN ('high', 'normal', 'low')),
  -- 'suggested' waits for the user's decision. 'paused' is kept, but not used.
  status           TEXT NOT NULL CHECK (status IN ('suggested', 'active', 'paused')),
  -- Only models on this computer may read it.
  local_only       INTEGER NOT NULL DEFAULT 0 CHECK (local_only IN (0, 1)),
  -- Words that bring it to mind besides its own, separated by spaces. NULL until they have been looked for.
  cues             TEXT,
  -- Whether it has been compared with the others since its text last changed.
  compared         INTEGER NOT NULL DEFAULT 0 CHECK (compared IN (0, 1)),
  source           TEXT NOT NULL CHECK (source IN ('user', 'conversation', 'import')),
  conversation_id  TEXT REFERENCES conversations (id) ON DELETE SET NULL,
  message_id       TEXT REFERENCES messages (id) ON DELETE SET NULL,
  quote            TEXT,
  -- The memory that a suggestion would correct.
  replaces         TEXT REFERENCES memories (id) ON DELETE SET NULL,
  created_at       INTEGER NOT NULL,
  updated_at       INTEGER NOT NULL,
  expires_at       INTEGER,
  used_at          INTEGER,
  used_count       INTEGER NOT NULL DEFAULT 0
) STRICT;
CREATE INDEX memories_message ON memories (message_id);
CREATE INDEX memories_conversation ON memories (conversation_id);
CREATE INDEX memories_replaces ON memories (replaces);

-- Former texts, and where each came from. Any of them can be brought back.
CREATE TABLE memory_history (
  seq              INTEGER PRIMARY KEY,
  memory_id        TEXT NOT NULL REFERENCES memories (id) ON DELETE CASCADE,
  text             TEXT NOT NULL,
  since            INTEGER NOT NULL,
  until            INTEGER NOT NULL,
  changed_by       TEXT NOT NULL CHECK (changed_by IN ('user', 'conversation')),
  conversation_id  TEXT REFERENCES conversations (id) ON DELETE SET NULL,
  message_id       TEXT REFERENCES messages (id) ON DELETE SET NULL,
  quote            TEXT
) STRICT;
CREATE INDEX memory_history_of ON memory_history (memory_id, seq);
CREATE INDEX memory_history_conversation ON memory_history (conversation_id);
CREATE INDEX memory_history_message ON memory_history (message_id);

-- Two memories that cannot both be true. The one with the smaller id is always `a`.
CREATE TABLE memory_conflicts (
  a         TEXT NOT NULL REFERENCES memories (id) ON DELETE CASCADE,
  b         TEXT NOT NULL REFERENCES memories (id) ON DELETE CASCADE,
  reason    TEXT NOT NULL,
  found_at  INTEGER NOT NULL,
  -- The user said that both are right.
  settled   INTEGER NOT NULL DEFAULT 0 CHECK (settled IN (0, 1)),
  PRIMARY KEY (a, b),
  CHECK (a < b)
) STRICT;
CREATE INDEX memory_conflicts_b ON memory_conflicts (b);

-- What a model was given for an answer.
CREATE TABLE message_memories (
  message_id  TEXT NOT NULL REFERENCES messages (id) ON DELETE CASCADE,
  memory_id   TEXT NOT NULL REFERENCES memories (id) ON DELETE CASCADE,
  position    INTEGER NOT NULL,
  PRIMARY KEY (message_id, memory_id)
) STRICT;
CREATE INDEX message_memories_memory ON message_memories (memory_id);

CREATE TABLE documents (
  seq         INTEGER PRIMARY KEY,
  id          TEXT NOT NULL UNIQUE,
  name        TEXT NOT NULL,
  media_type  TEXT NOT NULL,
  size        INTEGER NOT NULL,
  pages       INTEGER,
  -- How long the text was before it was cut, and how much of it is kept.
  text_chars  INTEGER NOT NULL,
  kept_chars  INTEGER NOT NULL,
  -- SHA-256 of the file, to notice one that is already here.
  digest      TEXT NOT NULL UNIQUE,
  enabled     INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
  local_only  INTEGER NOT NULL DEFAULT 1 CHECK (local_only IN (0, 1)),
  created_at  INTEGER NOT NULL
) STRICT;

-- A document, cut into pieces that follow each other. Together they are its whole text.
CREATE TABLE passages (
  id           INTEGER PRIMARY KEY AUTOINCREMENT,
  document_id  TEXT NOT NULL REFERENCES documents (id) ON DELETE CASCADE,
  position     INTEGER NOT NULL,
  text         TEXT NOT NULL,
  page         INTEGER,
  heading      TEXT
) STRICT;
CREATE UNIQUE INDEX passages_of ON passages (document_id, position);

CREATE VIRTUAL TABLE passage_search USING fts5 (text, tokenize = 'unicode61 remove_diacritics 0');
INSERT INTO passage_search (passage_search, rank) VALUES ('secure-delete', 1);
CREATE TRIGGER passages_unindex AFTER DELETE ON passages BEGIN
  DELETE FROM passage_search WHERE rowid = OLD.id;
END;

CREATE TABLE message_passages (
  message_id  TEXT NOT NULL REFERENCES messages (id) ON DELETE CASCADE,
  passage_id  INTEGER NOT NULL REFERENCES passages (id) ON DELETE CASCADE,
  -- As in "[3]". A passage keeps its number for the rest of a conversation.
  number      INTEGER NOT NULL,
  PRIMARY KEY (message_id, passage_id)
) STRICT;
CREATE INDEX message_passages_passage ON message_passages (passage_id);

CREATE TABLE rules (
  id          TEXT PRIMARY KEY,
  text        TEXT NOT NULL,
  enabled     INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
  position    INTEGER NOT NULL,
  created_at  INTEGER NOT NULL,
  updated_at  INTEGER NOT NULL
) STRICT;

-- Settings of the assistant itself, as JSON. Those of the interface stay in the browser.
CREATE TABLE choices (
  name   TEXT PRIMARY KEY,
  value  TEXT NOT NULL
) STRICT;

-- Every change to the assistant, and who made it. It can only grow.
CREATE TABLE journal (
  seq      INTEGER PRIMARY KEY,
  id       TEXT NOT NULL UNIQUE,
  at       INTEGER NOT NULL,
  actor    TEXT NOT NULL,
  action   TEXT NOT NULL,
  -- The rule, document or backup it was about.
  subject  TEXT,
  -- JSON: a list of [field, before, after].
  details  TEXT NOT NULL DEFAULT '[]',
  -- The creator's own words that led to it.
  command  TEXT,
  -- The entry that this one takes back.
  undoes   TEXT
) STRICT;
CREATE INDEX journal_undoes ON journal (undoes);
CREATE TRIGGER journal_is_not_changed BEFORE UPDATE ON journal BEGIN
  SELECT RAISE(ABORT, 'the journal can only grow');
END;
CREATE TRIGGER journal_is_not_shortened BEFORE DELETE ON journal BEGIN
  SELECT RAISE(ABORT, 'the journal can only grow');
END;

ALTER TABLE conversations ADD COLUMN uses_memory INTEGER NOT NULL DEFAULT 1 CHECK (uses_memory IN (0, 1));
-- On an answer: how much would have helped, but may only be read by models on this computer.
ALTER TABLE messages ADD COLUMN withheld INTEGER NOT NULL DEFAULT 0;
-- On a question: whether it has been looked through for something worth remembering.
ALTER TABLE messages ADD COLUMN examined INTEGER NOT NULL DEFAULT 0 CHECK (examined IN (0, 1));

-- Requests to models now also serve other purposes than answers and titles.
CREATE TABLE usage_now (
  seq               INTEGER PRIMARY KEY,
  at                INTEGER NOT NULL,
  conversation_id   TEXT REFERENCES conversations (id) ON DELETE SET NULL,
  provider          TEXT NOT NULL,
  model             TEXT NOT NULL,
  purpose           TEXT NOT NULL,
  input_tokens      INTEGER,
  output_tokens     INTEGER,
  reasoning_tokens  INTEGER,
  cached_tokens     INTEGER,
  duration_ms       INTEGER NOT NULL,
  first_token_ms    INTEGER,
  error             TEXT
) STRICT;
INSERT INTO usage_now SELECT * FROM usage;
DROP TABLE usage;
ALTER TABLE usage_now RENAME TO usage;
CREATE INDEX usage_at ON usage (at);

-- Search now reads Cyrillic as Latin letters, so what is already there is written again.
DELETE FROM message_search;
INSERT INTO message_search (rowid, text)
  SELECT m.seq, simplify(m.content || ' ' || coalesce((
    SELECT group_concat(a.name, ' ') FROM message_attachments l JOIN attachments a ON a.id = l.attachment_id
    WHERE l.message_id = m.id), ''))
  FROM messages m WHERE m.status != 'running';
DELETE FROM title_search;
INSERT INTO title_search (rowid, text) SELECT seq, simplify(title) FROM conversations;
