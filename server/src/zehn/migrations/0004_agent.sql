-- What the assistant does while it answers, and what it may do.

-- Why the work on an answer was brought to an end before the assistant had finished it.
ALTER TABLE messages ADD COLUMN halted TEXT;
-- JSON: files that the answer names although nobody has made them.
ALTER TABLE messages ADD COLUMN absent TEXT NOT NULL DEFAULT '[]';
-- How much of the model's context the conversation took up after the answer. The other numbers are sums: an answer
-- with steps takes several requests, and each of them sends the conversation again.
ALTER TABLE messages ADD COLUMN context_tokens INTEGER;
UPDATE messages SET context_tokens = input_tokens + coalesce(output_tokens, 0) - coalesce(reasoning_tokens, 0)
WHERE input_tokens IS NOT NULL;

-- Everything that a model asked for while it was writing an answer, and what came of it.
CREATE TABLE steps (
  seq           INTEGER PRIMARY KEY,
  id            TEXT NOT NULL UNIQUE,
  message_id    TEXT NOT NULL REFERENCES messages (id) ON DELETE CASCADE,
  -- Which request to the model it belongs to, and how many characters of the answer and of the model's thoughts
  -- were written by then.
  turn          INTEGER NOT NULL,
  text_at       INTEGER NOT NULL,
  reasoning_at  INTEGER NOT NULL,
  -- What the model calls it.
  call_id       TEXT NOT NULL,
  tool          TEXT NOT NULL,
  -- JSON, exactly as it was checked, shown and carried out.
  arguments     TEXT NOT NULL,
  -- The argument that says most, for a line on the screen.
  about         TEXT NOT NULL,
  effect        TEXT NOT NULL CHECK (effect IN ('none', 'look', 'web', 'make', 'change', 'delete', 'run')),
  status        TEXT NOT NULL CHECK (status IN
                  ('waiting', 'asking', 'running', 'done', 'failed', 'refused', 'stopped')),
  -- JSON: why the user was asked, or why it was refused.
  reasons       TEXT NOT NULL DEFAULT '[]',
  -- What the user decided.
  decision      TEXT CHECK (decision IN ('once', 'task', 'no')),
  -- What the model was told.
  result        TEXT NOT NULL DEFAULT '',
  -- JSON: files, pages and other things that it was about.
  touched       TEXT NOT NULL DEFAULT '[]',
  -- Whether the effect was found to be there afterwards. NULL if there was nothing to check.
  checked       INTEGER CHECK (checked IN (0, 1)),
  -- Whether the model had read something by then that only models on this computer may read.
  private       INTEGER NOT NULL DEFAULT 0 CHECK (private IN (0, 1)),
  error         TEXT,
  began_at      INTEGER NOT NULL,
  ended_at      INTEGER
) STRICT;
CREATE INDEX steps_of ON steps (message_id, seq);

-- Folders that the user has opened for the assistant, besides its own.
CREATE TABLE folders (
  path        TEXT PRIMARY KEY,
  -- What models call it, so that they do not learn where it is.
  label       TEXT NOT NULL UNIQUE COLLATE NOCASE,
  -- read: look only. add: also make new files. change: also change and move what is there.
  access      TEXT NOT NULL CHECK (access IN ('read', 'add', 'change')),
  local_only  INTEGER NOT NULL CHECK (local_only IN (0, 1)),
  added_at    INTEGER NOT NULL
) STRICT;

-- Files that the assistant made, changed, moved or deleted. What was there before is kept, to take it back.
CREATE TABLE file_changes (
  seq        INTEGER PRIMARY KEY,
  id         TEXT NOT NULL UNIQUE,
  step_id    TEXT REFERENCES steps (id) ON DELETE SET NULL,
  at         INTEGER NOT NULL,
  kind       TEXT NOT NULL CHECK (kind IN ('made', 'changed', 'moved', 'deleted')),
  path       TEXT NOT NULL,
  -- Where it was moved to.
  target     TEXT,
  -- SHA-256 of the file before and after. The former one is kept under this name.
  before     TEXT,
  after      TEXT,
  size       INTEGER NOT NULL,
  undone_at  INTEGER
) STRICT;
CREATE INDEX file_changes_step ON file_changes (step_id);
CREATE INDEX file_changes_path ON file_changes (path);

-- Pages on the web that an answer was given, with the numbers that they have in its conversation.
CREATE TABLE message_pages (
  message_id  TEXT NOT NULL REFERENCES messages (id) ON DELETE CASCADE,
  number      INTEGER NOT NULL,
  address     TEXT NOT NULL,
  title       TEXT NOT NULL,
  -- How it begins, or what a search said about it.
  text        TEXT NOT NULL,
  at          INTEGER NOT NULL,
  PRIMARY KEY (message_id, number)
) STRICT;

-- Whether the assistant has looked something up while it worked on the answer. What it was told then stands in its
-- steps. The rest is put next to the question.
ALTER TABLE message_memories ADD COLUMN found INTEGER NOT NULL DEFAULT 0 CHECK (found IN (0, 1));
ALTER TABLE message_passages ADD COLUMN found INTEGER NOT NULL DEFAULT 0 CHECK (found IN (0, 1));
ALTER TABLE message_notes ADD COLUMN found INTEGER NOT NULL DEFAULT 0 CHECK (found IN (0, 1));
