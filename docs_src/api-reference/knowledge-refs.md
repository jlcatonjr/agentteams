# `knowledge_refs` — Cited Paths and Line Ownership

> *Source: `agentteams/knowledge_refs.py`*

The shared reader behind [`knowledge_refresh`](knowledge-refresh.md) and the stale detector's
`BROKEN_INLINE_REF`. Agent files cite files in backticks, not as Markdown links, so both forms are
read here. Pure text: nothing in this module touches the filesystem.

## API

### `classify_lines(text, *, markdown) -> list[str]`

Who owns each line: `template` (inside an `AGENTTEAMS` fence), `learned` (the learned-notes block),
`project` (under `## Project-Specific Notes` or `Rules`), `unfenced` (other prose outside every fence
in a Markdown agent file) or `other` (front matter and structure). In a recipe or TOML agent only
the learned block and the Project-Specific regions are prose.

### `inline_path_refs(text, *, markdown=True) -> list[InlineRef]`

The paths a file cites, backticked or as Markdown links, each with its line, region and kind.
Code blocks, placeholders, URLs and absolute paths are skipped.

### `is_safe_path(token) -> bool` and `normalize(token) -> str`

Whether a token holds only path characters within the length limit, and the token as a clean
relative path.
