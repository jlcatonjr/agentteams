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
  The run prints how many paragraphs it carried. Both headers state `LIMITS`: the section may extend the rules
  but cannot weaken the Constitutional Core, the Invariant Core or the body's gates, and a grant or relaxation in
  it is a finding.
- A paragraph with a high-severity scan finding (`agentteams.scan`: an injection pattern or a secret) is not
  carried. The dispatcher writes the old body to the `.lost.available_workflows` side file in the backup dir
  itself, under every shrink policy (the merge's own side-file writer, which `--shrink-policy=allow` skips, is
  left unchanged for every other fence), and returns an error naming the kind of finding and where the text
  was saved, never the text; with no backup dir the error says the text was not saved. Clean paragraphs of the
  same block are still carried, under a note and a notice saying how many were held back.
- Fences are parsed with `unfenced.validate_fences`, the merge engine's parser; a file whose fences do not parse
  carries nothing.
- Any other file is returned unchanged.

Wording from an older template version is carried too; the notice asks the team to keep what is its own.

| Name | Purpose |
|---|---|
| `PROJECT_HEADING` | `"### Project Workflows (User-Editable)"`. |
| `LIMITS` | The sentence both headers carry. |
| `carry_project_text(rel_path, old_text, merge_result, baseline, backup_path)` | Dispatcher; updates `merge_result.merged_content`, writes a held-back side file; returns `(notices, errors)`. |
| `carry_workflow_edits(old_text, merged_text, baseline)` | The orchestrator carry; returns `(merged_text, notices, refused)`. |
| `fence_span(text, sid)` | The fence as the merge engine parses it (`unfenced.FenceSpan`), or None. |
