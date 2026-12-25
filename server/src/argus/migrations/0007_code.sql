-- Changes to the program itself. The files are not here: the copy that is worked on and the former versions are in
-- data/code/, where they can also be found when the server does not start.
CREATE TABLE code_changes (
  id               TEXT PRIMARY KEY,
  -- The creator's words.
  wish             TEXT NOT NULL,
  status           TEXT NOT NULL CHECK (status IN ('open', 'installed', 'dropped')),
  -- Where the assistant works on it.
  conversation_id  TEXT REFERENCES conversations (id) ON DELETE SET NULL,
  -- The version of the program that the copy was made of.
  base             INTEGER NOT NULL,
  -- Which files were checked last, and JSON: what came of it.
  checked          TEXT,
  results          TEXT NOT NULL DEFAULT '[]',
  -- Why it did not stay when it was installed, and what the server said last.
  trouble          TEXT,
  said             TEXT NOT NULL DEFAULT '',
  -- What it became.
  version          INTEGER,
  created_at       INTEGER NOT NULL,
  updated_at       INTEGER NOT NULL
) STRICT, WITHOUT ROWID;
CREATE UNIQUE INDEX code_changes_conversation ON code_changes (conversation_id) WHERE conversation_id IS NOT NULL;
