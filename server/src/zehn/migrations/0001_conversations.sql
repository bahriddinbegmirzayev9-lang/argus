CREATE TABLE conversations (
  seq         INTEGER PRIMARY KEY,
  id          TEXT NOT NULL UNIQUE,
  title       TEXT NOT NULL,
  -- Who chose the title. The model may replace an automatic one, never the user's.
  title_by    TEXT NOT NULL DEFAULT 'auto' CHECK (title_by IN ('auto', 'model', 'user')),
  pinned      INTEGER NOT NULL DEFAULT 0 CHECK (pinned IN (0, 1)),
  archived    INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1)),
  group_name  TEXT,
  -- The last message of the version on screen.
  leaf_id     TEXT,
  created_at  INTEGER NOT NULL,
  updated_at  INTEGER NOT NULL
) STRICT;
CREATE INDEX conversations_recent ON conversations (archived, pinned, updated_at DESC, seq DESC);

-- Messages form a tree. Editing or regenerating adds a sibling, so no version is lost.
CREATE TABLE messages (
  seq               INTEGER PRIMARY KEY,
  id                TEXT NOT NULL UNIQUE,
  conversation_id   TEXT NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
  parent_id         TEXT REFERENCES messages (id),
  role              TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
  content           TEXT NOT NULL DEFAULT '',
  reasoning         TEXT NOT NULL DEFAULT '',
  status            TEXT NOT NULL CHECK (status IN ('running', 'complete', 'stopped', 'failed')),
  error             TEXT,
  finish            TEXT,
  provider          TEXT,
  model             TEXT,
  thinking          TEXT,
  input_tokens      INTEGER,
  output_tokens     INTEGER,
  reasoning_tokens  INTEGER,
  cached_tokens     INTEGER,
  reasoning_ms      INTEGER,
  -- What did not fit into the model's context.
  omitted           INTEGER NOT NULL DEFAULT 0,
  trimmed           INTEGER NOT NULL DEFAULT 0 CHECK (trimmed IN (0, 1)),
  created_at        INTEGER NOT NULL,
  finished_at       INTEGER
) STRICT;
CREATE INDEX messages_conversation ON messages (conversation_id);
CREATE INDEX messages_parent ON messages (parent_id);

CREATE TABLE attachments (
  seq         INTEGER PRIMARY KEY,
  id          TEXT NOT NULL UNIQUE,
  name        TEXT NOT NULL,
  kind        TEXT NOT NULL CHECK (kind IN ('image', 'document')),
  media_type  TEXT NOT NULL,
  size        INTEGER NOT NULL,
  width       INTEGER,
  height      INTEGER,
  pages       INTEGER,
  -- Text the model reads, and how long it was before it was cut.
  text        TEXT,
  text_chars  INTEGER,
  created_at  INTEGER NOT NULL
) STRICT;

CREATE TABLE message_attachments (
  message_id     TEXT NOT NULL REFERENCES messages (id) ON DELETE CASCADE,
  attachment_id  TEXT NOT NULL REFERENCES attachments (id),
  position       INTEGER NOT NULL,
  PRIMARY KEY (message_id, attachment_id)
) STRICT;
CREATE INDEX message_attachments_file ON message_attachments (attachment_id);

-- One row per request to a model, kept when a conversation is deleted but no longer tied to it.
CREATE TABLE usage (
  seq               INTEGER PRIMARY KEY,
  at                INTEGER NOT NULL,
  conversation_id   TEXT REFERENCES conversations (id) ON DELETE SET NULL,
  provider          TEXT NOT NULL,
  model             TEXT NOT NULL,
  purpose           TEXT NOT NULL CHECK (purpose IN ('chat', 'title')),
  input_tokens      INTEGER,
  output_tokens     INTEGER,
  reasoning_tokens  INTEGER,
  cached_tokens     INTEGER,
  duration_ms       INTEGER NOT NULL,
  first_token_ms    INTEGER,
  error             TEXT
) STRICT;
CREATE INDEX usage_at ON usage (at);

-- Search works on simplified text (see chat/search.py). Rows are tied by seq, which never changes.
CREATE VIRTUAL TABLE message_search USING fts5 (text, tokenize = 'unicode61 remove_diacritics 0');
CREATE VIRTUAL TABLE title_search USING fts5 (text, tokenize = 'unicode61 remove_diacritics 0');
-- Deleted text must not survive inside the index.
INSERT INTO message_search (message_search, rank) VALUES ('secure-delete', 1);
INSERT INTO title_search (title_search, rank) VALUES ('secure-delete', 1);
CREATE TRIGGER messages_unindex AFTER DELETE ON messages BEGIN
  DELETE FROM message_search WHERE rowid = OLD.seq;
END;
CREATE TRIGGER conversations_unindex AFTER DELETE ON conversations BEGIN
  DELETE FROM title_search WHERE rowid = OLD.seq;
END;
