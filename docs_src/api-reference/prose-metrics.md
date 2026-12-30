# `agentteams.prose_metrics`

Generic, bounded-pattern prose metrics CLI (`python -m agentteams.prose_metrics --glob <pattern> [--config <brief-or-json>] [--json]`) for writing and documentation teams (`#392` Item 6).

- **No hard-coded paths:** scans Markdown and HTML files matched by repeatable `--glob` patterns (stripping fenced code blocks from Markdown and `<script>`/`<style>`/tags from HTML).
- **ReDoS-safe pattern guard:** rejects regexes longer than `MAX_PATTERN_LEN` or containing nested quantifiers; literal substring checks run without regex backtracking.
- **Thresholds & exit codes:** without `--config`, reports built-in default markers (`em_dash_per_paragraph`, `semicolons`, `negation_assertion`, `herald_enumerations`, `filler_openings`) and exits `0`; with configured thresholds (standalone JSON or `voice_governance.mechanical_checks`), exits `1` when any threshold is exceeded.

::: agentteams.prose_metrics
