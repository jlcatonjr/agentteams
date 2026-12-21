# `agentteams.onboard`

> *Source: `agentteams/onboard.py`*

Guided onboarding wizard (`--onboard`) and multi-surface `agentteams-onboard` skill generator supporting Quick Setup (recommended defaults with default-on automated message bus) and the 6-group Full Guided Walkthrough while enforcing C-4 inert-data handling and stripping `operator_only` keys.

## Command line

```bash
agentteams --onboard
agentteams --onboard --defaults --output-brief brief.json
```

## Public API

### `render_onboard_skill()`

Render the canonical `agentteams-onboard/SKILL.md` markdown document shipped to generated teams.

### `onboard_skill_rel_path(framework_id, output_dir=None)`

Return the repo-relative path where `agentteams-onboard/SKILL.md` should be emitted for `framework_id`, or `None` if unsupported.

### `run_onboard_cli(args, *, input_fn=input, out_fn=print)`

Run the interactive or `--defaults` onboarding wizard, writing the resulting brief JSON without touching `operator_only` keys.
