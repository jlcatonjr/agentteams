# `knowledge_hooks` — Knowledge-Refresh Git Hooks

> *Source: `agentteams/knowledge_hooks.py`*

Renders the shell blocks that run [`knowledge_refresh`](knowledge-refresh.md) at commit, push and
merge. [`git_hooks.install_pre_commit_hook`](git-hooks.md) installs them.

## API

### `render_block(hook, checkout="", *, recorded_python="", from_git_config=False) -> str`

The sentinel-delimited shell block for `pre-commit`, `pre-push`, `post-merge` or `post-rewrite`.
Each block keeps the exit status it was entered with, stages nothing, and can change that status
only for a strict-mode refusal on commit or push. **Raises:** `ValueError` for any other hook.

### `install_event_hooks(hooks_dir, checkout="", *, recorded_python="", from_git_config=False) -> list[Path]`

Install or refresh the `post-merge` and `post-rewrite` hooks, keeping any hook body the project
already has. A hook the project wrote in a language other than shell is left alone, with a note.
Called by [`git_hooks.install_pre_commit_hook`](git-hooks.md).
