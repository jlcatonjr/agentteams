# `plan_header` — AgentTeamsModule

Writes and checks a short header at the top of a plan or report: what it is, and whether it is still open.

> *Source: `agentteams/plan_header.py`*

---

**Why it exists.** Plans and reports pile up. Until now only reading each one could say which are
open, which reached a decision, or what replaced what. A header with a few fixed fields answers that
with `grep`, today, with no index:

```
grep -l '^state: open' tmp/by-week/*/*.plan.md
```

**What it does.**

- `--new` writes the header at the top of a `.md` document. The rest of an existing file is kept, byte
  for byte, below it; only a leading byte-order mark is dropped, since the header must come first.
- `--set` changes the author's fields. Nothing below the header is touched.
- `--check` reports what is wrong with a header.

**Who fills in what.**

| Field | Filled in by | Value |
|---|---|---|
| `type` | The tool | `plan` or `report`, from the file name (`.plan.md`, `.report.md`) |
| `date` | The tool | The day the header was written, `YYYY-MM-DD` |
| `week` | The tool | The `by-week/YYYY-Www` folder the file is under, else the ISO week of the date |
| `topic` | The author | A line of subject words |
| `state` | The author | `open`, `closed`, `superseded` or `abandoned`. A new header is `open` |
| `outcome` | The author | One sentence on how it ended. Required for every state but `open` |
| `supersedes` | The author | The document this one replaces, if any |

**The state is never worked out from the step table.** A plan with an unfinished step is not thereby
open: in practice a third of plans show one at every age. The author closes the plan and says how it
ended.

## The header

```
---
type: plan
date: 2026-11-28
week: 2026-W48
topic: census slice 2 classify fragments
state: closed
outcome: "Merged as #653."
supersedes:
---
```

- It is the first thing in the file, between two `---` lines.
- One field per line, in the order above. Every field is present; an unused one is left empty.
- A value is written bare when it starts with a letter or digit and holds only letters, digits,
  spaces and `_ . / , ( ) -`. Any other value is written in double quotes, so the header is also valid
  YAML front matter.
- A value is one line of at most 300 characters. Line breaks in a value are folded to spaces. Control
  characters and invisible format characters (zero-width, text-direction marks) are refused.

## Command line

```
python -m agentteams.plan_header --new PATH --topic WORDS [--type TYPE] [--date YYYY-MM-DD] [--supersedes PATH]
python -m agentteams.plan_header --set PATH [--state STATE] [--outcome TEXT] [--topic WORDS] [--supersedes PATH]
python -m agentteams.plan_header --check PATH [PATH ...]
```

- `--new` creates the file, and its folder, when they do not exist. It refuses a file that is not
  `.md`, a document that already has a header, and a `--type` that contradicts the file name. `--type`
  is needed only when the file name does not say.
- In a shell, put `--topic` and `--outcome` values in single quotes, so that `$` and backticks in them
  are not expanded.
- `--set` refuses `type`, `date` and `week`, a state outside the four, and an end state with no
  outcome. A refusal writes nothing.
- `--check` prints `OK` or `FAIL` per file, with one line per problem. A file with no header fails.
- Exit status: 0 when the header was written or every checked file passes; 1 when `--check` finds a
  problem; 2 for a request that cannot be carried out.
- A symbolic link is neither read nor written through. Writes replace the file in one step.

## Key surface

### new_header(path, *, topic, kind, date, supersedes)

Writes a header at the top of the document and returns it. Raises `HeaderError` when the file is
not `.md`, is a symbolic link, already has a header, the type cannot be worked out, or a value does
not pass the check; `TypeError` when a value is not text.

### set_fields(path, **changes)

Changes any of `topic`, `state`, `outcome`, `supersedes` and returns the header as written. Raises
`HeaderError` when there is no header, the field is not the author's, or the result does not pass
the check.

### check(path)

The problems with a document's header as a list of sentences; empty when it passes.

### parse(text)

The header of a document as a dict, or `None` when it has none. Raises `HeaderError` for a header
that never closes, a line that is not `key: value`, a repeated key, or a bad quoted value.

### problems(fields, path)

What is wrong with a parsed header. `check` is `problems(parse(text), path)`.

### main(argv)

The command line. Returns the exit status.

### Constants

`FIELDS`, `DERIVED_FIELDS`, `TYPES`, `STATES`, `END_STATES`, `MAX_VALUE`, `MAX_BYTES`.

### HeaderError

A header that cannot be written or does not pass the check. A subclass of `ValueError`.

## See also

- [`plan_steps`](plan_steps.md): the step table that sits beside a plan.
