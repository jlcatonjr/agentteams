"""cli.py — ``python -m agentteams.collab_watch {validate,poll,respond,health,draft,send,autosend-activate,install,
uninstall,selftest}``.

* With tracking issues on, every command first refuses a config file that is a symlink, inside a git worktree, not
  the user's own, or group- or world-writable (SEC-2026-11-30-collab-watch-engine-impl, M6).
* ``validate`` checks the config and the watchlist (a watchlist naming a repository the config doesn't list is
  refused) and reads nothing from GitHub.
* ``poll`` runs one poll (:func:`agentteams.collab_watch.poll.run_poll`) and then a health check. With tracking
  issues enabled it refuses to run inside an agent session (@security SEC-2026-11-30-collab-watch-design, 2).
* ``poll`` runs the phase 2 reviewer after the outbox is persisted when ``reviewer.enabled`` is set, unless
  ``--no-review`` is given (:func:`agentteams.collab_watch.reviewer.review_outbox`; it refuses itself inside an agent
  session, off macOS, and until the selftest has passed for the pinned Goose).
* ``selftest`` tests the reviewer's barriers and records the Goose that passed
  (:func:`agentteams.collab_watch.selftest.run_selftest`); exit 0 passed, 1 failed, 2 refused.
* ``respond`` is the respond service's run (:func:`agentteams.collab_watch.respond.run_respond`): it starts the
  configured agent for queued triggers, or exits at once when none are queued. It takes its own lock, not the poll's.
  Exit 0 ran or idle, 1 the agent failed or timed out, 2 refused.
* ``health`` reports, and raises a notice once per episode and once on recovery.
* ``draft`` writes a notice draft (:mod:`agentteams.collab_watch.drafts`); it sends nothing.
* ``install`` is the operator-run service installer (:mod:`agentteams.collab_watch.install`): a sealed snapshot, a
  launchd or systemd unit, a first ``validate`` and ``poll``; it prints the load commands and runs none of them.
  ``uninstall`` prints the commands that remove it.
* ``--snapshot DIR --snapshot-sha256 HEX`` (the installed unit passes both) checks the snapshot against its manifest
  before anything else runs, and refuses on any mismatch (:func:`agentteams.collab_watch.snapshot.verify_snapshot`).
* ``send DRAFT_META`` is the operator-only send (:mod:`agentteams.collab_watch.send`), normally run through
  ``send.sh``. Its exit codes are its own: 0 sent, 2 refused with nothing spent, 3 refused after the clearance was
  spent, 1 gh failed after starting.
* ``autosend-activate --repo OWNER/NAME`` is operator-only (an agent session or a missing terminal refuses): with the
  installed snapshot's ``--snapshot`` and ``--snapshot-sha256`` it spends and registers the operator's signed
  ``collab-autosend-target`` and ``collab-send-target`` grants for that repository and writes the autosend anchor
  (:func:`agentteams.collab_watch.publish.activate`). Exit 0 activated, 2 refused.

Both ``poll`` and ``health`` take the state directory's lock; a second run sees it held and exits 0. Exit codes: 0
ran (or was skipped), 1 a source failed or the service is unhealthy, 2 refused (config, watchlist, state directory
or agent session). Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agentteams.collab_watch import outputs
from agentteams.collab_watch.clock import iso, utc_now
from agentteams.collab_watch.config import (
    TARGET_KINDS,
    ConfigError,
    check_config_file,
    load_config,
    load_watchlist,
)
from agentteams.collab_watch.fetch import make_backends
from agentteams.collab_watch.health import find_problems, health_transition
from agentteams.collab_watch.poll import run_poll
from agentteams.collab_watch.state import (
    Lock,
    State,
    StateDirError,
    StateTooLargeError,
    check_state_dir,
    default_state_dir,
)


def build_parser() -> argparse.ArgumentParser:
    """The argument parser.

    Returns:
        The parser.

    Raises:
        Nothing.
    """
    ap = argparse.ArgumentParser(prog="python -m agentteams.collab_watch",
                                 description="Watch a project's GitHub collaboration: blockers clearing and coauthor "
                                             "activity, recorded in a local inbox.")
    ap.add_argument("--config", type=Path, required=True, help="the config file (the operator's pinned policy)")
    ap.add_argument("--watchlist", type=Path, help="the watchlist file (the team's blockers); none means no blockers")
    ap.add_argument("--state-dir", type=Path, help=f"default {default_state_dir()}")
    ap.add_argument("--snapshot", type=Path, help="the installed snapshot this run comes from (set by the unit)")
    ap.add_argument("--snapshot-sha256", help="the snapshot manifest's sha256 (set by the unit)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate", help="check the config and the watchlist")
    for name, text in (("poll", "run one poll, then a health check"), ("health", "report the service's health")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--no-notify", action="store_true", help="show no desktop notification")
        if name == "poll":
            p.add_argument("--no-review", action="store_true", help="skip the phase 2 model reviewer this run")
    sub.add_parser("respond", help="start the configured agent for queued triggers (the respond service runs it)")
    sub.add_parser("selftest", help="operator only: test the reviewer's sandbox barriers and record the Goose")
    d = sub.add_parser("draft", help="write a notice draft (sends nothing)")
    d.add_argument("--repo", required=True, help="the target repository, owner/name")
    d.add_argument("--kind", required=True, choices=TARGET_KINDS)
    d.add_argument("--number", required=True, type=int)
    d.add_argument("--recipient", required=True, action="append", help="a login the draft addresses (repeatable)")
    d.add_argument("--body-file", required=True, type=Path, help="the body (UTF-8 Markdown)")
    a = sub.add_parser("autosend-activate", help="operator only: activate autosend's signed grant for a repository")
    a.add_argument("--repo", required=True, help="the watched repository, owner/name")
    s = sub.add_parser("send", help="operator only: post a cleared draft (run it through send.sh)")
    s.add_argument("draft_meta", type=Path, help="the draft's metadata file in drafts_dir")
    i = sub.add_parser("install", help="operator only: snapshot, render and lint the service unit, check it")
    i.add_argument("--interval", type=int, help="seconds between polls (default limits.min_poll_interval_s; >= 300)")
    i.add_argument("--repin-gh", action="store_true",
                   help="accept a gh whose sha256 differs from the config's pin (after checking the upgrade)")
    i.add_argument("--repin-goose", action="store_true",
                   help="accept a Goose whose sha256 differs from the reviewer's pin (after checking the upgrade)")
    i.add_argument("--repin-agent", action="store_true",
                   help="accept a responder agent whose sha256 differs from its pin (after checking the upgrade)")
    sub.add_parser("uninstall", help="print the commands that stop and remove the service (runs nothing)")
    return ap


def snapshot_config(snapshot: Path | None, manifest: dict[str, Any] | None, config_path: Path) -> dict[str, Any] | None:
    """The verified snapshot's own config, parsed from the exact bytes checked against its manifest (rev-3 C(4)).

    Args:
        snapshot: ``--snapshot``, or None.
        manifest: The manifest :func:`agentteams.collab_watch.snapshot.verify_snapshot` returned, or None.
        config_path: ``--config``.

    Returns:
        The validated config when *config_path* is the snapshot's ``config.json``, else None.

    Raises:
        ConfigError: The file can't be read, its sha256 differs from the manifest's, or it doesn't validate.
    """
    import hashlib
    import os

    from agentteams.atomicio import read_regular_nofollow
    from agentteams.collab_watch.config import MAX_CONFIG_BYTES, validate_config

    if snapshot is None or manifest is None:
        return None
    own = Path(snapshot) / "config.json"
    if os.path.realpath(config_path) != os.path.realpath(own):
        return None
    try:
        data = read_regular_nofollow(own, MAX_CONFIG_BYTES)
        raw = json.loads(data.decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"the snapshot's config.json can't be read ({exc})") from exc
    files = manifest.get("files") if isinstance(manifest, dict) else None
    if not isinstance(files, dict) or files.get("config.json") != hashlib.sha256(data).hexdigest():
        raise ConfigError("the snapshot's config.json does not match its manifest")
    return validate_config(raw)


def _draft(cfg: dict[str, Any], args: argparse.Namespace) -> int:
    from agentteams.atomicio import read_regular_nofollow
    from agentteams.collab_watch import drafts

    try:
        body = read_regular_nofollow(args.body_file, drafts.MAX_BODY_BYTES).decode("utf-8")
        meta = drafts.write_draft(cfg, {"repo": args.repo, "kind": args.kind, "number": args.number},
                                  args.recipient, body)
    except (drafts.DraftError, OSError, ValueError) as exc:
        _err(f"refused: {exc}")
        return 2
    print(f"draft written: {meta}")
    return 0


def _err(msg: str) -> None:
    print(f"collab-watch: {msg}", file=sys.stderr)


_TOO_LARGE = ("collab-watch: state too large", "the state file is over its size cap; run the health command")


def _health(cfg: dict[str, Any], state_dir: Path, notifier: Callable[[str, str], str | None] | None) -> list[str]:
    from agentteams.collab_watch.review_gate import reviewer_problems

    try:
        st = State(state_dir).load()
    except StateTooLargeError as exc:   # reported as a problem, never a crash; the file is left as it is
        if notifier is not None:
            notifier(*_TOO_LARGE)
        return [str(exc)]
    now = utc_now()
    from agentteams.collab_watch.respond import respond_problems

    problems = (find_problems(cfg, st.data, now) + reviewer_problems(cfg, state_dir, st.data)
                + (respond_problems(state_dir) if cfg["respond"]["enabled"] else []))
    notice = health_transition(st.data, problems, iso(now))
    st.save()
    if notice and notifier is not None:
        notifier(*notice)
    return problems


def _reviewer(cfg: dict[str, Any], args: argparse.Namespace, deps: Any) -> Callable[..., None] | None:
    if not cfg["reviewer"]["enabled"] or args.no_review:
        return None
    from agentteams.collab_watch.reviewer import review_outbox

    def review(st: State, summary: dict[str, Any]) -> None:
        review_outbox(cfg, st, utc_now().strftime("%Y-%m-%d"), summary, deps)
    return review


def main(argv: list[str] | None = None, *, backends: dict[str, Any] | None = None,
         notifier: Callable[[str, str], str | None] | None = None,
         session: Callable[[], str | None] | None = None, reviewer_deps: Any = None) -> int:
    """Run the command line.

    Args:
        argv: The arguments (default ``sys.argv[1:]``).
        backends: Backend doubles for tests (default built from the config).
        notifier: A notification double for tests (default the desktop notification).
        session: The agent-session detector (default ``agentteams.cli.dev_merge.agent_session``).
        reviewer_deps: The reviewer's dependencies (:class:`agentteams.collab_watch.reviewer.ReviewDeps`; tests).

    Returns:
        The exit code.

    Raises:
        Nothing beyond argparse's own exit.
    """
    args = build_parser().parse_args(argv)
    manifest = None
    if args.snapshot is not None or args.snapshot_sha256 is not None:
        import agentteams
        from agentteams.collab_watch.snapshot import SnapshotError, verify_snapshot

        try:
            if args.snapshot is None or args.snapshot_sha256 is None:
                raise SnapshotError("--snapshot and --snapshot-sha256 go together")
            manifest = verify_snapshot(args.snapshot, args.snapshot_sha256,
                                       package_dir=Path(agentteams.__file__).parent)
        except SnapshotError as exc:
            _err(f"refused: {exc}")
            return 2
    if args.cmd == "uninstall":
        from agentteams.collab_watch.install import run_uninstall

        return run_uninstall(args.state_dir)
    if args.cmd == "install":   # it reads and checks the config itself, once
        from agentteams.collab_watch.install import run_install

        return run_install(args.config.absolute(), args.watchlist, args.state_dir, interval=args.interval,
                           repin_gh=args.repin_gh, repin_goose=args.repin_goose, repin_agent=args.repin_agent)
    try:
        snap_cfg = snapshot_config(args.snapshot, manifest, args.config)
        cfg = snap_cfg if snap_cfg is not None else load_config(args.config)
        if cfg["autosend"]["enabled"] and args.cmd in ("respond", "autosend-activate") and snap_cfg is None:
            raise ConfigError("autosend is on: run only with --snapshot and that snapshot's own config.json "
                              "(design revision 3 C)")
        if cfg["tracking_issue"]["enabled"]:
            check_config_file(args.config)
        watchlist = load_watchlist(args.watchlist, cfg)
    except ConfigError as exc:
        _err(f"refused: {exc}")
        return 2
    if args.cmd == "validate":
        print(f"ok: {len(cfg['repos'])} repositories, {len(watchlist)} watchlist entries, tracking issue "
              f"{'on' if cfg['tracking_issue']['enabled'] else 'off'}")
        return 0
    if args.cmd == "draft":
        return _draft(cfg, args)

    if args.cmd == "autosend-activate":
        from agentteams.collab_watch.publish import PublishError, activate

        try:
            check_config_file(args.config)
            print(activate(cfg, args.repo, args.snapshot_sha256, session=session))
        except (ConfigError, PublishError) as exc:
            _err(f"refused: {exc}")
            return 2
        return 0
    if args.cmd == "send":
        from agentteams.collab_watch.send import send_draft

        return send_draft(cfg, args.config, args.draft_meta, session=session)
    if args.cmd == "poll" and cfg["tracking_issue"]["enabled"]:
        if session is None:
            from agentteams.cli.dev_merge import agent_session as session
        host = session()
        if host:
            _err(f"refused: tracking issues are on, and this is an agent session ({host}); run poll from the "
                 "operator's own service or terminal")
            return 2
    try:
        state_dir = check_state_dir(args.state_dir or default_state_dir())
    except StateDirError as exc:
        _err(f"refused: {exc}")
        return 2
    quiet = getattr(args, "no_notify", False)
    if notifier is None and not quiet:
        def notifier(title: str, message: str) -> str | None:
            return outputs.desktop_notify(title, message, cfg)
    elif quiet:
        notifier = None
    if args.cmd == "respond":
        from agentteams.collab_watch.respond import RespondError, run_respond

        try:
            result = run_respond(cfg, state_dir, manifest_sha256=args.snapshot_sha256, session=session)
        except (OSError, RespondError) as exc:
            _err(f"respond: {exc}")
            return 2
        if result["outcome"] not in ("idle", "off", "busy"):
            print(json.dumps(result, sort_keys=True))
        return {"refused": 2, "failed": 1, "timeout": 1}.get(result["outcome"], 0)
    lock = Lock(state_dir)
    try:
        if not lock.acquire():
            _err("another run holds the lock; exiting")
            return 0
        if args.cmd == "selftest":
            from agentteams.collab_watch.selftest import run_selftest

            return run_selftest(cfg, state_dir, deps=reviewer_deps)
        if args.cmd == "health":
            problems = _health(cfg, state_dir, notifier)
            print("healthy" if not problems else "UNHEALTHY: " + "; ".join(problems))
            return 1 if problems else 0
        detector = session

        def filer(entry: dict[str, Any], c: dict[str, Any], counts: dict[str, int], today: int) -> int:
            return outputs.file_tracking_issue(entry, c, counts, today, session=detector)
        summary = run_poll(cfg, watchlist, state_dir, backends=backends or make_backends(cfg), notifier=notifier,
                           issue_filer=filer, reviewer=_reviewer(cfg, args, reviewer_deps))
        print(json.dumps(summary, indent=1, sort_keys=True))
        if "skipped" not in summary:
            _health(cfg, state_dir, notifier)
        return 1 if summary.get("errors") else 0
    except StateTooLargeError as exc:
        _err(f"refused: {exc}")
        if notifier is not None:
            notifier(*_TOO_LARGE)
        return 2
    finally:
        lock.release()
