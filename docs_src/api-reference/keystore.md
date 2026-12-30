# `agentteams.keystore`

Generalized OS keystore for API keys (`macOS` `/usr/bin/security` and `Linux` `secret-tool`)
under `DEFAULT_SERVICE = "agentteams-api-keys"`, preserving `agentteams.collab_watch.keystore`
(`SERVICE = "agentteams-collab-watch-reviewer"`) unchanged.

- **Condition-6 refusal:** every read, status, write, and `run_with_key` call refuses inside an agent session.
- **Operator-terminal writes:** `store_key`, `rotate_key`, and `delete_key` require a live operator TTY.
- **Scrubbed child execution:** `run_with_key` injects only the allowlisted environment variable for the requested
  provider (`xai`, `openrouter`, `openai`, `anthropic`, `semanticscholar`), disables core dumps (`RLIMIT_CORE=0`),
  and optionally verifies an exact SHA-256 digest on the target executable or script.

::: agentteams.keystore
