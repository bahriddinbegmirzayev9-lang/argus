-- What the assistant does with the desktop of this computer: it looks at the screen, opens programs, uses the mouse
-- and the keyboard, and runs commands.

-- The kinds of effects are a rule of the table, and SQLite can only change such a rule by making the table anew. When
-- the former table goes, what refers to it loses its links, so these are kept beside meanwhile.
CREATE TEMP TABLE kept_links AS SELECT id, step_id FROM file_changes WHERE step_id IS NOT NULL;

CREATE TABLE steps_new (
  seq            INTEGER PRIMARY KEY,
  id             TEXT NOT NULL UNIQUE,
  message_id     TEXT NOT NULL REFERENCES messages (id) ON DELETE CASCADE,
  turn           INTEGER NOT NULL,
  text_at        INTEGER NOT NULL,
  reasoning_at   INTEGER NOT NULL,
  call_id        TEXT NOT NULL,
  tool           TEXT NOT NULL,
  arguments      TEXT NOT NULL,
  about          TEXT NOT NULL,
  effect         TEXT NOT NULL CHECK (effect IN ('none', 'look', 'web', 'make', 'change', 'delete', 'run',
                   'screen', 'open', 'control', 'command')),
  status         TEXT NOT NULL CHECK (status IN
                   ('waiting', 'asking', 'running', 'done', 'failed', 'refused', 'stopped')),
  reasons        TEXT NOT NULL DEFAULT '[]',
  decision       TEXT CHECK (decision IN ('once', 'task', 'no')),
  -- What the model was told, but never what was on the screen.
  result         TEXT NOT NULL DEFAULT '',
  touched        TEXT NOT NULL DEFAULT '[]',
  checked        INTEGER CHECK (checked IN (0, 1)),
  private        INTEGER NOT NULL DEFAULT 0 CHECK (private IN (0, 1)),
  error          TEXT,
  began_at       INTEGER NOT NULL,
  ended_at       INTEGER,
  skill_id       TEXT REFERENCES skills (id) ON DELETE SET NULL,
  skill_version  INTEGER
) STRICT;
INSERT INTO steps_new (seq, id, message_id, turn, text_at, reasoning_at, call_id, tool, arguments, about, effect,
  status, reasons, decision, result, touched, checked, private, error, began_at, ended_at, skill_id, skill_version)
SELECT seq, id, message_id, turn, text_at, reasoning_at, call_id, tool, arguments, about, effect,
  status, reasons, decision, result, touched, checked, private, error, began_at, ended_at, skill_id, skill_version
FROM steps;
DROP TABLE steps;
ALTER TABLE steps_new RENAME TO steps;
CREATE INDEX steps_of ON steps (message_id, seq);
CREATE INDEX steps_by_skill ON steps (skill_id, seq) WHERE skill_id IS NOT NULL;

UPDATE file_changes SET step_id = (SELECT step_id FROM kept_links WHERE kept_links.id = file_changes.id)
WHERE id IN (SELECT id FROM kept_links);
DROP TABLE kept_links;
