-- The spatial workspace. What lies in an arrangement is JSON: it is only ever read and written as a whole.
CREATE TABLE layouts (
  id          TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  -- The size of the area that it was arranged in.
  width       INTEGER NOT NULL,
  height      INTEGER NOT NULL,
  items       TEXT NOT NULL,
  created_at  INTEGER NOT NULL,
  updated_at  INTEGER NOT NULL
) STRICT, WITHOUT ROWID;

-- Three-dimensional objects of the user's. The files are in data/bodies/, in a folder for each.
CREATE TABLE bodies (
  id          TEXT PRIMARY KEY,
  name        TEXT NOT NULL,
  kind        TEXT NOT NULL CHECK (kind IN ('stl', 'obj', 'glb')),
  size        INTEGER NOT NULL,
  created_at  INTEGER NOT NULL
) STRICT, WITHOUT ROWID;
