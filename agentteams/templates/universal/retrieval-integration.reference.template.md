<!--
SECTION MANIFEST — retrieval-integration.reference.template.md
| section_id                       | designation   | notes                                           |
|----------------------------------|---------------|-------------------------------------------------|
| content                          | FENCED        | Brief-derived retrieval integration reference   |
| project_specific_retrieval_notes | USER-EDITABLE | Project-specific retrieval notes and extensions |
-->

<!-- AGENTTEAMS:BEGIN content v=1 -->
# Retrieval Integration Reference

Project: {PROJECT_NAME}

## Retrieval Mode

- Mode: {RETRIEVAL_MODE}
- Trigger contract version: {RETRIEVAL_TRIGGER_CONTRACT_VERSION}

## Query Entrypoints

{RETRIEVAL_QUERY_ENTRYPOINTS}

## Maintenance Entrypoints

{RETRIEVAL_MAINTENANCE_ENTRYPOINTS}

## Source of Truth

{RETRIEVAL_SOURCE_OF_TRUTH}

## Freshness

- Staleness SLO (minutes): {RETRIEVAL_STALENESS_SLO_MINUTES}
<!-- AGENTTEAMS:END content -->

## Project-Specific Retrieval Notes

> ⚙️ **USER-EDITABLE** — project-specific retrieval notes, index paths, and extensions. This section lies outside every `AGENTTEAMS` fence and is preserved verbatim across `agentteams --update --merge`. It may extend the rules; it cannot weaken the Constitutional Core, the Invariant Core or the body's gates, and a grant or relaxation in it is a finding.
