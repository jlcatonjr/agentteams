"""collab_watch — a standing, unattended monitor of a project's GitHub collaboration (phase 1: the engine).

It notices blockers clearing (from a watchlist the team writes) and coauthor activity, records each in a local inbox,
raises one counts-only desktop notification, and, when the operator turns it on, files a tracking issue in the team's
own repository. Every decision is deterministic; no model is involved.

Run it as ``python -m agentteams.collab_watch --config CONFIG [--watchlist WATCHLIST]
{validate,poll,health,draft,send,install,uninstall}``: ``draft`` writes a notice draft, ``send`` is the operator-only
send (run through ``send.sh``), and ``install`` is the operator-run service installer.

Modules: :mod:`.config` (config and watchlist), :mod:`.sanitize` (the one untrusted-text sanitizer), :mod:`.fetch`
(GET-only reads), :mod:`.writes` (the tracking issue and a notice comment, the only GitHub writes), :mod:`.drafts`
and :mod:`.send` (notice drafts and the operator-only send), :mod:`.proc` (running a backend executable), :mod:`.budget` (the request
budget), :mod:`.clock`, :mod:`.state` (state directory, lock, atomic state), :mod:`.blockers`,
:mod:`.activity`, :mod:`.outputs` (inbox, notification, tracking issue), :mod:`.health`, :mod:`.poll`,
:mod:`.install`, :mod:`.pins`, :mod:`.snapshot` and :mod:`.units` (the installer, its tool pins, its sealed snapshot
and its service units), :mod:`.terminal` (the operator-only check ``send`` and ``install`` share), :mod:`.wheel_record` (a wheel
install's RECORD check) and
:mod:`.cli`. Design: ``references/plans/2026-11-30-collab-watch-design.plan.md``; ruling
SEC-2026-11-30-collab-watch-design. Stdlib only.
"""
