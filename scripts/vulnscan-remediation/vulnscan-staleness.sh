# vulnscan-staleness.sh — sourced by vulnscan-daily-wrapped.sh and vulnscan-remediate-auto.sh (not run).
#
# Leaves a durable record when scheduled runs stop, written before the install guard can refuse a run, with the
# system python only (/usr/bin/python3 -I, no agentteams import: the venv is what may be broken).
#
#   vulnscan_record <state dir> <job> [<key> <value>]...   # append one line to <state>/refusals.jsonl
#   staleness_check <state dir> <config file>              # record that no daily run completed recently
#
# vulnscan_record: one JSON object per line, {"at": <UTC now>, "job": <job>, <key>: <value>, ...}; a value written
# json:<literal> is parsed as JSON (json:true, json:0), and the key "@" merges a JSON object (never over "at" or
# "job"); a key given without a value is recorded as null, with a warning on stderr. The file is opened
# append-only, mode 0600, never through a symlink, and rotated to refusals.1.jsonl (one rotation kept) once it
# passes 1 MiB. The install guard calls it for every refusal.
#
# staleness_check: when the config file exists (no config: no daily run is configured, nothing to check) and the
# last completed run in <state>/heartbeat.json is older than the config's stale_after_hours (26 when unreadable),
# or the heartbeat is missing or unreadable, writes <state>/staleness.json
# ({"stale_since", "last_run", "hours", "threshold", "checked_at"}, written to a fresh temp file created exclusively,
# then renamed over it) and appends the same
# object to refusals.jsonl as job "staleness", at most once every 6 hours. A fresh heartbeat removes
# staleness.json. It never fails the caller: an error is logged on stderr and the status ignored.

vulnscan_record() {
  local state="${1:-}" job="${2:-}"
  [[ -n "$state" && -n "$job" ]] || { echo "vulnscan-record: no state dir or job" >&2; return 0; }
  shift 2
  /usr/bin/python3 -I -c 'import datetime, json, os, sys
state, job, pairs = sys.argv[1], sys.argv[2], sys.argv[3:]
if len(pairs) % 2:
    print("vulnscan-record: a key has no value; recorded as null", file=sys.stderr)
    pairs.append("json:null")
rec = {}
for key, value in zip(pairs[::2], pairs[1::2]):
    if key == "@":
        rec.update(json.loads(value))
    else:
        rec[key] = json.loads(value[5:]) if value.startswith("json:") else value
rec.update({"at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "job": job})
log = os.path.join(state, "refusals.jsonl")
try:
    if os.lstat(log).st_size > 1 << 20:
        os.replace(log, os.path.join(state, "refusals.1.jsonl"))
except FileNotFoundError:
    pass
fd = os.open(log, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
with os.fdopen(fd, "a", encoding="utf-8") as f:
    f.write(json.dumps(rec, sort_keys=True) + "\n")' "$state" "$job" "$@" \
    || echo "$(date -u +%FT%TZ) vulnscan-record: could not append to $state/refusals.jsonl" >&2
  return 0
}

staleness_check() {
  local state="${1:-}" config="${2:-}" due
  [[ -n "$state" && -n "$config" ]] || { echo "staleness-check: no state dir or config file" >&2; return 0; }
  [[ -e "$config" ]] || return 0
  mkdir -p "$state" 2>/dev/null || true
  due="$(/usr/bin/python3 -I -c 'import datetime, json, os, sys
state, config = sys.argv[1], sys.argv[2]
now = datetime.datetime.now(datetime.timezone.utc)
try:
    threshold = float(json.load(open(config, encoding="utf-8")).get("stale_after_hours", 26))
except (OSError, ValueError, TypeError, AttributeError):
    threshold = 26.0
if not threshold > 0:
    threshold = 26.0
last = None
try:
    raw = json.load(open(os.path.join(state, "heartbeat.json"), encoding="utf-8")).get("last_run")
    last = datetime.datetime.fromisoformat(raw)
    last = last if last.tzinfo else last.replace(tzinfo=datetime.timezone.utc)
except (OSError, ValueError, TypeError, AttributeError):
    pass
path = os.path.join(state, "staleness.json")
hours = None if last is None else (now - last).total_seconds() / 3600
if hours is not None and hours <= threshold:
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass
    sys.exit(0)
try:
    old = json.load(open(path, encoding="utf-8"))
    recorded = datetime.datetime.fromisoformat(old["recorded"])
    since = str(old["stale_since"])
except (OSError, ValueError, TypeError, KeyError, AttributeError):
    old, recorded, since = None, None, ""
if last is not None:
    since = (last + datetime.timedelta(hours=threshold)).isoformat(timespec="seconds")
elif not since:
    since = now.isoformat(timespec="seconds")
append = recorded is None or (now - recorded).total_seconds() >= 6 * 3600
rec = {"stale_since": since, "last_run": None if last is None else last.isoformat(timespec="seconds"),
       "hours": None if hours is None else round(hours, 1), "threshold": threshold,
       "checked_at": now.isoformat(timespec="seconds")}
out = {**rec, "recorded": now.isoformat(timespec="seconds") if append else old["recorded"]}
tmp = path + ".tmp"
try:
    os.unlink(tmp)   # a leftover (or planted) temp file is removed, never written through
except FileNotFoundError:
    pass
fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as f:
    json.dump(out, f)
os.replace(tmp, path)
print(json.dumps(rec) if append else "")' "$state" "$config")" \
    || { echo "$(date -u +%FT%TZ) staleness-check: could not check or record $state/staleness.json" >&2; return 0; }
  [[ -z "$due" ]] || vulnscan_record "$state" staleness @ "$due"
  return 0
}
