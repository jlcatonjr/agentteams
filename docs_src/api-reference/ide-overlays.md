# `agentteams.ide_overlays`

Generalized inert `--ide <target>` overlay registry (`agentteams --ide <target>`).

- `SUPPORTED_IDES`: `("android-studio", "positron", "codex", "claude", "goose", "grok")`.
- `READ_ONLY_GLOBAL_COORD_TOOLS`: `("coord_inbox", "coord_verify_authority")`, enforced on every IDE-global example alongside `coord-read` mode and a cross-project exposure warning.
- `REPO_LOCAL_COORD_TOOLS`: `("coord_inbox", "coord_verify_authority", "coord_claim", "coord_ack")`.
- `render_overlay_files(ide, *, team_slug=None, project_root=None) -> dict[str, str]` renders all inert overlay files for `ide` (delegating `android-studio` to `agentteams.ide_android_studio`).
- `emit_ide_overlay(ide, project_root, *, team_slug=None, dry_run=False) -> OverlayResult` idempotently writes `*.agentteams.example*` and `IDE-README.md` (or `README.md`) under `<project>/.<ide>/`, refusing symlinks and path escapes.
- `run_ide_overlay(ide, project=None, *, team_slug=None, dry_run=False) -> int` is the CLI handler for `--ide`.
