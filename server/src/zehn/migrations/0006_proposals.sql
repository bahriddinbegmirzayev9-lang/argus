-- What the assistant proposes to change about itself because something keeps going wrong.
CREATE TABLE proposals (
  id          TEXT PRIMARY KEY,
  -- What it is about, always written the same way. Only what happens after `made_at` counts as new again.
  subject     TEXT NOT NULL,
  -- JSON: what was noticed, without anything from the conversations.
  observed    TEXT NOT NULL,
  kind        TEXT NOT NULL CHECK (kind IN ('rule', 'skill', 'code', 'nothing')),
  -- Empty once somebody has decided about it.
  text        TEXT NOT NULL,
  reason      TEXT NOT NULL,
  -- Which model has proposed it. Empty if nobody was asked.
  model       TEXT NOT NULL,
  made_at     INTEGER NOT NULL,
  decided_at  INTEGER,
  accepted    INTEGER CHECK (accepted IN (0, 1))
) STRICT, WITHOUT ROWID;
CREATE INDEX proposals_by_subject ON proposals (subject, made_at);
