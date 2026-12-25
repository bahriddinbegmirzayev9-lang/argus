-- What the assistant can do in a set way: guides that it follows, and programs that it runs. None of them is used
-- before the creator has turned on a version whose tests have passed.
CREATE TABLE skills (
  seq         INTEGER PRIMARY KEY,
  id          TEXT NOT NULL UNIQUE,
  -- The version that is in use. NULL: none.
  active      INTEGER,
  created_at  INTEGER NOT NULL,
  updated_at  INTEGER NOT NULL
);

CREATE TABLE skill_versions (
  skill_id     TEXT NOT NULL REFERENCES skills (id) ON DELETE CASCADE,
  number       INTEGER NOT NULL,
  name         TEXT NOT NULL,
  -- When it should be used.
  purpose      TEXT NOT NULL,
  guide        TEXT NOT NULL,
  -- Python with a function "run". NULL: it is only a guide.
  program      TEXT,
  -- JSON: what the program is given, and what is tried with it.
  inputs       TEXT NOT NULL DEFAULT '[]',
  tests        TEXT NOT NULL DEFAULT '[]',
  -- Whether only models on this computer may use it, and whether files that it makes are kept.
  local_only   INTEGER NOT NULL CHECK (local_only IN (0, 1)),
  makes_files  INTEGER NOT NULL CHECK (makes_files IN (0, 1)),
  author       TEXT NOT NULL CHECK (author IN ('creator', 'assistant')),
  -- Why the assistant proposes it, and in which answer.
  reason       TEXT NOT NULL DEFAULT '',
  message_id   TEXT REFERENCES messages (id) ON DELETE SET NULL,
  -- Whether it had read something from the web by then, which may have told it what to propose.
  influenced   INTEGER NOT NULL DEFAULT 0 CHECK (influenced IN (0, 1)),
  made_at      INTEGER NOT NULL,
  -- JSON: what came of each test the last time.
  tested_at    INTEGER,
  results      TEXT NOT NULL DEFAULT '[]',
  -- Once it was in use it is never changed again. What is written after that is a new version.
  was_on       INTEGER NOT NULL DEFAULT 0 CHECK (was_on IN (0, 1)),
  PRIMARY KEY (skill_id, number)
);
CREATE INDEX skill_versions_by_message ON skill_versions (message_id) WHERE message_id IS NOT NULL;

-- Which skill a step has used.
ALTER TABLE steps ADD COLUMN skill_id TEXT REFERENCES skills (id) ON DELETE SET NULL;
ALTER TABLE steps ADD COLUMN skill_version INTEGER;
CREATE INDEX steps_by_skill ON steps (skill_id, seq) WHERE skill_id IS NOT NULL;
