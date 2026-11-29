# `script_census_check` — AgentTeamsModule

Reports which script families and code fragments recur, and which recurrences are new.

> *Source: `agentteams/script_census_check.py`*

---

**Why it exists.** A [fragments table](script-census-rules.md) says where each pattern is found. A
review needs the next fact: which ones recur often enough to be worth one shared tool, and which of
those have appeared since the last review. This command reports both.

**What it is not.** It is evidence for a judgment (CH-08, common utilities over duplication), not a
conformance check. Two scripts that share a fragment may still be different jobs; the review decides.

**What it does.**

- Reads an inventory on stdin and applies the repository's family and fragment rules, as `classify` and
  `fragments` do.
- Reports every family and every fragment found in at least `--threshold` distinct scripts (default 3).
  Scripts with identical bytes count once: copies are what `mark-copies` reports.
- Hashes each script from its own bytes. The inventory's `sha256` column is text on stdin and is not
  used, so a hand-made row cannot pass a forged or smuggled value into a baseline. A script that cannot
  be read counts toward nothing.
- Runs two matching passes, families then fragments; `--timeout` limits each one.
- Leaves out what `--declared` says is intended, and what `--baseline` already holds.
- Exits 1 when anything is left, so it can run in a review or a scheduled job.

## Command line

```
python -m agentteams.script_census check [--config FILE] [--threshold N] [--declared FILE]
    [--baseline FILE | --write-baseline FILE] [--max-bytes N] [--timeout SECONDS] < inventory.csv
```

A first run records what is there; later runs report only what is new:

```
python -m agentteams.script_census inventory scripts tmp > inventory.csv
python -m agentteams.script_census check --write-baseline references/script-census-baseline.json < inventory.csv
python -m agentteams.script_census check --baseline references/script-census-baseline.json < inventory.csv
```

Exit status: 0 when nothing new recurs, or when a baseline was written; 1 when something new recurs;
2 for a request that cannot be carried out.

## Output

Tab-separated, with the header `signal`, `key`, `count`, `paths`:

| Column | Meaning |
|---|---|
| `signal` | `family-recurrence` or `fragment-recurrence` |
| `key` | The family or fragment name from the configuration |
| `count` | Distinct scripts, by content |
| `paths` | The scripts, each as root and path joined with `/`, separated by spaces |

Only new recurrences are printed. Stderr counts all of them, the ones the baseline holds, the declared
ones, baseline entries that no longer recur, declarations that matched nothing, and scripts that could
not be read.

## The declared file

```json
{"recurrences": [
  {"signal": "fragment-recurrence", "key": "main-guard", "reason": "Every script has one; not worth a tool."}
]}
```

Each entry needs exactly `signal`, `key` and a non-empty `reason`. A declared recurrence is counted on
stderr, never printed, never failed, and never written into a baseline.

## The baseline

- `--write-baseline FILE` records the current recurrences, less the declared ones, and exits 0. It is the
  only write. The file is replaced in one step and never through a symbolic link.
- Each entry holds the distinct SHA-256 of its scripts, so renaming a script changes nothing. A
  recurrence is new when the baseline does not hold it, or when one of its scripts has content the
  baseline has not seen.
- A baseline made with another `--threshold` is refused.
- Writing is refused when a location is absolute, starts with a backslash, has a `..` component or is
  longer than 4,096 characters, because a home path or a folder outside the repository would land in a
  file meant to be committed: make the inventory with relative roots inside the repository. It is also refused when the secret scanner finds
  anything in the rule names or paths. The content hashes are this tool's own digests, and the scanner
  would read every one as a credential, so they are not scanned.
- An entry that no longer recurs is stale. It is reported, and it does not fail the run; the next
  `--write-baseline` drops it.

## Key surface

### recurrences(rows, config, *, threshold, max_bytes, timeout)

Returns `(found, unreadable)`: `Recurrence` objects ordered by signal and then key. Raises
`CensusError` for a threshold below 2, a row with no `path` or `root`, or a refused match.

### load_declared(path)

Returns `{"signal:key": reason}`. Raises `CensusError` for a file that cannot be read or an entry that
is not complete.

### baseline_from(found, declared, *, threshold)

The baseline that holds `found`, less what is declared.

### write_baseline(baseline, path)

Writes it, after the absolute-path and secret refusals. Raises `CensusError` for a refusal, `OSError`
when the file cannot be written.

### load_baseline(path, *, threshold)

Returns `{"signal:key": [content hashes]}`. Raises `CensusError` for a file that is not a baseline or
was made with another threshold.

### compare(found, declared, baseline)

Returns `(new, held, declared_found, stale)`.

### Recurrence

`signal`, `key`, `paths`, `content`; `count` is the number of distinct contents, and `id` is
`signal:key`.

### Constants

`SIGNALS`, `THRESHOLD`, `CHECK_COLUMNS`, `BASELINE_VERSION`, `MAX_LOCATION`.

### check_threshold(threshold)

Raises `CensusError` unless the threshold is a whole number of at least 2.
