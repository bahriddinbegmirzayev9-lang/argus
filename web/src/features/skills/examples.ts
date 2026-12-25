import type { SkillText } from '../../api/client'
import type { Dictionary } from '../../i18n'

/** The same for every language: only the names in the file differ. */
const ADD_UP = `import csv


def run(file, column):
    with open(file, newline="", encoding="utf-8-sig") as source:
        start = source.read(4096)
        source.seek(0)
        rows = list(csv.DictReader(source, dialect=csv.Sniffer().sniff(start, delimiters=",;\\t")))
    if rows and column not in rows[0]:
        return f"There is no column {column}. There are: {', '.join(rows[0])}"
    total, skipped = 0.0, 0
    for row in rows:
        try:
            total += float("".join((row[column] or "").split()).replace(",", "."))
        except ValueError:
            skipped += 1
    return {"sum": round(total, 6), "rows": len(rows) - skipped, "skipped": skipped}
`

export const EXAMPLES = ['report', 'minutes', 'column'] as const
export type Example = (typeof EXAMPLES)[number]

export const EMPTY: SkillText = {
  name: '',
  purpose: '',
  guide: '',
  program: null,
  inputs: [],
  tests: [{ given: '', expect: '' }],
  local_only: false,
  makes_files: false,
}

/** Something to begin with, in the language of the interface. */
export function exampleText(t: Dictionary, which: Example): SkillText {
  if (which !== 'column') {
    const { given, expect, ...words } = t.skills.examples[which]
    return { ...EMPTY, ...words, tests: [{ given, expect }] }
  }
  const words = t.skills.examples.column
  const given = { file: { name: words.fileName, text: words.fileText }, column: words.columnName }
  return {
    ...EMPTY,
    name: words.name,
    purpose: words.purpose,
    guide: words.guide,
    program: ADD_UP,
    inputs: [
      { name: 'file', kind: 'file', about: words.file, required: true },
      { name: 'column', kind: 'text', about: words.column, required: true },
    ],
    tests: [{ given: JSON.stringify(given), expect: '"sum": 12.5\n"skipped": 1' }],
  }
}
