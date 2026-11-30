# `project_text_carry`

Project text inside a fence the template now owns is carried out of it during `--update --merge`, never
dropped.

> *Source: `agentteams/project_text_carry.py`*

## Why it exists

A template-owned fence is replaced on every merge; its old body goes to the run's `.lost` side file. Two
such fences can hold text a team added by hand: the code-hygiene reference's managed region (project rules)
and the orchestrator's `available_workflows` fence, which became a workflow index whose procedures live in
`references/orchestrator-workflows.reference.md`. The index tells the orchestrator never to work from a side
file, so a hand edit left only there would be lost in practice.

## Behaviour

`emit_all` calls `carry_project_text` for every merged file.

- For the code-hygiene reference it runs `hygiene_rules.migrate_project_rules`, unchanged.
- For an orchestrator file (`orchestrator.*`) it runs `carry_workflow_edits`. When the `available_workflows`
  body changed and the build log's `fence_baseline` does not prove the old block unedited, each paragraph of
  the old block that is not template text is copied verbatim into `### Project Workflows (User-Editable)`,
  under a "Carried from the replaced workflow section" heading, just before the fence (the section is created
  when the file has none). A paragraph is template text when every line matches a line of the orchestrator
  or procedures template (a placeholder matches any text), or every sentence occurs in those templates. The
  carried lines keep their indentation, so a Goose recipe's block scalar and a Codex TOML string stay valid.
  The run prints how many paragraphs it carried, and the result of an injection/secret scan of them.
- Any other file is returned unchanged.

Wording from an older template version is carried too; the notice asks the team to keep what is its own.

| Name | Purpose |
|---|---|
| `PROJECT_HEADING` | `"### Project Workflows (User-Editable)"`. |
| `carry_project_text(rel_path, old_text, merged_text, baseline)` | Dispatcher; returns `(merged_text, notices)`. |
| `carry_workflow_edits(old_text, merged_text, baseline)` | The orchestrator carry; returns `(merged_text, notices)`. |
