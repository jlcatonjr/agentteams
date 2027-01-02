<!-- AGENTTEAMS:BEGIN content v=1 -->
# agentteams — Repository Architecture Map

> **Auto-generated.** Regenerated on every commit that touches the `agentteams` package. Do not edit manually — changes will be overwritten.

- Modules mapped: **683**
- Packages: **16**
- Internal import edges: **2813**
- Distinct external dependencies: **13**

---

## Package Dependency Diagram

Inter-package import dependencies (module-level detail in the tables below).

![agentteams package dependency diagram](architecture-graph.svg)

---

## Packages

| Package | Modules | Depends on |
| --- | --- | --- |
| `agentteams` | 319 | `agentteams.cli`, `agentteams.collab_watch`, `agentteams.enrich`, `agentteams.frameworks`, `agentteams.mcp_servers`, `agentteams.model_providers`, `agentteams.redteam`, `agentteams.research`, `agentteams.vulnscan`, `agentteams.wasm_agent` |
| `agentteams.cli` | 100 | `agentteams`, `agentteams.frameworks`, `agentteams.redteam`, `agentteams.vulnscan`, `agentteams.wasm_agent` |
| `agentteams.collab_watch` | 35 | `agentteams`, `agentteams.cli` |
| `agentteams.comm_graph` | 1 | `agentteams` |
| `agentteams.data` | 9 | — |
| `agentteams.data.vulnscan_tools` | 2 | — |
| `agentteams.data.wasm_probes` | 1 | — |
| `agentteams.enrich` | 6 | `agentteams`, `agentteams.frameworks` |
| `agentteams.eval_adapters` | 2 | — |
| `agentteams.frameworks` | 50 | `agentteams`, `agentteams.cli`, `agentteams.wasm_agent` |
| `agentteams.mcp_servers` | 8 | `agentteams`, `agentteams.cli` |
| `agentteams.model_providers` | 8 | `agentteams`, `agentteams.vulnscan` |
| `agentteams.redteam` | 21 | `agentteams`, `agentteams.frameworks`, `agentteams.research` |
| `agentteams.research` | 11 | `agentteams` |
| `agentteams.vulnscan` | 97 | `agentteams`, `agentteams.cli`, `agentteams.frameworks` |
| `agentteams.wasm_agent` | 13 | `agentteams`, `agentteams.frameworks`, `agentteams.vulnscan` |

---

## Module Dependency Diagram

Every module, coloured by package (full adjacency in the table below).

![agentteams module dependencies](architecture-modules.svg)

---

## Module Dependency Table

| Module | Imports (internal) | Imported by |
| --- | --- | --- |
| `agentteams` | — | `agentteams._coord_worker_sandbox`, `agentteams.backup`, `agentteams.capability_hints`, `agentteams.cli.artifacts`, `agentteams.cli.generate_helpers`, `agentteams.cli.operator_signing`, `agentteams.cli.parser`, `agentteams.cli.signer_location`, `agentteams.collab_watch.cli`, `agentteams.collab_watch.install`, `agentteams.collab_watch.review_child`, `agentteams.git_hooks`, `agentteams.projection_marker`, `agentteams.sandbox_projection`, `agentteams.source_provenance`, `agentteams.vulnscan.executor_guard`, `agentteams.wasm_agent.launch`, `agentteams.wasm_session` |
| `agentteams._agent_stub_check` | `agentteams.frameworks.registry`, `agentteams.sync_pin` | `agentteams.doctor`, `agentteams.multi_sync` |
| `agentteams._agents_md_reference_projection` | `agentteams.agents_md_order`, `agentteams.frameworks._agents_md_ownership`, `agentteams.rules_projection`, `agentteams.unfenced`, `agentteams.user_regions` | `agentteams.rules_projection` |
| `agentteams._api_impact_categories` | `agentteams._api_surface`, `agentteams.api_impact` | `agentteams.api_impact` |
| `agentteams._api_impact_checklist` | — | `agentteams.api_impact` |
| `agentteams._api_impact_range` | — | `agentteams.api_impact`, `agentteams.knowledge_refresh` |
| `agentteams._api_surface` | — | `agentteams._api_impact_categories`, `agentteams.api_impact` |
| `agentteams._application_tester` | `agentteams._application_tester_contracts` | `agentteams.analyze`, `agentteams.app_tester_runner` |
| `agentteams._application_tester_contracts` | — | `agentteams._application_tester`, `agentteams.app_tester_runner` |
| `agentteams._archetype_placeholders` | — | `agentteams.cli.render_pipeline`, `agentteams.enrich._fills` |
| `agentteams._build_meta` | `agentteams.git_exec` | — |
| `agentteams._bus_db` | `agentteams._bus_db_ops`, `agentteams._bus_db_rows`, `agentteams._bus_db_schema`, `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_identity`, `agentteams._coord_notify`, `agentteams._coord_team_discovery`, `agentteams._local_db`, `agentteams.coord` | `agentteams._bus_db_ops`, `agentteams._bus_db_transfer`, `agentteams._coord_busdb_backend`, `agentteams._coord_dual`, `agentteams._coord_notify` |
| `agentteams._bus_db_ops` | `agentteams._bus_db`, `agentteams._bus_db_rows`, `agentteams._bus_db_schema`, `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_busdb_backend`, `agentteams._coord_dual`, `agentteams._coord_identity`, `agentteams._coord_team_discovery` | `agentteams._bus_db`, `agentteams._bus_db_transfer`, `agentteams._coord_busdb_backend`, `agentteams._coord_dashboard_workflows`, `agentteams._coord_dual`, `agentteams._coord_fleet`, `agentteams.coord_dashboard` |
| `agentteams._bus_db_rows` | `agentteams._coord_identity` | `agentteams._bus_db`, `agentteams._bus_db_ops`, `agentteams._bus_db_transfer` |
| `agentteams._bus_db_schema` | — | `agentteams._bus_db`, `agentteams._bus_db_ops` |
| `agentteams._bus_db_transfer` | `agentteams._bus_db`, `agentteams._bus_db_ops`, `agentteams._bus_db_rows`, `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_dual`, `agentteams._coord_notify`, `agentteams._coord_team_discovery` | `agentteams._coord_busdb_backend`, `agentteams._coord_fleet`, `agentteams.cli.app`, `agentteams.coord`, `agentteams.coord_daemon` |
| `agentteams._bwrap_survivors` | `agentteams._sandbox_profiles` | `agentteams.confinement` |
| `agentteams._coord_auto_spawn` | `agentteams._coord_identity`, `agentteams._coord_team_discovery`, `agentteams._coord_worker_sandbox`, `agentteams.atomicio`, `agentteams.cli._directive_paths`, `agentteams.cli.artifacts`, `agentteams.cli.management_directives` | `agentteams.coord_daemon` |
| `agentteams._coord_backend` | `agentteams._coord_bus`, `agentteams._coord_busdb_backend`, `agentteams._coord_dual`, `agentteams._coord_identity`, `agentteams._coord_notify`, `agentteams.atomicio`, `agentteams.coord`, `agentteams.sandbox_handoff` | `agentteams._bus_db`, `agentteams._bus_db_ops`, `agentteams._bus_db_transfer`, `agentteams._coord_bus`, `agentteams._coord_busdb_backend`, `agentteams._coord_dashboard_workflows`, `agentteams._coord_dispatch`, `agentteams._coord_dual`, `agentteams._coord_fallback_runner`, `agentteams._coord_fleet`, `agentteams._coord_lifecycle`, `agentteams._coord_memory`, `agentteams._coord_mode2b_supervisor`, `agentteams._coord_notify`, `agentteams._coord_postprod_validate`, `agentteams._coord_quarantine`, `agentteams._coord_runtime`, `agentteams._coord_stale_triage`, `agentteams._coord_stale_watchdog`, `agentteams._coord_threads`, `agentteams.coord`, `agentteams.coord_daemon`, `agentteams.coord_dashboard`, `agentteams.mcp_servers._coord_tools`, `agentteams.mcp_servers.coord`, `agentteams.mcp_servers.hub`, `agentteams.message_bus` |
| `agentteams._coord_bus` | `agentteams._coord_backend`, `agentteams._coord_crypto`, `agentteams._coord_identity`, `agentteams._coord_quarantine`, `agentteams.atomicio`, `agentteams.coord` | `agentteams._bus_db`, `agentteams._bus_db_ops`, `agentteams._bus_db_transfer`, `agentteams._coord_backend`, `agentteams._coord_busdb_backend`, `agentteams._coord_crypto`, `agentteams._coord_dashboard_workflows`, `agentteams._coord_dispatch`, `agentteams._coord_fallback_runner`, `agentteams._coord_lifecycle`, `agentteams._coord_memory`, `agentteams._coord_mode2b_supervisor`, `agentteams._coord_postprod_validate`, `agentteams._coord_quarantine`, `agentteams._coord_runtime`, `agentteams._coord_stale_watchdog`, `agentteams._coord_threads`, `agentteams.coord`, `agentteams.coord_dashboard`, `agentteams.mcp_servers._coord_tools`, `agentteams.mcp_servers.coord` |
| `agentteams._coord_busdb_backend` | `agentteams._bus_db`, `agentteams._bus_db_ops`, `agentteams._bus_db_transfer`, `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_crypto`, `agentteams._coord_identity`, `agentteams._coord_notify`, `agentteams._coord_team_discovery`, `agentteams._local_db`, `agentteams.coord` | `agentteams._bus_db_ops`, `agentteams._coord_backend` |
| `agentteams._coord_crypto` | `agentteams._coord_bus`, `agentteams._coord_keyring`, `agentteams.coord` | `agentteams._coord_bus`, `agentteams._coord_busdb_backend`, `agentteams._coord_dispatch`, `agentteams._coord_fallback_runner`, `agentteams._coord_fleet`, `agentteams._coord_launchd`, `agentteams._coord_lifecycle`, `agentteams._coord_mode2b_supervisor`, `agentteams._coord_postprod_validate`, `agentteams._coord_router`, `agentteams._coord_runtime`, `agentteams.cli.enable_coord`, `agentteams.coord`, `agentteams.coord_daemon`, `agentteams.mcp_servers._coord_tools`, `agentteams.mcp_servers.coord`, `agentteams.message_bus` |
| `agentteams._coord_daemon_receiver` | `agentteams._coord_dispatch`, `agentteams._coord_mode2b`, `agentteams._coord_mode2b_supervisor`, `agentteams._coord_receiver`, `agentteams._coord_router`, `agentteams._coord_runtime` | `agentteams.coord_daemon` |
| `agentteams._coord_dashboard_ci` | `agentteams.local_ci` | `agentteams.coord_dashboard` |
| `agentteams._coord_dashboard_workflows` | `agentteams._bus_db_ops`, `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_dashboard_workflows_ui`, `agentteams._coord_keyring`, `agentteams._coord_team_discovery`, `agentteams._coord_threads`, `agentteams.comm_graph` | `agentteams.coord_dashboard` |
| `agentteams._coord_dashboard_workflows_ui` | — | `agentteams._coord_dashboard_workflows` |
| `agentteams._coord_dispatch` | `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_crypto`, `agentteams._coord_fallback_runner`, `agentteams._coord_identity`, `agentteams._coord_lifecycle`, `agentteams._coord_notify`, `agentteams._coord_team_discovery`, `agentteams.atomicio`, `agentteams.cli._directive_paths`, `agentteams.cli.management_directives`, `agentteams.coord` | `agentteams._coord_daemon_receiver`, `agentteams._coord_router`, `agentteams.cli.enable_coord`, `agentteams.coord`, `agentteams.coord_agy_hook`, `agentteams.coord_daemon`, `agentteams.mcp_servers.coord` |
| `agentteams._coord_dual` | `agentteams._bus_db`, `agentteams._bus_db_ops`, `agentteams._coord_backend`, `agentteams._coord_team_discovery`, `agentteams._local_db` | `agentteams._bus_db_ops`, `agentteams._bus_db_transfer`, `agentteams._coord_backend`, `agentteams._coord_notify`, `agentteams.cli.app`, `agentteams.coord`, `agentteams.coord_daemon` |
| `agentteams._coord_fallback_runner` | `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_crypto`, `agentteams._coord_team_discovery`, `agentteams._coord_threads`, `agentteams._coord_worker_sandbox`, `agentteams.atomicio`, `agentteams.coord` | `agentteams._coord_dispatch`, `agentteams._coord_fleet`, `agentteams._coord_receiver`, `agentteams._coord_worker_sandbox`, `agentteams.coord_daemon` |
| `agentteams._coord_fleet` | `agentteams._bus_db_ops`, `agentteams._bus_db_transfer`, `agentteams._coord_backend`, `agentteams._coord_crypto`, `agentteams._coord_fallback_runner`, `agentteams._coord_runtime`, `agentteams._coord_team_discovery`, `agentteams.coord_daemon` | `agentteams.coord` |
| `agentteams._coord_identity` | `agentteams.atomicio`, `agentteams.coord`, `agentteams.sandbox_handoff` | `agentteams._bus_db`, `agentteams._bus_db_ops`, `agentteams._bus_db_rows`, `agentteams._coord_auto_spawn`, `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_busdb_backend`, `agentteams._coord_dispatch`, `agentteams._coord_lifecycle`, `agentteams._coord_runtime`, `agentteams._coord_stale_watchdog`, `agentteams._coord_threads`, `agentteams.mcp_servers._coord_pointer`, `agentteams.mcp_servers._coord_tools`, `agentteams.mcp_servers.coord` |
| `agentteams._coord_keyring` | `agentteams._coord_team_discovery`, `agentteams.atomicio`, `agentteams.coord` | `agentteams._coord_crypto`, `agentteams._coord_dashboard_workflows`, `agentteams._coord_mode2b_supervisor`, `agentteams.coord` |
| `agentteams._coord_launchd` | `agentteams._coord_crypto`, `agentteams._coord_mode2b`, `agentteams._coord_receiver`, `agentteams._coord_team_discovery`, `agentteams._coord_worker_sandbox` | `agentteams._coord_mode2b_supervisor`, `agentteams._coord_runtime`, `agentteams.cli.coord_provision`, `agentteams.coord_daemon` |
| `agentteams._coord_lifecycle` | `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_crypto`, `agentteams._coord_identity`, `agentteams._coord_notify`, `agentteams._coord_receiver`, `agentteams._coord_router`, `agentteams._coord_runtime`, `agentteams._coord_threads`, `agentteams.atomicio`, `agentteams.coord`, `agentteams.coord_agy_hook` | `agentteams._coord_dispatch`, `agentteams._coord_mode2b_supervisor`, `agentteams.coord`, `agentteams.coord_daemon`, `agentteams.mcp_servers.coord` |
| `agentteams._coord_memory` | `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams.coord` | `agentteams.message_bus` |
| `agentteams._coord_mode2b` | `agentteams._coord_router`, `agentteams._coord_threads`, `agentteams._coord_worker_sandbox`, `agentteams._sandbox_profiles` | `agentteams._coord_daemon_receiver`, `agentteams._coord_launchd`, `agentteams._coord_mode2b_supervisor`, `agentteams._coord_worker_sandbox` |
| `agentteams._coord_mode2b_supervisor` | `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_crypto`, `agentteams._coord_keyring`, `agentteams._coord_launchd`, `agentteams._coord_lifecycle`, `agentteams._coord_mode2b`, `agentteams._coord_team_discovery`, `agentteams._coord_threads`, `agentteams._coord_worker_sandbox`, `agentteams._sandbox_profiles`, `agentteams.coord`, `agentteams.mcp_servers._coord_pointer` | `agentteams._coord_daemon_receiver` |
| `agentteams._coord_notify` | `agentteams._bus_db`, `agentteams._coord_backend`, `agentteams._coord_dual`, `agentteams._coord_team_discovery`, `agentteams._local_db` | `agentteams._bus_db`, `agentteams._bus_db_transfer`, `agentteams._coord_backend`, `agentteams._coord_busdb_backend`, `agentteams._coord_dispatch`, `agentteams._coord_lifecycle`, `agentteams._coord_quarantine`, `agentteams.coord` |
| `agentteams._coord_postprod_validate` | `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_crypto`, `agentteams._coord_stale_watchdog`, `agentteams._coord_threads`, `agentteams.coord_daemon`, `agentteams.mcp_servers._coord_tools`, `agentteams.mcp_servers.coord` | — |
| `agentteams._coord_quarantine` | `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_notify`, `agentteams.coord` | `agentteams._coord_bus` |
| `agentteams._coord_receiver` | `agentteams._coord_fallback_runner`, `agentteams._coord_router`, `agentteams._coord_team_discovery`, `agentteams._coord_threads`, `agentteams.atomicio`, `agentteams.cli.enable_coord`, `agentteams.cli.management_directives` | `agentteams._coord_daemon_receiver`, `agentteams._coord_launchd`, `agentteams._coord_lifecycle` |
| `agentteams._coord_router` | `agentteams._coord_crypto`, `agentteams._coord_dispatch`, `agentteams._coord_team_discovery`, `agentteams._coord_threads` | `agentteams._coord_daemon_receiver`, `agentteams._coord_lifecycle`, `agentteams._coord_mode2b`, `agentteams._coord_receiver` |
| `agentteams._coord_runtime` | `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_crypto`, `agentteams._coord_identity`, `agentteams._coord_launchd`, `agentteams._coord_team_discovery`, `agentteams._coord_team_projects` | `agentteams._coord_daemon_receiver`, `agentteams._coord_fleet`, `agentteams._coord_lifecycle`, `agentteams._coord_stale_triage`, `agentteams._coord_stale_watchdog`, `agentteams.coord`, `agentteams.coord_agy_hook`, `agentteams.coord_daemon` |
| `agentteams._coord_stale_digest` | — | `agentteams.coord_dashboard` |
| `agentteams._coord_stale_triage` | `agentteams._coord_backend`, `agentteams._coord_runtime`, `agentteams._coord_threads`, `agentteams.atomicio`, `agentteams.coord_daemon` | `agentteams._coord_stale_watchdog` |
| `agentteams._coord_stale_watchdog` | `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_identity`, `agentteams._coord_runtime`, `agentteams._coord_stale_triage`, `agentteams._coord_threads`, `agentteams.coord_daemon` | `agentteams._coord_postprod_validate`, `agentteams.coord_daemon` |
| `agentteams._coord_team_discovery` | — | `agentteams._bus_db`, `agentteams._bus_db_ops`, `agentteams._bus_db_transfer`, `agentteams._coord_auto_spawn`, `agentteams._coord_busdb_backend`, `agentteams._coord_dashboard_workflows`, `agentteams._coord_dispatch`, `agentteams._coord_dual`, `agentteams._coord_fallback_runner`, `agentteams._coord_fleet`, `agentteams._coord_keyring`, `agentteams._coord_launchd`, `agentteams._coord_mode2b_supervisor`, `agentteams._coord_notify`, `agentteams._coord_receiver`, `agentteams._coord_router`, `agentteams._coord_runtime`, `agentteams._coord_team_projects`, `agentteams.cli.coord_provision`, `agentteams.cli.enable_coord`, `agentteams.coord`, `agentteams.coord_agy_hook`, `agentteams.coord_daemon`, `agentteams.coord_dashboard`, `agentteams.mcp_servers._coord_pointer`, `agentteams.mcp_servers._coord_tools`, `agentteams.mcp_servers.coord`, `agentteams.onboard` |
| `agentteams._coord_team_projects` | `agentteams._coord_team_discovery` | `agentteams._coord_runtime`, `agentteams.cli.enable_coord` |
| `agentteams._coord_threads` | `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_identity` | `agentteams._coord_dashboard_workflows`, `agentteams._coord_fallback_runner`, `agentteams._coord_lifecycle`, `agentteams._coord_mode2b`, `agentteams._coord_mode2b_supervisor`, `agentteams._coord_postprod_validate`, `agentteams._coord_receiver`, `agentteams._coord_router`, `agentteams._coord_stale_triage`, `agentteams._coord_stale_watchdog`, `agentteams.coord_daemon`, `agentteams.mcp_servers._coord_tools`, `agentteams.mcp_servers.coord` |
| `agentteams._coord_worker_sandbox` | `agentteams`, `agentteams._coord_fallback_runner`, `agentteams._coord_mode2b`, `agentteams._sandbox_profiles` | `agentteams._coord_auto_spawn`, `agentteams._coord_fallback_runner`, `agentteams._coord_launchd`, `agentteams._coord_mode2b`, `agentteams._coord_mode2b_supervisor` |
| `agentteams._doctor_coord` | `agentteams.memory_index_surfaces` | `agentteams.doctor` |
| `agentteams._doctor_sot` | `agentteams.atomicio`, `agentteams.liaison_logs`, `agentteams.plan_paths`, `agentteams.prompt_roots` | `agentteams.doctor` |
| `agentteams._doctor_wasm` | `agentteams.wasm_pins`, `agentteams.wasm_runtime` | `agentteams.doctor` |
| `agentteams._emit_build_state` | `agentteams.drift` | `agentteams.emit` |
| `agentteams._fleet_bridge` | `agentteams.fences` | `agentteams.fleet` |
| `agentteams._fleet_fences` | `agentteams.fences` | `agentteams.fleet` |
| `agentteams._fleet_grok` | `agentteams.frameworks._agents_md_ownership`, `agentteams.projection_marker` | `agentteams.fleet` |
| `agentteams._fleet_locks` | — | `agentteams.fleet` |
| `agentteams._fleet_report` | `agentteams._fleet_shrink_grants`, `agentteams._fleet_snapshot`, `agentteams.user_regions`, `agentteams.vulnscan.project_policy` | `agentteams.fleet` |
| `agentteams._fleet_shrink_grants` | — | `agentteams._fleet_report`, `agentteams.fleet` |
| `agentteams._fleet_snapshot` | `agentteams.git_exec`, `agentteams.scan` | `agentteams._fleet_report`, `agentteams.fleet` |
| `agentteams._fleet_twin_acks` | `agentteams.atomicio`, `agentteams.fence_twins`, `agentteams.fleet`, `agentteams.git_exec` | `agentteams.fleet` |
| `agentteams._hardening_merge` | `agentteams.frameworks.goose_recipe_merge` | `agentteams.emit` |
| `agentteams._hook_python` | — | `agentteams.api_impact`, `agentteams.git_hooks`, `agentteams.knowledge_hooks` |
| `agentteams._ide_launcher` | — | `agentteams.coord_dashboard` |
| `agentteams._ingest_authority` | — | `agentteams.ingest` |
| `agentteams._interop_grok` | `agentteams.capability_map`, `agentteams.frameworks._agents_md_ownership`, `agentteams.frameworks._agents_md_slim`, `agentteams.frameworks.base`, `agentteams.frameworks.grok`, `agentteams.interop`, `agentteams.interop_helpers` | `agentteams.interop` |
| `agentteams._local_ci_container` | — | `agentteams.local_ci` |
| `agentteams._local_ci_pre_push` | `agentteams.branch_model`, `agentteams.git_exec`, `agentteams.local_ci` | `agentteams.git_hooks` |
| `agentteams._local_db` | — | `agentteams._bus_db`, `agentteams._coord_busdb_backend`, `agentteams._coord_dual`, `agentteams._coord_notify`, `agentteams._local_db_index`, `agentteams._local_db_quarantine`, `agentteams.memory_index_surfaces` |
| `agentteams._local_db_index` | `agentteams._local_db`, `agentteams._local_db_quarantine`, `agentteams.cli.artifacts`, `agentteams.git_exec`, `agentteams.memory_index`, `agentteams.memory_index_surfaces` | `agentteams.cli.local_db_commands`, `agentteams.mcp_servers.recall` |
| `agentteams._local_db_quarantine` | `agentteams._local_db` | `agentteams._local_db_index` |
| `agentteams._makefile_screen` | — | `agentteams.vscode_tasks` |
| `agentteams._prune_guard` | `agentteams.backup`, `agentteams.cli.security_gate`, `agentteams.emit`, `agentteams.unfenced` | — |
| `agentteams._retrieval_carry` | `agentteams.fence_baseline`, `agentteams.fences`, `agentteams.project_text_carry`, `agentteams.scan`, `agentteams.user_regions` | `agentteams.emit` |
| `agentteams._sandbox_profiles` | — | `agentteams._bwrap_survivors`, `agentteams._coord_mode2b`, `agentteams._coord_mode2b_supervisor`, `agentteams._coord_worker_sandbox`, `agentteams.cli.os_sandbox_switch`, `agentteams.cli.wasm_sandbox_switch`, `agentteams.collab_watch.review_child`, `agentteams.collab_watch.review_gate`, `agentteams.confinement`, `agentteams.frameworks._wasm_team_docs`, `agentteams.runner_wasm`, `agentteams.sandbox_state`, `agentteams.wasm_agent.launch`, `agentteams.wasm_agent.team`, `agentteams.wasm_config`, `agentteams.wasm_session` |
| `agentteams._scan_public_hashes` | — | `agentteams.scan` |
| `agentteams._schema_redos` | — | — |
| `agentteams._ssl_context` | — | `agentteams.security_refs`, `agentteams.vulnscan._http` |
| `agentteams._term_text` | — | `agentteams.term_governance`, `agentteams.term_index` |
| `agentteams._text_governance` | — | `agentteams.analyze`, `agentteams.ingest` |
| `agentteams._utils` | — | `agentteams.analyze`, `agentteams.analyze_tools`, `agentteams.branch_cleanup`, `agentteams.carveouts`, `agentteams.cli.key_retirement`, `agentteams.ingest` |
| `agentteams._ux_auditor` | — | `agentteams.analyze` |
| `agentteams._wasm_archive` | `agentteams.wasm_pins` | `agentteams._wasm_pin_update`, `agentteams.wasm_runtime` |
| `agentteams._wasm_pin_update` | `agentteams._wasm_archive`, `agentteams.cli.security_gate`, `agentteams.git_exec`, `agentteams.wasm_pins`, `agentteams.wasm_runtime` | `agentteams.collab_watch.providers`, `agentteams.wasm_runtime` |
| `agentteams._wasm_session_bench` | `agentteams.wasm_exec`, `agentteams.wasm_session` | `agentteams.wasm_session` |
| `agentteams._x_discourse` | `agentteams.atomicio`, `agentteams.render` | `agentteams.analyze`, `agentteams.cli.adopt_step`, `agentteams.cli.artifacts` |
| `agentteams.adopted_agents` | `agentteams.manifest_format`, `agentteams.yaml_frontmatter` | `agentteams.analyze`, `agentteams.cli.adopt_only`, `agentteams.cli.adopt_step` |
| `agentteams.advisory` | — | — |
| `agentteams.agent_doc_sync` | `agentteams.learned_blocks`, `agentteams.scan` | `agentteams.cli.agent_doc_sync_switch`, `agentteams.knowledge_refresh` |
| `agentteams.agent_refactor_codes` | — | `agentteams.analyze` |
| `agentteams.agent_runtime` | `agentteams.write_policy` | `agentteams.analyze`, `agentteams.doctor`, `agentteams.emit_report`, `agentteams.frameworks._claude_model`, `agentteams.frameworks._claude_wiring_check`, `agentteams.frameworks.codex`, `agentteams.frameworks.copilot_vscode`, `agentteams.frameworks.structural_merge`, `agentteams.ingest`, `agentteams.interop_helpers` |
| `agentteams.agents_md_order` | `agentteams.frameworks._agents_md_ownership`, `agentteams.orphan_fences`, `agentteams.project_notes`, `agentteams.rules_projection`, `agentteams.unfenced` | `agentteams._agents_md_reference_projection`, `agentteams.budget`, `agentteams.cli.app`, `agentteams.frameworks.structural_merge` |
| `agentteams.ai_bad_habits` | — | `agentteams.cli.generate` |
| `agentteams.analyze` | `agentteams._application_tester`, `agentteams._text_governance`, `agentteams._utils`, `agentteams._ux_auditor`, `agentteams._x_discourse`, `agentteams.adopted_agents`, `agentteams.agent_refactor_codes`, `agentteams.agent_runtime`, `agentteams.analyze_tools`, `agentteams.branch_model`, `agentteams.control_plane_field`, `agentteams.coord`, `agentteams.frameworks._goose_egress`, `agentteams.frameworks.canonical_paths`, `agentteams.frameworks.registry`, `agentteams.github_management`, `agentteams.host_features`, `agentteams.manifest_format`, `agentteams.mcp_catalog`, `agentteams.mcp_detect`, `agentteams.mcp_emit`, `agentteams.output_plan`, `agentteams.plan_paths`, `agentteams.recipe_fields`, `agentteams.sandbox_state`, `agentteams.tool_metadata_catalog`, `agentteams.wasm_agent.team`, `agentteams.wasm_policy`, `agentteams.write_policy` | `agentteams.cli.adopt_step`, `agentteams.cli.generate`, `agentteams.cli.toolchain_group_commands`, `agentteams.frozen_team_spec`, `agentteams.output_plan`, `agentteams.rank_conformance` |
| `agentteams.analyze_tools` | `agentteams._utils`, `agentteams.tool_metadata_catalog` | `agentteams.analyze`, `agentteams.ingest` |
| `agentteams.api_impact` | `agentteams._api_impact_categories`, `agentteams._api_impact_checklist`, `agentteams._api_impact_range`, `agentteams._api_surface`, `agentteams._hook_python`, `agentteams.ref_branch` | `agentteams._api_impact_categories`, `agentteams.script_census_rules` |
| `agentteams.app_tester_runner` | `agentteams._application_tester`, `agentteams._application_tester_contracts` | — |
| `agentteams.architecture` | `agentteams.backup`, `agentteams.svg_render` | `agentteams.git_hooks` |
| `agentteams.atomicio` | — | `agentteams._coord_auto_spawn`, `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_dispatch`, `agentteams._coord_fallback_runner`, `agentteams._coord_identity`, `agentteams._coord_keyring`, `agentteams._coord_lifecycle`, `agentteams._coord_receiver`, `agentteams._coord_stale_triage`, `agentteams._doctor_sot`, `agentteams._fleet_twin_acks`, `agentteams._x_discourse`, `agentteams.backup`, `agentteams.canonical`, `agentteams.cli.adopt_merge_gate`, `agentteams.cli.adopt_only`, `agentteams.cli.artifacts`, `agentteams.cli.decision_log_migrate`, `agentteams.cli.exception_registry`, `agentteams.cli.grants`, `agentteams.cli.key_retirement`, `agentteams.cli.key_retirement_verb`, `agentteams.cli.management_directives`, `agentteams.cli.mcp_grant_commands`, `agentteams.cli.schema_cache`, `agentteams.cli.security_gate`, `agentteams.cli.signed_ledger`, `agentteams.cli.wasm_agent_commands`, `agentteams.codex_mcp_emit`, `agentteams.collab_watch.cli`, `agentteams.collab_watch.config`, `agentteams.collab_watch.drafts`, `agentteams.collab_watch.install`, `agentteams.collab_watch.outputs`, `agentteams.collab_watch.publish`, `agentteams.collab_watch.review_gate`, `agentteams.collab_watch.snapshot`, `agentteams.collab_watch.state`, `agentteams.confinement`, `agentteams.coord`, `agentteams.emit`, `agentteams.enrich._enrich`, `agentteams.explorer_sync`, `agentteams.fence_inject`, `agentteams.fences`, `agentteams.frameworks._claude_wiring_check`, `agentteams.gitdirs`, `agentteams.hooks_emit`, `agentteams.hygiene`, `agentteams.interop_write_policy`, `agentteams.launcher_lineage`, `agentteams.liaison_logs`, `agentteams.local_ci`, `agentteams.mcp_emit`, `agentteams.memory_index_store`, `agentteams.model_providers._stub`, `agentteams.orphan_fences`, `agentteams.plan_header`, `agentteams.plan_steps_todo`, `agentteams.proposal_runner`, `agentteams.proposal_staging`, `agentteams.proposals`, `agentteams.redteam.findings_ledger`, `agentteams.redteam.stage_markers`, `agentteams.sandbox_handoff`, `agentteams.sandbox_projection`, `agentteams.schedule_emit`, `agentteams.script_census_check`, `agentteams.signing_switch`, `agentteams.sync_baseline`, `agentteams.sync_pin`, `agentteams.team_package`, `agentteams.update_lock`, `agentteams.user_verify_keys`, `agentteams.vulnscan.npm_ops`, `agentteams.vulnscan.scan_mirror`, `agentteams.vulnscan.subproc_confine_ssh`, `agentteams.wasm_agent.team`, `agentteams.wasm_agent.transcript` |
| `agentteams.audit` | `agentteams.audit_agent_contract`, `agentteams.audit_types`, `agentteams.backup`, `agentteams.frameworks.format_spec`, `agentteams.frameworks.goose`, `agentteams.frameworks.goose_tool_scoping`, `agentteams.living_doc`, `agentteams.placeholder_scan` | `agentteams.cli.generate`, `agentteams.cli.write_policy_warning`, `agentteams.doctor` |
| `agentteams.audit_agent_contract` | `agentteams.audit_types`, `agentteams.frameworks.goose_recipe_read`, `agentteams.frameworks.goose_recipe_validate`, `agentteams.frameworks.goose_tool_scoping`, `agentteams.front_matter_merge`, `agentteams.runner_mcp`, `agentteams.write_policy` | `agentteams.audit`, `agentteams.cli.write_policy_warning`, `agentteams.doctor`, `agentteams.frameworks.goose_recipe_merge`, `agentteams.interop_write_policy` |
| `agentteams.audit_types` | `agentteams.frameworks.registry` | `agentteams.audit`, `agentteams.audit_agent_contract`, `agentteams.cli.standalone_modes`, `agentteams.cli.write_policy_warning`, `agentteams.rank_conformance` |
| `agentteams.auto_governance` | `agentteams.frameworks._control_plane_protect`, `agentteams.write_policy` | `agentteams.message_bus` |
| `agentteams.backup` | `agentteams`, `agentteams.atomicio`, `agentteams.frameworks.registry`, `agentteams.git_exec`, `agentteams.liaison_logs`, `agentteams.prompt_roots` | `agentteams._prune_guard`, `agentteams.architecture`, `agentteams.audit`, `agentteams.bridge`, `agentteams.canonical`, `agentteams.cli.adopt_merge_gate`, `agentteams.cli.adopt_only`, `agentteams.cli.artifacts`, `agentteams.cli.code_index_artifacts`, `agentteams.cli.commands`, `agentteams.cli.decision_log_migrate`, `agentteams.cli.generate_helpers`, `agentteams.cli.output_target`, `agentteams.cli.render_pipeline`, `agentteams.cli.retire_handoff_sidecar`, `agentteams.doctor`, `agentteams.emit`, `agentteams.fence_inject`, `agentteams.fences`, `agentteams.fleet`, `agentteams.governance_log_repair`, `agentteams.ingest`, `agentteams.interop`, `agentteams.interop_helpers`, `agentteams.multi_sync`, `agentteams.orphan_fences`, `agentteams.runner_mcp`, `agentteams.script_census`, `agentteams.stale_detector`, `agentteams.stale_remediate`, `agentteams.sync_hub_refresh`, `agentteams.sync_roster` |
| `agentteams.baseline` | — | `agentteams.cli.app` |
| `agentteams.behavioral_drift` | `agentteams.handoff_payloads` | — |
| `agentteams.branch_cleanup` | `agentteams._utils`, `agentteams.branch_inventory`, `agentteams.cli.grants`, `agentteams.cli.security_gate` | `agentteams.cli.branch_switch` |
| `agentteams.branch_inventory` | `agentteams.branch_model` | `agentteams.branch_cleanup`, `agentteams.carveouts`, `agentteams.cli.branch_switch` |
| `agentteams.branch_model` | `agentteams.memory_index_surfaces`, `agentteams.vulnscan.project_policy` | `agentteams._local_ci_pre_push`, `agentteams.analyze`, `agentteams.branch_inventory`, `agentteams.cli.dev_merge`, `agentteams.cli.dev_merge_commands`, `agentteams.cli.render_pipeline`, `agentteams.release_required_checks`, `agentteams.vulnscan.executor_guard` |
| `agentteams.bridge` | `agentteams.backup`, `agentteams.bridge_pair_docs`, `agentteams.bridge_refresh`, `agentteams.bridge_skills`, `agentteams.bridge_sources`, `agentteams.bridge_subagents`, `agentteams.bridge_subagents_goose`, `agentteams.canonical`, `agentteams.capability_hints`, `agentteams.frameworks.goose`, `agentteams.hooks_emit`, `agentteams.instructions_split`, `agentteams.interop`, `agentteams.interop_write_policy`, `agentteams.parallel_plan`, `agentteams.plan_steps_todo`, `agentteams.projection_marker`, `agentteams.schedule_emit` | `agentteams.bridge_refresh`, `agentteams.cli.commands`, `agentteams.stale_detector`, `agentteams.team_package` |
| `agentteams.bridge_pair_docs` | `agentteams.canonical` | `agentteams.bridge` |
| `agentteams.bridge_refresh` | `agentteams.bridge` | `agentteams.bridge` |
| `agentteams.bridge_skills` | — | `agentteams.bridge` |
| `agentteams.bridge_sources` | `agentteams.canonical`, `agentteams.yaml_frontmatter` | `agentteams.bridge`, `agentteams.redteam.instantiate` |
| `agentteams.bridge_subagents` | `agentteams.frameworks._claude_model`, `agentteams.frameworks.claude` | `agentteams.bridge`, `agentteams.bridge_subagents_goose` |
| `agentteams.bridge_subagents_goose` | `agentteams.bridge_subagents`, `agentteams.frameworks.goose` | `agentteams.bridge`, `agentteams.frameworks.goose`, `agentteams.orphan_advisory` |
| `agentteams.brief_schema` | — | `agentteams.fleet`, `agentteams.frozen_team_spec`, `agentteams.ingest` |
| `agentteams.budget` | `agentteams.agents_md_order`, `agentteams.rules_projection`, `agentteams.unfenced` | `agentteams.cli.standalone_modes`, `agentteams.doctor`, `agentteams.emit` |
| `agentteams.canonical` | `agentteams.atomicio`, `agentteams.backup`, `agentteams.interop`, `agentteams.interop_helpers`, `agentteams.slugs`, `agentteams.yaml_frontmatter` | `agentteams.bridge`, `agentteams.bridge_pair_docs`, `agentteams.bridge_sources`, `agentteams.cli.commands`, `agentteams.interop`, `agentteams.interop_helpers`, `agentteams.multi_sync`, `agentteams.sync_hub_refresh`, `agentteams.team_package` |
| `agentteams.capability_hints` | `agentteams` | `agentteams.bridge`, `agentteams.cli.commands`, `agentteams.cli.parser`, `agentteams.cli.signed_ledger`, `agentteams.frameworks.goose_docs` |
| `agentteams.capability_map` | `agentteams.frameworks._grok_tool_scoping`, `agentteams.yaml_frontmatter` | `agentteams._interop_grok`, `agentteams.cli.adopt_only`, `agentteams.frameworks.antigravity`, `agentteams.frameworks.codex`, `agentteams.frameworks.goose`, `agentteams.frameworks.grok`, `agentteams.interop`, `agentteams.interop_grant_check`, `agentteams.interop_helpers`, `agentteams.rank_conformance`, `agentteams.wasm_config` |
| `agentteams.carveout_checks` | `agentteams.carveouts`, `agentteams.cli.clearance_binding`, `agentteams.cli.decision_log`, `agentteams.cli.exception_registry` | `agentteams.carveouts`, `agentteams.cli.carveout_commands`, `agentteams.cli.exception_registry` |
| `agentteams.carveouts` | `agentteams._utils`, `agentteams.branch_inventory`, `agentteams.carveout_checks`, `agentteams.cli.decision_log`, `agentteams.cli.effect_classifier`, `agentteams.cli.governance_targets`, `agentteams.cli.signed_ledger`, `agentteams.memory_index_surfaces`, `agentteams.rules_projection`, `agentteams.user_regions` | `agentteams.carveout_checks`, `agentteams.cli.carveout_commands`, `agentteams.cli.clearance_binding`, `agentteams.cli.exception_registry`, `agentteams.cli.key_retirement`, `agentteams.cli.key_retirement_verb`, `agentteams.user_verify_keys` |
| `agentteams.cli` | — | — |
| `agentteams.cli._directive_paths` | — | `agentteams._coord_auto_spawn`, `agentteams._coord_dispatch`, `agentteams.cli.coord_provision`, `agentteams.cli.management_directives` |
| `agentteams.cli.action_ids` | `agentteams.cli.decision_chain`, `agentteams.cli.decision_log`, `agentteams.cli.sandbox_effects` | `agentteams.cli.commands`, `agentteams.cli.decision_log`, `agentteams.cli.decision_log_migrate`, `agentteams.cli.exception_registry`, `agentteams.cli.open_halts`, `agentteams.cli.s10_deprecation_gate`, `agentteams.cli.security_gate` |
| `agentteams.cli.adopt_merge_gate` | `agentteams.atomicio`, `agentteams.backup`, `agentteams.cli.decision_log`, `agentteams.cli.exception_registry`, `agentteams.cli.security_gate`, `agentteams.slugs` | `agentteams.cli.adopt_only`, `agentteams.cli.adopt_step`, `agentteams.orphan_advisory` |
| `agentteams.cli.adopt_only` | `agentteams.adopted_agents`, `agentteams.atomicio`, `agentteams.backup`, `agentteams.capability_map`, `agentteams.cli.adopt_merge_gate`, `agentteams.cli.json_mode`, `agentteams.cli.output_target`, `agentteams.fleet`, `agentteams.frameworks.registry`, `agentteams.memory_index_surfaces`, `agentteams.slugs`, `agentteams.yaml_frontmatter` | `agentteams.cli.app`, `agentteams.cli.standalone_modes` |
| `agentteams.cli.adopt_step` | `agentteams._x_discourse`, `agentteams.adopted_agents`, `agentteams.analyze`, `agentteams.cli.adopt_merge_gate`, `agentteams.cli.json_mode`, `agentteams.cli.routing_at_risk`, `agentteams.emit` | `agentteams.cli.generate` |
| `agentteams.cli.agent_doc_sync_switch` | `agentteams.agent_doc_sync` | `agentteams.cli.app`, `agentteams.cli.parser`, `agentteams.cli.parser_validate` |
| `agentteams.cli.agent_runtime_switch` | — | `agentteams.cli.generate`, `agentteams.cli.parser` |
| `agentteams.cli.all_surfaces_switch` | `agentteams.frameworks.registry`, `agentteams.ingest` | `agentteams.cli.app`, `agentteams.cli.parser`, `agentteams.doctor` |
| `agentteams.cli.app` | `agentteams._bus_db_transfer`, `agentteams._coord_dual`, `agentteams.agents_md_order`, `agentteams.baseline`, `agentteams.cli.adopt_only`, `agentteams.cli.agent_doc_sync_switch`, `agentteams.cli.all_surfaces_switch`, `agentteams.cli.artifacts`, `agentteams.cli.branch_switch`, `agentteams.cli.carveout_commands`, `agentteams.cli.commands`, `agentteams.cli.decision_log_migrate`, `agentteams.cli.dev_merge_commands`, `agentteams.cli.docs_sync_switch`, `agentteams.cli.enable_coord`, `agentteams.cli.generate`, `agentteams.cli.goose_switch`, `agentteams.cli.json_mode`, `agentteams.cli.key_retirement_verb`, `agentteams.cli.knowledge_switch`, `agentteams.cli.local_ci_switch`, `agentteams.cli.managed_merge_commands`, `agentteams.cli.mcp_grant_commands`, `agentteams.cli.package_switch`, `agentteams.cli.parser`, `agentteams.cli.post_build`, `agentteams.cli.proposal_commands`, `agentteams.cli.recipe_check`, `agentteams.cli.render_pipeline`, `agentteams.cli.signed_ledger`, `agentteams.cli.sync_switch`, `agentteams.cli.term_check`, `agentteams.cli.toolchain_group_commands`, `agentteams.cli.wasm_agent_commands`, `agentteams.cli.wasm_commands`, `agentteams.coord`, `agentteams.coord_dashboard`, `agentteams.doctor`, `agentteams.feature_catalog`, `agentteams.fence_inject`, `agentteams.fleet`, `agentteams.frameworks._claude_wiring_check`, `agentteams.frameworks.goose`, `agentteams.frameworks.registry`, `agentteams.git_hooks`, `agentteams.host_features`, `agentteams.hygiene`, `agentteams.ide_overlays`, `agentteams.ingest`, `agentteams.interop_write_policy`, `agentteams.mcp_need_report`, `agentteams.mcp_servers`, `agentteams.memory_index_surfaces`, `agentteams.onboard`, `agentteams.orphan_fences`, `agentteams.signing_switch`, `agentteams.vulnscan.project_policy` | — |
| `agentteams.cli.artifacts` | `agentteams`, `agentteams._x_discourse`, `agentteams.atomicio`, `agentteams.backup`, `agentteams.cli.code_index_artifacts`, `agentteams.cli.coord_provision`, `agentteams.cli.grants`, `agentteams.cli.local_db_commands`, `agentteams.cli.management_directives`, `agentteams.cli.os_sandbox_switch`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.cli.schema_cache`, `agentteams.cli.wasm_sandbox_switch`, `agentteams.cli.write_root_policy`, `agentteams.codex_mcp_emit`, `agentteams.drift`, `agentteams.errors`, `agentteams.eval_suite`, `agentteams.fences`, `agentteams.framework_conformance`, `agentteams.frameworks._wasm_wiring`, `agentteams.frameworks.claude`, `agentteams.front_matter_baseline`, `agentteams.gate_policy`, `agentteams.grok_config_emit`, `agentteams.host_features`, `agentteams.mcp_catalog`, `agentteams.mcp_emit`, `agentteams.memory_index`, `agentteams.memory_index_incremental`, `agentteams.memory_index_query_log`, `agentteams.memory_index_store`, `agentteams.memory_index_surfaces`, `agentteams.model_routing`, `agentteams.plan_paths`, `agentteams.sandbox_projection`, `agentteams.sandbox_state`, `agentteams.signing_switch`, `agentteams.wasm_mcp`, `agentteams.write_policy` | `agentteams._coord_auto_spawn`, `agentteams._local_db_index`, `agentteams.cli.app`, `agentteams.cli.generate`, `agentteams.cli.generate_helpers`, `agentteams.cli.local_db_commands`, `agentteams.cli.post_build`, `agentteams.cli.standalone_modes`, `agentteams.fence_baseline`, `agentteams.git_hooks` |
| `agentteams.cli.backup_switch` | `agentteams.emit` | `agentteams.cli.parser` |
| `agentteams.cli.branch_switch` | `agentteams.branch_cleanup`, `agentteams.branch_inventory` | `agentteams.cli.app`, `agentteams.cli.parser`, `agentteams.cli.parser_validate` |
| `agentteams.cli.carveout_commands` | `agentteams.carveout_checks`, `agentteams.carveouts`, `agentteams.cli.clearance_binding`, `agentteams.cli.operator_signing`, `agentteams.cli.signed_ledger`, `agentteams.memory_index_surfaces` | `agentteams.cli.app`, `agentteams.cli.post_build` |
| `agentteams.cli.clearance_binding` | `agentteams.carveouts`, `agentteams.cli.decision_log`, `agentteams.cli.security_gate` | `agentteams.carveout_checks`, `agentteams.cli.carveout_commands`, `agentteams.cli.decision_log`, `agentteams.cli.gates_only`, `agentteams.cli.governance_redirect`, `agentteams.cli.key_retirement`, `agentteams.cli.key_retirement_verb`, `agentteams.cli.s10_exempt_gate`, `agentteams.cli.sign_decision_refusals`, `agentteams.cli.toolchain_group`, `agentteams.user_verify_keys` |
| `agentteams.cli.code_index_artifacts` | `agentteams.backup`, `agentteams.cli.schema_cache`, `agentteams.code_index`, `agentteams.code_sources`, `agentteams.errors`, `agentteams.memory_index` | `agentteams.cli.artifacts` |
| `agentteams.cli.collab_send_gate` | `agentteams.cli.decision_log`, `agentteams.cli.effect_classifier`, `agentteams.cli.exception_registry`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.cli.security_gate` | `agentteams.collab_watch.publish`, `agentteams.collab_watch.respond`, `agentteams.collab_watch.respond_install`, `agentteams.collab_watch.reviewer`, `agentteams.collab_watch.send` |
| `agentteams.cli.commands` | `agentteams.backup`, `agentteams.bridge`, `agentteams.canonical`, `agentteams.capability_hints`, `agentteams.cli.action_ids`, `agentteams.cli.commands_output`, `agentteams.cli.decision_chain`, `agentteams.cli.decision_text`, `agentteams.cli.exception_registry`, `agentteams.cli.grant_commands`, `agentteams.cli.key_retirement`, `agentteams.cli.management_directives`, `agentteams.cli.operator_signing`, `agentteams.cli.render_pipeline`, `agentteams.cli.security_gate`, `agentteams.convert`, `agentteams.drift`, `agentteams.emit`, `agentteams.framework_freshness`, `agentteams.frameworks.registry`, `agentteams.governance_logs`, `agentteams.integrity`, `agentteams.interop`, `agentteams.redteam.cycle`, `agentteams.redteam.freshness`, `agentteams.research`, `agentteams.sandbox_projection`, `agentteams.security_refs`, `agentteams.stale_detector`, `agentteams.stale_remediate`, `agentteams.sync_baseline`, `agentteams.sync_classifier` | `agentteams.cli.app`, `agentteams.stale_remediate` |
| `agentteams.cli.commands_output` | — | `agentteams.cli.commands`, `agentteams.cli.dev_merge_commands`, `agentteams.cli.grant_commands`, `agentteams.cli.managed_merge_commands`, `agentteams.cli.toolchain_group_commands` |
| `agentteams.cli.coord_provision` | `agentteams._coord_launchd`, `agentteams._coord_team_discovery`, `agentteams.cli._directive_paths`, `agentteams.cli.enable_coord`, `agentteams.cli.management_directives`, `agentteams.coord_daemon` | `agentteams.cli.artifacts`, `agentteams.cli.enable_coord`, `agentteams.cli.generate`, `agentteams.onboard` |
| `agentteams.cli.decision_authors` | — | `agentteams.cli.decision_log`, `agentteams.cli.decision_uses`, `agentteams.cli.managed_merge` |
| `agentteams.cli.decision_chain` | `agentteams.cli.decision_log`, `agentteams.cli.decision_uses` | `agentteams.cli.action_ids`, `agentteams.cli.commands`, `agentteams.cli.decision_log`, `agentteams.cli.decision_uses`, `agentteams.cli.operator_signing`, `agentteams.cli.waiver_anchor`, `agentteams.governance_logs`, `agentteams.interop_grant_check` |
| `agentteams.cli.decision_expiry` | — | `agentteams.cli.decision_log`, `agentteams.cli.exception_registry`, `agentteams.cli.managed_merge`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.cli.security_gate`, `agentteams.cli.sign_decision_refusals`, `agentteams.cli.toolchain_group`, `agentteams.vulnscan.known_report` |
| `agentteams.cli.decision_lineage` | — | `agentteams.cli.decision_log`, `agentteams.cli.open_halts`, `agentteams.cli.toolchain_group` |
| `agentteams.cli.decision_log` | `agentteams.cli.action_ids`, `agentteams.cli.clearance_binding`, `agentteams.cli.decision_authors`, `agentteams.cli.decision_chain`, `agentteams.cli.decision_expiry`, `agentteams.cli.decision_lineage`, `agentteams.cli.decision_text`, `agentteams.cli.decision_uses`, `agentteams.cli.effect_classifier`, `agentteams.cli.gates_only`, `agentteams.cli.grants`, `agentteams.cli.key_retirement`, `agentteams.cli.signed_ledger`, `agentteams.governance_logs`, `agentteams.signing_switch` | `agentteams.carveout_checks`, `agentteams.carveouts`, `agentteams.cli.action_ids`, `agentteams.cli.adopt_merge_gate`, `agentteams.cli.clearance_binding`, `agentteams.cli.collab_send_gate`, `agentteams.cli.decision_chain`, `agentteams.cli.decision_log_migrate`, `agentteams.cli.decision_text`, `agentteams.cli.decision_uses`, `agentteams.cli.exception_registry`, `agentteams.cli.governance_redirect`, `agentteams.cli.grants`, `agentteams.cli.key_retirement`, `agentteams.cli.key_retirement_verb`, `agentteams.cli.managed_merge`, `agentteams.cli.open_halts`, `agentteams.cli.operator_signing`, `agentteams.cli.reconcile_apply_gate`, `agentteams.cli.s10_deprecation_gate`, `agentteams.cli.s10_exempt_gate`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.cli.security_gate`, `agentteams.cli.sign_decision_refusals`, `agentteams.cli.signed_authorization`, `agentteams.cli.toolchain_group`, `agentteams.cli.toolchain_group_commands`, `agentteams.cli.wasm_agent_commands`, `agentteams.collab_watch.respond`, `agentteams.collab_watch.respond_install`, `agentteams.governance_logs`, `agentteams.interop_grant_check`, `agentteams.signing_switch`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.known_report`, `agentteams.vulnscan.operator_cli`, `agentteams.vulnscan.publish` |
| `agentteams.cli.decision_log_migrate` | `agentteams.atomicio`, `agentteams.backup`, `agentteams.cli.action_ids`, `agentteams.cli.decision_log`, `agentteams.cli.decision_uses`, `agentteams.cli.json_mode`, `agentteams.cli.output_target`, `agentteams.frameworks.registry`, `agentteams.governance_log_repair`, `agentteams.ingest` | `agentteams.cli.app`, `agentteams.governance_log_repair`, `agentteams.governance_logs` |
| `agentteams.cli.decision_text` | `agentteams.cli.decision_log` | `agentteams.cli.commands`, `agentteams.cli.decision_log`, `agentteams.cli.operator_signing` |
| `agentteams.cli.decision_uses` | `agentteams.cli.decision_authors`, `agentteams.cli.decision_chain`, `agentteams.cli.decision_log`, `agentteams.governance_logs` | `agentteams.cli.decision_chain`, `agentteams.cli.decision_log`, `agentteams.cli.decision_log_migrate`, `agentteams.cli.s10_deprecation_gate`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.cli.security_gate` |
| `agentteams.cli.dev_merge` | `agentteams.branch_model`, `agentteams.cli.dev_merge_release`, `agentteams.cli.exception_registry`, `agentteams.cli.governance_targets`, `agentteams.cli.security_gate`, `agentteams.cli.signed_authorization`, `agentteams.cli.toolchain_group`, `agentteams.integrity`, `agentteams.manifest_format` | `agentteams.cli.dev_merge_commands`, `agentteams.cli.key_retirement_verb`, `agentteams.cli.managed_merge`, `agentteams.cli.operator_signing`, `agentteams.collab_watch.cli`, `agentteams.collab_watch.outputs`, `agentteams.collab_watch.respond`, `agentteams.github_management` |
| `agentteams.cli.dev_merge_commands` | `agentteams.branch_model`, `agentteams.cli.commands_output`, `agentteams.cli.dev_merge`, `agentteams.cli.toolchain_group_commands` | `agentteams.cli.app`, `agentteams.cli.merge_pr_main` |
| `agentteams.cli.dev_merge_release` | — | `agentteams.cli.dev_merge` |
| `agentteams.cli.dev_merge_switch` | — | `agentteams.cli.merge_authorization_switch` |
| `agentteams.cli.docs_sync_switch` | `agentteams.explorer_sync` | `agentteams.cli.app`, `agentteams.cli.parser`, `agentteams.cli.parser_validate` |
| `agentteams.cli.effect_classifier` | `agentteams.cli.frozen_surfaces`, `agentteams.cli.governance_targets`, `agentteams.cli.management_directives`, `agentteams.cli.sandbox_effects` | `agentteams.carveouts`, `agentteams.cli.collab_send_gate`, `agentteams.cli.decision_log`, `agentteams.cli.exception_registry`, `agentteams.cli.operator_signing`, `agentteams.cli.s10_deprecation_gate`, `agentteams.cli.s10_exempt_gate`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.vulnscan.known` |
| `agentteams.cli.enable_coord` | `agentteams._coord_crypto`, `agentteams._coord_dispatch`, `agentteams._coord_team_discovery`, `agentteams._coord_team_projects`, `agentteams.cli.coord_provision`, `agentteams.frameworks._coord_hook_emit` | `agentteams._coord_receiver`, `agentteams.cli.app`, `agentteams.cli.coord_provision`, `agentteams.doctor`, `agentteams.onboard` |
| `agentteams.cli.entry` | `agentteams.cli.keystore_commands`, `agentteams.cli.merge_pr_main` | — |
| `agentteams.cli.exception_registry` | `agentteams.atomicio`, `agentteams.carveout_checks`, `agentteams.carveouts`, `agentteams.cli.action_ids`, `agentteams.cli.decision_expiry`, `agentteams.cli.decision_log`, `agentteams.cli.effect_classifier`, `agentteams.cli.signed_ledger` | `agentteams.carveout_checks`, `agentteams.cli.adopt_merge_gate`, `agentteams.cli.collab_send_gate`, `agentteams.cli.commands`, `agentteams.cli.dev_merge`, `agentteams.cli.governance_redirect`, `agentteams.cli.reconcile_apply_gate`, `agentteams.cli.s10_deprecation_gate`, `agentteams.cli.s10_exempt_gate`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.cli.sign_decision_refusals`, `agentteams.cli.signed_authorization`, `agentteams.cli.toolchain_group` |
| `agentteams.cli.exit_codes` | `agentteams.emit` | `agentteams.cli.generate` |
| `agentteams.cli.fleet_switch` | — | `agentteams.cli.parser` |
| `agentteams.cli.frozen_render` | `agentteams.cli.frozen_surfaces`, `agentteams.cli.post_build` | `agentteams.cli.generate`, `agentteams.cli.generate_helpers`, `agentteams.cli.retire_handoff_sidecar`, `agentteams.cli.routing_at_risk` |
| `agentteams.cli.frozen_surfaces` | — | `agentteams.cli.effect_classifier`, `agentteams.cli.frozen_render`, `agentteams.cli.management_directives`, `agentteams.memory_index_surfaces`, `agentteams.rules_projection` |
| `agentteams.cli.gates_only` | `agentteams.cli.clearance_binding`, `agentteams.cli.signed_ledger`, `agentteams.signing_switch` | `agentteams.cli.decision_log`, `agentteams.cli.security_gate` |
| `agentteams.cli.generate` | `agentteams.ai_bad_habits`, `agentteams.analyze`, `agentteams.audit`, `agentteams.cli.adopt_step`, `agentteams.cli.agent_runtime_switch`, `agentteams.cli.artifacts`, `agentteams.cli.coord_provision`, `agentteams.cli.exit_codes`, `agentteams.cli.frozen_render`, `agentteams.cli.generate_helpers`, `agentteams.cli.json_mode`, `agentteams.cli.output_target`, `agentteams.cli.post_build`, `agentteams.cli.post_emit_checks`, `agentteams.cli.render_pipeline`, `agentteams.cli.retire_handoff_sidecar`, `agentteams.cli.routing_at_risk`, `agentteams.cli.s10_deprecation_gate`, `agentteams.cli.s10_exempt_gate`, `agentteams.cli.security_gate`, `agentteams.cli.standalone_modes`, `agentteams.cli.update_notices`, `agentteams.cli.write_policy_warning`, `agentteams.descriptor_union`, `agentteams.drift`, `agentteams.emit`, `agentteams.enrich`, `agentteams.errors`, `agentteams.fences`, `agentteams.framework_research`, `agentteams.frameworks.goose_tool_scoping`, `agentteams.frameworks.registry`, `agentteams.front_matter_reconcile`, `agentteams.git_hooks`, `agentteams.github_management`, `agentteams.graph`, `agentteams.handoff_sidecar`, `agentteams.ingest`, `agentteams.liaison_logs`, `agentteams.mcp_need`, `agentteams.render`, `agentteams.security_refs`, `agentteams.shrink_allow`, `agentteams.template_pins`, `agentteams.update_lock`, `agentteams.update_report`, `agentteams.vulnscan.project_policy`, `agentteams.wasm_config`, `agentteams.write_policy` | `agentteams.cli.app` |
| `agentteams.cli.generate_helpers` | `agentteams`, `agentteams.backup`, `agentteams.cli.artifacts`, `agentteams.cli.frozen_render`, `agentteams.cli.management_directives`, `agentteams.cli.post_build`, `agentteams.cli.render_pipeline`, `agentteams.control_plane_io`, `agentteams.copilot_body_limit`, `agentteams.drift`, `agentteams.emit`, `agentteams.frameworks._claude_wiring_check`, `agentteams.frameworks._goose_sandbox_emit`, `agentteams.frameworks._linux_sandbox_emit`, `agentteams.frameworks._prompt_root_protect`, `agentteams.frameworks._sandbox_emit`, `agentteams.frameworks._write_roots`, `agentteams.frameworks.claude`, `agentteams.frameworks.goose_tool_scoping`, `agentteams.frameworks.wasm`, `agentteams.front_matter_reconcile`, `agentteams.handoff_sidecar`, `agentteams.integrity`, `agentteams.projection_marker`, `agentteams.prompt_roots`, `agentteams.signing_switch`, `agentteams.team_dir_advisories` | `agentteams.cli.generate`, `agentteams.cli.standalone_modes` |
| `agentteams.cli.goose_switch` | `agentteams.goose_config` | `agentteams.cli.app`, `agentteams.cli.parser` |
| `agentteams.cli.governance_redirect` | `agentteams.cli.clearance_binding`, `agentteams.cli.decision_log`, `agentteams.cli.exception_registry`, `agentteams.cli.security_gate`, `agentteams.cli.signed_authorization`, `agentteams.frameworks._sandbox_emit`, `agentteams.prompt_roots` | `agentteams.cli.s10_exempt_gate` |
| `agentteams.cli.governance_targets` | — | `agentteams.carveouts`, `agentteams.cli.dev_merge`, `agentteams.cli.effect_classifier`, `agentteams.cli.management_directives`, `agentteams.cli.signed_authorization`, `agentteams.cli.toolchain_group`, `agentteams.github_management`, `agentteams.sandbox_handoff`, `agentteams.vulnscan.known`, `agentteams.wasm_config` |
| `agentteams.cli.grant_commands` | `agentteams.cli.commands_output`, `agentteams.cli.grants`, `agentteams.cli.operator_signing`, `agentteams.frameworks.registry` | `agentteams.cli.commands` |
| `agentteams.cli.grants` | `agentteams.atomicio`, `agentteams.cli.decision_log`, `agentteams.cli.signed_ledger` | `agentteams.branch_cleanup`, `agentteams.cli.artifacts`, `agentteams.cli.decision_log`, `agentteams.cli.grant_commands`, `agentteams.cli.key_retirement_verb`, `agentteams.cli.operator_signing` |
| `agentteams.cli.itest_tripwire` | — | `agentteams.cli.standalone_modes` |
| `agentteams.cli.json_mode` | — | `agentteams.cli.adopt_only`, `agentteams.cli.adopt_step`, `agentteams.cli.app`, `agentteams.cli.decision_log_migrate`, `agentteams.cli.generate` |
| `agentteams.cli.key_retirement` | `agentteams._utils`, `agentteams.atomicio`, `agentteams.carveouts`, `agentteams.cli.clearance_binding`, `agentteams.cli.decision_log`, `agentteams.cli.signed_ledger`, `agentteams.git_exec` | `agentteams.cli.commands`, `agentteams.cli.decision_log`, `agentteams.cli.key_retirement_verb`, `agentteams.cli.operator_signing`, `agentteams.user_verify_keys` |
| `agentteams.cli.key_retirement_verb` | `agentteams.atomicio`, `agentteams.carveouts`, `agentteams.cli.clearance_binding`, `agentteams.cli.decision_log`, `agentteams.cli.dev_merge`, `agentteams.cli.grants`, `agentteams.cli.key_retirement`, `agentteams.cli.operator_signing`, `agentteams.cli.sign_decision_refusals`, `agentteams.cli.signed_ledger`, `agentteams.cli.toolchain_group`, `agentteams.user_verify_keys` | `agentteams.cli.app`, `agentteams.cli.parser` |
| `agentteams.cli.keystore_commands` | `agentteams.keystore` | `agentteams.cli.entry` |
| `agentteams.cli.knowledge_switch` | `agentteams.knowledge_refresh`, `agentteams.knowledge_report`, `agentteams.knowledge_session` | `agentteams.cli.app`, `agentteams.cli.parser`, `agentteams.cli.parser_validate` |
| `agentteams.cli.local_ci_switch` | `agentteams.local_ci` | `agentteams.cli.app`, `agentteams.cli.parser`, `agentteams.cli.parser_validate` |
| `agentteams.cli.local_db_commands` | `agentteams._local_db_index`, `agentteams.cli.artifacts` | `agentteams.cli.artifacts` |
| `agentteams.cli.managed_merge` | `agentteams.cli.decision_authors`, `agentteams.cli.decision_expiry`, `agentteams.cli.decision_log`, `agentteams.cli.dev_merge`, `agentteams.cli.security_gate`, `agentteams.cli.signed_authorization`, `agentteams.cli.toolchain_group`, `agentteams.manifest_format` | `agentteams.cli.managed_merge_commands`, `agentteams.cli.operator_signing` |
| `agentteams.cli.managed_merge_commands` | `agentteams.cli.commands_output`, `agentteams.cli.managed_merge`, `agentteams.cli.toolchain_group_commands` | `agentteams.cli.app` |
| `agentteams.cli.management_directives` | `agentteams.atomicio`, `agentteams.cli._directive_paths`, `agentteams.cli.frozen_surfaces`, `agentteams.cli.governance_targets`, `agentteams.cli.sandbox_effects`, `agentteams.cli.signed_ledger` | `agentteams._coord_auto_spawn`, `agentteams._coord_dispatch`, `agentteams._coord_receiver`, `agentteams.cli.artifacts`, `agentteams.cli.commands`, `agentteams.cli.coord_provision`, `agentteams.cli.effect_classifier`, `agentteams.cli.generate_helpers`, `agentteams.vulnscan.handoff` |
| `agentteams.cli.mcp_grant_commands` | `agentteams.atomicio`, `agentteams.cli.operator_signing`, `agentteams.ingest`, `agentteams.mcp_direct_grants`, `agentteams.proposal_policy`, `agentteams.user_verify_keys` | `agentteams.cli.app` |
| `agentteams.cli.merge_authorization_switch` | `agentteams.cli.dev_merge_switch` | `agentteams.cli.parser` |
| `agentteams.cli.merge_pr_main` | `agentteams.cli.dev_merge_commands` | `agentteams.cli.entry` |
| `agentteams.cli.open_halts` | `agentteams.cli.action_ids`, `agentteams.cli.decision_lineage`, `agentteams.cli.decision_log` | — |
| `agentteams.cli.operator_signing` | `agentteams`, `agentteams.cli.decision_chain`, `agentteams.cli.decision_log`, `agentteams.cli.decision_text`, `agentteams.cli.dev_merge`, `agentteams.cli.effect_classifier`, `agentteams.cli.grants`, `agentteams.cli.key_retirement`, `agentteams.cli.managed_merge`, `agentteams.cli.sign_decision_refusals`, `agentteams.cli.signed_ledger`, `agentteams.cli.signer_location`, `agentteams.cli.toolchain_group`, `agentteams.frameworks._sandbox_emit`, `agentteams.git_exec`, `agentteams.integrity`, `agentteams.mcp_direct_grants` | `agentteams.cli.carveout_commands`, `agentteams.cli.commands`, `agentteams.cli.grant_commands`, `agentteams.cli.key_retirement_verb`, `agentteams.cli.mcp_grant_commands`, `agentteams.cli.signed_authorization`, `agentteams.cli.toolchain_group`, `agentteams.vulnscan.grant` |
| `agentteams.cli.os_sandbox_switch` | `agentteams._sandbox_profiles`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.cli.write_root_policy`, `agentteams.frameworks._control_plane_protect`, `agentteams.frameworks.claude`, `agentteams.gate_policy`, `agentteams.host_features`, `agentteams.runner_wasm`, `agentteams.sandbox_state`, `agentteams.signing_switch`, `agentteams.wasm_config`, `agentteams.wasm_enforcement` | `agentteams.cli.artifacts`, `agentteams.multi_sync` |
| `agentteams.cli.output_target` | `agentteams.backup`, `agentteams.drift` | `agentteams.cli.adopt_only`, `agentteams.cli.decision_log_migrate`, `agentteams.cli.generate` |
| `agentteams.cli.package_switch` | `agentteams.cli.security_gate`, `agentteams.security_refs`, `agentteams.team_package` | `agentteams.cli.app`, `agentteams.cli.parser` |
| `agentteams.cli.parser` | `agentteams`, `agentteams.capability_hints`, `agentteams.cli.agent_doc_sync_switch`, `agentteams.cli.agent_runtime_switch`, `agentteams.cli.all_surfaces_switch`, `agentteams.cli.backup_switch`, `agentteams.cli.branch_switch`, `agentteams.cli.docs_sync_switch`, `agentteams.cli.fleet_switch`, `agentteams.cli.goose_switch`, `agentteams.cli.key_retirement_verb`, `agentteams.cli.knowledge_switch`, `agentteams.cli.local_ci_switch`, `agentteams.cli.merge_authorization_switch`, `agentteams.cli.package_switch`, `agentteams.cli.parser_validate`, `agentteams.cli.sync_switch`, `agentteams.emit`, `agentteams.frameworks.registry`, `agentteams.mcp_servers`, `agentteams.source_provenance` | `agentteams.cli.app`, `agentteams.update_lock` |
| `agentteams.cli.parser_validate` | `agentteams.cli.agent_doc_sync_switch`, `agentteams.cli.branch_switch`, `agentteams.cli.docs_sync_switch`, `agentteams.cli.knowledge_switch`, `agentteams.cli.local_ci_switch`, `agentteams.cli.routing_at_risk` | `agentteams.cli.parser` |
| `agentteams.cli.post_build` | `agentteams.cli.artifacts`, `agentteams.cli.carveout_commands`, `agentteams.memory_index_surfaces`, `agentteams.prompt_roots`, `agentteams.rules_projection`, `agentteams.surface_matrix` | `agentteams.cli.app`, `agentteams.cli.frozen_render`, `agentteams.cli.generate`, `agentteams.cli.generate_helpers`, `agentteams.cli.retire_handoff_sidecar` |
| `agentteams.cli.post_emit_checks` | `agentteams.emit`, `agentteams.scan` | `agentteams.cli.generate` |
| `agentteams.cli.proposal_commands` | `agentteams.confinement`, `agentteams.ingest`, `agentteams.proposal_policy`, `agentteams.proposal_runner`, `agentteams.proposals`, `agentteams.runner_wasm` | `agentteams.cli.app` |
| `agentteams.cli.recipe_check` | `agentteams.frameworks.goose` | `agentteams.cli.app` |
| `agentteams.cli.reconcile_apply_gate` | `agentteams.cli.decision_log`, `agentteams.cli.exception_registry`, `agentteams.cli.security_gate` | `agentteams.front_matter_reconcile` |
| `agentteams.cli.render_pipeline` | `agentteams._archetype_placeholders`, `agentteams.backup`, `agentteams.branch_model`, `agentteams.emit`, `agentteams.fence_twin_acks`, `agentteams.fence_twins`, `agentteams.frameworks._agents_md_slim`, `agentteams.frameworks.agents_md`, `agentteams.frameworks.base`, `agentteams.frameworks.claude`, `agentteams.frameworks.copilot_cli`, `agentteams.frameworks.copilot_vscode`, `agentteams.frameworks.goose`, `agentteams.graph`, `agentteams.mcp_need`, `agentteams.onboard`, `agentteams.placeholder_scan`, `agentteams.render`, `agentteams.user_regions`, `agentteams.vscode_tasks`, `agentteams.wasm_enforcement`, `agentteams.wasm_policy`, `agentteams.write_policy` | `agentteams.cli.app`, `agentteams.cli.commands`, `agentteams.cli.generate`, `agentteams.cli.generate_helpers`, `agentteams.wasm_enforcement` |
| `agentteams.cli.retire_handoff_sidecar` | `agentteams.backup`, `agentteams.cli.frozen_render`, `agentteams.cli.post_build`, `agentteams.frameworks._agents_md_ownership`, `agentteams.frameworks.base`, `agentteams.handoff_sidecar` | `agentteams.cli.generate` |
| `agentteams.cli.routing_at_risk` | `agentteams.cli.frozen_render`, `agentteams.cli.security_gate`, `agentteams.emit`, `agentteams.update_report`, `agentteams.user_regions` | `agentteams.cli.adopt_step`, `agentteams.cli.generate`, `agentteams.cli.parser_validate`, `agentteams.cli.update_notices` |
| `agentteams.cli.s10_deprecation_gate` | `agentteams.cli.action_ids`, `agentteams.cli.decision_log`, `agentteams.cli.decision_uses`, `agentteams.cli.effect_classifier`, `agentteams.cli.exception_registry`, `agentteams.cli.s10_exempt_gate`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.cli.security_gate`, `agentteams.cli.toolchain_group`, `agentteams.manifest_format` | `agentteams.cli.generate` |
| `agentteams.cli.s10_exempt_gate` | `agentteams.cli.clearance_binding`, `agentteams.cli.decision_log`, `agentteams.cli.effect_classifier`, `agentteams.cli.exception_registry`, `agentteams.cli.governance_redirect`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.cli.security_gate`, `agentteams.cli.toolchain_group`, `agentteams.frameworks._sandbox_emit`, `agentteams.manifest_format`, `agentteams.prompt_roots` | `agentteams.cli.generate`, `agentteams.cli.s10_deprecation_gate`, `agentteams.cli.toolchain_group_commands` |
| `agentteams.cli.sandbox_effects` | `agentteams.sandbox_tokens` | `agentteams.cli.action_ids`, `agentteams.cli.effect_classifier`, `agentteams.cli.management_directives`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.cli.wasm_agent_commands`, `agentteams.cli.write_root_policy`, `agentteams.frameworks._control_plane_protect`, `agentteams.runner_wasm`, `agentteams.wasm_config`, `agentteams.wasm_policy` |
| `agentteams.cli.sandbox_relaxation_gate` | `agentteams.cli.decision_expiry`, `agentteams.cli.decision_log`, `agentteams.cli.decision_uses`, `agentteams.cli.effect_classifier`, `agentteams.cli.exception_registry`, `agentteams.cli.sandbox_effects`, `agentteams.cli.security_gate`, `agentteams.frameworks.registry`, `agentteams.gate_policy`, `agentteams.sandbox_state` | `agentteams.cli.artifacts`, `agentteams.cli.collab_send_gate`, `agentteams.cli.os_sandbox_switch`, `agentteams.cli.s10_deprecation_gate`, `agentteams.cli.s10_exempt_gate`, `agentteams.cli.wasm_agent_commands`, `agentteams.cli.write_root_policy`, `agentteams.multi_sync`, `agentteams.runner_wasm` |
| `agentteams.cli.schema_cache` | `agentteams.atomicio` | `agentteams.cli.artifacts`, `agentteams.cli.code_index_artifacts`, `agentteams.mcp_servers.recall`, `agentteams.security_refs` |
| `agentteams.cli.security_gate` | `agentteams.atomicio`, `agentteams.cli.action_ids`, `agentteams.cli.decision_expiry`, `agentteams.cli.decision_log`, `agentteams.cli.decision_uses`, `agentteams.cli.gates_only`, `agentteams.cli.signed_ledger`, `agentteams.cli.waiver_anchor` | `agentteams._prune_guard`, `agentteams._wasm_pin_update`, `agentteams.branch_cleanup`, `agentteams.cli.adopt_merge_gate`, `agentteams.cli.clearance_binding`, `agentteams.cli.collab_send_gate`, `agentteams.cli.commands`, `agentteams.cli.dev_merge`, `agentteams.cli.generate`, `agentteams.cli.governance_redirect`, `agentteams.cli.managed_merge`, `agentteams.cli.package_switch`, `agentteams.cli.reconcile_apply_gate`, `agentteams.cli.routing_at_risk`, `agentteams.cli.s10_deprecation_gate`, `agentteams.cli.s10_exempt_gate`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.cli.standalone_modes`, `agentteams.cli.toolchain_group`, `agentteams.cli.waiver_anchor`, `agentteams.security_refs`, `agentteams.vulnscan.server_apply` |
| `agentteams.cli.sign_decision_refusals` | `agentteams.cli.clearance_binding`, `agentteams.cli.decision_expiry`, `agentteams.cli.decision_log`, `agentteams.cli.exception_registry` | `agentteams.cli.key_retirement_verb`, `agentteams.cli.operator_signing` |
| `agentteams.cli.signed_authorization` | `agentteams.cli.decision_log`, `agentteams.cli.exception_registry`, `agentteams.cli.governance_targets`, `agentteams.cli.operator_signing`, `agentteams.cli.signed_ledger`, `agentteams.cli.toolchain_group`, `agentteams.cli.trust_root_base`, `agentteams.update_lock` | `agentteams.cli.dev_merge`, `agentteams.cli.governance_redirect`, `agentteams.cli.managed_merge`, `agentteams.cli.toolchain_group`, `agentteams.frameworks._claude_wiring_check` |
| `agentteams.cli.signed_ledger` | `agentteams.atomicio`, `agentteams.capability_hints`, `agentteams.cli.signer_location` | `agentteams.carveouts`, `agentteams.cli.app`, `agentteams.cli.carveout_commands`, `agentteams.cli.decision_log`, `agentteams.cli.exception_registry`, `agentteams.cli.gates_only`, `agentteams.cli.grants`, `agentteams.cli.key_retirement`, `agentteams.cli.key_retirement_verb`, `agentteams.cli.management_directives`, `agentteams.cli.operator_signing`, `agentteams.cli.security_gate`, `agentteams.cli.signed_authorization`, `agentteams.cli.toolchain_group`, `agentteams.mcp_direct_grants`, `agentteams.proposals`, `agentteams.user_verify_keys`, `agentteams.vulnscan.escalations`, `agentteams.vulnscan.executor_guard`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.known`, `agentteams.vulnscan.publish` |
| `agentteams.cli.signer_location` | `agentteams`, `agentteams.git_exec` | `agentteams.cli.operator_signing`, `agentteams.cli.signed_ledger` |
| `agentteams.cli.standalone_modes` | `agentteams.audit_types`, `agentteams.budget`, `agentteams.cli.adopt_only`, `agentteams.cli.artifacts`, `agentteams.cli.generate_helpers`, `agentteams.cli.itest_tripwire`, `agentteams.cli.security_gate`, `agentteams.confinement`, `agentteams.emit`, `agentteams.frameworks._claude_egress_check`, `agentteams.frameworks._claude_wiring_check`, `agentteams.frameworks._goose_sandbox_emit`, `agentteams.frameworks._grok_sandbox_emit`, `agentteams.frameworks._sandbox_emit`, `agentteams.frameworks._wasm_wiring`, `agentteams.frameworks._write_roots`, `agentteams.frameworks.claude`, `agentteams.frameworks.goose_tool_scoping`, `agentteams.gate_policy`, `agentteams.proposal_policy`, `agentteams.rank_conformance`, `agentteams.runner_mcp`, `agentteams.sandbox_projection`, `agentteams.sandbox_state`, `agentteams.scan`, `agentteams.template_pins`, `agentteams.wasm_config`, `agentteams.wasm_enforcement`, `agentteams.write_policy` | `agentteams.cli.generate` |
| `agentteams.cli.sync_switch` | `agentteams.multi_sync`, `agentteams.sync_hub_refresh` | `agentteams.cli.app`, `agentteams.cli.parser` |
| `agentteams.cli.term_check` | `agentteams.term_index`, `agentteams.unfenced` | `agentteams.cli.app`, `agentteams.hooks_emit` |
| `agentteams.cli.toolchain_group` | `agentteams.cli.clearance_binding`, `agentteams.cli.decision_expiry`, `agentteams.cli.decision_lineage`, `agentteams.cli.decision_log`, `agentteams.cli.exception_registry`, `agentteams.cli.governance_targets`, `agentteams.cli.operator_signing`, `agentteams.cli.security_gate`, `agentteams.cli.signed_authorization`, `agentteams.cli.signed_ledger`, `agentteams.manifest_format` | `agentteams.cli.dev_merge`, `agentteams.cli.key_retirement_verb`, `agentteams.cli.managed_merge`, `agentteams.cli.operator_signing`, `agentteams.cli.s10_deprecation_gate`, `agentteams.cli.s10_exempt_gate`, `agentteams.cli.signed_authorization`, `agentteams.cli.toolchain_group_commands` |
| `agentteams.cli.toolchain_group_commands` | `agentteams.analyze`, `agentteams.cli.commands_output`, `agentteams.cli.decision_log`, `agentteams.cli.s10_exempt_gate`, `agentteams.cli.toolchain_group`, `agentteams.memory_index_surfaces` | `agentteams.cli.app`, `agentteams.cli.dev_merge_commands`, `agentteams.cli.managed_merge_commands` |
| `agentteams.cli.trust_root_base` | `agentteams.git_exec`, `agentteams.ref_branch` | `agentteams.cli.signed_authorization` |
| `agentteams.cli.update_notices` | `agentteams.cli.routing_at_risk`, `agentteams.drift`, `agentteams.fence_baseline` | `agentteams.cli.generate` |
| `agentteams.cli.waiver_anchor` | `agentteams.cli.decision_chain`, `agentteams.cli.security_gate` | `agentteams.cli.security_gate` |
| `agentteams.cli.wasm_agent_commands` | `agentteams.atomicio`, `agentteams.cli.decision_log`, `agentteams.cli.sandbox_effects`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.sandbox_state`, `agentteams.wasm_agent.delegation`, `agentteams.wasm_agent.launch`, `agentteams.wasm_agent.team`, `agentteams.wasm_agent.transcript`, `agentteams.wasm_exec`, `agentteams.wasm_runtime` | `agentteams.cli.app` |
| `agentteams.cli.wasm_commands` | `agentteams.wasm_runtime` | `agentteams.cli.app` |
| `agentteams.cli.wasm_sandbox_switch` | `agentteams._sandbox_profiles`, `agentteams.frameworks._wasm_wiring`, `agentteams.sandbox_projection`, `agentteams.sandbox_state`, `agentteams.wasm_config`, `agentteams.wasm_enforcement`, `agentteams.wasm_exec` | `agentteams.cli.artifacts` |
| `agentteams.cli.write_policy_warning` | `agentteams.audit`, `agentteams.audit_agent_contract`, `agentteams.audit_types`, `agentteams.frameworks.goose_tool_scoping` | `agentteams.cli.generate` |
| `agentteams.cli.write_root_policy` | `agentteams.cli.sandbox_effects`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.frameworks._prompt_root_protect`, `agentteams.frameworks._write_roots`, `agentteams.sandbox_state` | `agentteams.cli.artifacts`, `agentteams.cli.os_sandbox_switch`, `agentteams.multi_sync` |
| `agentteams.code_index` | — | `agentteams.cli.code_index_artifacts`, `agentteams.code_sources`, `agentteams.mcp_servers.recall` |
| `agentteams.code_sources` | `agentteams.code_index` | `agentteams.cli.code_index_artifacts` |
| `agentteams.codex_mcp_emit` | `agentteams.atomicio`, `agentteams.mcp_emit`, `agentteams.team_dir_advisories`, `agentteams.toml_write`, `agentteams.wasm_mcp` | `agentteams.cli.artifacts`, `agentteams.frameworks._wasm_wiring`, `agentteams.grok_config_emit`, `agentteams.mcp_catalog`, `agentteams.sandbox_state` |
| `agentteams.collab_watch` | — | — |
| `agentteams.collab_watch.__main__` | `agentteams.collab_watch.cli` | — |
| `agentteams.collab_watch.activity` | `agentteams.collab_watch.budget`, `agentteams.collab_watch.config`, `agentteams.collab_watch.fetch`, `agentteams.collab_watch.sanitize` | `agentteams.collab_watch.poll`, `agentteams.collab_watch.publish` |
| `agentteams.collab_watch.blockers` | `agentteams.collab_watch.budget`, `agentteams.collab_watch.fetch` | `agentteams.collab_watch.poll` |
| `agentteams.collab_watch.budget` | `agentteams.collab_watch.clock` | `agentteams.collab_watch.activity`, `agentteams.collab_watch.blockers`, `agentteams.collab_watch.fetch`, `agentteams.collab_watch.install`, `agentteams.collab_watch.keystore`, `agentteams.collab_watch.outputs`, `agentteams.collab_watch.poll`, `agentteams.collab_watch.proc`, `agentteams.collab_watch.publish`, `agentteams.collab_watch.publish_git`, `agentteams.collab_watch.respond`, `agentteams.collab_watch.respond_install`, `agentteams.collab_watch.review_gate`, `agentteams.collab_watch.reviewer`, `agentteams.collab_watch.selftest`, `agentteams.collab_watch.send`, `agentteams.collab_watch.workspace`, `agentteams.collab_watch.writes`, `agentteams.keystore` |
| `agentteams.collab_watch.cli` | `agentteams`, `agentteams.atomicio`, `agentteams.cli.dev_merge`, `agentteams.collab_watch.clock`, `agentteams.collab_watch.config`, `agentteams.collab_watch.drafts`, `agentteams.collab_watch.fetch`, `agentteams.collab_watch.health`, `agentteams.collab_watch.install`, `agentteams.collab_watch.outputs`, `agentteams.collab_watch.poll`, `agentteams.collab_watch.publish`, `agentteams.collab_watch.respond`, `agentteams.collab_watch.review_gate`, `agentteams.collab_watch.reviewer`, `agentteams.collab_watch.selftest`, `agentteams.collab_watch.send`, `agentteams.collab_watch.snapshot`, `agentteams.collab_watch.state` | `agentteams.collab_watch.__main__` |
| `agentteams.collab_watch.clock` | — | `agentteams.collab_watch.budget`, `agentteams.collab_watch.cli`, `agentteams.collab_watch.drafts`, `agentteams.collab_watch.health`, `agentteams.collab_watch.poll`, `agentteams.collab_watch.publish`, `agentteams.collab_watch.respond` |
| `agentteams.collab_watch.config` | `agentteams.atomicio`, `agentteams.collab_watch.providers`, `agentteams.gitdirs`, `agentteams.scan` | `agentteams.collab_watch.activity`, `agentteams.collab_watch.cli`, `agentteams.collab_watch.drafts`, `agentteams.collab_watch.fetch`, `agentteams.collab_watch.install`, `agentteams.collab_watch.outputs`, `agentteams.collab_watch.pins`, `agentteams.collab_watch.publish_git`, `agentteams.collab_watch.respond`, `agentteams.collab_watch.respond_install`, `agentteams.collab_watch.send`, `agentteams.collab_watch.writes` |
| `agentteams.collab_watch.drafts` | `agentteams.atomicio`, `agentteams.collab_watch.clock`, `agentteams.collab_watch.config`, `agentteams.collab_watch.sanitize`, `agentteams.collab_watch.state`, `agentteams.scan` | `agentteams.collab_watch.cli`, `agentteams.collab_watch.publish`, `agentteams.collab_watch.send` |
| `agentteams.collab_watch.fetch` | `agentteams.collab_watch.budget`, `agentteams.collab_watch.config`, `agentteams.collab_watch.proc`, `agentteams.collab_watch.sanitize` | `agentteams.collab_watch.activity`, `agentteams.collab_watch.blockers`, `agentteams.collab_watch.cli`, `agentteams.collab_watch.outputs`, `agentteams.collab_watch.poll`, `agentteams.collab_watch.publish`, `agentteams.collab_watch.send`, `agentteams.collab_watch.writes` |
| `agentteams.collab_watch.health` | `agentteams.collab_watch.clock` | `agentteams.collab_watch.cli` |
| `agentteams.collab_watch.install` | `agentteams`, `agentteams.atomicio`, `agentteams.collab_watch.budget`, `agentteams.collab_watch.config`, `agentteams.collab_watch.pins`, `agentteams.collab_watch.proc`, `agentteams.collab_watch.respond_install`, `agentteams.collab_watch.review_install`, `agentteams.collab_watch.sanitize`, `agentteams.collab_watch.snapshot`, `agentteams.collab_watch.state`, `agentteams.collab_watch.terminal`, `agentteams.collab_watch.units`, `agentteams.collab_watch.wheel_record` | `agentteams.collab_watch.cli` |
| `agentteams.collab_watch.keystore` | `agentteams.collab_watch.budget`, `agentteams.collab_watch.pins`, `agentteams.collab_watch.proc`, `agentteams.collab_watch.providers`, `agentteams.collab_watch.terminal` | `agentteams.collab_watch.review_gate`, `agentteams.collab_watch.review_install`, `agentteams.collab_watch.selftest` |
| `agentteams.collab_watch.outputs` | `agentteams.atomicio`, `agentteams.cli.dev_merge`, `agentteams.collab_watch.budget`, `agentteams.collab_watch.config`, `agentteams.collab_watch.fetch`, `agentteams.collab_watch.sanitize`, `agentteams.collab_watch.state`, `agentteams.collab_watch.writes` | `agentteams.collab_watch.cli`, `agentteams.collab_watch.poll` |
| `agentteams.collab_watch.pins` | `agentteams.collab_watch.config`, `agentteams.collab_watch.proc`, `agentteams.collab_watch.sanitize`, `agentteams.scan` | `agentteams.collab_watch.install`, `agentteams.collab_watch.keystore`, `agentteams.collab_watch.publish_git`, `agentteams.collab_watch.respond_install`, `agentteams.collab_watch.review_install`, `agentteams.collab_watch.workspace`, `agentteams.keystore` |
| `agentteams.collab_watch.poll` | `agentteams.collab_watch.activity`, `agentteams.collab_watch.blockers`, `agentteams.collab_watch.budget`, `agentteams.collab_watch.clock`, `agentteams.collab_watch.fetch`, `agentteams.collab_watch.outputs`, `agentteams.collab_watch.respond`, `agentteams.collab_watch.sanitize`, `agentteams.collab_watch.state` | `agentteams.collab_watch.cli` |
| `agentteams.collab_watch.proc` | `agentteams.collab_watch.budget`, `agentteams.collab_watch.sanitize`, `agentteams.scan` | `agentteams.collab_watch.fetch`, `agentteams.collab_watch.install`, `agentteams.collab_watch.keystore`, `agentteams.collab_watch.pins`, `agentteams.collab_watch.publish`, `agentteams.collab_watch.publish_git`, `agentteams.collab_watch.respond`, `agentteams.collab_watch.respond_install`, `agentteams.collab_watch.review_child`, `agentteams.collab_watch.review_gate`, `agentteams.collab_watch.review_install`, `agentteams.collab_watch.selftest`, `agentteams.collab_watch.send`, `agentteams.collab_watch.snapshot`, `agentteams.collab_watch.workspace`, `agentteams.collab_watch.writes`, `agentteams.keystore` |
| `agentteams.collab_watch.providers` | `agentteams._wasm_pin_update` | `agentteams.collab_watch.config`, `agentteams.collab_watch.keystore`, `agentteams.collab_watch.review_child`, `agentteams.collab_watch.review_gate`, `agentteams.collab_watch.review_install`, `agentteams.collab_watch.reviewer`, `agentteams.collab_watch.selftest` |
| `agentteams.collab_watch.publish` | `agentteams.atomicio`, `agentteams.cli.collab_send_gate`, `agentteams.collab_watch.activity`, `agentteams.collab_watch.budget`, `agentteams.collab_watch.clock`, `agentteams.collab_watch.drafts`, `agentteams.collab_watch.fetch`, `agentteams.collab_watch.proc`, `agentteams.collab_watch.publish_git`, `agentteams.collab_watch.sanitize`, `agentteams.collab_watch.state`, `agentteams.collab_watch.terminal`, `agentteams.collab_watch.workspace`, `agentteams.collab_watch.writes`, `agentteams.user_verify_keys` | `agentteams.collab_watch.cli`, `agentteams.collab_watch.respond` |
| `agentteams.collab_watch.publish_git` | `agentteams.collab_watch.budget`, `agentteams.collab_watch.config`, `agentteams.collab_watch.pins`, `agentteams.collab_watch.proc`, `agentteams.collab_watch.sanitize`, `agentteams.collab_watch.workspace`, `agentteams.scan` | `agentteams.collab_watch.publish` |
| `agentteams.collab_watch.respond` | `agentteams.cli.collab_send_gate`, `agentteams.cli.decision_log`, `agentteams.cli.dev_merge`, `agentteams.collab_watch.budget`, `agentteams.collab_watch.clock`, `agentteams.collab_watch.config`, `agentteams.collab_watch.proc`, `agentteams.collab_watch.publish`, `agentteams.collab_watch.state`, `agentteams.collab_watch.workspace` | `agentteams.collab_watch.cli`, `agentteams.collab_watch.poll`, `agentteams.collab_watch.respond_install` |
| `agentteams.collab_watch.respond_install` | `agentteams.cli.collab_send_gate`, `agentteams.cli.decision_log`, `agentteams.collab_watch.budget`, `agentteams.collab_watch.config`, `agentteams.collab_watch.pins`, `agentteams.collab_watch.proc`, `agentteams.collab_watch.respond` | `agentteams.collab_watch.install` |
| `agentteams.collab_watch.review_child` | `agentteams`, `agentteams._sandbox_profiles`, `agentteams.collab_watch.proc`, `agentteams.collab_watch.providers`, `agentteams.ollama_filter` | `agentteams.collab_watch.review_gate`, `agentteams.collab_watch.reviewer`, `agentteams.collab_watch.selftest` |
| `agentteams.collab_watch.review_gate` | `agentteams._sandbox_profiles`, `agentteams.atomicio`, `agentteams.collab_watch.budget`, `agentteams.collab_watch.keystore`, `agentteams.collab_watch.proc`, `agentteams.collab_watch.providers`, `agentteams.collab_watch.review_child`, `agentteams.collab_watch.sanitize` | `agentteams.collab_watch.cli`, `agentteams.collab_watch.reviewer`, `agentteams.collab_watch.selftest` |
| `agentteams.collab_watch.review_install` | `agentteams.collab_watch.keystore`, `agentteams.collab_watch.pins`, `agentteams.collab_watch.proc`, `agentteams.collab_watch.providers` | `agentteams.collab_watch.install` |
| `agentteams.collab_watch.reviewer` | `agentteams.cli.collab_send_gate`, `agentteams.collab_watch.budget`, `agentteams.collab_watch.providers`, `agentteams.collab_watch.review_child`, `agentteams.collab_watch.review_gate`, `agentteams.collab_watch.sanitize`, `agentteams.collab_watch.state`, `agentteams.scan` | `agentteams.collab_watch.cli`, `agentteams.collab_watch.selftest` |
| `agentteams.collab_watch.sanitize` | — | `agentteams.collab_watch.activity`, `agentteams.collab_watch.drafts`, `agentteams.collab_watch.fetch`, `agentteams.collab_watch.install`, `agentteams.collab_watch.outputs`, `agentteams.collab_watch.pins`, `agentteams.collab_watch.poll`, `agentteams.collab_watch.proc`, `agentteams.collab_watch.publish`, `agentteams.collab_watch.publish_git`, `agentteams.collab_watch.review_gate`, `agentteams.collab_watch.reviewer`, `agentteams.collab_watch.send` |
| `agentteams.collab_watch.selftest` | `agentteams.collab_watch.budget`, `agentteams.collab_watch.keystore`, `agentteams.collab_watch.proc`, `agentteams.collab_watch.providers`, `agentteams.collab_watch.review_child`, `agentteams.collab_watch.review_gate`, `agentteams.collab_watch.reviewer`, `agentteams.collab_watch.state` | `agentteams.collab_watch.cli` |
| `agentteams.collab_watch.send` | `agentteams.cli.collab_send_gate`, `agentteams.collab_watch.budget`, `agentteams.collab_watch.config`, `agentteams.collab_watch.drafts`, `agentteams.collab_watch.fetch`, `agentteams.collab_watch.proc`, `agentteams.collab_watch.sanitize`, `agentteams.collab_watch.terminal`, `agentteams.collab_watch.writes` | `agentteams.collab_watch.cli` |
| `agentteams.collab_watch.snapshot` | `agentteams.atomicio`, `agentteams.collab_watch.proc`, `agentteams.gitdirs` | `agentteams.collab_watch.cli`, `agentteams.collab_watch.install`, `agentteams.collab_watch.wheel_record` |
| `agentteams.collab_watch.state` | `agentteams.atomicio`, `agentteams.gitdirs` | `agentteams.collab_watch.cli`, `agentteams.collab_watch.drafts`, `agentteams.collab_watch.install`, `agentteams.collab_watch.outputs`, `agentteams.collab_watch.poll`, `agentteams.collab_watch.publish`, `agentteams.collab_watch.respond`, `agentteams.collab_watch.reviewer`, `agentteams.collab_watch.selftest` |
| `agentteams.collab_watch.terminal` | `agentteams.update_lock` | `agentteams.collab_watch.install`, `agentteams.collab_watch.keystore`, `agentteams.collab_watch.publish`, `agentteams.collab_watch.send`, `agentteams.keystore` |
| `agentteams.collab_watch.units` | — | `agentteams.collab_watch.install` |
| `agentteams.collab_watch.wheel_record` | `agentteams.collab_watch.snapshot` | `agentteams.collab_watch.install` |
| `agentteams.collab_watch.workspace` | `agentteams.collab_watch.budget`, `agentteams.collab_watch.pins`, `agentteams.collab_watch.proc` | `agentteams.collab_watch.publish`, `agentteams.collab_watch.publish_git`, `agentteams.collab_watch.respond` |
| `agentteams.collab_watch.writes` | `agentteams.collab_watch.budget`, `agentteams.collab_watch.config`, `agentteams.collab_watch.fetch`, `agentteams.collab_watch.proc` | `agentteams.collab_watch.outputs`, `agentteams.collab_watch.publish`, `agentteams.collab_watch.send` |
| `agentteams.comm_graph` | — | `agentteams._coord_dashboard_workflows`, `agentteams.comm_graph.__main__` |
| `agentteams.comm_graph.__main__` | `agentteams.comm_graph` | — |
| `agentteams.confinement` | `agentteams._bwrap_survivors`, `agentteams._sandbox_profiles`, `agentteams.atomicio`, `agentteams.frameworks._sandbox_emit`, `agentteams.runner_wasm` | `agentteams.cli.proposal_commands`, `agentteams.cli.standalone_modes`, `agentteams.mcp_direct_grants`, `agentteams.memory_index_surfaces`, `agentteams.proposal_policy`, `agentteams.proposal_runner`, `agentteams.proposals`, `agentteams.runner_wasm`, `agentteams.surface_matrix` |
| `agentteams.control_plane_field` | `agentteams.host_features`, `agentteams.sandbox_state` | `agentteams.analyze`, `agentteams.doctor`, `agentteams.multi_sync` |
| `agentteams.control_plane_io` | `agentteams.frameworks._sandbox_emit`, `agentteams.sandbox_state` | `agentteams.cli.generate_helpers`, `agentteams.multi_sync`, `agentteams.projection_marker` |
| `agentteams.convert` | `agentteams.frameworks._agents_md_ownership`, `agentteams.frameworks._agents_md_slim`, `agentteams.frameworks.base`, `agentteams.frameworks.registry`, `agentteams.handoff_sidecar`, `agentteams.interop_grant_check`, `agentteams.interop_helpers`, `agentteams.interop_write_policy`, `agentteams.wasm_enforcement` | `agentteams.cli.commands` |
| `agentteams.coord` | `agentteams._bus_db_transfer`, `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_crypto`, `agentteams._coord_dispatch`, `agentteams._coord_dual`, `agentteams._coord_fleet`, `agentteams._coord_keyring`, `agentteams._coord_lifecycle`, `agentteams._coord_notify`, `agentteams._coord_runtime`, `agentteams._coord_team_discovery`, `agentteams.atomicio`, `agentteams.coord_agy_hook`, `agentteams.sandbox_handoff` | `agentteams._bus_db`, `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_busdb_backend`, `agentteams._coord_crypto`, `agentteams._coord_dispatch`, `agentteams._coord_fallback_runner`, `agentteams._coord_identity`, `agentteams._coord_keyring`, `agentteams._coord_lifecycle`, `agentteams._coord_memory`, `agentteams._coord_mode2b_supervisor`, `agentteams._coord_quarantine`, `agentteams.analyze`, `agentteams.cli.app`, `agentteams.mcp_servers._coord_tools`, `agentteams.mcp_servers.coord`, `agentteams.message_bus` |
| `agentteams.coord_agy_hook` | `agentteams._coord_dispatch`, `agentteams._coord_runtime`, `agentteams._coord_team_discovery` | `agentteams._coord_lifecycle`, `agentteams.coord` |
| `agentteams.coord_daemon` | `agentteams._bus_db_transfer`, `agentteams._coord_auto_spawn`, `agentteams._coord_backend`, `agentteams._coord_crypto`, `agentteams._coord_daemon_receiver`, `agentteams._coord_dispatch`, `agentteams._coord_dual`, `agentteams._coord_fallback_runner`, `agentteams._coord_launchd`, `agentteams._coord_lifecycle`, `agentteams._coord_runtime`, `agentteams._coord_stale_watchdog`, `agentteams._coord_team_discovery`, `agentteams._coord_threads` | `agentteams._coord_fleet`, `agentteams._coord_postprod_validate`, `agentteams._coord_stale_triage`, `agentteams._coord_stale_watchdog`, `agentteams.cli.coord_provision`, `agentteams.coord_dashboard` |
| `agentteams.coord_dashboard` | `agentteams._bus_db_ops`, `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_dashboard_ci`, `agentteams._coord_dashboard_workflows`, `agentteams._coord_stale_digest`, `agentteams._coord_team_discovery`, `agentteams._ide_launcher`, `agentteams.coord_daemon` | `agentteams.cli.app` |
| `agentteams.copilot_body_limit` | `agentteams.frameworks.copilot_vscode`, `agentteams.user_regions`, `agentteams.yaml_frontmatter` | `agentteams.cli.generate_helpers`, `agentteams.doctor` |
| `agentteams.data.agentteams-runner-mcp` | — | — |
| `agentteams.data.agentteams-wasm-mcp` | — | — |
| `agentteams.data.codex-role-gate` | — | — |
| `agentteams.data.goose-coordination-mcp` | — | — |
| `agentteams.data.goose-openrouter-route-proxy` | — | — |
| `agentteams.data.goose-readfs-mcp` | — | — |
| `agentteams.data.goose-run-resilient` | — | — |
| `agentteams.data.vulnscan_tools.egress_proxy` | — | — |
| `agentteams.data.vulnscan_tools.selftest` | — | — |
| `agentteams.data.wasm_agent_guest` | — | — |
| `agentteams.data.wasm_probes.probe` | — | — |
| `agentteams.data.x-discourse-worker` | — | — |
| `agentteams.descriptor_union` | — | `agentteams.cli.generate` |
| `agentteams.doc_overlap` | — | — |
| `agentteams.doctor` | `agentteams._agent_stub_check`, `agentteams._doctor_coord`, `agentteams._doctor_sot`, `agentteams._doctor_wasm`, `agentteams.agent_runtime`, `agentteams.audit`, `agentteams.audit_agent_contract`, `agentteams.backup`, `agentteams.budget`, `agentteams.cli.all_surfaces_switch`, `agentteams.cli.enable_coord`, `agentteams.control_plane_field`, `agentteams.copilot_body_limit`, `agentteams.env_hygiene`, `agentteams.frameworks._claude_model`, `agentteams.frameworks._claude_wiring_check`, `agentteams.frameworks.goose_recipe_merge`, `agentteams.frameworks.goose_recipe_read`, `agentteams.frameworks.goose_tool_scoping`, `agentteams.hygiene_rules`, `agentteams.memory_index_surfaces`, `agentteams.orphan_fences`, `agentteams.prompt_roots`, `agentteams.rules_projection`, `agentteams.signing_switch`, `agentteams.source_provenance`, `agentteams.surface_matrix`, `agentteams.yaml_frontmatter` | `agentteams.cli.app` |
| `agentteams.drift` | `agentteams.emit`, `agentteams.frameworks.claude`, `agentteams.frameworks.format_spec`, `agentteams.frameworks.registry` | `agentteams._emit_build_state`, `agentteams.cli.artifacts`, `agentteams.cli.commands`, `agentteams.cli.generate`, `agentteams.cli.generate_helpers`, `agentteams.cli.output_target`, `agentteams.cli.update_notices`, `agentteams.fence_baseline`, `agentteams.framework_freshness`, `agentteams.front_matter_baseline`, `agentteams.knowledge_refresh`, `agentteams.signing_switch`, `agentteams.stale_detector` |
| `agentteams.emit` | `agentteams._emit_build_state`, `agentteams._hardening_merge`, `agentteams._retrieval_carry`, `agentteams.atomicio`, `agentteams.backup`, `agentteams.budget`, `agentteams.emit_report`, `agentteams.fence_baseline`, `agentteams.fence_inject`, `agentteams.fence_twins`, `agentteams.fences`, `agentteams.frameworks.codex`, `agentteams.frameworks.structural_merge`, `agentteams.front_matter_baseline`, `agentteams.front_matter_merge`, `agentteams.learned_blocks`, `agentteams.project_notes`, `agentteams.project_text_carry`, `agentteams.shrink_allow`, `agentteams.stale_surface_paths`, `agentteams.user_regions` | `agentteams._prune_guard`, `agentteams.cli.adopt_step`, `agentteams.cli.backup_switch`, `agentteams.cli.commands`, `agentteams.cli.exit_codes`, `agentteams.cli.generate`, `agentteams.cli.generate_helpers`, `agentteams.cli.parser`, `agentteams.cli.post_emit_checks`, `agentteams.cli.render_pipeline`, `agentteams.cli.routing_at_risk`, `agentteams.cli.standalone_modes`, `agentteams.drift`, `agentteams.emit_report`, `agentteams.fence_inject`, `agentteams.git_hooks` |
| `agentteams.emit_report` | `agentteams.agent_runtime`, `agentteams.emit`, `agentteams.front_matter_merge`, `agentteams.placeholder_scan` | `agentteams.emit` |
| `agentteams.enrich` | `agentteams.enrich._audit`, `agentteams.enrich._enrich`, `agentteams.enrich._models`, `agentteams.enrich._tools` | `agentteams.cli.generate` |
| `agentteams.enrich._audit` | `agentteams.enrich._fills`, `agentteams.enrich._models`, `agentteams.enrich._tools`, `agentteams.placeholder_scan`, `agentteams.tool_metadata_catalog` | `agentteams.enrich` |
| `agentteams.enrich._enrich` | `agentteams.atomicio`, `agentteams.enrich._fills`, `agentteams.enrich._models`, `agentteams.enrich._notebooks`, `agentteams.enrich._tools` | `agentteams.enrich` |
| `agentteams.enrich._fills` | `agentteams._archetype_placeholders`, `agentteams.frameworks.registry` | `agentteams.enrich._audit`, `agentteams.enrich._enrich` |
| `agentteams.enrich._models` | — | `agentteams.enrich`, `agentteams.enrich._audit`, `agentteams.enrich._enrich`, `agentteams.enrich._notebooks` |
| `agentteams.enrich._notebooks` | `agentteams.enrich._models`, `agentteams.enrich._tools`, `agentteams.tool_metadata_catalog` | `agentteams.enrich._enrich` |
| `agentteams.enrich._tools` | `agentteams.tool_metadata_catalog` | `agentteams.enrich`, `agentteams.enrich._audit`, `agentteams.enrich._enrich`, `agentteams.enrich._notebooks` |
| `agentteams.env_hygiene` | `agentteams.git_exec`, `agentteams.scan` | `agentteams.doctor` |
| `agentteams.errors` | — | `agentteams.cli.artifacts`, `agentteams.cli.code_index_artifacts`, `agentteams.cli.generate`, `agentteams.git_hooks`, `agentteams.mcp_servers.recall`, `agentteams.memory_index_store`, `agentteams.template_pins` |
| `agentteams.eval_adapters` | — | — |
| `agentteams.eval_adapters.inspect_ai` | — | — |
| `agentteams.eval_adapters.openai_evals` | — | — |
| `agentteams.eval_suite` | `agentteams.redteam.workflow_spec` | `agentteams.cli.artifacts` |
| `agentteams.explorer_sync` | `agentteams.atomicio` | `agentteams.cli.docs_sync_switch`, `agentteams.local_ci` |
| `agentteams.feature_audit` | — | — |
| `agentteams.feature_catalog` | — | `agentteams.cli.app`, `agentteams.onboard` |
| `agentteams.fence_baseline` | `agentteams.cli.artifacts`, `agentteams.drift`, `agentteams.fences` | `agentteams._retrieval_carry`, `agentteams.cli.update_notices`, `agentteams.emit`, `agentteams.fences`, `agentteams.project_text_carry` |
| `agentteams.fence_inject` | `agentteams.atomicio`, `agentteams.backup`, `agentteams.emit`, `agentteams.fences`, `agentteams.frameworks.codex` | `agentteams.cli.app`, `agentteams.emit` |
| `agentteams.fence_twin_acks` | — | `agentteams.cli.render_pipeline`, `agentteams.fence_twins` |
| `agentteams.fence_twins` | `agentteams.fence_twin_acks`, `agentteams.fences`, `agentteams.frameworks.goose_recipe_merge`, `agentteams.unfenced`, `agentteams.user_regions` | `agentteams._fleet_twin_acks`, `agentteams.cli.render_pipeline`, `agentteams.emit`, `agentteams.fences`, `agentteams.fleet`, `agentteams.whole_body_migration` |
| `agentteams.fences` | `agentteams.atomicio`, `agentteams.backup`, `agentteams.fence_baseline`, `agentteams.fence_twins`, `agentteams.frameworks.goose_recipe_merge`, `agentteams.front_matter_merge`, `agentteams.shrink_allow`, `agentteams.unfenced`, `agentteams.whole_body_migration` | `agentteams._fleet_bridge`, `agentteams._fleet_fences`, `agentteams._retrieval_carry`, `agentteams.cli.artifacts`, `agentteams.cli.generate`, `agentteams.emit`, `agentteams.fence_baseline`, `agentteams.fence_inject`, `agentteams.fence_twins`, `agentteams.fleet`, `agentteams.frameworks._agents_md_ownership`, `agentteams.frameworks._agents_md_slim`, `agentteams.frameworks.codex`, `agentteams.hygiene_rules`, `agentteams.interop`, `agentteams.interop_helpers`, `agentteams.learned_blocks`, `agentteams.project_notes`, `agentteams.project_text_carry`, `agentteams.prompt_roots`, `agentteams.shrink_allow`, `agentteams.sync_hub_refresh`, `agentteams.whole_body_migration` |
| `agentteams.fleet` | `agentteams._fleet_bridge`, `agentteams._fleet_fences`, `agentteams._fleet_grok`, `agentteams._fleet_locks`, `agentteams._fleet_report`, `agentteams._fleet_shrink_grants`, `agentteams._fleet_snapshot`, `agentteams._fleet_twin_acks`, `agentteams.backup`, `agentteams.brief_schema`, `agentteams.fence_twins`, `agentteams.fences`, `agentteams.front_matter_baseline`, `agentteams.git_exec`, `agentteams.projection_marker`, `agentteams.signing_switch`, `agentteams.vulnscan.project_policy`, `agentteams.whole_body_migration` | `agentteams._fleet_twin_acks`, `agentteams.cli.adopt_only`, `agentteams.cli.app`, `agentteams.memory_index_surfaces`, `agentteams.redteam.realcopy`, `agentteams.stale_detector`, `agentteams.stale_remediate`, `agentteams.vulnscan.project_policy`, `agentteams.vulnscan.registry` |
| `agentteams.framework_conformance` | `agentteams.framework_research` | `agentteams.cli.artifacts` |
| `agentteams.framework_freshness` | `agentteams.drift` | `agentteams.cli.commands` |
| `agentteams.framework_research` | `agentteams.frameworks.format_spec` | `agentteams.cli.generate`, `agentteams.framework_conformance` |
| `agentteams.frameworks` | — | — |
| `agentteams.frameworks._agents_dir_rewrite` | — | `agentteams.frameworks.agents_md`, `agentteams.frameworks.codex`, `agentteams.frameworks.wasm` |
| `agentteams.frameworks._agents_md_ownership` | `agentteams.fences` | `agentteams._agents_md_reference_projection`, `agentteams._fleet_grok`, `agentteams._interop_grok`, `agentteams.agents_md_order`, `agentteams.cli.retire_handoff_sidecar`, `agentteams.convert`, `agentteams.frameworks.agents_md`, `agentteams.frameworks.antigravity`, `agentteams.frameworks.codex`, `agentteams.frameworks.goose`, `agentteams.frameworks.grok`, `agentteams.grok_config_emit`, `agentteams.interop`, `agentteams.interop_helpers`, `agentteams.orphan_fences` |
| `agentteams.frameworks._agents_md_rules` | `agentteams.render` | `agentteams.frameworks.agents_md`, `agentteams.frameworks.antigravity`, `agentteams.frameworks.codex`, `agentteams.frameworks.goose`, `agentteams.frameworks.grok`, `agentteams.frameworks.structural_merge`, `agentteams.frameworks.wasm` |
| `agentteams.frameworks._agents_md_slim` | `agentteams.fences`, `agentteams.unfenced` | `agentteams._interop_grok`, `agentteams.cli.render_pipeline`, `agentteams.convert`, `agentteams.frameworks.agents_md`, `agentteams.frameworks.goose`, `agentteams.frameworks.structural_merge`, `agentteams.interop`, `agentteams.sync_hub_refresh` |
| `agentteams.frameworks._claude_egress_check` | — | `agentteams.cli.standalone_modes`, `agentteams.frameworks._claude_wiring_check` |
| `agentteams.frameworks._claude_model` | `agentteams.agent_runtime`, `agentteams.write_policy`, `agentteams.yaml_frontmatter` | `agentteams.bridge_subagents`, `agentteams.doctor`, `agentteams.frameworks._claude_wiring_check`, `agentteams.frameworks.claude` |
| `agentteams.frameworks._claude_wiring_check` | `agentteams.agent_runtime`, `agentteams.atomicio`, `agentteams.cli.signed_authorization`, `agentteams.frameworks._claude_egress_check`, `agentteams.frameworks._claude_model`, `agentteams.frameworks.claude` | `agentteams.cli.app`, `agentteams.cli.generate_helpers`, `agentteams.cli.standalone_modes`, `agentteams.doctor`, `agentteams.frameworks.claude` |
| `agentteams.frameworks._codex_role_gate_emit` | `agentteams.frameworks._codex_sandbox_emit`, `agentteams.frameworks.goose_docs`, `agentteams.frameworks.goose_tool_scoping`, `agentteams.write_policy` | `agentteams.frameworks._codex_sandbox_emit`, `agentteams.frameworks._codex_wasm_gate`, `agentteams.frameworks.codex`, `agentteams.interop_grant_check`, `agentteams.interop_write_policy`, `agentteams.wasm_enforcement` |
| `agentteams.frameworks._codex_sandbox_emit` | `agentteams.frameworks._codex_role_gate_emit`, `agentteams.frameworks._codex_wasm_gate`, `agentteams.frameworks._control_plane_protect`, `agentteams.frameworks._goose_sandbox_emit`, `agentteams.frameworks._write_roots`, `agentteams.frameworks.goose_tool_scoping`, `agentteams.sandbox_state` | `agentteams.frameworks._codex_role_gate_emit`, `agentteams.frameworks._codex_wasm_gate`, `agentteams.frameworks._grok_sandbox_emit`, `agentteams.frameworks.codex`, `agentteams.interop_write_policy`, `agentteams.wasm_enforcement` |
| `agentteams.frameworks._codex_wasm_gate` | `agentteams.frameworks._codex_role_gate_emit`, `agentteams.frameworks._codex_sandbox_emit`, `agentteams.slugs`, `agentteams.wasm_config`, `agentteams.wasm_enforcement`, `agentteams.write_policy` | `agentteams.frameworks._codex_sandbox_emit`, `agentteams.wasm_enforcement` |
| `agentteams.frameworks._control_plane_protect` | `agentteams.cli.sandbox_effects`, `agentteams.gate_policy`, `agentteams.wasm_config` | `agentteams.auto_governance`, `agentteams.cli.os_sandbox_switch`, `agentteams.frameworks._codex_sandbox_emit`, `agentteams.frameworks._goose_sandbox_emit`, `agentteams.frameworks._sandbox_emit`, `agentteams.frameworks.claude`, `agentteams.multi_sync`, `agentteams.wasm_enforcement`, `agentteams.wasm_mcp` |
| `agentteams.frameworks._coord_hook_emit` | — | `agentteams.cli.enable_coord`, `agentteams.frameworks._knowledge_hook_emit`, `agentteams.frameworks.antigravity`, `agentteams.frameworks.base` |
| `agentteams.frameworks._gate_firing_hook_emit` | `agentteams.frameworks.claude` | `agentteams.frameworks._knowledge_hook_emit` |
| `agentteams.frameworks._goose_egress` | — | `agentteams.analyze`, `agentteams.frameworks._goose_sandbox_emit`, `agentteams.multi_sync` |
| `agentteams.frameworks._goose_sandbox_emit` | `agentteams.frameworks._control_plane_protect`, `agentteams.frameworks._goose_egress`, `agentteams.frameworks._linux_sandbox_emit`, `agentteams.frameworks._sandbox_drift`, `agentteams.frameworks._sandbox_emit`, `agentteams.frameworks._write_roots`, `agentteams.host_features`, `agentteams.sandbox_state` | `agentteams.cli.generate_helpers`, `agentteams.cli.standalone_modes`, `agentteams.frameworks._codex_sandbox_emit`, `agentteams.frameworks._grok_sandbox_emit`, `agentteams.frameworks.goose` |
| `agentteams.frameworks._grok_sandbox_emit` | `agentteams.frameworks._codex_sandbox_emit`, `agentteams.frameworks._goose_sandbox_emit`, `agentteams.frameworks._write_roots`, `agentteams.frameworks.claude`, `agentteams.grok_config_emit`, `agentteams.sandbox_state` | `agentteams.cli.standalone_modes`, `agentteams.frameworks.grok` |
| `agentteams.frameworks._grok_tool_scoping` | — | `agentteams.capability_map`, `agentteams.frameworks.grok`, `agentteams.interop_helpers` |
| `agentteams.frameworks._knowledge_hook_emit` | `agentteams.frameworks._coord_hook_emit`, `agentteams.frameworks._gate_firing_hook_emit`, `agentteams.frameworks.claude` | `agentteams.frameworks.base`, `agentteams.frameworks.claude` |
| `agentteams.frameworks._linux_sandbox_emit` | `agentteams.host_features`, `agentteams.sandbox_state` | `agentteams.cli.generate_helpers`, `agentteams.frameworks._goose_sandbox_emit`, `agentteams.frameworks.base`, `agentteams.frameworks.codex`, `agentteams.launcher_lineage` |
| `agentteams.frameworks._prompt_root_protect` | — | `agentteams.cli.generate_helpers`, `agentteams.cli.write_root_policy`, `agentteams.frameworks._sandbox_emit`, `agentteams.frameworks.claude` |
| `agentteams.frameworks._sandbox_drift` | `agentteams.sandbox_state` | `agentteams.frameworks._goose_sandbox_emit`, `agentteams.frameworks.claude`, `agentteams.wasm_enforcement`, `agentteams.wasm_mcp` |
| `agentteams.frameworks._sandbox_emit` | `agentteams.frameworks._control_plane_protect`, `agentteams.frameworks._prompt_root_protect`, `agentteams.frameworks._signing_key_paths`, `agentteams.frameworks._write_roots`, `agentteams.sandbox_state` | `agentteams.cli.generate_helpers`, `agentteams.cli.governance_redirect`, `agentteams.cli.operator_signing`, `agentteams.cli.s10_exempt_gate`, `agentteams.cli.standalone_modes`, `agentteams.confinement`, `agentteams.control_plane_io`, `agentteams.frameworks._goose_sandbox_emit`, `agentteams.frameworks._wasm_wiring`, `agentteams.frameworks.base`, `agentteams.frameworks.claude`, `agentteams.grok_config_emit`, `agentteams.mcp_direct_grants`, `agentteams.multi_sync`, `agentteams.projection_marker`, `agentteams.sandbox_projection`, `agentteams.signing_switch` |
| `agentteams.frameworks._signing_key_paths` | — | `agentteams.frameworks._sandbox_emit` |
| `agentteams.frameworks._wasm_team_docs` | `agentteams._sandbox_profiles`, `agentteams.frameworks._write_roots`, `agentteams.model_providers`, `agentteams.sandbox_state`, `agentteams.wasm_agent.team` | `agentteams.frameworks.wasm` |
| `agentteams.frameworks._wasm_tool_scoping` | — | `agentteams.frameworks.wasm`, `agentteams.wasm_agent.delegation`, `agentteams.wasm_agent.team` |
| `agentteams.frameworks._wasm_wiring` | `agentteams.codex_mcp_emit`, `agentteams.frameworks._sandbox_emit`, `agentteams.frameworks.goose_tool_scoping`, `agentteams.sandbox_state`, `agentteams.wasm_config`, `agentteams.wasm_mcp` | `agentteams.cli.artifacts`, `agentteams.cli.standalone_modes`, `agentteams.cli.wasm_sandbox_switch`, `agentteams.frameworks.base`, `agentteams.frameworks.claude`, `agentteams.frameworks.goose_recipe_grants`, `agentteams.wasm_enforcement`, `agentteams.wasm_mcp`, `agentteams.wasm_policy` |
| `agentteams.frameworks._work_summary_hook_emit` | `agentteams.frameworks.claude` | `agentteams.frameworks.claude` |
| `agentteams.frameworks._write_roots` | — | `agentteams.cli.generate_helpers`, `agentteams.cli.standalone_modes`, `agentteams.cli.write_root_policy`, `agentteams.frameworks._codex_sandbox_emit`, `agentteams.frameworks._goose_sandbox_emit`, `agentteams.frameworks._grok_sandbox_emit`, `agentteams.frameworks._sandbox_emit`, `agentteams.frameworks._wasm_team_docs`, `agentteams.frameworks.claude`, `agentteams.frameworks.goose_tool_scoping`, `agentteams.gate_policy`, `agentteams.multi_sync`, `agentteams.proposal_policy`, `agentteams.proposals`, `agentteams.sandbox_state`, `agentteams.vulnscan.team_dir`, `agentteams.wasm_config`, `agentteams.wasm_enforcement` |
| `agentteams.frameworks.agents_md` | `agentteams.frameworks._agents_dir_rewrite`, `agentteams.frameworks._agents_md_ownership`, `agentteams.frameworks._agents_md_rules`, `agentteams.frameworks._agents_md_slim`, `agentteams.frameworks.base`, `agentteams.yaml_frontmatter` | `agentteams.cli.render_pipeline`, `agentteams.frameworks.antigravity`, `agentteams.frameworks.codex`, `agentteams.frameworks.grok`, `agentteams.frameworks.registry`, `agentteams.frameworks.wasm` |
| `agentteams.frameworks.antigravity` | `agentteams.capability_map`, `agentteams.frameworks._agents_md_ownership`, `agentteams.frameworks._agents_md_rules`, `agentteams.frameworks._coord_hook_emit`, `agentteams.frameworks.agents_md`, `agentteams.frameworks.base`, `agentteams.frameworks.claude`, `agentteams.frameworks.format_spec`, `agentteams.yaml_frontmatter` | `agentteams.frameworks.registry` |
| `agentteams.frameworks.base` | `agentteams.frameworks._coord_hook_emit`, `agentteams.frameworks._knowledge_hook_emit`, `agentteams.frameworks._linux_sandbox_emit`, `agentteams.frameworks._sandbox_emit`, `agentteams.frameworks._wasm_wiring`, `agentteams.yaml_frontmatter` | `agentteams._interop_grok`, `agentteams.cli.render_pipeline`, `agentteams.cli.retire_handoff_sidecar`, `agentteams.convert`, `agentteams.frameworks.agents_md`, `agentteams.frameworks.antigravity`, `agentteams.frameworks.claude`, `agentteams.frameworks.copilot_cli`, `agentteams.frameworks.copilot_vscode`, `agentteams.frameworks.goose`, `agentteams.frameworks.goose_recipe_emit`, `agentteams.frameworks.grok`, `agentteams.frameworks.registry`, `agentteams.frameworks.wasm`, `agentteams.handoff_sidecar`, `agentteams.interop`, `agentteams.output_plan` |
| `agentteams.frameworks.canonical_paths` | `agentteams.frameworks.format_spec`, `agentteams.frameworks.registry` | `agentteams.analyze` |
| `agentteams.frameworks.claude` | `agentteams.frameworks._claude_model`, `agentteams.frameworks._claude_wiring_check`, `agentteams.frameworks._control_plane_protect`, `agentteams.frameworks._knowledge_hook_emit`, `agentteams.frameworks._prompt_root_protect`, `agentteams.frameworks._sandbox_drift`, `agentteams.frameworks._sandbox_emit`, `agentteams.frameworks._wasm_wiring`, `agentteams.frameworks._work_summary_hook_emit`, `agentteams.frameworks._write_roots`, `agentteams.frameworks.base`, `agentteams.gate_policy`, `agentteams.runner_mcp`, `agentteams.sandbox_state`, `agentteams.wasm_enforcement`, `agentteams.wasm_mcp`, `agentteams.write_policy`, `agentteams.yaml_frontmatter` | `agentteams.bridge_subagents`, `agentteams.cli.artifacts`, `agentteams.cli.generate_helpers`, `agentteams.cli.os_sandbox_switch`, `agentteams.cli.render_pipeline`, `agentteams.cli.standalone_modes`, `agentteams.drift`, `agentteams.frameworks._claude_wiring_check`, `agentteams.frameworks._gate_firing_hook_emit`, `agentteams.frameworks._grok_sandbox_emit`, `agentteams.frameworks._knowledge_hook_emit`, `agentteams.frameworks._work_summary_hook_emit`, `agentteams.frameworks.antigravity`, `agentteams.frameworks.grok`, `agentteams.frameworks.registry`, `agentteams.multi_sync`, `agentteams.wasm_enforcement` |
| `agentteams.frameworks.codex` | `agentteams.agent_runtime`, `agentteams.capability_map`, `agentteams.fences`, `agentteams.frameworks._agents_dir_rewrite`, `agentteams.frameworks._agents_md_ownership`, `agentteams.frameworks._agents_md_rules`, `agentteams.frameworks._codex_role_gate_emit`, `agentteams.frameworks._codex_sandbox_emit`, `agentteams.frameworks._linux_sandbox_emit`, `agentteams.frameworks.agents_md`, `agentteams.frameworks.copilot_vscode`, `agentteams.yaml_frontmatter` | `agentteams.emit`, `agentteams.fence_inject`, `agentteams.frameworks.registry`, `agentteams.learned_blocks` |
| `agentteams.frameworks.copilot_cli` | `agentteams.frameworks.base`, `agentteams.frameworks.copilot_vscode`, `agentteams.yaml_frontmatter` | `agentteams.cli.render_pipeline`, `agentteams.frameworks.registry` |
| `agentteams.frameworks.copilot_vscode` | `agentteams.agent_runtime`, `agentteams.frameworks.base`, `agentteams.frameworks.format_spec`, `agentteams.slugs`, `agentteams.yaml_frontmatter` | `agentteams.cli.render_pipeline`, `agentteams.copilot_body_limit`, `agentteams.frameworks.codex`, `agentteams.frameworks.copilot_cli`, `agentteams.frameworks.registry`, `agentteams.interop_grant_check` |
| `agentteams.frameworks.format_spec` | — | `agentteams.audit`, `agentteams.drift`, `agentteams.framework_research`, `agentteams.frameworks.antigravity`, `agentteams.frameworks.canonical_paths`, `agentteams.frameworks.copilot_vscode`, `agentteams.frameworks.grok`, `agentteams.interop_helpers`, `agentteams.output_plan` |
| `agentteams.frameworks.goose` | `agentteams.bridge_subagents_goose`, `agentteams.capability_map`, `agentteams.frameworks._agents_md_ownership`, `agentteams.frameworks._agents_md_rules`, `agentteams.frameworks._agents_md_slim`, `agentteams.frameworks._goose_sandbox_emit`, `agentteams.frameworks.base`, `agentteams.frameworks.goose_coordination`, `agentteams.frameworks.goose_docs`, `agentteams.frameworks.goose_recipe_emit`, `agentteams.frameworks.goose_recipe_grants`, `agentteams.frameworks.goose_recipe_read`, `agentteams.frameworks.goose_recipe_validate`, `agentteams.frameworks.goose_tool_scoping`, `agentteams.runner_mcp`, `agentteams.write_policy` | `agentteams.audit`, `agentteams.bridge`, `agentteams.bridge_subagents_goose`, `agentteams.cli.app`, `agentteams.cli.recipe_check`, `agentteams.cli.render_pipeline`, `agentteams.frameworks.goose_coordination`, `agentteams.frameworks.registry`, `agentteams.mcp_catalog` |
| `agentteams.frameworks.goose_coordination` | `agentteams.frameworks.goose` | `agentteams.frameworks.goose`, `agentteams.frameworks.goose_recipe_grants` |
| `agentteams.frameworks.goose_docs` | `agentteams.capability_hints`, `agentteams.frameworks.goose_tool_scoping` | `agentteams.frameworks._codex_role_gate_emit`, `agentteams.frameworks.goose` |
| `agentteams.frameworks.goose_recipe_emit` | `agentteams.frameworks.base`, `agentteams.frameworks.goose_recipe_merge`, `agentteams.yaml_frontmatter` | `agentteams.frameworks.goose`, `agentteams.frameworks.goose_recipe_grants`, `agentteams.frameworks.goose_tool_scoping`, `agentteams.vulnscan.agent_recipe` |
| `agentteams.frameworks.goose_recipe_grants` | `agentteams.frameworks._wasm_wiring`, `agentteams.frameworks.goose_coordination`, `agentteams.frameworks.goose_recipe_emit`, `agentteams.frameworks.goose_tool_scoping`, `agentteams.runner_mcp`, `agentteams.wasm_enforcement`, `agentteams.wasm_mcp`, `agentteams.write_policy` | `agentteams.frameworks.goose` |
| `agentteams.frameworks.goose_recipe_merge` | `agentteams.audit_agent_contract`, `agentteams.frameworks.goose_recipe_read`, `agentteams.frameworks.goose_recipe_validate`, `agentteams.frameworks.goose_tool_scoping` | `agentteams._hardening_merge`, `agentteams.doctor`, `agentteams.fence_twins`, `agentteams.fences`, `agentteams.frameworks.goose_recipe_emit`, `agentteams.frameworks.structural_merge` |
| `agentteams.frameworks.goose_recipe_read` | — | `agentteams.audit_agent_contract`, `agentteams.doctor`, `agentteams.frameworks.goose`, `agentteams.frameworks.goose_recipe_merge`, `agentteams.frameworks.goose_recipe_validate`, `agentteams.frameworks.goose_tool_scoping`, `agentteams.interop_grant_check`, `agentteams.wasm_enforcement` |
| `agentteams.frameworks.goose_recipe_validate` | `agentteams.frameworks.goose_recipe_read` | `agentteams.audit_agent_contract`, `agentteams.frameworks.goose`, `agentteams.frameworks.goose_recipe_merge`, `agentteams.learned_blocks` |
| `agentteams.frameworks.goose_tool_scoping` | `agentteams.frameworks._write_roots`, `agentteams.frameworks.goose_recipe_emit`, `agentteams.frameworks.goose_recipe_read` | `agentteams.audit`, `agentteams.audit_agent_contract`, `agentteams.cli.generate`, `agentteams.cli.generate_helpers`, `agentteams.cli.standalone_modes`, `agentteams.cli.write_policy_warning`, `agentteams.doctor`, `agentteams.frameworks._codex_role_gate_emit`, `agentteams.frameworks._codex_sandbox_emit`, `agentteams.frameworks._wasm_wiring`, `agentteams.frameworks.goose`, `agentteams.frameworks.goose_docs`, `agentteams.frameworks.goose_recipe_grants`, `agentteams.frameworks.goose_recipe_merge`, `agentteams.interop_grant_check`, `agentteams.interop_write_policy`, `agentteams.proposal_runner`, `agentteams.wasm_enforcement` |
| `agentteams.frameworks.grok` | `agentteams.capability_map`, `agentteams.frameworks._agents_md_ownership`, `agentteams.frameworks._agents_md_rules`, `agentteams.frameworks._grok_sandbox_emit`, `agentteams.frameworks._grok_tool_scoping`, `agentteams.frameworks.agents_md`, `agentteams.frameworks.base`, `agentteams.frameworks.claude`, `agentteams.frameworks.format_spec`, `agentteams.yaml_frontmatter` | `agentteams._interop_grok`, `agentteams.frameworks.registry`, `agentteams.interop` |
| `agentteams.frameworks.registry` | `agentteams.frameworks.agents_md`, `agentteams.frameworks.antigravity`, `agentteams.frameworks.base`, `agentteams.frameworks.claude`, `agentteams.frameworks.codex`, `agentteams.frameworks.copilot_cli`, `agentteams.frameworks.copilot_vscode`, `agentteams.frameworks.goose`, `agentteams.frameworks.grok`, `agentteams.frameworks.wasm` | `agentteams._agent_stub_check`, `agentteams.analyze`, `agentteams.audit_types`, `agentteams.backup`, `agentteams.cli.adopt_only`, `agentteams.cli.all_surfaces_switch`, `agentteams.cli.app`, `agentteams.cli.commands`, `agentteams.cli.decision_log_migrate`, `agentteams.cli.generate`, `agentteams.cli.grant_commands`, `agentteams.cli.parser`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.convert`, `agentteams.drift`, `agentteams.enrich._fills`, `agentteams.frameworks.canonical_paths`, `agentteams.gate_catch_ledger`, `agentteams.handoff_sidecar`, `agentteams.interop`, `agentteams.interop_grant_check`, `agentteams.interop_helpers`, `agentteams.manifest_format`, `agentteams.memory_index_surfaces`, `agentteams.multi_sync`, `agentteams.orphan_fences`, `agentteams.output_plan`, `agentteams.project_text_carry`, `agentteams.redteam.instantiate`, `agentteams.redteam.sweep`, `agentteams.render`, `agentteams.runner_wasm`, `agentteams.stale_detector`, `agentteams.stale_surface_paths`, `agentteams.sync_hub_refresh` |
| `agentteams.frameworks.structural_merge` | `agentteams.agent_runtime`, `agentteams.agents_md_order`, `agentteams.frameworks._agents_md_rules`, `agentteams.frameworks._agents_md_slim`, `agentteams.frameworks.goose_recipe_merge`, `agentteams.learned_blocks`, `agentteams.user_regions` | `agentteams.emit` |
| `agentteams.frameworks.wasm` | `agentteams.frameworks._agents_dir_rewrite`, `agentteams.frameworks._agents_md_rules`, `agentteams.frameworks._wasm_team_docs`, `agentteams.frameworks._wasm_tool_scoping`, `agentteams.frameworks.agents_md`, `agentteams.frameworks.base`, `agentteams.model_routing`, `agentteams.sandbox_state`, `agentteams.wasm_agent.team`, `agentteams.wasm_config`, `agentteams.yaml_frontmatter` | `agentteams.cli.generate_helpers`, `agentteams.frameworks.registry` |
| `agentteams.front_matter_baseline` | `agentteams.drift`, `agentteams.front_matter_merge` | `agentteams.cli.artifacts`, `agentteams.emit`, `agentteams.fleet` |
| `agentteams.front_matter_merge` | — | `agentteams.audit_agent_contract`, `agentteams.emit`, `agentteams.emit_report`, `agentteams.fences`, `agentteams.front_matter_baseline`, `agentteams.front_matter_reconcile`, `agentteams.front_matter_widening`, `agentteams.sync_classifier`, `agentteams.unfenced` |
| `agentteams.front_matter_reconcile` | `agentteams.cli.reconcile_apply_gate`, `agentteams.front_matter_merge`, `agentteams.front_matter_widening`, `agentteams.yaml_frontmatter` | `agentteams.cli.generate`, `agentteams.cli.generate_helpers` |
| `agentteams.front_matter_widening` | `agentteams.front_matter_merge` | `agentteams.front_matter_reconcile` |
| `agentteams.frozen_team_spec` | `agentteams.analyze`, `agentteams.brief_schema`, `agentteams.write_policy` | — |
| `agentteams.gate_catch_ledger` | `agentteams.frameworks.registry`, `agentteams.liaison_logs`, `agentteams.plan_paths`, `agentteams.plan_steps` | — |
| `agentteams.gate_policy` | `agentteams.frameworks._write_roots` | `agentteams.cli.artifacts`, `agentteams.cli.os_sandbox_switch`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.cli.standalone_modes`, `agentteams.frameworks._control_plane_protect`, `agentteams.frameworks.claude`, `agentteams.sandbox_state` |
| `agentteams.git_exec` | — | `agentteams._build_meta`, `agentteams._fleet_snapshot`, `agentteams._fleet_twin_acks`, `agentteams._local_ci_pre_push`, `agentteams._local_db_index`, `agentteams._wasm_pin_update`, `agentteams.backup`, `agentteams.cli.key_retirement`, `agentteams.cli.operator_signing`, `agentteams.cli.signer_location`, `agentteams.cli.trust_root_base`, `agentteams.env_hygiene`, `agentteams.fleet`, `agentteams.integrity`, `agentteams.knowledge_refresh`, `agentteams.local_ci`, `agentteams.mcp_servers._coord_pointer`, `agentteams.memory_index_surfaces`, `agentteams.multi_sync`, `agentteams.plan_scan`, `agentteams.proposals`, `agentteams.ref_branch`, `agentteams.research.cache`, `agentteams.script_census`, `agentteams.signing_switch`, `agentteams.source_provenance`, `agentteams.sync_roster`, `agentteams.vulnscan.known_report`, `agentteams.wasm_runtime` |
| `agentteams.git_hooks` | `agentteams`, `agentteams._hook_python`, `agentteams._local_ci_pre_push`, `agentteams.architecture`, `agentteams.cli.artifacts`, `agentteams.emit`, `agentteams.errors`, `agentteams.graph`, `agentteams.knowledge_hooks`, `agentteams.update_lock` | `agentteams.cli.app`, `agentteams.cli.generate`, `agentteams.knowledge_hooks`, `agentteams.knowledge_refresh` |
| `agentteams.gitdirs` | `agentteams.atomicio` | `agentteams.collab_watch.config`, `agentteams.collab_watch.snapshot`, `agentteams.collab_watch.state`, `agentteams.update_lock`, `agentteams.vulnscan.scan_mirror` |
| `agentteams.github_management` | `agentteams.cli.dev_merge`, `agentteams.cli.governance_targets`, `agentteams.integrity`, `agentteams.mcp_catalog`, `agentteams.release_required_checks` | `agentteams.analyze`, `agentteams.cli.generate` |
| `agentteams.goose_config` | — | `agentteams.cli.goose_switch` |
| `agentteams.governance_log_repair` | `agentteams.backup`, `agentteams.cli.decision_log_migrate`, `agentteams.governance_logs` | `agentteams.cli.decision_log_migrate`, `agentteams.governance_logs` |
| `agentteams.governance_logs` | `agentteams.cli.decision_chain`, `agentteams.cli.decision_log`, `agentteams.cli.decision_log_migrate`, `agentteams.governance_log_repair` | `agentteams.cli.commands`, `agentteams.cli.decision_log`, `agentteams.cli.decision_uses`, `agentteams.governance_log_repair`, `agentteams.interop_grant_check` |
| `agentteams.graph` | `agentteams.graph_inputs`, `agentteams.svg_render` | `agentteams.cli.generate`, `agentteams.cli.render_pipeline`, `agentteams.git_hooks` |
| `agentteams.graph_inputs` | `agentteams.yaml_frontmatter` | `agentteams.graph` |
| `agentteams.grok_config_emit` | `agentteams.codex_mcp_emit`, `agentteams.frameworks._agents_md_ownership`, `agentteams.frameworks._sandbox_emit`, `agentteams.mcp_emit`, `agentteams.toml_write`, `agentteams.wasm_mcp` | `agentteams.cli.artifacts`, `agentteams.frameworks._grok_sandbox_emit`, `agentteams.mcp_catalog` |
| `agentteams.handoff_payloads` | — | `agentteams.behavioral_drift`, `agentteams.script_census_rules` |
| `agentteams.handoff_sidecar` | `agentteams.frameworks.base`, `agentteams.frameworks.registry`, `agentteams.interop_helpers` | `agentteams.cli.generate`, `agentteams.cli.generate_helpers`, `agentteams.cli.retire_handoff_sidecar`, `agentteams.convert`, `agentteams.interop`, `agentteams.multi_sync` |
| `agentteams.hook_guard` | — | — |
| `agentteams.hooks_emit` | `agentteams.atomicio`, `agentteams.cli.term_check` | `agentteams.bridge` |
| `agentteams.host_features` | — | `agentteams.analyze`, `agentteams.cli.app`, `agentteams.cli.artifacts`, `agentteams.cli.os_sandbox_switch`, `agentteams.control_plane_field`, `agentteams.frameworks._goose_sandbox_emit`, `agentteams.frameworks._linux_sandbox_emit`, `agentteams.multi_sync`, `agentteams.wasm_config` |
| `agentteams.hygiene` | `agentteams.atomicio` | `agentteams.cli.app` |
| `agentteams.hygiene_rules` | `agentteams.fences`, `agentteams.scan` | `agentteams.doctor`, `agentteams.project_text_carry` |
| `agentteams.ide_android_studio` | — | `agentteams.ide_overlays` |
| `agentteams.ide_overlays` | `agentteams.ide_android_studio` | `agentteams.cli.app` |
| `agentteams.ingest` | `agentteams._ingest_authority`, `agentteams._text_governance`, `agentteams._utils`, `agentteams.agent_runtime`, `agentteams.analyze_tools`, `agentteams.backup`, `agentteams.brief_schema`, `agentteams.tool_version_source` | `agentteams.cli.all_surfaces_switch`, `agentteams.cli.app`, `agentteams.cli.decision_log_migrate`, `agentteams.cli.generate`, `agentteams.cli.mcp_grant_commands`, `agentteams.cli.proposal_commands`, `agentteams.onboard`, `agentteams.script_census` |
| `agentteams.instructions_split` | — | `agentteams.bridge` |
| `agentteams.integrity` | `agentteams.git_exec` | `agentteams.cli.commands`, `agentteams.cli.dev_merge`, `agentteams.cli.generate_helpers`, `agentteams.cli.operator_signing`, `agentteams.github_management`, `agentteams.redteam.checks_static`, `agentteams.redteam.runner` |
| `agentteams.interop` | `agentteams._interop_grok`, `agentteams.backup`, `agentteams.canonical`, `agentteams.capability_map`, `agentteams.fences`, `agentteams.frameworks._agents_md_ownership`, `agentteams.frameworks._agents_md_slim`, `agentteams.frameworks.base`, `agentteams.frameworks.grok`, `agentteams.frameworks.registry`, `agentteams.handoff_sidecar`, `agentteams.interop_grant_check`, `agentteams.interop_helpers`, `agentteams.interop_write_policy`, `agentteams.mcp_emit`, `agentteams.projection_marker`, `agentteams.wasm_enforcement`, `agentteams.write_policy`, `agentteams.yaml_frontmatter` | `agentteams._interop_grok`, `agentteams.bridge`, `agentteams.canonical`, `agentteams.cli.commands`, `agentteams.multi_sync`, `agentteams.sync_hub_refresh`, `agentteams.team_package` |
| `agentteams.interop_grant_check` | `agentteams.capability_map`, `agentteams.cli.decision_chain`, `agentteams.cli.decision_log`, `agentteams.frameworks._codex_role_gate_emit`, `agentteams.frameworks.copilot_vscode`, `agentteams.frameworks.goose_recipe_read`, `agentteams.frameworks.goose_tool_scoping`, `agentteams.frameworks.registry`, `agentteams.governance_logs`, `agentteams.runner_mcp`, `agentteams.slugs`, `agentteams.write_policy`, `agentteams.yaml_frontmatter` | `agentteams.convert`, `agentteams.interop`, `agentteams.multi_sync` |
| `agentteams.interop_helpers` | `agentteams.agent_runtime`, `agentteams.backup`, `agentteams.canonical`, `agentteams.capability_map`, `agentteams.fences`, `agentteams.frameworks._agents_md_ownership`, `agentteams.frameworks._grok_tool_scoping`, `agentteams.frameworks.format_spec`, `agentteams.frameworks.registry`, `agentteams.mcp_emit`, `agentteams.memory_index_surfaces`, `agentteams.projection_marker`, `agentteams.slugs`, `agentteams.yaml_frontmatter` | `agentteams._interop_grok`, `agentteams.canonical`, `agentteams.convert`, `agentteams.handoff_sidecar`, `agentteams.interop`, `agentteams.multi_sync`, `agentteams.sync_hub_refresh` |
| `agentteams.interop_write_policy` | `agentteams.atomicio`, `agentteams.audit_agent_contract`, `agentteams.frameworks._codex_role_gate_emit`, `agentteams.frameworks._codex_sandbox_emit`, `agentteams.frameworks.goose_tool_scoping`, `agentteams.proposal_policy`, `agentteams.runner_mcp`, `agentteams.write_policy` | `agentteams.bridge`, `agentteams.cli.app`, `agentteams.convert`, `agentteams.interop` |
| `agentteams.keystore` | `agentteams.collab_watch.budget`, `agentteams.collab_watch.pins`, `agentteams.collab_watch.proc`, `agentteams.collab_watch.terminal` | `agentteams.cli.keystore_commands` |
| `agentteams.knowledge_hooks` | `agentteams._hook_python`, `agentteams.git_hooks` | `agentteams.git_hooks` |
| `agentteams.knowledge_refresh` | `agentteams._api_impact_range`, `agentteams.agent_doc_sync`, `agentteams.drift`, `agentteams.git_exec`, `agentteams.git_hooks`, `agentteams.knowledge_refs`, `agentteams.knowledge_report`, `agentteams.learned_blocks`, `agentteams.living_doc`, `agentteams.scan` | `agentteams.cli.knowledge_switch`, `agentteams.knowledge_report`, `agentteams.knowledge_session`, `agentteams.mcp_servers.knowledge`, `agentteams.stale_detector` |
| `agentteams.knowledge_refs` | — | `agentteams.knowledge_refresh`, `agentteams.knowledge_report`, `agentteams.living_doc` |
| `agentteams.knowledge_report` | `agentteams.knowledge_refresh`, `agentteams.knowledge_refs` | `agentteams.cli.knowledge_switch`, `agentteams.knowledge_refresh`, `agentteams.knowledge_session`, `agentteams.mcp_servers.knowledge` |
| `agentteams.knowledge_session` | `agentteams.knowledge_refresh`, `agentteams.knowledge_report`, `agentteams.update_lock` | `agentteams.cli.knowledge_switch` |
| `agentteams.launcher_lineage` | `agentteams.atomicio`, `agentteams.frameworks._linux_sandbox_emit` | `agentteams.vulnscan.handoff`, `agentteams.vulnscan.project_cli` |
| `agentteams.learned_blocks` | `agentteams.fences`, `agentteams.frameworks.codex`, `agentteams.frameworks.goose_recipe_validate`, `agentteams.scan`, `agentteams.unfenced` | `agentteams.agent_doc_sync`, `agentteams.emit`, `agentteams.frameworks.structural_merge`, `agentteams.knowledge_refresh`, `agentteams.living_doc` |
| `agentteams.liaison_logs` | `agentteams.atomicio`, `agentteams.mcp_need` | `agentteams._doctor_sot`, `agentteams.backup`, `agentteams.cli.generate`, `agentteams.gate_catch_ledger` |
| `agentteams.living_doc` | `agentteams.knowledge_refs`, `agentteams.learned_blocks` | `agentteams.audit`, `agentteams.knowledge_refresh` |
| `agentteams.local_ci` | `agentteams._local_ci_container`, `agentteams.atomicio`, `agentteams.explorer_sync`, `agentteams.git_exec` | `agentteams._coord_dashboard_ci`, `agentteams._local_ci_pre_push`, `agentteams.cli.local_ci_switch` |
| `agentteams.man` | — | — |
| `agentteams.manifest_format` | `agentteams.frameworks.registry`, `agentteams.wasm_config` | `agentteams.adopted_agents`, `agentteams.analyze`, `agentteams.cli.dev_merge`, `agentteams.cli.managed_merge`, `agentteams.cli.s10_deprecation_gate`, `agentteams.cli.s10_exempt_gate`, `agentteams.cli.toolchain_group`, `agentteams.render` |
| `agentteams.mcp_catalog` | `agentteams.codex_mcp_emit`, `agentteams.frameworks.goose`, `agentteams.grok_config_emit`, `agentteams.mcp_emit` | `agentteams.analyze`, `agentteams.cli.artifacts`, `agentteams.github_management` |
| `agentteams.mcp_detect` | `agentteams.mcp_need`, `agentteams.slugs`, `agentteams.write_policy` | `agentteams.analyze` |
| `agentteams.mcp_direct_grants` | `agentteams.cli.signed_ledger`, `agentteams.confinement`, `agentteams.frameworks._sandbox_emit`, `agentteams.proposal_policy`, `agentteams.proposals`, `agentteams.runner_mcp`, `agentteams.user_verify_keys` | `agentteams.cli.mcp_grant_commands`, `agentteams.cli.operator_signing`, `agentteams.proposal_runner`, `agentteams.proposal_staging`, `agentteams.user_verify_keys` |
| `agentteams.mcp_emit` | `agentteams.atomicio` | `agentteams.analyze`, `agentteams.cli.artifacts`, `agentteams.codex_mcp_emit`, `agentteams.grok_config_emit`, `agentteams.interop`, `agentteams.interop_helpers`, `agentteams.mcp_catalog` |
| `agentteams.mcp_need` | — | `agentteams.cli.generate`, `agentteams.cli.render_pipeline`, `agentteams.liaison_logs`, `agentteams.mcp_detect`, `agentteams.mcp_need_report` |
| `agentteams.mcp_need_report` | `agentteams.mcp_need` | `agentteams.cli.app` |
| `agentteams.mcp_servers` | `agentteams.mcp_servers._stdio` | `agentteams.cli.app`, `agentteams.cli.parser` |
| `agentteams.mcp_servers._coord_pointer` | `agentteams._coord_identity`, `agentteams._coord_team_discovery`, `agentteams.git_exec`, `agentteams.mcp_servers._stdio` | `agentteams._coord_mode2b_supervisor`, `agentteams.mcp_servers._coord_tools` |
| `agentteams.mcp_servers._coord_tools` | `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_crypto`, `agentteams._coord_identity`, `agentteams._coord_team_discovery`, `agentteams._coord_threads`, `agentteams.coord`, `agentteams.mcp_servers._coord_pointer`, `agentteams.mcp_servers._stdio` | `agentteams._coord_postprod_validate`, `agentteams.mcp_servers.coord` |
| `agentteams.mcp_servers._stdio` | — | `agentteams.mcp_servers`, `agentteams.mcp_servers._coord_pointer`, `agentteams.mcp_servers._coord_tools`, `agentteams.mcp_servers.coord`, `agentteams.mcp_servers.gitread`, `agentteams.mcp_servers.hub`, `agentteams.mcp_servers.knowledge`, `agentteams.mcp_servers.recall` |
| `agentteams.mcp_servers.coord` | `agentteams._coord_backend`, `agentteams._coord_bus`, `agentteams._coord_crypto`, `agentteams._coord_dispatch`, `agentteams._coord_identity`, `agentteams._coord_lifecycle`, `agentteams._coord_team_discovery`, `agentteams._coord_threads`, `agentteams.coord`, `agentteams.mcp_servers._coord_tools`, `agentteams.mcp_servers._stdio` | `agentteams._coord_postprod_validate`, `agentteams.mcp_servers.hub` |
| `agentteams.mcp_servers.gitread` | `agentteams.mcp_servers._stdio` | — |
| `agentteams.mcp_servers.hub` | `agentteams._coord_backend`, `agentteams.mcp_servers._stdio`, `agentteams.mcp_servers.coord`, `agentteams.mcp_servers.recall` | — |
| `agentteams.mcp_servers.knowledge` | `agentteams.knowledge_refresh`, `agentteams.knowledge_report`, `agentteams.mcp_servers._stdio` | — |
| `agentteams.mcp_servers.recall` | `agentteams._local_db_index`, `agentteams.cli.schema_cache`, `agentteams.code_index`, `agentteams.errors`, `agentteams.mcp_servers._stdio`, `agentteams.memory_index`, `agentteams.memory_index_store` | `agentteams.mcp_servers.hub` |
| `agentteams.memory_index` | — | `agentteams._local_db_index`, `agentteams.cli.artifacts`, `agentteams.cli.code_index_artifacts`, `agentteams.mcp_servers.recall`, `agentteams.memory_index_incremental`, `agentteams.memory_index_surfaces`, `agentteams.research.briefing`, `agentteams.research.verify` |
| `agentteams.memory_index_incremental` | `agentteams.memory_index` | `agentteams.cli.artifacts` |
| `agentteams.memory_index_query_log` | `agentteams.scan` | `agentteams.cli.artifacts` |
| `agentteams.memory_index_store` | `agentteams.atomicio`, `agentteams.errors` | `agentteams.cli.artifacts`, `agentteams.mcp_servers.recall` |
| `agentteams.memory_index_surfaces` | `agentteams._local_db`, `agentteams.cli.frozen_surfaces`, `agentteams.confinement`, `agentteams.fleet`, `agentteams.frameworks.registry`, `agentteams.git_exec`, `agentteams.memory_index` | `agentteams._doctor_coord`, `agentteams._local_db_index`, `agentteams.branch_model`, `agentteams.carveouts`, `agentteams.cli.adopt_only`, `agentteams.cli.app`, `agentteams.cli.artifacts`, `agentteams.cli.carveout_commands`, `agentteams.cli.post_build`, `agentteams.cli.toolchain_group_commands`, `agentteams.doctor`, `agentteams.interop_helpers`, `agentteams.multi_sync` |
| `agentteams.message_bus` | `agentteams._coord_backend`, `agentteams._coord_crypto`, `agentteams._coord_memory`, `agentteams.auto_governance`, `agentteams.coord` | — |
| `agentteams.model_providers` | `agentteams.model_providers._anthropic`, `agentteams.model_providers._common`, `agentteams.model_providers._config`, `agentteams.model_providers._gemini`, `agentteams.model_providers._openai`, `agentteams.model_providers._stub`, `agentteams.model_providers._transport`, `agentteams.model_providers._validate` | `agentteams.frameworks._wasm_team_docs`, `agentteams.wasm_agent.host`, `agentteams.wasm_agent.launch`, `agentteams.wasm_agent.mediation`, `agentteams.wasm_agent.stage1`, `agentteams.wasm_agent.team`, `agentteams.wasm_agent.tools` |
| `agentteams.model_providers._anthropic` | `agentteams.model_providers._common`, `agentteams.model_providers._config`, `agentteams.vulnscan.gateway_dialects` | `agentteams.model_providers`, `agentteams.model_providers._validate` |
| `agentteams.model_providers._common` | `agentteams.vulnscan.gateway_dialects` | `agentteams.model_providers`, `agentteams.model_providers._anthropic`, `agentteams.model_providers._config`, `agentteams.model_providers._gemini`, `agentteams.model_providers._openai`, `agentteams.model_providers._stub`, `agentteams.model_providers._transport`, `agentteams.model_providers._validate` |
| `agentteams.model_providers._config` | `agentteams.model_providers._common`, `agentteams.model_providers._stub` | `agentteams.model_providers`, `agentteams.model_providers._anthropic`, `agentteams.model_providers._gemini`, `agentteams.model_providers._openai`, `agentteams.model_providers._transport` |
| `agentteams.model_providers._gemini` | `agentteams.model_providers._common`, `agentteams.model_providers._config` | `agentteams.model_providers`, `agentteams.model_providers._validate` |
| `agentteams.model_providers._openai` | `agentteams.model_providers._common`, `agentteams.model_providers._config` | `agentteams.model_providers` |
| `agentteams.model_providers._stub` | `agentteams.atomicio`, `agentteams.model_providers._common` | `agentteams.model_providers`, `agentteams.model_providers._config` |
| `agentteams.model_providers._transport` | `agentteams.model_providers._common`, `agentteams.model_providers._config` | `agentteams.model_providers` |
| `agentteams.model_providers._validate` | `agentteams.model_providers._anthropic`, `agentteams.model_providers._common`, `agentteams.model_providers._gemini` | `agentteams.model_providers` |
| `agentteams.model_routing` | — | `agentteams.cli.artifacts`, `agentteams.frameworks.wasm` |
| `agentteams.multi_sync` | `agentteams._agent_stub_check`, `agentteams.backup`, `agentteams.canonical`, `agentteams.cli.os_sandbox_switch`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.cli.write_root_policy`, `agentteams.control_plane_field`, `agentteams.control_plane_io`, `agentteams.frameworks._control_plane_protect`, `agentteams.frameworks._goose_egress`, `agentteams.frameworks._sandbox_emit`, `agentteams.frameworks._write_roots`, `agentteams.frameworks.claude`, `agentteams.frameworks.registry`, `agentteams.git_exec`, `agentteams.handoff_sidecar`, `agentteams.host_features`, `agentteams.interop`, `agentteams.interop_grant_check`, `agentteams.interop_helpers`, `agentteams.memory_index_surfaces`, `agentteams.sandbox_projection`, `agentteams.sandbox_state`, `agentteams.sync_baseline`, `agentteams.sync_classifier`, `agentteams.sync_hub_refresh`, `agentteams.sync_pin`, `agentteams.sync_roster`, `agentteams.wasm_config` | `agentteams.cli.sync_switch`, `agentteams.orphan_fences`, `agentteams.stale_detector` |
| `agentteams.ollama_filter` | — | `agentteams.collab_watch.review_child` |
| `agentteams.onboard` | `agentteams._coord_team_discovery`, `agentteams.cli.coord_provision`, `agentteams.cli.enable_coord`, `agentteams.feature_catalog`, `agentteams.ingest` | `agentteams.cli.app`, `agentteams.cli.render_pipeline` |
| `agentteams.operator_script_check` | — | `agentteams.sandbox_handoff` |
| `agentteams.orphan_advisory` | `agentteams.bridge_subagents_goose`, `agentteams.cli.adopt_merge_gate` | — |
| `agentteams.orphan_fences` | `agentteams.atomicio`, `agentteams.backup`, `agentteams.frameworks._agents_md_ownership`, `agentteams.frameworks.registry`, `agentteams.multi_sync`, `agentteams.sync_pin` | `agentteams.agents_md_order`, `agentteams.cli.app`, `agentteams.doctor` |
| `agentteams.output_plan` | `agentteams.analyze`, `agentteams.frameworks.base`, `agentteams.frameworks.format_spec`, `agentteams.frameworks.registry` | `agentteams.analyze` |
| `agentteams.parallel_plan` | `agentteams.plan_priority`, `agentteams.plan_steps` | `agentteams.bridge`, `agentteams.plan_priority` |
| `agentteams.placeholder_scan` | `agentteams.render` | `agentteams.audit`, `agentteams.cli.render_pipeline`, `agentteams.emit_report`, `agentteams.enrich._audit` |
| `agentteams.plan_header` | `agentteams.atomicio`, `agentteams.plan_paths`, `agentteams.sandbox_handoff` | — |
| `agentteams.plan_paths` | — | `agentteams._doctor_sot`, `agentteams.analyze`, `agentteams.cli.artifacts`, `agentteams.gate_catch_ledger`, `agentteams.plan_header`, `agentteams.plan_scan`, `agentteams.redteam.workflow_trace`, `agentteams.render`, `agentteams.session_scan` |
| `agentteams.plan_priority` | `agentteams.parallel_plan` | `agentteams.parallel_plan` |
| `agentteams.plan_scan` | `agentteams.git_exec`, `agentteams.plan_paths`, `agentteams.scan` | — |
| `agentteams.plan_steps` | — | `agentteams.gate_catch_ledger`, `agentteams.parallel_plan`, `agentteams.plan_steps_todo`, `agentteams.session_scan` |
| `agentteams.plan_steps_todo` | `agentteams.atomicio`, `agentteams.plan_steps` | `agentteams.bridge` |
| `agentteams.pr_management` | — | — |
| `agentteams.project_notes` | `agentteams.fences`, `agentteams.user_regions` | `agentteams.agents_md_order`, `agentteams.emit`, `agentteams.user_regions` |
| `agentteams.project_text_carry` | `agentteams.fence_baseline`, `agentteams.fences`, `agentteams.frameworks.registry`, `agentteams.hygiene_rules`, `agentteams.scan`, `agentteams.unfenced` | `agentteams._retrieval_carry`, `agentteams.emit` |
| `agentteams.projection_marker` | `agentteams`, `agentteams.control_plane_io`, `agentteams.frameworks._sandbox_emit`, `agentteams.signing_switch` | `agentteams._fleet_grok`, `agentteams.bridge`, `agentteams.cli.generate_helpers`, `agentteams.fleet`, `agentteams.interop`, `agentteams.interop_helpers` |
| `agentteams.prompt_roots` | `agentteams.fences` | `agentteams._doctor_sot`, `agentteams.backup`, `agentteams.cli.generate_helpers`, `agentteams.cli.governance_redirect`, `agentteams.cli.post_build`, `agentteams.cli.s10_exempt_gate`, `agentteams.doctor` |
| `agentteams.proposal_policy` | `agentteams.confinement`, `agentteams.frameworks._write_roots` | `agentteams.cli.mcp_grant_commands`, `agentteams.cli.proposal_commands`, `agentteams.cli.standalone_modes`, `agentteams.interop_write_policy`, `agentteams.mcp_direct_grants`, `agentteams.proposal_run`, `agentteams.proposal_staging`, `agentteams.proposals`, `agentteams.runner_wasm` |
| `agentteams.proposal_run` | `agentteams.proposal_policy`, `agentteams.proposals`, `agentteams.runner_wasm` | `agentteams.proposals` |
| `agentteams.proposal_runner` | `agentteams.atomicio`, `agentteams.confinement`, `agentteams.frameworks.goose_tool_scoping`, `agentteams.mcp_direct_grants`, `agentteams.proposal_staging`, `agentteams.proposals`, `agentteams.runner_mcp`, `agentteams.runner_wasm`, `agentteams.sealed_result` | `agentteams.cli.proposal_commands` |
| `agentteams.proposal_staging` | `agentteams.atomicio`, `agentteams.mcp_direct_grants`, `agentteams.proposal_policy`, `agentteams.proposals` | `agentteams.proposal_runner`, `agentteams.proposals` |
| `agentteams.proposals` | `agentteams.atomicio`, `agentteams.cli.signed_ledger`, `agentteams.confinement`, `agentteams.frameworks._write_roots`, `agentteams.git_exec`, `agentteams.proposal_policy`, `agentteams.proposal_run`, `agentteams.proposal_staging` | `agentteams.cli.proposal_commands`, `agentteams.mcp_direct_grants`, `agentteams.proposal_run`, `agentteams.proposal_runner`, `agentteams.proposal_staging` |
| `agentteams.prose_metrics` | — | — |
| `agentteams.provenance` | — | — |
| `agentteams.rank_conformance` | `agentteams.analyze`, `agentteams.audit_types`, `agentteams.capability_map` | `agentteams.cli.standalone_modes` |
| `agentteams.recipe_fields` | — | `agentteams.analyze` |
| `agentteams.redteam` | — | — |
| `agentteams.redteam.budget` | — | — |
| `agentteams.redteam.checks_report` | `agentteams.redteam.registry` | `agentteams.redteam.cycle`, `agentteams.redteam.selfaudit` |
| `agentteams.redteam.checks_static` | `agentteams.integrity`, `agentteams.redteam.registry` | `agentteams.redteam.selfaudit` |
| `agentteams.redteam.conformance_report` | `agentteams.redteam.workflow_spec` | — |
| `agentteams.redteam.corpus` | `agentteams.scan` | `agentteams.redteam.runner` |
| `agentteams.redteam.coverage` | `agentteams.redteam.registry` | — |
| `agentteams.redteam.cycle` | `agentteams.redteam.checks_report`, `agentteams.redteam.kev_correlation`, `agentteams.redteam.realcopy`, `agentteams.redteam.registry`, `agentteams.redteam.report`, `agentteams.redteam.runner`, `agentteams.redteam.selfaudit` | `agentteams.cli.commands` |
| `agentteams.redteam.findings_ledger` | `agentteams.atomicio` | — |
| `agentteams.redteam.freshness` | `agentteams.research.search` | `agentteams.cli.commands` |
| `agentteams.redteam.instantiate` | `agentteams.bridge_sources`, `agentteams.frameworks.registry` | — |
| `agentteams.redteam.kev_correlation` | — | `agentteams.redteam.cycle` |
| `agentteams.redteam.realcopy` | `agentteams.fleet` | `agentteams.redteam.cycle` |
| `agentteams.redteam.registry` | — | `agentteams.redteam.checks_report`, `agentteams.redteam.checks_static`, `agentteams.redteam.coverage`, `agentteams.redteam.cycle`, `agentteams.redteam.report`, `agentteams.redteam.runner`, `agentteams.redteam.selfaudit` |
| `agentteams.redteam.report` | `agentteams.redteam.registry`, `agentteams.redteam.runner`, `agentteams.redteam.selfaudit` | `agentteams.redteam.cycle` |
| `agentteams.redteam.runner` | `agentteams.integrity`, `agentteams.redteam.corpus`, `agentteams.redteam.registry` | `agentteams.redteam.cycle`, `agentteams.redteam.report` |
| `agentteams.redteam.selfaudit` | `agentteams.redteam.checks_report`, `agentteams.redteam.checks_static`, `agentteams.redteam.registry` | `agentteams.redteam.cycle`, `agentteams.redteam.report` |
| `agentteams.redteam.stage_markers` | `agentteams.atomicio` | `agentteams.redteam.workflow_score` |
| `agentteams.redteam.sweep` | `agentteams.frameworks.registry` | — |
| `agentteams.redteam.workflow_score` | `agentteams.redteam.stage_markers`, `agentteams.redteam.workflow_spec`, `agentteams.redteam.workflow_trace` | — |
| `agentteams.redteam.workflow_spec` | `agentteams.unfenced` | `agentteams.eval_suite`, `agentteams.redteam.conformance_report`, `agentteams.redteam.workflow_score` |
| `agentteams.redteam.workflow_trace` | `agentteams.plan_paths`, `agentteams.sandbox_handoff` | `agentteams.redteam.workflow_score` |
| `agentteams.ref_branch` | `agentteams.git_exec` | `agentteams.api_impact`, `agentteams.cli.trust_root_base` |
| `agentteams.release_required_checks` | `agentteams.branch_model` | `agentteams.github_management` |
| `agentteams.remediate` | — | — |
| `agentteams.render` | `agentteams.frameworks.registry`, `agentteams.manifest_format`, `agentteams.plan_paths`, `agentteams.tool_version_source` | `agentteams._x_discourse`, `agentteams.cli.generate`, `agentteams.cli.render_pipeline`, `agentteams.frameworks._agents_md_rules`, `agentteams.placeholder_scan`, `agentteams.template_pins` |
| `agentteams.research` | `agentteams.research.backends`, `agentteams.research.briefing`, `agentteams.research.news`, `agentteams.research.reputable`, `agentteams.research.scholarly`, `agentteams.research.screen`, `agentteams.research.search`, `agentteams.research.verify` | `agentteams.cli.commands` |
| `agentteams.research.__main__` | `agentteams.research.browser`, `agentteams.research.scholarly`, `agentteams.research.search` | — |
| `agentteams.research.backends` | — | `agentteams.research`, `agentteams.research.search` |
| `agentteams.research.briefing` | `agentteams.memory_index`, `agentteams.research.news`, `agentteams.research.reputable`, `agentteams.research.scholarly`, `agentteams.research.screen`, `agentteams.research.search`, `agentteams.research.verify` | `agentteams.research` |
| `agentteams.research.browser` | `agentteams.research.search` | `agentteams.research.__main__` |
| `agentteams.research.cache` | `agentteams.git_exec` | `agentteams.research.scholarly`, `agentteams.research.search` |
| `agentteams.research.news` | `agentteams.research.reputable`, `agentteams.research.search` | `agentteams.research`, `agentteams.research.briefing` |
| `agentteams.research.reputable` | `agentteams.research.search` | `agentteams.research`, `agentteams.research.briefing`, `agentteams.research.news` |
| `agentteams.research.scholarly` | `agentteams.research.cache` | `agentteams.research`, `agentteams.research.__main__`, `agentteams.research.briefing` |
| `agentteams.research.screen` | `agentteams.scan` | `agentteams.research`, `agentteams.research.briefing` |
| `agentteams.research.search` | `agentteams.research.backends`, `agentteams.research.cache` | `agentteams.redteam.freshness`, `agentteams.research`, `agentteams.research.__main__`, `agentteams.research.briefing`, `agentteams.research.browser`, `agentteams.research.news`, `agentteams.research.reputable` |
| `agentteams.research.verify` | `agentteams.memory_index` | `agentteams.research`, `agentteams.research.briefing` |
| `agentteams.rules_projection` | `agentteams._agents_md_reference_projection`, `agentteams.cli.frozen_surfaces`, `agentteams.user_regions` | `agentteams._agents_md_reference_projection`, `agentteams.agents_md_order`, `agentteams.budget`, `agentteams.carveouts`, `agentteams.cli.post_build`, `agentteams.doctor` |
| `agentteams.runner_mcp` | `agentteams.backup` | `agentteams.audit_agent_contract`, `agentteams.cli.standalone_modes`, `agentteams.frameworks.claude`, `agentteams.frameworks.goose`, `agentteams.frameworks.goose_recipe_grants`, `agentteams.interop_grant_check`, `agentteams.interop_write_policy`, `agentteams.mcp_direct_grants`, `agentteams.proposal_runner`, `agentteams.wasm_mcp` |
| `agentteams.runner_wasm` | `agentteams._sandbox_profiles`, `agentteams.cli.sandbox_effects`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.confinement`, `agentteams.frameworks.registry`, `agentteams.proposal_policy`, `agentteams.sandbox_state`, `agentteams.wasm_config`, `agentteams.wasm_exec`, `agentteams.wasm_guests`, `agentteams.wasm_runtime` | `agentteams.cli.os_sandbox_switch`, `agentteams.cli.proposal_commands`, `agentteams.confinement`, `agentteams.proposal_run`, `agentteams.proposal_runner` |
| `agentteams.sandbox_handoff` | `agentteams.atomicio`, `agentteams.cli.governance_targets`, `agentteams.operator_script_check`, `agentteams.scan`, `agentteams.slugs` | `agentteams._coord_backend`, `agentteams._coord_identity`, `agentteams.coord`, `agentteams.plan_header`, `agentteams.redteam.workflow_trace` |
| `agentteams.sandbox_projection` | `agentteams`, `agentteams.atomicio`, `agentteams.frameworks._sandbox_emit`, `agentteams.sandbox_state`, `agentteams.wasm_config` | `agentteams.cli.artifacts`, `agentteams.cli.commands`, `agentteams.cli.standalone_modes`, `agentteams.cli.wasm_sandbox_switch`, `agentteams.multi_sync` |
| `agentteams.sandbox_state` | `agentteams._sandbox_profiles`, `agentteams.codex_mcp_emit`, `agentteams.frameworks._write_roots`, `agentteams.gate_policy`, `agentteams.sandbox_tokens`, `agentteams.signing_switch`, `agentteams.slugs`, `agentteams.wasm_config`, `agentteams.wasm_exec` | `agentteams.analyze`, `agentteams.cli.artifacts`, `agentteams.cli.os_sandbox_switch`, `agentteams.cli.sandbox_relaxation_gate`, `agentteams.cli.standalone_modes`, `agentteams.cli.wasm_agent_commands`, `agentteams.cli.wasm_sandbox_switch`, `agentteams.cli.write_root_policy`, `agentteams.control_plane_field`, `agentteams.control_plane_io`, `agentteams.frameworks._codex_sandbox_emit`, `agentteams.frameworks._goose_sandbox_emit`, `agentteams.frameworks._grok_sandbox_emit`, `agentteams.frameworks._linux_sandbox_emit`, `agentteams.frameworks._sandbox_drift`, `agentteams.frameworks._sandbox_emit`, `agentteams.frameworks._wasm_team_docs`, `agentteams.frameworks._wasm_wiring`, `agentteams.frameworks.claude`, `agentteams.frameworks.wasm`, `agentteams.multi_sync`, `agentteams.runner_wasm`, `agentteams.sandbox_projection`, `agentteams.wasm_agent.team`, `agentteams.wasm_config`, `agentteams.wasm_enforcement`, `agentteams.wasm_mcp` |
| `agentteams.sandbox_tokens` | `agentteams.slugs` | `agentteams.cli.sandbox_effects`, `agentteams.sandbox_state`, `agentteams.wasm_agent.team` |
| `agentteams.scan` | `agentteams._scan_public_hashes`, `agentteams.scan_operational` | `agentteams._fleet_snapshot`, `agentteams._retrieval_carry`, `agentteams.agent_doc_sync`, `agentteams.cli.post_emit_checks`, `agentteams.cli.standalone_modes`, `agentteams.collab_watch.config`, `agentteams.collab_watch.drafts`, `agentteams.collab_watch.pins`, `agentteams.collab_watch.proc`, `agentteams.collab_watch.publish_git`, `agentteams.collab_watch.reviewer`, `agentteams.env_hygiene`, `agentteams.hygiene_rules`, `agentteams.knowledge_refresh`, `agentteams.learned_blocks`, `agentteams.memory_index_query_log`, `agentteams.plan_scan`, `agentteams.project_text_carry`, `agentteams.redteam.corpus`, `agentteams.research.screen`, `agentteams.sandbox_handoff`, `agentteams.script_census_check`, `agentteams.vulnscan.publish`, `agentteams.whole_body_migration` |
| `agentteams.scan_operational` | — | `agentteams.scan` |
| `agentteams.schedule_emit` | `agentteams.atomicio` | `agentteams.bridge` |
| `agentteams.script_census` | `agentteams.backup`, `agentteams.git_exec`, `agentteams.ingest`, `agentteams.script_census_check`, `agentteams.script_census_rules` | `agentteams.script_census_check`, `agentteams.script_census_rules` |
| `agentteams.script_census_check` | `agentteams.atomicio`, `agentteams.scan`, `agentteams.script_census`, `agentteams.script_census_rules` | `agentteams.script_census` |
| `agentteams.script_census_rules` | `agentteams.api_impact`, `agentteams.handoff_payloads`, `agentteams.script_census` | `agentteams.script_census`, `agentteams.script_census_check` |
| `agentteams.sealed_result` | — | `agentteams.proposal_runner` |
| `agentteams.security_feed_render` | — | `agentteams.security_refs` |
| `agentteams.security_refs` | `agentteams._ssl_context`, `agentteams.cli.schema_cache`, `agentteams.cli.security_gate`, `agentteams.security_feed_render`, `agentteams.security_refs_data` | `agentteams.cli.commands`, `agentteams.cli.generate`, `agentteams.cli.package_switch` |
| `agentteams.security_refs_data` | — | `agentteams.security_refs` |
| `agentteams.session_scan` | `agentteams.plan_paths`, `agentteams.plan_steps` | — |
| `agentteams.shrink_allow` | `agentteams.fences` | `agentteams.cli.generate`, `agentteams.emit`, `agentteams.fences` |
| `agentteams.signing_switch` | `agentteams.atomicio`, `agentteams.cli.decision_log`, `agentteams.drift`, `agentteams.frameworks._sandbox_emit`, `agentteams.git_exec` | `agentteams.cli.app`, `agentteams.cli.artifacts`, `agentteams.cli.decision_log`, `agentteams.cli.gates_only`, `agentteams.cli.generate_helpers`, `agentteams.cli.os_sandbox_switch`, `agentteams.doctor`, `agentteams.fleet`, `agentteams.projection_marker`, `agentteams.sandbox_state` |
| `agentteams.slugs` | — | `agentteams.canonical`, `agentteams.cli.adopt_merge_gate`, `agentteams.cli.adopt_only`, `agentteams.frameworks._codex_wasm_gate`, `agentteams.frameworks.copilot_vscode`, `agentteams.interop_grant_check`, `agentteams.interop_helpers`, `agentteams.mcp_detect`, `agentteams.sandbox_handoff`, `agentteams.sandbox_state`, `agentteams.sandbox_tokens`, `agentteams.wasm_agent.team`, `agentteams.wasm_config` |
| `agentteams.source_provenance` | `agentteams`, `agentteams.git_exec` | `agentteams.cli.parser`, `agentteams.doctor` |
| `agentteams.stale_detector` | `agentteams.backup`, `agentteams.bridge`, `agentteams.drift`, `agentteams.fleet`, `agentteams.frameworks.registry`, `agentteams.knowledge_refresh`, `agentteams.multi_sync`, `agentteams.sync_pin` | `agentteams.cli.commands`, `agentteams.stale_remediate` |
| `agentteams.stale_remediate` | `agentteams.backup`, `agentteams.cli.commands`, `agentteams.fleet`, `agentteams.stale_detector` | `agentteams.cli.commands` |
| `agentteams.stale_surface_paths` | `agentteams.frameworks.registry`, `agentteams.unfenced`, `agentteams.user_regions` | `agentteams.emit` |
| `agentteams.surface_matrix` | `agentteams.confinement`, `agentteams.user_regions` | `agentteams.cli.post_build`, `agentteams.doctor` |
| `agentteams.svg_render` | — | `agentteams.architecture`, `agentteams.graph` |
| `agentteams.sync_baseline` | `agentteams.atomicio` | `agentteams.cli.commands`, `agentteams.multi_sync` |
| `agentteams.sync_classifier` | `agentteams.front_matter_merge` | `agentteams.cli.commands`, `agentteams.multi_sync` |
| `agentteams.sync_hub_refresh` | `agentteams.backup`, `agentteams.canonical`, `agentteams.fences`, `agentteams.frameworks._agents_md_slim`, `agentteams.frameworks.registry`, `agentteams.interop`, `agentteams.interop_helpers`, `agentteams.sync_pin` | `agentteams.cli.sync_switch`, `agentteams.multi_sync` |
| `agentteams.sync_pin` | `agentteams.atomicio` | `agentteams._agent_stub_check`, `agentteams.multi_sync`, `agentteams.orphan_fences`, `agentteams.stale_detector`, `agentteams.sync_hub_refresh` |
| `agentteams.sync_roster` | `agentteams.backup`, `agentteams.git_exec` | `agentteams.multi_sync` |
| `agentteams.team_dir_advisories` | — | `agentteams.cli.generate_helpers`, `agentteams.codex_mcp_emit` |
| `agentteams.team_package` | `agentteams.atomicio`, `agentteams.bridge`, `agentteams.canonical`, `agentteams.interop` | `agentteams.cli.package_switch` |
| `agentteams.template_pins` | `agentteams.errors`, `agentteams.render` | `agentteams.cli.generate`, `agentteams.cli.standalone_modes` |
| `agentteams.term_governance` | `agentteams._term_text`, `agentteams.term_index`, `agentteams.unfenced` | — |
| `agentteams.term_index` | `agentteams._term_text` | `agentteams.cli.term_check`, `agentteams.term_governance` |
| `agentteams.toml_write` | — | `agentteams.codex_mcp_emit`, `agentteams.grok_config_emit` |
| `agentteams.tool_metadata_catalog` | — | `agentteams.analyze`, `agentteams.analyze_tools`, `agentteams.enrich._audit`, `agentteams.enrich._notebooks`, `agentteams.enrich._tools` |
| `agentteams.tool_version_source` | — | `agentteams.ingest`, `agentteams.render` |
| `agentteams.unfenced` | `agentteams.front_matter_merge` | `agentteams._agents_md_reference_projection`, `agentteams._prune_guard`, `agentteams.agents_md_order`, `agentteams.budget`, `agentteams.cli.term_check`, `agentteams.fence_twins`, `agentteams.fences`, `agentteams.frameworks._agents_md_slim`, `agentteams.learned_blocks`, `agentteams.project_text_carry`, `agentteams.redteam.workflow_spec`, `agentteams.stale_surface_paths`, `agentteams.term_governance`, `agentteams.whole_body_migration` |
| `agentteams.update_lock` | `agentteams.atomicio`, `agentteams.cli.parser`, `agentteams.gitdirs` | `agentteams.cli.generate`, `agentteams.cli.signed_authorization`, `agentteams.collab_watch.terminal`, `agentteams.git_hooks`, `agentteams.knowledge_session`, `agentteams.wasm_session` |
| `agentteams.update_report` | — | `agentteams.cli.generate`, `agentteams.cli.routing_at_risk` |
| `agentteams.user_regions` | `agentteams.project_notes` | `agentteams._agents_md_reference_projection`, `agentteams._fleet_report`, `agentteams._retrieval_carry`, `agentteams.carveouts`, `agentteams.cli.render_pipeline`, `agentteams.cli.routing_at_risk`, `agentteams.copilot_body_limit`, `agentteams.emit`, `agentteams.fence_twins`, `agentteams.frameworks.structural_merge`, `agentteams.project_notes`, `agentteams.rules_projection`, `agentteams.stale_surface_paths`, `agentteams.surface_matrix`, `agentteams.whole_body_migration` |
| `agentteams.user_verify_keys` | `agentteams.atomicio`, `agentteams.carveouts`, `agentteams.cli.clearance_binding`, `agentteams.cli.key_retirement`, `agentteams.cli.signed_ledger`, `agentteams.mcp_direct_grants` | `agentteams.cli.key_retirement_verb`, `agentteams.cli.mcp_grant_commands`, `agentteams.collab_watch.publish`, `agentteams.mcp_direct_grants`, `agentteams.vulnscan.grant` |
| `agentteams.vscode_tasks` | `agentteams._makefile_screen` | `agentteams.cli.render_pipeline` |
| `agentteams.vulnscan` | — | `agentteams.vulnscan.report` |
| `agentteams.vulnscan.__main__` | `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.docker_readiness`, `agentteams.vulnscan.engine`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.fix`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.handoff`, `agentteams.vulnscan.host_change`, `agentteams.vulnscan.infra_retry`, `agentteams.vulnscan.kev`, `agentteams.vulnscan.known_cli`, `agentteams.vulnscan.operator_cli`, `agentteams.vulnscan.ops`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.project_cli`, `agentteams.vulnscan.remediation_report`, `agentteams.vulnscan.report`, `agentteams.vulnscan.review`, `agentteams.vulnscan.scan_mirror`, `agentteams.vulnscan.schedule`, `agentteams.vulnscan.tools_image`, `agentteams.vulnscan.verify` | — |
| `agentteams.vulnscan._http` | `agentteams._ssl_context` | `agentteams.vulnscan.cargo_fix`, `agentteams.vulnscan.distro_verdict`, `agentteams.vulnscan.engine`, `agentteams.vulnscan.fix`, `agentteams.vulnscan.kev`, `agentteams.vulnscan.npm_ops`, `agentteams.vulnscan.osv`, `agentteams.vulnscan.runtimes`, `agentteams.vulnscan.writer_prs` |
| `agentteams.vulnscan.actions` | `agentteams.vulnscan.manifests`, `agentteams.vulnscan.report` | `agentteams.vulnscan.engine` |
| `agentteams.vulnscan.agent_driver_base` | — | `agentteams.vulnscan.agent_drivers`, `agentteams.vulnscan.agent_drivers_codex`, `agentteams.vulnscan.agent_drivers_copilot`, `agentteams.vulnscan.agent_recipe` |
| `agentteams.vulnscan.agent_drivers` | `agentteams.vulnscan.agent_driver_base`, `agentteams.vulnscan.agent_drivers_codex`, `agentteams.vulnscan.agent_drivers_copilot`, `agentteams.vulnscan.agent_recipe`, `agentteams.vulnscan.agent_upstreams`, `agentteams.vulnscan.gateway_dialects`, `agentteams.vulnscan.selftest_probe` | `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.agent_settings`, `agentteams.vulnscan.debrief` |
| `agentteams.vulnscan.agent_drivers_codex` | `agentteams.vulnscan.agent_driver_base`, `agentteams.vulnscan.mcp` | `agentteams.vulnscan.agent_drivers`, `agentteams.vulnscan.selftest_cli` |
| `agentteams.vulnscan.agent_drivers_copilot` | `agentteams.vulnscan.agent_driver_base`, `agentteams.vulnscan.agent_recipe`, `agentteams.vulnscan.agent_upstreams`, `agentteams.vulnscan.mcp` | `agentteams.vulnscan.agent_drivers`, `agentteams.vulnscan.selftest_cli` |
| `agentteams.vulnscan.agent_recipe` | `agentteams.frameworks.goose_recipe_emit`, `agentteams.vulnscan.agent_driver_base` | `agentteams.vulnscan.agent_drivers`, `agentteams.vulnscan.agent_drivers_copilot`, `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.selftest_cli` |
| `agentteams.vulnscan.agent_run` | `agentteams.vulnscan.agent_drivers`, `agentteams.vulnscan.agent_recipe`, `agentteams.vulnscan.agent_settings`, `agentteams.vulnscan.agent_upstreams`, `agentteams.vulnscan.docker_mode`, `agentteams.vulnscan.docker_readiness`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.executor_guard`, `agentteams.vulnscan.executor_serve`, `agentteams.vulnscan.gateway_context`, `agentteams.vulnscan.ledger`, `agentteams.vulnscan.notes`, `agentteams.vulnscan.notify`, `agentteams.vulnscan.npm_ops`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.report_store`, `agentteams.vulnscan.run_records`, `agentteams.vulnscan.selftest_probe`, `agentteams.vulnscan.team_dir` | `agentteams.vulnscan.__main__`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.debrief`, `agentteams.vulnscan.docker_readiness`, `agentteams.vulnscan.report_store` |
| `agentteams.vulnscan.agent_settings` | `agentteams.vulnscan.agent_drivers`, `agentteams.vulnscan.debrief`, `agentteams.vulnscan.gateway_context` | `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.review` |
| `agentteams.vulnscan.agent_upstreams` | `agentteams.vulnscan.gateway_dialects` | `agentteams.vulnscan.agent_drivers`, `agentteams.vulnscan.agent_drivers_copilot`, `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.debrief`, `agentteams.vulnscan.gateway_context`, `agentteams.vulnscan.team_dir` |
| `agentteams.vulnscan.cargo_fix` | `agentteams.vulnscan._http`, `agentteams.vulnscan.executor_env`, `agentteams.vulnscan.fix`, `agentteams.vulnscan.manifests`, `agentteams.vulnscan.npm_ops`, `agentteams.vulnscan.osv`, `agentteams.vulnscan.project_policy`, `agentteams.vulnscan.subproc_confine`, `agentteams.vulnscan.versions`, `agentteams.vulnscan.writer_prs` | `agentteams.vulnscan.executor`, `agentteams.vulnscan.fix` |
| `agentteams.vulnscan.checkout_freshness` | `agentteams.vulnscan.daily`, `agentteams.vulnscan.manifests`, `agentteams.vulnscan.publish`, `agentteams.vulnscan.report` | `agentteams.vulnscan.daily` |
| `agentteams.vulnscan.coverage` | `agentteams.vulnscan.grant`, `agentteams.vulnscan.manifests`, `agentteams.vulnscan.project_policy`, `agentteams.vulnscan.registry`, `agentteams.vulnscan.report` | `agentteams.vulnscan.daily`, `agentteams.vulnscan.project_cli`, `agentteams.vulnscan.review`, `agentteams.vulnscan.scan_mirror`, `agentteams.vulnscan.verify` |
| `agentteams.vulnscan.cvss` | — | `agentteams.vulnscan.osv` |
| `agentteams.vulnscan.daily` | `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.checkout_freshness`, `agentteams.vulnscan.coverage`, `agentteams.vulnscan.docker_readiness`, `agentteams.vulnscan.effectiveness`, `agentteams.vulnscan.engine`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.fix`, `agentteams.vulnscan.handoff`, `agentteams.vulnscan.infra_retry`, `agentteams.vulnscan.kev`, `agentteams.vulnscan.known_report`, `agentteams.vulnscan.manifests`, `agentteams.vulnscan.merge_digest`, `agentteams.vulnscan.notify`, `agentteams.vulnscan.osv`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.publish`, `agentteams.vulnscan.registry`, `agentteams.vulnscan.remediation_status`, `agentteams.vulnscan.repo_alias`, `agentteams.vulnscan.report`, `agentteams.vulnscan.report_store`, `agentteams.vulnscan.review`, `agentteams.vulnscan.scan_mirror`, `agentteams.vulnscan.server_fixplan`, `agentteams.vulnscan.subproc_confine`, `agentteams.vulnscan.subproc_confine_ssh`, `agentteams.vulnscan.worktree_fixes` | `agentteams.vulnscan.__main__`, `agentteams.vulnscan.checkout_freshness`, `agentteams.vulnscan.docker_readiness`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.infra_retry`, `agentteams.vulnscan.operator_cli`, `agentteams.vulnscan.project_cli`, `agentteams.vulnscan.retry_guard`, `agentteams.vulnscan.review`, `agentteams.vulnscan.verify`, `agentteams.vulnscan.worktree_fixes` |
| `agentteams.vulnscan.debrief` | `agentteams.vulnscan.agent_drivers`, `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.agent_upstreams`, `agentteams.vulnscan.docker_mode`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.gateway_context`, `agentteams.vulnscan.paths` | `agentteams.vulnscan.agent_settings`, `agentteams.vulnscan.operator_cli` |
| `agentteams.vulnscan.distro_verdict` | `agentteams.vulnscan._http`, `agentteams.vulnscan.osv`, `agentteams.vulnscan.report`, `agentteams.vulnscan.versions` | `agentteams.vulnscan.engine` |
| `agentteams.vulnscan.docker_mode` | — | `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.debrief` |
| `agentteams.vulnscan.docker_readiness` | `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.subproc_confine`, `agentteams.vulnscan.tools_image` | `agentteams.vulnscan.__main__`, `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.executor_serve`, `agentteams.vulnscan.infra_retry`, `agentteams.vulnscan.remediation_status`, `agentteams.vulnscan.subproc_confine` |
| `agentteams.vulnscan.effectiveness` | `agentteams.vulnscan.engine`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.ledger`, `agentteams.vulnscan.merge_digest`, `agentteams.vulnscan.notify`, `agentteams.vulnscan.ops`, `agentteams.vulnscan.osv`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.publish`, `agentteams.vulnscan.report`, `agentteams.vulnscan.retry_guard` | `agentteams.vulnscan.daily`, `agentteams.vulnscan.verify` |
| `agentteams.vulnscan.engine` | `agentteams.vulnscan._http`, `agentteams.vulnscan.actions`, `agentteams.vulnscan.distro_verdict`, `agentteams.vulnscan.images`, `agentteams.vulnscan.manifests`, `agentteams.vulnscan.offnpm_sources`, `agentteams.vulnscan.osv`, `agentteams.vulnscan.private_sources`, `agentteams.vulnscan.project_policy`, `agentteams.vulnscan.report`, `agentteams.vulnscan.runtimes`, `agentteams.vulnscan.specifiers`, `agentteams.vulnscan.versions` | `agentteams.vulnscan.__main__`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.effectiveness`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.retry_guard`, `agentteams.vulnscan.runtime_patch`, `agentteams.vulnscan.scan_mirror`, `agentteams.vulnscan.server_apply` |
| `agentteams.vulnscan.escalations` | `agentteams.cli.signed_ledger`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.ledger` | `agentteams.vulnscan.executor`, `agentteams.vulnscan.executor_serve`, `agentteams.vulnscan.notify`, `agentteams.vulnscan.operator_cli`, `agentteams.vulnscan.remediation_status`, `agentteams.vulnscan.review`, `agentteams.vulnscan.runtime_patch`, `agentteams.vulnscan.server_apply` |
| `agentteams.vulnscan.executor` | `agentteams.cli.decision_log`, `agentteams.vulnscan.cargo_fix`, `agentteams.vulnscan.engine`, `agentteams.vulnscan.escalations`, `agentteams.vulnscan.executor_env`, `agentteams.vulnscan.executor_guard`, `agentteams.vulnscan.executor_pr`, `agentteams.vulnscan.executor_serve`, `agentteams.vulnscan.executor_supersede`, `agentteams.vulnscan.fix`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.grant_v2`, `agentteams.vulnscan.handoff`, `agentteams.vulnscan.handoff_lapse`, `agentteams.vulnscan.image_fix`, `agentteams.vulnscan.ledger`, `agentteams.vulnscan.manifests`, `agentteams.vulnscan.notify`, `agentteams.vulnscan.npm_major`, `agentteams.vulnscan.open_prs`, `agentteams.vulnscan.ops`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.repo_alias`, `agentteams.vulnscan.report_store`, `agentteams.vulnscan.retry_guard`, `agentteams.vulnscan.runtime_patch`, `agentteams.vulnscan.server_apply`, `agentteams.vulnscan.subproc_confine`, `agentteams.vulnscan.subproc_confine_ssh`, `agentteams.vulnscan.writer_prs` | `agentteams.vulnscan.__main__`, `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.debrief`, `agentteams.vulnscan.effectiveness`, `agentteams.vulnscan.executor_guard`, `agentteams.vulnscan.executor_serve`, `agentteams.vulnscan.executor_supersede`, `agentteams.vulnscan.fix`, `agentteams.vulnscan.handoff`, `agentteams.vulnscan.handoff_lapse`, `agentteams.vulnscan.notes`, `agentteams.vulnscan.operator_cli`, `agentteams.vulnscan.publish`, `agentteams.vulnscan.runtime_patch`, `agentteams.vulnscan.scan_mirror`, `agentteams.vulnscan.server_apply`, `agentteams.vulnscan.worktree_fixes` |
| `agentteams.vulnscan.executor_env` | `agentteams.vulnscan.paths` | `agentteams.vulnscan.cargo_fix`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.executor_pr`, `agentteams.vulnscan.fix`, `agentteams.vulnscan.handoff_lapse`, `agentteams.vulnscan.host_change`, `agentteams.vulnscan.open_prs`, `agentteams.vulnscan.runtime_patch`, `agentteams.vulnscan.server_apply`, `agentteams.vulnscan.writer_prs` |
| `agentteams.vulnscan.executor_guard` | `agentteams`, `agentteams.branch_model`, `agentteams.cli.signed_ledger`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.ledger`, `agentteams.vulnscan.manifests`, `agentteams.vulnscan.mcp`, `agentteams.vulnscan.npm_major`, `agentteams.vulnscan.npm_ops`, `agentteams.vulnscan.ops`, `agentteams.vulnscan.project_policy`, `agentteams.vulnscan.publish`, `agentteams.vulnscan.registry`, `agentteams.vulnscan.repo_alias`, `agentteams.vulnscan.retry_guard` | `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.grant` |
| `agentteams.vulnscan.executor_pr` | `agentteams.vulnscan.executor_env`, `agentteams.vulnscan.publish` | `agentteams.vulnscan.executor` |
| `agentteams.vulnscan.executor_serve` | `agentteams.vulnscan.docker_readiness`, `agentteams.vulnscan.escalations`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.grant_v2`, `agentteams.vulnscan.ledger`, `agentteams.vulnscan.notify`, `agentteams.vulnscan.ops`, `agentteams.vulnscan.retry_guard`, `agentteams.vulnscan.subproc_confine` | `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.executor` |
| `agentteams.vulnscan.executor_supersede` | `agentteams.vulnscan.executor`, `agentteams.vulnscan.ledger`, `agentteams.vulnscan.ops`, `agentteams.vulnscan.publish` | `agentteams.vulnscan.executor` |
| `agentteams.vulnscan.fix` | `agentteams.vulnscan._http`, `agentteams.vulnscan.cargo_fix`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.executor_env`, `agentteams.vulnscan.image_fix`, `agentteams.vulnscan.images`, `agentteams.vulnscan.lockfiles`, `agentteams.vulnscan.manifests`, `agentteams.vulnscan.npm_groups`, `agentteams.vulnscan.npm_kept`, `agentteams.vulnscan.npm_major`, `agentteams.vulnscan.npm_ops`, `agentteams.vulnscan.osv`, `agentteams.vulnscan.private_sources`, `agentteams.vulnscan.project_policy`, `agentteams.vulnscan.subproc_confine`, `agentteams.vulnscan.versions`, `agentteams.vulnscan.writer_prs` | `agentteams.vulnscan.__main__`, `agentteams.vulnscan.cargo_fix`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.image_fix`, `agentteams.vulnscan.scan_mirror`, `agentteams.vulnscan.worktree_fixes` |
| `agentteams.vulnscan.gateway` | `agentteams.vulnscan.gateway_dialects`, `agentteams.vulnscan.gateway_dlp`, `agentteams.vulnscan.gateway_peer` | — |
| `agentteams.vulnscan.gateway_context` | `agentteams.vulnscan.agent_upstreams`, `agentteams.vulnscan.gateway_dlp`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.project_policy`, `agentteams.vulnscan.registry`, `agentteams.vulnscan.subproc_confine`, `agentteams.vulnscan.subproc_confine_ssh` | `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.agent_settings`, `agentteams.vulnscan.debrief`, `agentteams.vulnscan.review` |
| `agentteams.vulnscan.gateway_dialects` | — | `agentteams.model_providers._anthropic`, `agentteams.model_providers._common`, `agentteams.vulnscan.agent_drivers`, `agentteams.vulnscan.agent_upstreams`, `agentteams.vulnscan.gateway`, `agentteams.vulnscan.gateway_dlp`, `agentteams.vulnscan.selftest_canary`, `agentteams.wasm_agent.mediation`, `agentteams.wasm_agent.team` |
| `agentteams.vulnscan.gateway_dlp` | `agentteams.vulnscan.gateway_dialects` | `agentteams.vulnscan.gateway`, `agentteams.vulnscan.gateway_context`, `agentteams.wasm_agent.launch`, `agentteams.wasm_agent.mediation` |
| `agentteams.vulnscan.gateway_peer` | — | `agentteams.vulnscan.gateway` |
| `agentteams.vulnscan.grant` | `agentteams.cli.operator_signing`, `agentteams.cli.signed_ledger`, `agentteams.user_verify_keys`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.executor_guard`, `agentteams.vulnscan.grant_v2`, `agentteams.vulnscan.ops`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.registry` | `agentteams.vulnscan.__main__`, `agentteams.vulnscan.coverage`, `agentteams.vulnscan.docker_readiness`, `agentteams.vulnscan.escalations`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.executor_guard`, `agentteams.vulnscan.executor_serve`, `agentteams.vulnscan.known`, `agentteams.vulnscan.known_report`, `agentteams.vulnscan.operator_cli`, `agentteams.vulnscan.project_cli`, `agentteams.vulnscan.publish`, `agentteams.vulnscan.registry`, `agentteams.vulnscan.remediation_status`, `agentteams.vulnscan.review`, `agentteams.vulnscan.runtime_patch`, `agentteams.vulnscan.server_apply` |
| `agentteams.vulnscan.grant_v2` | `agentteams.vulnscan.host_plan` | `agentteams.vulnscan.executor`, `agentteams.vulnscan.executor_serve`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.runtime_patch`, `agentteams.vulnscan.server_apply` |
| `agentteams.vulnscan.handoff` | `agentteams.cli.management_directives`, `agentteams.launcher_lineage`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.handoff_lapse`, `agentteams.vulnscan.handoff_stale`, `agentteams.vulnscan.ledger`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.project_policy` | `agentteams.vulnscan.__main__`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.handoff_lapse`, `agentteams.vulnscan.handoff_stale` |
| `agentteams.vulnscan.handoff_lapse` | `agentteams.vulnscan.executor`, `agentteams.vulnscan.executor_env`, `agentteams.vulnscan.handoff`, `agentteams.vulnscan.ledger`, `agentteams.vulnscan.open_prs`, `agentteams.vulnscan.retry_guard` | `agentteams.vulnscan.executor`, `agentteams.vulnscan.handoff` |
| `agentteams.vulnscan.handoff_stale` | `agentteams.vulnscan.handoff`, `agentteams.vulnscan.ledger` | `agentteams.vulnscan.handoff` |
| `agentteams.vulnscan.host_change` | `agentteams.vulnscan.executor_env`, `agentteams.vulnscan.host_plan`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.runtime_patch`, `agentteams.vulnscan.server_apply`, `agentteams.vulnscan.subproc_confine` | `agentteams.vulnscan.__main__` |
| `agentteams.vulnscan.host_plan` | — | `agentteams.vulnscan.grant_v2`, `agentteams.vulnscan.host_change`, `agentteams.vulnscan.runtime_patch`, `agentteams.vulnscan.server_apply` |
| `agentteams.vulnscan.image_fix` | `agentteams.vulnscan.fix`, `agentteams.vulnscan.images`, `agentteams.vulnscan.manifests`, `agentteams.vulnscan.npm_ops`, `agentteams.vulnscan.open_prs`, `agentteams.vulnscan.project_policy`, `agentteams.vulnscan.report`, `agentteams.vulnscan.retry_guard`, `agentteams.vulnscan.runtimes`, `agentteams.vulnscan.versions` | `agentteams.vulnscan.executor`, `agentteams.vulnscan.fix` |
| `agentteams.vulnscan.images` | `agentteams.vulnscan.manifests`, `agentteams.vulnscan.report`, `agentteams.vulnscan.runtimes` | `agentteams.vulnscan.engine`, `agentteams.vulnscan.fix`, `agentteams.vulnscan.image_fix` |
| `agentteams.vulnscan.infra_retry` | `agentteams.vulnscan.daily`, `agentteams.vulnscan.docker_readiness`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.report`, `agentteams.vulnscan.subproc_confine`, `agentteams.vulnscan.subproc_confine_ssh` | `agentteams.vulnscan.__main__`, `agentteams.vulnscan.daily` |
| `agentteams.vulnscan.kev` | `agentteams.vulnscan._http`, `agentteams.vulnscan.osv`, `agentteams.vulnscan.report` | `agentteams.vulnscan.__main__`, `agentteams.vulnscan.daily` |
| `agentteams.vulnscan.known` | `agentteams.cli.effect_classifier`, `agentteams.cli.governance_targets`, `agentteams.cli.signed_ledger`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.report` | `agentteams.vulnscan.known_cli`, `agentteams.vulnscan.known_report` |
| `agentteams.vulnscan.known_cli` | `agentteams.vulnscan.known`, `agentteams.vulnscan.known_report`, `agentteams.vulnscan.notes`, `agentteams.vulnscan.operator_cli`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.report` | `agentteams.vulnscan.__main__` |
| `agentteams.vulnscan.known_report` | `agentteams.cli.decision_expiry`, `agentteams.cli.decision_log`, `agentteams.git_exec`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.known`, `agentteams.vulnscan.osv`, `agentteams.vulnscan.report` | `agentteams.vulnscan.daily`, `agentteams.vulnscan.known_cli` |
| `agentteams.vulnscan.ledger` | `agentteams.vulnscan.paths` | `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.effectiveness`, `agentteams.vulnscan.escalations`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.executor_guard`, `agentteams.vulnscan.executor_serve`, `agentteams.vulnscan.executor_supersede`, `agentteams.vulnscan.handoff`, `agentteams.vulnscan.handoff_lapse`, `agentteams.vulnscan.handoff_stale`, `agentteams.vulnscan.project_cli`, `agentteams.vulnscan.publish`, `agentteams.vulnscan.review`, `agentteams.vulnscan.runtime_patch`, `agentteams.vulnscan.server_apply`, `agentteams.vulnscan.verify`, `agentteams.vulnscan.writer_prs` |
| `agentteams.vulnscan.lockfiles` | — | `agentteams.vulnscan.fix`, `agentteams.vulnscan.manifests` |
| `agentteams.vulnscan.manifests` | `agentteams.vulnscan.lockfiles`, `agentteams.vulnscan.npm_major`, `agentteams.vulnscan.versions` | `agentteams.vulnscan.actions`, `agentteams.vulnscan.cargo_fix`, `agentteams.vulnscan.checkout_freshness`, `agentteams.vulnscan.coverage`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.engine`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.executor_guard`, `agentteams.vulnscan.fix`, `agentteams.vulnscan.image_fix`, `agentteams.vulnscan.images`, `agentteams.vulnscan.npm_groups`, `agentteams.vulnscan.npm_kept`, `agentteams.vulnscan.npm_ops`, `agentteams.vulnscan.worktree_fixes`, `agentteams.vulnscan.writer_prs` |
| `agentteams.vulnscan.mcp` | `agentteams.vulnscan.ops`, `agentteams.vulnscan.repo_alias`, `agentteams.vulnscan.report_store` | `agentteams.vulnscan.agent_drivers_codex`, `agentteams.vulnscan.agent_drivers_copilot`, `agentteams.vulnscan.executor_guard`, `agentteams.vulnscan.selftest_canary` |
| `agentteams.vulnscan.merge_digest` | — | `agentteams.vulnscan.daily`, `agentteams.vulnscan.effectiveness` |
| `agentteams.vulnscan.notes` | `agentteams.vulnscan.executor`, `agentteams.vulnscan.paths` | `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.known_cli`, `agentteams.vulnscan.operator_cli`, `agentteams.vulnscan.review` |
| `agentteams.vulnscan.notify` | `agentteams.vulnscan.escalations` | `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.effectiveness`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.executor_serve`, `agentteams.vulnscan.remediation_status` |
| `agentteams.vulnscan.npm_groups` | `agentteams.vulnscan.manifests` | `agentteams.vulnscan.fix`, `agentteams.vulnscan.npm_ops`, `agentteams.vulnscan.writer_prs` |
| `agentteams.vulnscan.npm_kept` | `agentteams.vulnscan.manifests` | `agentteams.vulnscan.fix` |
| `agentteams.vulnscan.npm_major` | — | `agentteams.vulnscan.executor`, `agentteams.vulnscan.executor_guard`, `agentteams.vulnscan.fix`, `agentteams.vulnscan.manifests`, `agentteams.vulnscan.npm_ops` |
| `agentteams.vulnscan.npm_ops` | `agentteams.atomicio`, `agentteams.vulnscan._http`, `agentteams.vulnscan.manifests`, `agentteams.vulnscan.npm_groups`, `agentteams.vulnscan.npm_major`, `agentteams.vulnscan.osv`, `agentteams.vulnscan.project_policy`, `agentteams.vulnscan.subproc_confine` | `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.cargo_fix`, `agentteams.vulnscan.executor_guard`, `agentteams.vulnscan.fix`, `agentteams.vulnscan.image_fix` |
| `agentteams.vulnscan.offnpm_sources` | `agentteams.vulnscan.osv`, `agentteams.vulnscan.specifiers`, `agentteams.vulnscan.versions` | `agentteams.vulnscan.engine` |
| `agentteams.vulnscan.open_prs` | `agentteams.vulnscan.executor_env` | `agentteams.vulnscan.executor`, `agentteams.vulnscan.handoff_lapse`, `agentteams.vulnscan.image_fix`, `agentteams.vulnscan.writer_prs` |
| `agentteams.vulnscan.operator_cli` | `agentteams.cli.decision_log`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.debrief`, `agentteams.vulnscan.escalations`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.notes`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.publish` | `agentteams.vulnscan.__main__`, `agentteams.vulnscan.known_cli` |
| `agentteams.vulnscan.ops` | — | `agentteams.vulnscan.__main__`, `agentteams.vulnscan.effectiveness`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.executor_guard`, `agentteams.vulnscan.executor_serve`, `agentteams.vulnscan.executor_supersede`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.mcp`, `agentteams.vulnscan.project_cli`, `agentteams.vulnscan.retry_guard` |
| `agentteams.vulnscan.osv` | `agentteams.vulnscan._http`, `agentteams.vulnscan.cvss`, `agentteams.vulnscan.specifiers`, `agentteams.vulnscan.versions` | `agentteams.vulnscan.cargo_fix`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.distro_verdict`, `agentteams.vulnscan.effectiveness`, `agentteams.vulnscan.engine`, `agentteams.vulnscan.fix`, `agentteams.vulnscan.kev`, `agentteams.vulnscan.known_report`, `agentteams.vulnscan.npm_ops`, `agentteams.vulnscan.offnpm_sources`, `agentteams.vulnscan.project_cli`, `agentteams.vulnscan.report`, `agentteams.vulnscan.runtimes`, `agentteams.vulnscan.writer_prs` |
| `agentteams.vulnscan.paths` | — | `agentteams.vulnscan.__main__`, `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.debrief`, `agentteams.vulnscan.docker_readiness`, `agentteams.vulnscan.effectiveness`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.executor_env`, `agentteams.vulnscan.gateway_context`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.handoff`, `agentteams.vulnscan.host_change`, `agentteams.vulnscan.infra_retry`, `agentteams.vulnscan.known`, `agentteams.vulnscan.known_cli`, `agentteams.vulnscan.ledger`, `agentteams.vulnscan.notes`, `agentteams.vulnscan.operator_cli`, `agentteams.vulnscan.project_cli`, `agentteams.vulnscan.publish`, `agentteams.vulnscan.registry`, `agentteams.vulnscan.retry_guard`, `agentteams.vulnscan.review`, `agentteams.vulnscan.runtime_patch`, `agentteams.vulnscan.scan_mirror`, `agentteams.vulnscan.schedule`, `agentteams.vulnscan.server_apply`, `agentteams.vulnscan.subproc_confine`, `agentteams.vulnscan.subproc_confine_ssh`, `agentteams.vulnscan.team_dir`, `agentteams.vulnscan.tools_image`, `agentteams.vulnscan.verify` |
| `agentteams.vulnscan.private_sources` | — | `agentteams.vulnscan.engine`, `agentteams.vulnscan.fix` |
| `agentteams.vulnscan.project_cli` | `agentteams.launcher_lineage`, `agentteams.vulnscan.coverage`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.ledger`, `agentteams.vulnscan.ops`, `agentteams.vulnscan.osv`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.project_policy`, `agentteams.vulnscan.registry`, `agentteams.vulnscan.report` | `agentteams.vulnscan.__main__` |
| `agentteams.vulnscan.project_policy` | `agentteams.fleet` | `agentteams._fleet_report`, `agentteams.branch_model`, `agentteams.cli.app`, `agentteams.cli.generate`, `agentteams.fleet`, `agentteams.vulnscan.cargo_fix`, `agentteams.vulnscan.coverage`, `agentteams.vulnscan.engine`, `agentteams.vulnscan.executor_guard`, `agentteams.vulnscan.fix`, `agentteams.vulnscan.gateway_context`, `agentteams.vulnscan.handoff`, `agentteams.vulnscan.image_fix`, `agentteams.vulnscan.npm_ops`, `agentteams.vulnscan.project_cli` |
| `agentteams.vulnscan.publish` | `agentteams.cli.decision_log`, `agentteams.cli.signed_ledger`, `agentteams.scan`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.ledger`, `agentteams.vulnscan.paths` | `agentteams.vulnscan.checkout_freshness`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.effectiveness`, `agentteams.vulnscan.executor_guard`, `agentteams.vulnscan.executor_pr`, `agentteams.vulnscan.executor_supersede`, `agentteams.vulnscan.operator_cli`, `agentteams.vulnscan.review` |
| `agentteams.vulnscan.registry` | `agentteams.fleet`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.paths` | `agentteams.vulnscan.coverage`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.executor_guard`, `agentteams.vulnscan.gateway_context`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.project_cli`, `agentteams.vulnscan.scan_mirror`, `agentteams.vulnscan.verify` |
| `agentteams.vulnscan.remediation_report` | — | `agentteams.vulnscan.__main__` |
| `agentteams.vulnscan.remediation_status` | `agentteams.vulnscan.docker_readiness`, `agentteams.vulnscan.escalations`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.notify`, `agentteams.vulnscan.schedule`, `agentteams.vulnscan.subproc_confine` | `agentteams.vulnscan.daily` |
| `agentteams.vulnscan.repo_alias` | — | `agentteams.vulnscan.daily`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.executor_guard`, `agentteams.vulnscan.mcp` |
| `agentteams.vulnscan.report` | `agentteams.vulnscan`, `agentteams.vulnscan.osv`, `agentteams.vulnscan.versions` | `agentteams.vulnscan.__main__`, `agentteams.vulnscan.actions`, `agentteams.vulnscan.checkout_freshness`, `agentteams.vulnscan.coverage`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.distro_verdict`, `agentteams.vulnscan.effectiveness`, `agentteams.vulnscan.engine`, `agentteams.vulnscan.image_fix`, `agentteams.vulnscan.images`, `agentteams.vulnscan.infra_retry`, `agentteams.vulnscan.kev`, `agentteams.vulnscan.known`, `agentteams.vulnscan.known_cli`, `agentteams.vulnscan.known_report`, `agentteams.vulnscan.project_cli`, `agentteams.vulnscan.review`, `agentteams.vulnscan.scan_mirror`, `agentteams.vulnscan.server_fixplan`, `agentteams.vulnscan.verify` |
| `agentteams.vulnscan.report_store` | `agentteams.vulnscan.agent_run` | `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.mcp`, `agentteams.vulnscan.review`, `agentteams.vulnscan.run_records` |
| `agentteams.vulnscan.retry_guard` | `agentteams.vulnscan.daily`, `agentteams.vulnscan.engine`, `agentteams.vulnscan.ops`, `agentteams.vulnscan.paths` | `agentteams.vulnscan.effectiveness`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.executor_guard`, `agentteams.vulnscan.executor_serve`, `agentteams.vulnscan.handoff_lapse`, `agentteams.vulnscan.image_fix` |
| `agentteams.vulnscan.review` | `agentteams.vulnscan.agent_settings`, `agentteams.vulnscan.coverage`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.escalations`, `agentteams.vulnscan.gateway_context`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.ledger`, `agentteams.vulnscan.notes`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.publish`, `agentteams.vulnscan.report`, `agentteams.vulnscan.report_store`, `agentteams.vulnscan.run_records`, `agentteams.vulnscan.subproc_confine` | `agentteams.vulnscan.__main__`, `agentteams.vulnscan.daily` |
| `agentteams.vulnscan.run_records` | `agentteams.vulnscan.report_store` | `agentteams.vulnscan.agent_run`, `agentteams.vulnscan.review` |
| `agentteams.vulnscan.runtime_patch` | `agentteams.vulnscan.engine`, `agentteams.vulnscan.escalations`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.executor_env`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.grant_v2`, `agentteams.vulnscan.host_plan`, `agentteams.vulnscan.ledger`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.runtimes` | `agentteams.vulnscan.executor`, `agentteams.vulnscan.host_change` |
| `agentteams.vulnscan.runtimes` | `agentteams.vulnscan._http`, `agentteams.vulnscan.osv`, `agentteams.vulnscan.versions` | `agentteams.vulnscan.engine`, `agentteams.vulnscan.image_fix`, `agentteams.vulnscan.images`, `agentteams.vulnscan.runtime_patch` |
| `agentteams.vulnscan.scan_mirror` | `agentteams.atomicio`, `agentteams.gitdirs`, `agentteams.vulnscan.coverage`, `agentteams.vulnscan.engine`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.fix`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.registry`, `agentteams.vulnscan.report` | `agentteams.vulnscan.__main__`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.verify` |
| `agentteams.vulnscan.schedule` | `agentteams.vulnscan.paths` | `agentteams.vulnscan.__main__`, `agentteams.vulnscan.remediation_status` |
| `agentteams.vulnscan.selftest_canary` | `agentteams.vulnscan.gateway_dialects`, `agentteams.vulnscan.mcp` | `agentteams.vulnscan.selftest_cli` |
| `agentteams.vulnscan.selftest_cli` | `agentteams.vulnscan.agent_drivers_codex`, `agentteams.vulnscan.agent_drivers_copilot`, `agentteams.vulnscan.agent_recipe`, `agentteams.vulnscan.selftest_canary` | — |
| `agentteams.vulnscan.selftest_probe` | — | `agentteams.vulnscan.agent_drivers`, `agentteams.vulnscan.agent_run` |
| `agentteams.vulnscan.server_apply` | `agentteams.cli.security_gate`, `agentteams.vulnscan.engine`, `agentteams.vulnscan.escalations`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.executor_env`, `agentteams.vulnscan.grant`, `agentteams.vulnscan.grant_v2`, `agentteams.vulnscan.host_plan`, `agentteams.vulnscan.ledger`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.subproc_confine`, `agentteams.vulnscan.subproc_confine_ssh` | `agentteams.vulnscan.executor`, `agentteams.vulnscan.host_change` |
| `agentteams.vulnscan.server_fixplan` | `agentteams.vulnscan.report` | `agentteams.vulnscan.daily` |
| `agentteams.vulnscan.specifiers` | `agentteams.vulnscan.versions` | `agentteams.vulnscan.engine`, `agentteams.vulnscan.offnpm_sources`, `agentteams.vulnscan.osv` |
| `agentteams.vulnscan.subproc_confine` | `agentteams.vulnscan.docker_readiness`, `agentteams.vulnscan.paths` | `agentteams.vulnscan.cargo_fix`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.docker_readiness`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.executor_serve`, `agentteams.vulnscan.fix`, `agentteams.vulnscan.gateway_context`, `agentteams.vulnscan.host_change`, `agentteams.vulnscan.infra_retry`, `agentteams.vulnscan.npm_ops`, `agentteams.vulnscan.remediation_status`, `agentteams.vulnscan.review`, `agentteams.vulnscan.server_apply`, `agentteams.vulnscan.subproc_confine_ssh`, `agentteams.vulnscan.tools_image`, `agentteams.vulnscan.verify`, `agentteams.vulnscan.worktree_fixes` |
| `agentteams.vulnscan.subproc_confine_ssh` | `agentteams.atomicio`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.subproc_confine` | `agentteams.vulnscan.daily`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.gateway_context`, `agentteams.vulnscan.infra_retry`, `agentteams.vulnscan.server_apply` |
| `agentteams.vulnscan.team_dir` | `agentteams.frameworks._write_roots`, `agentteams.vulnscan.agent_upstreams`, `agentteams.vulnscan.paths` | `agentteams.vulnscan.agent_run` |
| `agentteams.vulnscan.tools_image` | `agentteams.vulnscan.paths`, `agentteams.vulnscan.subproc_confine` | `agentteams.vulnscan.__main__`, `agentteams.vulnscan.docker_readiness` |
| `agentteams.vulnscan.verify` | `agentteams.vulnscan.coverage`, `agentteams.vulnscan.daily`, `agentteams.vulnscan.effectiveness`, `agentteams.vulnscan.ledger`, `agentteams.vulnscan.paths`, `agentteams.vulnscan.registry`, `agentteams.vulnscan.report`, `agentteams.vulnscan.scan_mirror`, `agentteams.vulnscan.subproc_confine` | `agentteams.vulnscan.__main__` |
| `agentteams.vulnscan.versions` | — | `agentteams.vulnscan.cargo_fix`, `agentteams.vulnscan.distro_verdict`, `agentteams.vulnscan.engine`, `agentteams.vulnscan.fix`, `agentteams.vulnscan.image_fix`, `agentteams.vulnscan.manifests`, `agentteams.vulnscan.offnpm_sources`, `agentteams.vulnscan.osv`, `agentteams.vulnscan.report`, `agentteams.vulnscan.runtimes`, `agentteams.vulnscan.specifiers`, `agentteams.vulnscan.writer_prs` |
| `agentteams.vulnscan.worktree_fixes` | `agentteams.vulnscan.daily`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.fix`, `agentteams.vulnscan.manifests`, `agentteams.vulnscan.subproc_confine` | `agentteams.vulnscan.daily` |
| `agentteams.vulnscan.writer_prs` | `agentteams.vulnscan._http`, `agentteams.vulnscan.executor_env`, `agentteams.vulnscan.ledger`, `agentteams.vulnscan.manifests`, `agentteams.vulnscan.npm_groups`, `agentteams.vulnscan.open_prs`, `agentteams.vulnscan.osv`, `agentteams.vulnscan.versions` | `agentteams.vulnscan.cargo_fix`, `agentteams.vulnscan.executor`, `agentteams.vulnscan.fix` |
| `agentteams.wasm_agent` | `agentteams.wasm_agent.budget`, `agentteams.wasm_agent.host`, `agentteams.wasm_agent.launch`, `agentteams.wasm_agent.protocol`, `agentteams.wasm_agent.transcript` | — |
| `agentteams.wasm_agent.broker` | `agentteams.wasm_agent.protocol`, `agentteams.wasm_agent.tools` | `agentteams.wasm_agent.child_runs`, `agentteams.wasm_agent.delegation`, `agentteams.wasm_agent.host`, `agentteams.wasm_agent.launch`, `agentteams.wasm_agent.stage1` |
| `agentteams.wasm_agent.budget` | — | `agentteams.wasm_agent`, `agentteams.wasm_agent.delegation`, `agentteams.wasm_agent.host`, `agentteams.wasm_agent.launch`, `agentteams.wasm_agent.mediation`, `agentteams.wasm_agent.stage1`, `agentteams.wasm_agent.team` |
| `agentteams.wasm_agent.child_runs` | `agentteams.wasm_agent.broker`, `agentteams.wasm_agent.delegation`, `agentteams.wasm_agent.team`, `agentteams.wasm_agent.transcript`, `agentteams.wasm_exec` | `agentteams.wasm_agent.launch` |
| `agentteams.wasm_agent.delegation` | `agentteams.frameworks._wasm_tool_scoping`, `agentteams.wasm_agent.broker`, `agentteams.wasm_agent.budget`, `agentteams.wasm_agent.host`, `agentteams.wasm_agent.protocol`, `agentteams.wasm_agent.stage1`, `agentteams.wasm_agent.team`, `agentteams.wasm_agent.tools`, `agentteams.wasm_agent.transcript`, `agentteams.wasm_exec` | `agentteams.cli.wasm_agent_commands`, `agentteams.wasm_agent.child_runs`, `agentteams.wasm_agent.host`, `agentteams.wasm_agent.launch`, `agentteams.wasm_agent.stage1`, `agentteams.wasm_agent.team` |
| `agentteams.wasm_agent.guest_source` | — | `agentteams.wasm_agent.launch`, `agentteams.wasm_agent.team` |
| `agentteams.wasm_agent.host` | `agentteams.model_providers`, `agentteams.wasm_agent.broker`, `agentteams.wasm_agent.budget`, `agentteams.wasm_agent.delegation`, `agentteams.wasm_agent.mediation`, `agentteams.wasm_agent.protocol`, `agentteams.wasm_agent.tools`, `agentteams.wasm_agent.transcript` | `agentteams.wasm_agent`, `agentteams.wasm_agent.delegation`, `agentteams.wasm_agent.launch`, `agentteams.wasm_agent.stage1`, `agentteams.wasm_agent.team` |
| `agentteams.wasm_agent.launch` | `agentteams`, `agentteams._sandbox_profiles`, `agentteams.model_providers`, `agentteams.vulnscan.gateway_dlp`, `agentteams.wasm_agent.broker`, `agentteams.wasm_agent.budget`, `agentteams.wasm_agent.child_runs`, `agentteams.wasm_agent.delegation`, `agentteams.wasm_agent.guest_source`, `agentteams.wasm_agent.host`, `agentteams.wasm_agent.protocol`, `agentteams.wasm_agent.transcript`, `agentteams.wasm_exec`, `agentteams.wasm_guests`, `agentteams.wasm_runtime` | `agentteams.cli.wasm_agent_commands`, `agentteams.wasm_agent` |
| `agentteams.wasm_agent.mediation` | `agentteams.model_providers`, `agentteams.vulnscan.gateway_dialects`, `agentteams.vulnscan.gateway_dlp`, `agentteams.wasm_agent.budget`, `agentteams.wasm_agent.protocol`, `agentteams.wasm_agent.transcript` | `agentteams.wasm_agent.host` |
| `agentteams.wasm_agent.protocol` | — | `agentteams.wasm_agent`, `agentteams.wasm_agent.broker`, `agentteams.wasm_agent.delegation`, `agentteams.wasm_agent.host`, `agentteams.wasm_agent.launch`, `agentteams.wasm_agent.mediation`, `agentteams.wasm_agent.stage1`, `agentteams.wasm_agent.tools`, `agentteams.wasm_agent.transcript` |
| `agentteams.wasm_agent.stage1` | `agentteams.model_providers`, `agentteams.wasm_agent.broker`, `agentteams.wasm_agent.budget`, `agentteams.wasm_agent.delegation`, `agentteams.wasm_agent.host`, `agentteams.wasm_agent.protocol`, `agentteams.wasm_agent.transcript`, `agentteams.wasm_exec` | `agentteams.wasm_agent.delegation` |
| `agentteams.wasm_agent.team` | `agentteams._sandbox_profiles`, `agentteams.atomicio`, `agentteams.frameworks._wasm_tool_scoping`, `agentteams.model_providers`, `agentteams.sandbox_state`, `agentteams.sandbox_tokens`, `agentteams.slugs`, `agentteams.vulnscan.gateway_dialects`, `agentteams.wasm_agent.budget`, `agentteams.wasm_agent.delegation`, `agentteams.wasm_agent.guest_source`, `agentteams.wasm_agent.host`, `agentteams.wasm_agent.tools`, `agentteams.wasm_agent.transcript`, `agentteams.wasm_exec` | `agentteams.analyze`, `agentteams.cli.wasm_agent_commands`, `agentteams.frameworks._wasm_team_docs`, `agentteams.frameworks.wasm`, `agentteams.wasm_agent.child_runs`, `agentteams.wasm_agent.delegation` |
| `agentteams.wasm_agent.tools` | `agentteams.model_providers`, `agentteams.wasm_agent.protocol` | `agentteams.wasm_agent.broker`, `agentteams.wasm_agent.delegation`, `agentteams.wasm_agent.host`, `agentteams.wasm_agent.team` |
| `agentteams.wasm_agent.transcript` | `agentteams.atomicio`, `agentteams.wasm_agent.protocol` | `agentteams.cli.wasm_agent_commands`, `agentteams.wasm_agent`, `agentteams.wasm_agent.child_runs`, `agentteams.wasm_agent.delegation`, `agentteams.wasm_agent.host`, `agentteams.wasm_agent.launch`, `agentteams.wasm_agent.mediation`, `agentteams.wasm_agent.stage1`, `agentteams.wasm_agent.team` |
| `agentteams.wasm_config` | `agentteams._sandbox_profiles`, `agentteams.capability_map`, `agentteams.cli.governance_targets`, `agentteams.cli.sandbox_effects`, `agentteams.frameworks._write_roots`, `agentteams.host_features`, `agentteams.sandbox_state`, `agentteams.slugs`, `agentteams.wasm_exec`, `agentteams.wasm_guests` | `agentteams.cli.generate`, `agentteams.cli.os_sandbox_switch`, `agentteams.cli.standalone_modes`, `agentteams.cli.wasm_sandbox_switch`, `agentteams.frameworks._codex_wasm_gate`, `agentteams.frameworks._control_plane_protect`, `agentteams.frameworks._wasm_wiring`, `agentteams.frameworks.wasm`, `agentteams.manifest_format`, `agentteams.multi_sync`, `agentteams.runner_wasm`, `agentteams.sandbox_projection`, `agentteams.sandbox_state`, `agentteams.wasm_enforcement`, `agentteams.wasm_mcp`, `agentteams.wasm_policy` |
| `agentteams.wasm_enforcement` | `agentteams.cli.render_pipeline`, `agentteams.frameworks._codex_role_gate_emit`, `agentteams.frameworks._codex_sandbox_emit`, `agentteams.frameworks._codex_wasm_gate`, `agentteams.frameworks._control_plane_protect`, `agentteams.frameworks._sandbox_drift`, `agentteams.frameworks._wasm_wiring`, `agentteams.frameworks._write_roots`, `agentteams.frameworks.claude`, `agentteams.frameworks.goose_recipe_read`, `agentteams.frameworks.goose_tool_scoping`, `agentteams.sandbox_state`, `agentteams.wasm_config`, `agentteams.wasm_mcp`, `agentteams.write_policy` | `agentteams.cli.os_sandbox_switch`, `agentteams.cli.render_pipeline`, `agentteams.cli.standalone_modes`, `agentteams.cli.wasm_sandbox_switch`, `agentteams.convert`, `agentteams.frameworks._codex_wasm_gate`, `agentteams.frameworks.claude`, `agentteams.frameworks.goose_recipe_grants`, `agentteams.interop` |
| `agentteams.wasm_exec` | — | `agentteams._wasm_session_bench`, `agentteams.cli.wasm_agent_commands`, `agentteams.cli.wasm_sandbox_switch`, `agentteams.runner_wasm`, `agentteams.sandbox_state`, `agentteams.wasm_agent.child_runs`, `agentteams.wasm_agent.delegation`, `agentteams.wasm_agent.launch`, `agentteams.wasm_agent.stage1`, `agentteams.wasm_agent.team`, `agentteams.wasm_config`, `agentteams.wasm_mcp`, `agentteams.wasm_session` |
| `agentteams.wasm_guests` | — | `agentteams.runner_wasm`, `agentteams.wasm_agent.launch`, `agentteams.wasm_config` |
| `agentteams.wasm_mcp` | `agentteams.frameworks._control_plane_protect`, `agentteams.frameworks._sandbox_drift`, `agentteams.frameworks._wasm_wiring`, `agentteams.runner_mcp`, `agentteams.sandbox_state`, `agentteams.wasm_config`, `agentteams.wasm_exec`, `agentteams.wasm_runtime` | `agentteams.cli.artifacts`, `agentteams.codex_mcp_emit`, `agentteams.frameworks._wasm_wiring`, `agentteams.frameworks.claude`, `agentteams.frameworks.goose_recipe_grants`, `agentteams.grok_config_emit`, `agentteams.wasm_enforcement`, `agentteams.wasm_policy` |
| `agentteams.wasm_pins` | — | `agentteams._doctor_wasm`, `agentteams._wasm_archive`, `agentteams._wasm_pin_update`, `agentteams.wasm_runtime` |
| `agentteams.wasm_policy` | `agentteams.cli.sandbox_effects`, `agentteams.frameworks._wasm_wiring`, `agentteams.wasm_config`, `agentteams.wasm_mcp` | `agentteams.analyze`, `agentteams.cli.render_pipeline` |
| `agentteams.wasm_runtime` | `agentteams._wasm_archive`, `agentteams._wasm_pin_update`, `agentteams.git_exec`, `agentteams.wasm_pins` | `agentteams._doctor_wasm`, `agentteams._wasm_pin_update`, `agentteams.cli.wasm_agent_commands`, `agentteams.cli.wasm_commands`, `agentteams.runner_wasm`, `agentteams.wasm_agent.launch`, `agentteams.wasm_mcp`, `agentteams.wasm_session` |
| `agentteams.wasm_session` | `agentteams`, `agentteams._sandbox_profiles`, `agentteams._wasm_session_bench`, `agentteams.update_lock`, `agentteams.wasm_exec`, `agentteams.wasm_runtime` | `agentteams._wasm_session_bench` |
| `agentteams.whole_body_migration` | `agentteams.fence_twins`, `agentteams.fences`, `agentteams.scan`, `agentteams.unfenced`, `agentteams.user_regions` | `agentteams.fences`, `agentteams.fleet` |
| `agentteams.write_policy` | — | `agentteams.agent_runtime`, `agentteams.analyze`, `agentteams.audit_agent_contract`, `agentteams.auto_governance`, `agentteams.cli.artifacts`, `agentteams.cli.generate`, `agentteams.cli.render_pipeline`, `agentteams.cli.standalone_modes`, `agentteams.frameworks._claude_model`, `agentteams.frameworks._codex_role_gate_emit`, `agentteams.frameworks._codex_wasm_gate`, `agentteams.frameworks.claude`, `agentteams.frameworks.goose`, `agentteams.frameworks.goose_recipe_grants`, `agentteams.frozen_team_spec`, `agentteams.interop`, `agentteams.interop_grant_check`, `agentteams.interop_write_policy`, `agentteams.mcp_detect`, `agentteams.wasm_enforcement` |
| `agentteams.yaml_frontmatter` | — | `agentteams.adopted_agents`, `agentteams.bridge_sources`, `agentteams.canonical`, `agentteams.capability_map`, `agentteams.cli.adopt_only`, `agentteams.copilot_body_limit`, `agentteams.doctor`, `agentteams.frameworks._claude_model`, `agentteams.frameworks.agents_md`, `agentteams.frameworks.antigravity`, `agentteams.frameworks.base`, `agentteams.frameworks.claude`, `agentteams.frameworks.codex`, `agentteams.frameworks.copilot_cli`, `agentteams.frameworks.copilot_vscode`, `agentteams.frameworks.goose_recipe_emit`, `agentteams.frameworks.grok`, `agentteams.frameworks.wasm`, `agentteams.front_matter_reconcile`, `agentteams.graph_inputs`, `agentteams.interop`, `agentteams.interop_grant_check`, `agentteams.interop_helpers` |

---

## External Dependencies

Third-party (non-stdlib) top-level packages imported by the mapped package:

`PIL`, `_term_text`, `cryptography`, `cv2`, `httpx`, `jsonschema`, `numpy`, `playwright`, `pypdf`, `pytesseract`, `referencing`, `setuptools`, `yaml`

**Repo-local (outside the mapped package):** `build_team`

---

## Diagram Source

<details>
<summary>Mermaid &amp; DOT source for the diagram above</summary>

```mermaid
flowchart LR
    classDef root fill:#e8eefb,stroke:#1b3fa0,color:#000
    classDef sub  fill:#eef6ee,stroke:#3f8f4f,color:#000
    agentteams["agentteams"]
    class agentteams root
    agentteams_cli["agentteams.cli"]
    class agentteams_cli sub
    agentteams_collab_watch["agentteams.collab_watch"]
    class agentteams_collab_watch sub
    agentteams_comm_graph["agentteams.comm_graph"]
    class agentteams_comm_graph sub
    agentteams_data["agentteams.data"]
    class agentteams_data sub
    agentteams_data_vulnscan_tools["agentteams.data.vulnscan_tools"]
    class agentteams_data_vulnscan_tools sub
    agentteams_data_wasm_probes["agentteams.data.wasm_probes"]
    class agentteams_data_wasm_probes sub
    agentteams_enrich["agentteams.enrich"]
    class agentteams_enrich sub
    agentteams_eval_adapters["agentteams.eval_adapters"]
    class agentteams_eval_adapters sub
    agentteams_frameworks["agentteams.frameworks"]
    class agentteams_frameworks sub
    agentteams_mcp_servers["agentteams.mcp_servers"]
    class agentteams_mcp_servers sub
    agentteams_model_providers["agentteams.model_providers"]
    class agentteams_model_providers sub
    agentteams_redteam["agentteams.redteam"]
    class agentteams_redteam sub
    agentteams_research["agentteams.research"]
    class agentteams_research sub
    agentteams_vulnscan["agentteams.vulnscan"]
    class agentteams_vulnscan sub
    agentteams_wasm_agent["agentteams.wasm_agent"]
    class agentteams_wasm_agent sub
    agentteams --> agentteams_cli
    agentteams --> agentteams_collab_watch
    agentteams --> agentteams_enrich
    agentteams --> agentteams_frameworks
    agentteams --> agentteams_mcp_servers
    agentteams --> agentteams_model_providers
    agentteams --> agentteams_redteam
    agentteams --> agentteams_research
    agentteams --> agentteams_vulnscan
    agentteams --> agentteams_wasm_agent
    agentteams_cli --> agentteams
    agentteams_cli --> agentteams_frameworks
    agentteams_cli --> agentteams_redteam
    agentteams_cli --> agentteams_vulnscan
    agentteams_cli --> agentteams_wasm_agent
    agentteams_collab_watch --> agentteams
    agentteams_collab_watch --> agentteams_cli
    agentteams_comm_graph --> agentteams
    agentteams_enrich --> agentteams
    agentteams_enrich --> agentteams_frameworks
    agentteams_frameworks --> agentteams
    agentteams_frameworks --> agentteams_cli
    agentteams_frameworks --> agentteams_wasm_agent
    agentteams_mcp_servers --> agentteams
    agentteams_mcp_servers --> agentteams_cli
    agentteams_model_providers --> agentteams
    agentteams_model_providers --> agentteams_vulnscan
    agentteams_redteam --> agentteams
    agentteams_redteam --> agentteams_frameworks
    agentteams_redteam --> agentteams_research
    agentteams_research --> agentteams
    agentteams_vulnscan --> agentteams
    agentteams_vulnscan --> agentteams_cli
    agentteams_vulnscan --> agentteams_frameworks
    agentteams_wasm_agent --> agentteams
    agentteams_wasm_agent --> agentteams_frameworks
    agentteams_wasm_agent --> agentteams_vulnscan
```

```dot
digraph "agentteams architecture" {
    rankdir=LR;
    node [fontname="Helvetica", fontsize=11, shape=box, style="rounded,filled", fillcolor="#eef6ee"];
    edge [fontsize=9];
    "agentteams" [fillcolor="#e8eefb"];
    "agentteams.cli" [fillcolor="#eef6ee"];
    "agentteams.collab_watch" [fillcolor="#eef6ee"];
    "agentteams.comm_graph" [fillcolor="#eef6ee"];
    "agentteams.data" [fillcolor="#eef6ee"];
    "agentteams.data.vulnscan_tools" [fillcolor="#eef6ee"];
    "agentteams.data.wasm_probes" [fillcolor="#eef6ee"];
    "agentteams.enrich" [fillcolor="#eef6ee"];
    "agentteams.eval_adapters" [fillcolor="#eef6ee"];
    "agentteams.frameworks" [fillcolor="#eef6ee"];
    "agentteams.mcp_servers" [fillcolor="#eef6ee"];
    "agentteams.model_providers" [fillcolor="#eef6ee"];
    "agentteams.redteam" [fillcolor="#eef6ee"];
    "agentteams.research" [fillcolor="#eef6ee"];
    "agentteams.vulnscan" [fillcolor="#eef6ee"];
    "agentteams.wasm_agent" [fillcolor="#eef6ee"];
    "agentteams" -> "agentteams.cli";
    "agentteams" -> "agentteams.collab_watch";
    "agentteams" -> "agentteams.enrich";
    "agentteams" -> "agentteams.frameworks";
    "agentteams" -> "agentteams.mcp_servers";
    "agentteams" -> "agentteams.model_providers";
    "agentteams" -> "agentteams.redteam";
    "agentteams" -> "agentteams.research";
    "agentteams" -> "agentteams.vulnscan";
    "agentteams" -> "agentteams.wasm_agent";
    "agentteams.cli" -> "agentteams";
    "agentteams.cli" -> "agentteams.frameworks";
    "agentteams.cli" -> "agentteams.redteam";
    "agentteams.cli" -> "agentteams.vulnscan";
    "agentteams.cli" -> "agentteams.wasm_agent";
    "agentteams.collab_watch" -> "agentteams";
    "agentteams.collab_watch" -> "agentteams.cli";
    "agentteams.comm_graph" -> "agentteams";
    "agentteams.enrich" -> "agentteams";
    "agentteams.enrich" -> "agentteams.frameworks";
    "agentteams.frameworks" -> "agentteams";
    "agentteams.frameworks" -> "agentteams.cli";
    "agentteams.frameworks" -> "agentteams.wasm_agent";
    "agentteams.mcp_servers" -> "agentteams";
    "agentteams.mcp_servers" -> "agentteams.cli";
    "agentteams.model_providers" -> "agentteams";
    "agentteams.model_providers" -> "agentteams.vulnscan";
    "agentteams.redteam" -> "agentteams";
    "agentteams.redteam" -> "agentteams.frameworks";
    "agentteams.redteam" -> "agentteams.research";
    "agentteams.research" -> "agentteams";
    "agentteams.vulnscan" -> "agentteams";
    "agentteams.vulnscan" -> "agentteams.cli";
    "agentteams.vulnscan" -> "agentteams.frameworks";
    "agentteams.wasm_agent" -> "agentteams";
    "agentteams.wasm_agent" -> "agentteams.frameworks";
    "agentteams.wasm_agent" -> "agentteams.vulnscan";
}
```

</details>

---

## JSON (module-level)

```json
{
  "root_package": "agentteams",
  "modules": {
    "agentteams": {
      "package": "agentteams",
      "path": "agentteams/__init__.py",
      "is_package": true,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._agent_stub_check": {
      "package": "agentteams",
      "path": "agentteams/_agent_stub_check.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.registry",
        "agentteams.sync_pin"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._agents_md_reference_projection": {
      "package": "agentteams",
      "path": "agentteams/_agents_md_reference_projection.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.agents_md_order",
        "agentteams.frameworks._agents_md_ownership",
        "agentteams.rules_projection",
        "agentteams.unfenced",
        "agentteams.user_regions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._api_impact_categories": {
      "package": "agentteams",
      "path": "agentteams/_api_impact_categories.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._api_surface",
        "agentteams.api_impact"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._api_impact_checklist": {
      "package": "agentteams",
      "path": "agentteams/_api_impact_checklist.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._api_impact_range": {
      "package": "agentteams",
      "path": "agentteams/_api_impact_range.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._api_surface": {
      "package": "agentteams",
      "path": "agentteams/_api_surface.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._application_tester": {
      "package": "agentteams",
      "path": "agentteams/_application_tester.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._application_tester_contracts"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._application_tester_contracts": {
      "package": "agentteams",
      "path": "agentteams/_application_tester_contracts.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._archetype_placeholders": {
      "package": "agentteams",
      "path": "agentteams/_archetype_placeholders.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._build_meta": {
      "package": "agentteams",
      "path": "agentteams/_build_meta.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.git_exec"
      ],
      "external": [
        "setuptools"
      ],
      "repo_local": []
    },
    "agentteams._bus_db": {
      "package": "agentteams",
      "path": "agentteams/_bus_db.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._bus_db_ops",
        "agentteams._bus_db_rows",
        "agentteams._bus_db_schema",
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams._coord_identity",
        "agentteams._coord_notify",
        "agentteams._coord_team_discovery",
        "agentteams._local_db",
        "agentteams.coord"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._bus_db_ops": {
      "package": "agentteams",
      "path": "agentteams/_bus_db_ops.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._bus_db",
        "agentteams._bus_db_rows",
        "agentteams._bus_db_schema",
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams._coord_busdb_backend",
        "agentteams._coord_dual",
        "agentteams._coord_identity",
        "agentteams._coord_team_discovery"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._bus_db_rows": {
      "package": "agentteams",
      "path": "agentteams/_bus_db_rows.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_identity"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._bus_db_schema": {
      "package": "agentteams",
      "path": "agentteams/_bus_db_schema.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._bus_db_transfer": {
      "package": "agentteams",
      "path": "agentteams/_bus_db_transfer.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._bus_db",
        "agentteams._bus_db_ops",
        "agentteams._bus_db_rows",
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams._coord_dual",
        "agentteams._coord_notify",
        "agentteams._coord_team_discovery"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._bwrap_survivors": {
      "package": "agentteams",
      "path": "agentteams/_bwrap_survivors.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._sandbox_profiles"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_auto_spawn": {
      "package": "agentteams",
      "path": "agentteams/_coord_auto_spawn.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_identity",
        "agentteams._coord_team_discovery",
        "agentteams._coord_worker_sandbox",
        "agentteams.atomicio",
        "agentteams.cli._directive_paths",
        "agentteams.cli.artifacts",
        "agentteams.cli.management_directives"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_backend": {
      "package": "agentteams",
      "path": "agentteams/_coord_backend.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_bus",
        "agentteams._coord_busdb_backend",
        "agentteams._coord_dual",
        "agentteams._coord_identity",
        "agentteams._coord_notify",
        "agentteams.atomicio",
        "agentteams.coord",
        "agentteams.sandbox_handoff"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_bus": {
      "package": "agentteams",
      "path": "agentteams/_coord_bus.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_backend",
        "agentteams._coord_crypto",
        "agentteams._coord_identity",
        "agentteams._coord_quarantine",
        "agentteams.atomicio",
        "agentteams.coord"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_busdb_backend": {
      "package": "agentteams",
      "path": "agentteams/_coord_busdb_backend.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._bus_db",
        "agentteams._bus_db_ops",
        "agentteams._bus_db_transfer",
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams._coord_crypto",
        "agentteams._coord_identity",
        "agentteams._coord_notify",
        "agentteams._coord_team_discovery",
        "agentteams._local_db",
        "agentteams.coord"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_crypto": {
      "package": "agentteams",
      "path": "agentteams/_coord_crypto.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_bus",
        "agentteams._coord_keyring",
        "agentteams.coord"
      ],
      "external": [
        "cryptography"
      ],
      "repo_local": []
    },
    "agentteams._coord_daemon_receiver": {
      "package": "agentteams",
      "path": "agentteams/_coord_daemon_receiver.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_dispatch",
        "agentteams._coord_mode2b",
        "agentteams._coord_mode2b_supervisor",
        "agentteams._coord_receiver",
        "agentteams._coord_router",
        "agentteams._coord_runtime"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_dashboard_ci": {
      "package": "agentteams",
      "path": "agentteams/_coord_dashboard_ci.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.local_ci"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_dashboard_workflows": {
      "package": "agentteams",
      "path": "agentteams/_coord_dashboard_workflows.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._bus_db_ops",
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams._coord_dashboard_workflows_ui",
        "agentteams._coord_keyring",
        "agentteams._coord_team_discovery",
        "agentteams._coord_threads",
        "agentteams.comm_graph"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_dashboard_workflows_ui": {
      "package": "agentteams",
      "path": "agentteams/_coord_dashboard_workflows_ui.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_dispatch": {
      "package": "agentteams",
      "path": "agentteams/_coord_dispatch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams._coord_crypto",
        "agentteams._coord_fallback_runner",
        "agentteams._coord_identity",
        "agentteams._coord_lifecycle",
        "agentteams._coord_notify",
        "agentteams._coord_team_discovery",
        "agentteams.atomicio",
        "agentteams.cli._directive_paths",
        "agentteams.cli.management_directives",
        "agentteams.coord"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_dual": {
      "package": "agentteams",
      "path": "agentteams/_coord_dual.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._bus_db",
        "agentteams._bus_db_ops",
        "agentteams._coord_backend",
        "agentteams._coord_team_discovery",
        "agentteams._local_db"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_fallback_runner": {
      "package": "agentteams",
      "path": "agentteams/_coord_fallback_runner.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams._coord_crypto",
        "agentteams._coord_team_discovery",
        "agentteams._coord_threads",
        "agentteams._coord_worker_sandbox",
        "agentteams.atomicio",
        "agentteams.coord"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_fleet": {
      "package": "agentteams",
      "path": "agentteams/_coord_fleet.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._bus_db_ops",
        "agentteams._bus_db_transfer",
        "agentteams._coord_backend",
        "agentteams._coord_crypto",
        "agentteams._coord_fallback_runner",
        "agentteams._coord_runtime",
        "agentteams._coord_team_discovery",
        "agentteams.coord_daemon"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_identity": {
      "package": "agentteams",
      "path": "agentteams/_coord_identity.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.coord",
        "agentteams.sandbox_handoff"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_keyring": {
      "package": "agentteams",
      "path": "agentteams/_coord_keyring.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_team_discovery",
        "agentteams.atomicio",
        "agentteams.coord"
      ],
      "external": [
        "cryptography"
      ],
      "repo_local": []
    },
    "agentteams._coord_launchd": {
      "package": "agentteams",
      "path": "agentteams/_coord_launchd.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_crypto",
        "agentteams._coord_mode2b",
        "agentteams._coord_receiver",
        "agentteams._coord_team_discovery",
        "agentteams._coord_worker_sandbox"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_lifecycle": {
      "package": "agentteams",
      "path": "agentteams/_coord_lifecycle.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams._coord_crypto",
        "agentteams._coord_identity",
        "agentteams._coord_notify",
        "agentteams._coord_receiver",
        "agentteams._coord_router",
        "agentteams._coord_runtime",
        "agentteams._coord_threads",
        "agentteams.atomicio",
        "agentteams.coord",
        "agentteams.coord_agy_hook"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_memory": {
      "package": "agentteams",
      "path": "agentteams/_coord_memory.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams.coord"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_mode2b": {
      "package": "agentteams",
      "path": "agentteams/_coord_mode2b.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_router",
        "agentteams._coord_threads",
        "agentteams._coord_worker_sandbox",
        "agentteams._sandbox_profiles"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_mode2b_supervisor": {
      "package": "agentteams",
      "path": "agentteams/_coord_mode2b_supervisor.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams._coord_crypto",
        "agentteams._coord_keyring",
        "agentteams._coord_launchd",
        "agentteams._coord_lifecycle",
        "agentteams._coord_mode2b",
        "agentteams._coord_team_discovery",
        "agentteams._coord_threads",
        "agentteams._coord_worker_sandbox",
        "agentteams._sandbox_profiles",
        "agentteams.coord",
        "agentteams.mcp_servers._coord_pointer"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_notify": {
      "package": "agentteams",
      "path": "agentteams/_coord_notify.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._bus_db",
        "agentteams._coord_backend",
        "agentteams._coord_dual",
        "agentteams._coord_team_discovery",
        "agentteams._local_db"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_postprod_validate": {
      "package": "agentteams",
      "path": "agentteams/_coord_postprod_validate.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams._coord_crypto",
        "agentteams._coord_stale_watchdog",
        "agentteams._coord_threads",
        "agentteams.coord_daemon",
        "agentteams.mcp_servers._coord_tools",
        "agentteams.mcp_servers.coord"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_quarantine": {
      "package": "agentteams",
      "path": "agentteams/_coord_quarantine.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams._coord_notify",
        "agentteams.coord"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_receiver": {
      "package": "agentteams",
      "path": "agentteams/_coord_receiver.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_fallback_runner",
        "agentteams._coord_router",
        "agentteams._coord_team_discovery",
        "agentteams._coord_threads",
        "agentteams.atomicio",
        "agentteams.cli.enable_coord",
        "agentteams.cli.management_directives"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_router": {
      "package": "agentteams",
      "path": "agentteams/_coord_router.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_crypto",
        "agentteams._coord_dispatch",
        "agentteams._coord_team_discovery",
        "agentteams._coord_threads"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_runtime": {
      "package": "agentteams",
      "path": "agentteams/_coord_runtime.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams._coord_crypto",
        "agentteams._coord_identity",
        "agentteams._coord_launchd",
        "agentteams._coord_team_discovery",
        "agentteams._coord_team_projects"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_stale_digest": {
      "package": "agentteams",
      "path": "agentteams/_coord_stale_digest.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_stale_triage": {
      "package": "agentteams",
      "path": "agentteams/_coord_stale_triage.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_backend",
        "agentteams._coord_runtime",
        "agentteams._coord_threads",
        "agentteams.atomicio",
        "agentteams.coord_daemon"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_stale_watchdog": {
      "package": "agentteams",
      "path": "agentteams/_coord_stale_watchdog.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams._coord_identity",
        "agentteams._coord_runtime",
        "agentteams._coord_stale_triage",
        "agentteams._coord_threads",
        "agentteams.coord_daemon"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_team_discovery": {
      "package": "agentteams",
      "path": "agentteams/_coord_team_discovery.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_team_projects": {
      "package": "agentteams",
      "path": "agentteams/_coord_team_projects.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_team_discovery"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_threads": {
      "package": "agentteams",
      "path": "agentteams/_coord_threads.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams._coord_identity"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._coord_worker_sandbox": {
      "package": "agentteams",
      "path": "agentteams/_coord_worker_sandbox.py",
      "is_package": false,
      "imports_internal": [
        "agentteams",
        "agentteams._coord_fallback_runner",
        "agentteams._coord_mode2b",
        "agentteams._sandbox_profiles"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._doctor_coord": {
      "package": "agentteams",
      "path": "agentteams/_doctor_coord.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.memory_index_surfaces"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._doctor_sot": {
      "package": "agentteams",
      "path": "agentteams/_doctor_sot.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.liaison_logs",
        "agentteams.plan_paths",
        "agentteams.prompt_roots"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._doctor_wasm": {
      "package": "agentteams",
      "path": "agentteams/_doctor_wasm.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.wasm_pins",
        "agentteams.wasm_runtime"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._emit_build_state": {
      "package": "agentteams",
      "path": "agentteams/_emit_build_state.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.drift"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._fleet_bridge": {
      "package": "agentteams",
      "path": "agentteams/_fleet_bridge.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.fences"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._fleet_fences": {
      "package": "agentteams",
      "path": "agentteams/_fleet_fences.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.fences"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._fleet_grok": {
      "package": "agentteams",
      "path": "agentteams/_fleet_grok.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._agents_md_ownership",
        "agentteams.projection_marker"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._fleet_locks": {
      "package": "agentteams",
      "path": "agentteams/_fleet_locks.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._fleet_report": {
      "package": "agentteams",
      "path": "agentteams/_fleet_report.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._fleet_shrink_grants",
        "agentteams._fleet_snapshot",
        "agentteams.user_regions",
        "agentteams.vulnscan.project_policy"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._fleet_shrink_grants": {
      "package": "agentteams",
      "path": "agentteams/_fleet_shrink_grants.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._fleet_snapshot": {
      "package": "agentteams",
      "path": "agentteams/_fleet_snapshot.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.git_exec",
        "agentteams.scan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._fleet_twin_acks": {
      "package": "agentteams",
      "path": "agentteams/_fleet_twin_acks.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.fence_twins",
        "agentteams.fleet",
        "agentteams.git_exec"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._hardening_merge": {
      "package": "agentteams",
      "path": "agentteams/_hardening_merge.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.goose_recipe_merge"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._hook_python": {
      "package": "agentteams",
      "path": "agentteams/_hook_python.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._ide_launcher": {
      "package": "agentteams",
      "path": "agentteams/_ide_launcher.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._ingest_authority": {
      "package": "agentteams",
      "path": "agentteams/_ingest_authority.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._interop_grok": {
      "package": "agentteams",
      "path": "agentteams/_interop_grok.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.capability_map",
        "agentteams.frameworks._agents_md_ownership",
        "agentteams.frameworks._agents_md_slim",
        "agentteams.frameworks.base",
        "agentteams.frameworks.grok",
        "agentteams.interop",
        "agentteams.interop_helpers"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._local_ci_container": {
      "package": "agentteams",
      "path": "agentteams/_local_ci_container.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._local_ci_pre_push": {
      "package": "agentteams",
      "path": "agentteams/_local_ci_pre_push.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.branch_model",
        "agentteams.git_exec",
        "agentteams.local_ci"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._local_db": {
      "package": "agentteams",
      "path": "agentteams/_local_db.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._local_db_index": {
      "package": "agentteams",
      "path": "agentteams/_local_db_index.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._local_db",
        "agentteams._local_db_quarantine",
        "agentteams.cli.artifacts",
        "agentteams.git_exec",
        "agentteams.memory_index",
        "agentteams.memory_index_surfaces"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._local_db_quarantine": {
      "package": "agentteams",
      "path": "agentteams/_local_db_quarantine.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._local_db"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._makefile_screen": {
      "package": "agentteams",
      "path": "agentteams/_makefile_screen.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._prune_guard": {
      "package": "agentteams",
      "path": "agentteams/_prune_guard.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.backup",
        "agentteams.cli.security_gate",
        "agentteams.emit",
        "agentteams.unfenced"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._retrieval_carry": {
      "package": "agentteams",
      "path": "agentteams/_retrieval_carry.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.fence_baseline",
        "agentteams.fences",
        "agentteams.project_text_carry",
        "agentteams.scan",
        "agentteams.user_regions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._sandbox_profiles": {
      "package": "agentteams",
      "path": "agentteams/_sandbox_profiles.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._scan_public_hashes": {
      "package": "agentteams",
      "path": "agentteams/_scan_public_hashes.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._schema_redos": {
      "package": "agentteams",
      "path": "agentteams/_schema_redos.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._ssl_context": {
      "package": "agentteams",
      "path": "agentteams/_ssl_context.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._term_text": {
      "package": "agentteams",
      "path": "agentteams/_term_text.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._text_governance": {
      "package": "agentteams",
      "path": "agentteams/_text_governance.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._utils": {
      "package": "agentteams",
      "path": "agentteams/_utils.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._ux_auditor": {
      "package": "agentteams",
      "path": "agentteams/_ux_auditor.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams._wasm_archive": {
      "package": "agentteams",
      "path": "agentteams/_wasm_archive.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.wasm_pins"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._wasm_pin_update": {
      "package": "agentteams",
      "path": "agentteams/_wasm_pin_update.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._wasm_archive",
        "agentteams.cli.security_gate",
        "agentteams.git_exec",
        "agentteams.wasm_pins",
        "agentteams.wasm_runtime"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._wasm_session_bench": {
      "package": "agentteams",
      "path": "agentteams/_wasm_session_bench.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.wasm_exec",
        "agentteams.wasm_session"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams._x_discourse": {
      "package": "agentteams",
      "path": "agentteams/_x_discourse.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.render"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.adopted_agents": {
      "package": "agentteams",
      "path": "agentteams/adopted_agents.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.manifest_format",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.advisory": {
      "package": "agentteams",
      "path": "agentteams/advisory.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.agent_doc_sync": {
      "package": "agentteams",
      "path": "agentteams/agent_doc_sync.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.learned_blocks",
        "agentteams.scan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.agent_refactor_codes": {
      "package": "agentteams",
      "path": "agentteams/agent_refactor_codes.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.agent_runtime": {
      "package": "agentteams",
      "path": "agentteams/agent_runtime.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.write_policy"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.agents_md_order": {
      "package": "agentteams",
      "path": "agentteams/agents_md_order.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._agents_md_ownership",
        "agentteams.orphan_fences",
        "agentteams.project_notes",
        "agentteams.rules_projection",
        "agentteams.unfenced"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.ai_bad_habits": {
      "package": "agentteams",
      "path": "agentteams/ai_bad_habits.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.analyze": {
      "package": "agentteams",
      "path": "agentteams/analyze.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._application_tester",
        "agentteams._text_governance",
        "agentteams._utils",
        "agentteams._ux_auditor",
        "agentteams._x_discourse",
        "agentteams.adopted_agents",
        "agentteams.agent_refactor_codes",
        "agentteams.agent_runtime",
        "agentteams.analyze_tools",
        "agentteams.branch_model",
        "agentteams.control_plane_field",
        "agentteams.coord",
        "agentteams.frameworks._goose_egress",
        "agentteams.frameworks.canonical_paths",
        "agentteams.frameworks.registry",
        "agentteams.github_management",
        "agentteams.host_features",
        "agentteams.manifest_format",
        "agentteams.mcp_catalog",
        "agentteams.mcp_detect",
        "agentteams.mcp_emit",
        "agentteams.output_plan",
        "agentteams.plan_paths",
        "agentteams.recipe_fields",
        "agentteams.sandbox_state",
        "agentteams.tool_metadata_catalog",
        "agentteams.wasm_agent.team",
        "agentteams.wasm_policy",
        "agentteams.write_policy"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.analyze_tools": {
      "package": "agentteams",
      "path": "agentteams/analyze_tools.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._utils",
        "agentteams.tool_metadata_catalog"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.api_impact": {
      "package": "agentteams",
      "path": "agentteams/api_impact.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._api_impact_categories",
        "agentteams._api_impact_checklist",
        "agentteams._api_impact_range",
        "agentteams._api_surface",
        "agentteams._hook_python",
        "agentteams.ref_branch"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.app_tester_runner": {
      "package": "agentteams",
      "path": "agentteams/app_tester_runner.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._application_tester",
        "agentteams._application_tester_contracts"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.architecture": {
      "package": "agentteams",
      "path": "agentteams/architecture.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.backup",
        "agentteams.svg_render"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.atomicio": {
      "package": "agentteams",
      "path": "agentteams/atomicio.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.audit": {
      "package": "agentteams",
      "path": "agentteams/audit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.audit_agent_contract",
        "agentteams.audit_types",
        "agentteams.backup",
        "agentteams.frameworks.format_spec",
        "agentteams.frameworks.goose",
        "agentteams.frameworks.goose_tool_scoping",
        "agentteams.living_doc",
        "agentteams.placeholder_scan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.audit_agent_contract": {
      "package": "agentteams",
      "path": "agentteams/audit_agent_contract.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.audit_types",
        "agentteams.frameworks.goose_recipe_read",
        "agentteams.frameworks.goose_recipe_validate",
        "agentteams.frameworks.goose_tool_scoping",
        "agentteams.front_matter_merge",
        "agentteams.runner_mcp",
        "agentteams.write_policy"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.audit_types": {
      "package": "agentteams",
      "path": "agentteams/audit_types.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.registry"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.auto_governance": {
      "package": "agentteams",
      "path": "agentteams/auto_governance.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._control_plane_protect",
        "agentteams.write_policy"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.backup": {
      "package": "agentteams",
      "path": "agentteams/backup.py",
      "is_package": false,
      "imports_internal": [
        "agentteams",
        "agentteams.atomicio",
        "agentteams.frameworks.registry",
        "agentteams.git_exec",
        "agentteams.liaison_logs",
        "agentteams.prompt_roots"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.baseline": {
      "package": "agentteams",
      "path": "agentteams/baseline.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.behavioral_drift": {
      "package": "agentteams",
      "path": "agentteams/behavioral_drift.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.handoff_payloads"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.branch_cleanup": {
      "package": "agentteams",
      "path": "agentteams/branch_cleanup.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._utils",
        "agentteams.branch_inventory",
        "agentteams.cli.grants",
        "agentteams.cli.security_gate"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.branch_inventory": {
      "package": "agentteams",
      "path": "agentteams/branch_inventory.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.branch_model"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.branch_model": {
      "package": "agentteams",
      "path": "agentteams/branch_model.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.memory_index_surfaces",
        "agentteams.vulnscan.project_policy"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.bridge": {
      "package": "agentteams",
      "path": "agentteams/bridge.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.backup",
        "agentteams.bridge_pair_docs",
        "agentteams.bridge_refresh",
        "agentteams.bridge_skills",
        "agentteams.bridge_sources",
        "agentteams.bridge_subagents",
        "agentteams.bridge_subagents_goose",
        "agentteams.canonical",
        "agentteams.capability_hints",
        "agentteams.frameworks.goose",
        "agentteams.hooks_emit",
        "agentteams.instructions_split",
        "agentteams.interop",
        "agentteams.interop_write_policy",
        "agentteams.parallel_plan",
        "agentteams.plan_steps_todo",
        "agentteams.projection_marker",
        "agentteams.schedule_emit"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.bridge_pair_docs": {
      "package": "agentteams",
      "path": "agentteams/bridge_pair_docs.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.canonical"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.bridge_refresh": {
      "package": "agentteams",
      "path": "agentteams/bridge_refresh.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.bridge"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.bridge_skills": {
      "package": "agentteams",
      "path": "agentteams/bridge_skills.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.bridge_sources": {
      "package": "agentteams",
      "path": "agentteams/bridge_sources.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.canonical",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.bridge_subagents": {
      "package": "agentteams",
      "path": "agentteams/bridge_subagents.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._claude_model",
        "agentteams.frameworks.claude"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.bridge_subagents_goose": {
      "package": "agentteams",
      "path": "agentteams/bridge_subagents_goose.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.bridge_subagents",
        "agentteams.frameworks.goose"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.brief_schema": {
      "package": "agentteams",
      "path": "agentteams/brief_schema.py",
      "is_package": false,
      "imports_internal": [],
      "external": [
        "jsonschema",
        "referencing"
      ],
      "repo_local": []
    },
    "agentteams.budget": {
      "package": "agentteams",
      "path": "agentteams/budget.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.agents_md_order",
        "agentteams.rules_projection",
        "agentteams.unfenced"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.canonical": {
      "package": "agentteams",
      "path": "agentteams/canonical.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.backup",
        "agentteams.interop",
        "agentteams.interop_helpers",
        "agentteams.slugs",
        "agentteams.yaml_frontmatter"
      ],
      "external": [
        "jsonschema",
        "referencing",
        "yaml"
      ],
      "repo_local": []
    },
    "agentteams.capability_hints": {
      "package": "agentteams",
      "path": "agentteams/capability_hints.py",
      "is_package": false,
      "imports_internal": [
        "agentteams"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.capability_map": {
      "package": "agentteams",
      "path": "agentteams/capability_map.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._grok_tool_scoping",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.carveout_checks": {
      "package": "agentteams",
      "path": "agentteams/carveout_checks.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.carveouts",
        "agentteams.cli.clearance_binding",
        "agentteams.cli.decision_log",
        "agentteams.cli.exception_registry"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.carveouts": {
      "package": "agentteams",
      "path": "agentteams/carveouts.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._utils",
        "agentteams.branch_inventory",
        "agentteams.carveout_checks",
        "agentteams.cli.decision_log",
        "agentteams.cli.effect_classifier",
        "agentteams.cli.governance_targets",
        "agentteams.cli.signed_ledger",
        "agentteams.memory_index_surfaces",
        "agentteams.rules_projection",
        "agentteams.user_regions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli": {
      "package": "agentteams",
      "path": "agentteams/cli/__init__.py",
      "is_package": true,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli._directive_paths": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/_directive_paths.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.action_ids": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/action_ids.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.decision_chain",
        "agentteams.cli.decision_log",
        "agentteams.cli.sandbox_effects"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.adopt_merge_gate": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/adopt_merge_gate.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.backup",
        "agentteams.cli.decision_log",
        "agentteams.cli.exception_registry",
        "agentteams.cli.security_gate",
        "agentteams.slugs"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.adopt_only": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/adopt_only.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.adopted_agents",
        "agentteams.atomicio",
        "agentteams.backup",
        "agentteams.capability_map",
        "agentteams.cli.adopt_merge_gate",
        "agentteams.cli.json_mode",
        "agentteams.cli.output_target",
        "agentteams.fleet",
        "agentteams.frameworks.registry",
        "agentteams.memory_index_surfaces",
        "agentteams.slugs",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.adopt_step": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/adopt_step.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._x_discourse",
        "agentteams.adopted_agents",
        "agentteams.analyze",
        "agentteams.cli.adopt_merge_gate",
        "agentteams.cli.json_mode",
        "agentteams.cli.routing_at_risk",
        "agentteams.emit"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.agent_doc_sync_switch": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/agent_doc_sync_switch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.agent_doc_sync"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.agent_runtime_switch": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/agent_runtime_switch.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.all_surfaces_switch": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/all_surfaces_switch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.registry",
        "agentteams.ingest"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.app": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/app.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._bus_db_transfer",
        "agentteams._coord_dual",
        "agentteams.agents_md_order",
        "agentteams.baseline",
        "agentteams.cli.adopt_only",
        "agentteams.cli.agent_doc_sync_switch",
        "agentteams.cli.all_surfaces_switch",
        "agentteams.cli.artifacts",
        "agentteams.cli.branch_switch",
        "agentteams.cli.carveout_commands",
        "agentteams.cli.commands",
        "agentteams.cli.decision_log_migrate",
        "agentteams.cli.dev_merge_commands",
        "agentteams.cli.docs_sync_switch",
        "agentteams.cli.enable_coord",
        "agentteams.cli.generate",
        "agentteams.cli.goose_switch",
        "agentteams.cli.json_mode",
        "agentteams.cli.key_retirement_verb",
        "agentteams.cli.knowledge_switch",
        "agentteams.cli.local_ci_switch",
        "agentteams.cli.managed_merge_commands",
        "agentteams.cli.mcp_grant_commands",
        "agentteams.cli.package_switch",
        "agentteams.cli.parser",
        "agentteams.cli.post_build",
        "agentteams.cli.proposal_commands",
        "agentteams.cli.recipe_check",
        "agentteams.cli.render_pipeline",
        "agentteams.cli.signed_ledger",
        "agentteams.cli.sync_switch",
        "agentteams.cli.term_check",
        "agentteams.cli.toolchain_group_commands",
        "agentteams.cli.wasm_agent_commands",
        "agentteams.cli.wasm_commands",
        "agentteams.coord",
        "agentteams.coord_dashboard",
        "agentteams.doctor",
        "agentteams.feature_catalog",
        "agentteams.fence_inject",
        "agentteams.fleet",
        "agentteams.frameworks._claude_wiring_check",
        "agentteams.frameworks.goose",
        "agentteams.frameworks.registry",
        "agentteams.git_hooks",
        "agentteams.host_features",
        "agentteams.hygiene",
        "agentteams.ide_overlays",
        "agentteams.ingest",
        "agentteams.interop_write_policy",
        "agentteams.mcp_need_report",
        "agentteams.mcp_servers",
        "agentteams.memory_index_surfaces",
        "agentteams.onboard",
        "agentteams.orphan_fences",
        "agentteams.signing_switch",
        "agentteams.vulnscan.project_policy"
      ],
      "external": [],
      "repo_local": [
        "build_team"
      ]
    },
    "agentteams.cli.artifacts": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/artifacts.py",
      "is_package": false,
      "imports_internal": [
        "agentteams",
        "agentteams._x_discourse",
        "agentteams.atomicio",
        "agentteams.backup",
        "agentteams.cli.code_index_artifacts",
        "agentteams.cli.coord_provision",
        "agentteams.cli.grants",
        "agentteams.cli.local_db_commands",
        "agentteams.cli.management_directives",
        "agentteams.cli.os_sandbox_switch",
        "agentteams.cli.sandbox_relaxation_gate",
        "agentteams.cli.schema_cache",
        "agentteams.cli.wasm_sandbox_switch",
        "agentteams.cli.write_root_policy",
        "agentteams.codex_mcp_emit",
        "agentteams.drift",
        "agentteams.errors",
        "agentteams.eval_suite",
        "agentteams.fences",
        "agentteams.framework_conformance",
        "agentteams.frameworks._wasm_wiring",
        "agentteams.frameworks.claude",
        "agentteams.front_matter_baseline",
        "agentteams.gate_policy",
        "agentteams.grok_config_emit",
        "agentteams.host_features",
        "agentteams.mcp_catalog",
        "agentteams.mcp_emit",
        "agentteams.memory_index",
        "agentteams.memory_index_incremental",
        "agentteams.memory_index_query_log",
        "agentteams.memory_index_store",
        "agentteams.memory_index_surfaces",
        "agentteams.model_routing",
        "agentteams.plan_paths",
        "agentteams.sandbox_projection",
        "agentteams.sandbox_state",
        "agentteams.signing_switch",
        "agentteams.wasm_mcp",
        "agentteams.write_policy"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.backup_switch": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/backup_switch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.emit"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.branch_switch": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/branch_switch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.branch_cleanup",
        "agentteams.branch_inventory"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.carveout_commands": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/carveout_commands.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.carveout_checks",
        "agentteams.carveouts",
        "agentteams.cli.clearance_binding",
        "agentteams.cli.operator_signing",
        "agentteams.cli.signed_ledger",
        "agentteams.memory_index_surfaces"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.clearance_binding": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/clearance_binding.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.carveouts",
        "agentteams.cli.decision_log",
        "agentteams.cli.security_gate"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.code_index_artifacts": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/code_index_artifacts.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.backup",
        "agentteams.cli.schema_cache",
        "agentteams.code_index",
        "agentteams.code_sources",
        "agentteams.errors",
        "agentteams.memory_index"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.collab_send_gate": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/collab_send_gate.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.decision_log",
        "agentteams.cli.effect_classifier",
        "agentteams.cli.exception_registry",
        "agentteams.cli.sandbox_relaxation_gate",
        "agentteams.cli.security_gate"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.commands": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/commands.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.backup",
        "agentteams.bridge",
        "agentteams.canonical",
        "agentteams.capability_hints",
        "agentteams.cli.action_ids",
        "agentteams.cli.commands_output",
        "agentteams.cli.decision_chain",
        "agentteams.cli.decision_text",
        "agentteams.cli.exception_registry",
        "agentteams.cli.grant_commands",
        "agentteams.cli.key_retirement",
        "agentteams.cli.management_directives",
        "agentteams.cli.operator_signing",
        "agentteams.cli.render_pipeline",
        "agentteams.cli.security_gate",
        "agentteams.convert",
        "agentteams.drift",
        "agentteams.emit",
        "agentteams.framework_freshness",
        "agentteams.frameworks.registry",
        "agentteams.governance_logs",
        "agentteams.integrity",
        "agentteams.interop",
        "agentteams.redteam.cycle",
        "agentteams.redteam.freshness",
        "agentteams.research",
        "agentteams.sandbox_projection",
        "agentteams.security_refs",
        "agentteams.stale_detector",
        "agentteams.stale_remediate",
        "agentteams.sync_baseline",
        "agentteams.sync_classifier"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.commands_output": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/commands_output.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.coord_provision": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/coord_provision.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_launchd",
        "agentteams._coord_team_discovery",
        "agentteams.cli._directive_paths",
        "agentteams.cli.enable_coord",
        "agentteams.cli.management_directives",
        "agentteams.coord_daemon"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.decision_authors": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/decision_authors.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.decision_chain": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/decision_chain.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.decision_log",
        "agentteams.cli.decision_uses"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.decision_expiry": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/decision_expiry.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.decision_lineage": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/decision_lineage.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.decision_log": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/decision_log.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.action_ids",
        "agentteams.cli.clearance_binding",
        "agentteams.cli.decision_authors",
        "agentteams.cli.decision_chain",
        "agentteams.cli.decision_expiry",
        "agentteams.cli.decision_lineage",
        "agentteams.cli.decision_text",
        "agentteams.cli.decision_uses",
        "agentteams.cli.effect_classifier",
        "agentteams.cli.gates_only",
        "agentteams.cli.grants",
        "agentteams.cli.key_retirement",
        "agentteams.cli.signed_ledger",
        "agentteams.governance_logs",
        "agentteams.signing_switch"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.decision_log_migrate": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/decision_log_migrate.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.backup",
        "agentteams.cli.action_ids",
        "agentteams.cli.decision_log",
        "agentteams.cli.decision_uses",
        "agentteams.cli.json_mode",
        "agentteams.cli.output_target",
        "agentteams.frameworks.registry",
        "agentteams.governance_log_repair",
        "agentteams.ingest"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.decision_text": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/decision_text.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.decision_log"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.decision_uses": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/decision_uses.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.decision_authors",
        "agentteams.cli.decision_chain",
        "agentteams.cli.decision_log",
        "agentteams.governance_logs"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.dev_merge": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/dev_merge.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.branch_model",
        "agentteams.cli.dev_merge_release",
        "agentteams.cli.exception_registry",
        "agentteams.cli.governance_targets",
        "agentteams.cli.security_gate",
        "agentteams.cli.signed_authorization",
        "agentteams.cli.toolchain_group",
        "agentteams.integrity",
        "agentteams.manifest_format"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.dev_merge_commands": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/dev_merge_commands.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.branch_model",
        "agentteams.cli.commands_output",
        "agentteams.cli.dev_merge",
        "agentteams.cli.toolchain_group_commands"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.dev_merge_release": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/dev_merge_release.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.dev_merge_switch": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/dev_merge_switch.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.docs_sync_switch": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/docs_sync_switch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.explorer_sync"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.effect_classifier": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/effect_classifier.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.frozen_surfaces",
        "agentteams.cli.governance_targets",
        "agentteams.cli.management_directives",
        "agentteams.cli.sandbox_effects"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.enable_coord": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/enable_coord.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_crypto",
        "agentteams._coord_dispatch",
        "agentteams._coord_team_discovery",
        "agentteams._coord_team_projects",
        "agentteams.cli.coord_provision",
        "agentteams.frameworks._coord_hook_emit"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.entry": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/entry.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.keystore_commands",
        "agentteams.cli.merge_pr_main"
      ],
      "external": [],
      "repo_local": [
        "build_team"
      ]
    },
    "agentteams.cli.exception_registry": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/exception_registry.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.carveout_checks",
        "agentteams.carveouts",
        "agentteams.cli.action_ids",
        "agentteams.cli.decision_expiry",
        "agentteams.cli.decision_log",
        "agentteams.cli.effect_classifier",
        "agentteams.cli.signed_ledger"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.exit_codes": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/exit_codes.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.emit"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.fleet_switch": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/fleet_switch.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.frozen_render": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/frozen_render.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.frozen_surfaces",
        "agentteams.cli.post_build"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.frozen_surfaces": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/frozen_surfaces.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.gates_only": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/gates_only.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.clearance_binding",
        "agentteams.cli.signed_ledger",
        "agentteams.signing_switch"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.generate": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/generate.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.ai_bad_habits",
        "agentteams.analyze",
        "agentteams.audit",
        "agentteams.cli.adopt_step",
        "agentteams.cli.agent_runtime_switch",
        "agentteams.cli.artifacts",
        "agentteams.cli.coord_provision",
        "agentteams.cli.exit_codes",
        "agentteams.cli.frozen_render",
        "agentteams.cli.generate_helpers",
        "agentteams.cli.json_mode",
        "agentteams.cli.output_target",
        "agentteams.cli.post_build",
        "agentteams.cli.post_emit_checks",
        "agentteams.cli.render_pipeline",
        "agentteams.cli.retire_handoff_sidecar",
        "agentteams.cli.routing_at_risk",
        "agentteams.cli.s10_deprecation_gate",
        "agentteams.cli.s10_exempt_gate",
        "agentteams.cli.security_gate",
        "agentteams.cli.standalone_modes",
        "agentteams.cli.update_notices",
        "agentteams.cli.write_policy_warning",
        "agentteams.descriptor_union",
        "agentteams.drift",
        "agentteams.emit",
        "agentteams.enrich",
        "agentteams.errors",
        "agentteams.fences",
        "agentteams.framework_research",
        "agentteams.frameworks.goose_tool_scoping",
        "agentteams.frameworks.registry",
        "agentteams.front_matter_reconcile",
        "agentteams.git_hooks",
        "agentteams.github_management",
        "agentteams.graph",
        "agentteams.handoff_sidecar",
        "agentteams.ingest",
        "agentteams.liaison_logs",
        "agentteams.mcp_need",
        "agentteams.render",
        "agentteams.security_refs",
        "agentteams.shrink_allow",
        "agentteams.template_pins",
        "agentteams.update_lock",
        "agentteams.update_report",
        "agentteams.vulnscan.project_policy",
        "agentteams.wasm_config",
        "agentteams.write_policy"
      ],
      "external": [],
      "repo_local": [
        "build_team"
      ]
    },
    "agentteams.cli.generate_helpers": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/generate_helpers.py",
      "is_package": false,
      "imports_internal": [
        "agentteams",
        "agentteams.backup",
        "agentteams.cli.artifacts",
        "agentteams.cli.frozen_render",
        "agentteams.cli.management_directives",
        "agentteams.cli.post_build",
        "agentteams.cli.render_pipeline",
        "agentteams.control_plane_io",
        "agentteams.copilot_body_limit",
        "agentteams.drift",
        "agentteams.emit",
        "agentteams.frameworks._claude_wiring_check",
        "agentteams.frameworks._goose_sandbox_emit",
        "agentteams.frameworks._linux_sandbox_emit",
        "agentteams.frameworks._prompt_root_protect",
        "agentteams.frameworks._sandbox_emit",
        "agentteams.frameworks._write_roots",
        "agentteams.frameworks.claude",
        "agentteams.frameworks.goose_tool_scoping",
        "agentteams.frameworks.wasm",
        "agentteams.front_matter_reconcile",
        "agentteams.handoff_sidecar",
        "agentteams.integrity",
        "agentteams.projection_marker",
        "agentteams.prompt_roots",
        "agentteams.signing_switch",
        "agentteams.team_dir_advisories"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.goose_switch": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/goose_switch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.goose_config"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.governance_redirect": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/governance_redirect.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.clearance_binding",
        "agentteams.cli.decision_log",
        "agentteams.cli.exception_registry",
        "agentteams.cli.security_gate",
        "agentteams.cli.signed_authorization",
        "agentteams.frameworks._sandbox_emit",
        "agentteams.prompt_roots"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.governance_targets": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/governance_targets.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.grant_commands": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/grant_commands.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.commands_output",
        "agentteams.cli.grants",
        "agentteams.cli.operator_signing",
        "agentteams.frameworks.registry"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.grants": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/grants.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.cli.decision_log",
        "agentteams.cli.signed_ledger"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.itest_tripwire": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/itest_tripwire.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.json_mode": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/json_mode.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.key_retirement": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/key_retirement.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._utils",
        "agentteams.atomicio",
        "agentteams.carveouts",
        "agentteams.cli.clearance_binding",
        "agentteams.cli.decision_log",
        "agentteams.cli.signed_ledger",
        "agentteams.git_exec"
      ],
      "external": [
        "cryptography"
      ],
      "repo_local": []
    },
    "agentteams.cli.key_retirement_verb": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/key_retirement_verb.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.carveouts",
        "agentteams.cli.clearance_binding",
        "agentteams.cli.decision_log",
        "agentteams.cli.dev_merge",
        "agentteams.cli.grants",
        "agentteams.cli.key_retirement",
        "agentteams.cli.operator_signing",
        "agentteams.cli.sign_decision_refusals",
        "agentteams.cli.signed_ledger",
        "agentteams.cli.toolchain_group",
        "agentteams.user_verify_keys"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.keystore_commands": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/keystore_commands.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.keystore"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.knowledge_switch": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/knowledge_switch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.knowledge_refresh",
        "agentteams.knowledge_report",
        "agentteams.knowledge_session"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.local_ci_switch": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/local_ci_switch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.local_ci"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.local_db_commands": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/local_db_commands.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._local_db_index",
        "agentteams.cli.artifacts"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.managed_merge": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/managed_merge.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.decision_authors",
        "agentteams.cli.decision_expiry",
        "agentteams.cli.decision_log",
        "agentteams.cli.dev_merge",
        "agentteams.cli.security_gate",
        "agentteams.cli.signed_authorization",
        "agentteams.cli.toolchain_group",
        "agentteams.manifest_format"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.managed_merge_commands": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/managed_merge_commands.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.commands_output",
        "agentteams.cli.managed_merge",
        "agentteams.cli.toolchain_group_commands"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.management_directives": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/management_directives.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.cli._directive_paths",
        "agentteams.cli.frozen_surfaces",
        "agentteams.cli.governance_targets",
        "agentteams.cli.sandbox_effects",
        "agentteams.cli.signed_ledger"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.mcp_grant_commands": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/mcp_grant_commands.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.cli.operator_signing",
        "agentteams.ingest",
        "agentteams.mcp_direct_grants",
        "agentteams.proposal_policy",
        "agentteams.user_verify_keys"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.merge_authorization_switch": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/merge_authorization_switch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.dev_merge_switch"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.merge_pr_main": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/merge_pr_main.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.dev_merge_commands"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.open_halts": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/open_halts.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.action_ids",
        "agentteams.cli.decision_lineage",
        "agentteams.cli.decision_log"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.operator_signing": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/operator_signing.py",
      "is_package": false,
      "imports_internal": [
        "agentteams",
        "agentteams.cli.decision_chain",
        "agentteams.cli.decision_log",
        "agentteams.cli.decision_text",
        "agentteams.cli.dev_merge",
        "agentteams.cli.effect_classifier",
        "agentteams.cli.grants",
        "agentteams.cli.key_retirement",
        "agentteams.cli.managed_merge",
        "agentteams.cli.sign_decision_refusals",
        "agentteams.cli.signed_ledger",
        "agentteams.cli.signer_location",
        "agentteams.cli.toolchain_group",
        "agentteams.frameworks._sandbox_emit",
        "agentteams.git_exec",
        "agentteams.integrity",
        "agentteams.mcp_direct_grants"
      ],
      "external": [
        "cryptography"
      ],
      "repo_local": []
    },
    "agentteams.cli.os_sandbox_switch": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/os_sandbox_switch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._sandbox_profiles",
        "agentteams.cli.sandbox_relaxation_gate",
        "agentteams.cli.write_root_policy",
        "agentteams.frameworks._control_plane_protect",
        "agentteams.frameworks.claude",
        "agentteams.gate_policy",
        "agentteams.host_features",
        "agentteams.runner_wasm",
        "agentteams.sandbox_state",
        "agentteams.signing_switch",
        "agentteams.wasm_config",
        "agentteams.wasm_enforcement"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.output_target": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/output_target.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.backup",
        "agentteams.drift"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.package_switch": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/package_switch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.security_gate",
        "agentteams.security_refs",
        "agentteams.team_package"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.parser": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/parser.py",
      "is_package": false,
      "imports_internal": [
        "agentteams",
        "agentteams.capability_hints",
        "agentteams.cli.agent_doc_sync_switch",
        "agentteams.cli.agent_runtime_switch",
        "agentteams.cli.all_surfaces_switch",
        "agentteams.cli.backup_switch",
        "agentteams.cli.branch_switch",
        "agentteams.cli.docs_sync_switch",
        "agentteams.cli.fleet_switch",
        "agentteams.cli.goose_switch",
        "agentteams.cli.key_retirement_verb",
        "agentteams.cli.knowledge_switch",
        "agentteams.cli.local_ci_switch",
        "agentteams.cli.merge_authorization_switch",
        "agentteams.cli.package_switch",
        "agentteams.cli.parser_validate",
        "agentteams.cli.sync_switch",
        "agentteams.emit",
        "agentteams.frameworks.registry",
        "agentteams.mcp_servers",
        "agentteams.source_provenance"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.parser_validate": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/parser_validate.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.agent_doc_sync_switch",
        "agentteams.cli.branch_switch",
        "agentteams.cli.docs_sync_switch",
        "agentteams.cli.knowledge_switch",
        "agentteams.cli.local_ci_switch",
        "agentteams.cli.routing_at_risk"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.post_build": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/post_build.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.artifacts",
        "agentteams.cli.carveout_commands",
        "agentteams.memory_index_surfaces",
        "agentteams.prompt_roots",
        "agentteams.rules_projection",
        "agentteams.surface_matrix"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.post_emit_checks": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/post_emit_checks.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.emit",
        "agentteams.scan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.proposal_commands": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/proposal_commands.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.confinement",
        "agentteams.ingest",
        "agentteams.proposal_policy",
        "agentteams.proposal_runner",
        "agentteams.proposals",
        "agentteams.runner_wasm"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.recipe_check": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/recipe_check.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.goose"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.reconcile_apply_gate": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/reconcile_apply_gate.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.decision_log",
        "agentteams.cli.exception_registry",
        "agentteams.cli.security_gate"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.render_pipeline": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/render_pipeline.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._archetype_placeholders",
        "agentteams.backup",
        "agentteams.branch_model",
        "agentteams.emit",
        "agentteams.fence_twin_acks",
        "agentteams.fence_twins",
        "agentteams.frameworks._agents_md_slim",
        "agentteams.frameworks.agents_md",
        "agentteams.frameworks.base",
        "agentteams.frameworks.claude",
        "agentteams.frameworks.copilot_cli",
        "agentteams.frameworks.copilot_vscode",
        "agentteams.frameworks.goose",
        "agentteams.graph",
        "agentteams.mcp_need",
        "agentteams.onboard",
        "agentteams.placeholder_scan",
        "agentteams.render",
        "agentteams.user_regions",
        "agentteams.vscode_tasks",
        "agentteams.wasm_enforcement",
        "agentteams.wasm_policy",
        "agentteams.write_policy"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.retire_handoff_sidecar": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/retire_handoff_sidecar.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.backup",
        "agentteams.cli.frozen_render",
        "agentteams.cli.post_build",
        "agentteams.frameworks._agents_md_ownership",
        "agentteams.frameworks.base",
        "agentteams.handoff_sidecar"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.routing_at_risk": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/routing_at_risk.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.frozen_render",
        "agentteams.cli.security_gate",
        "agentteams.emit",
        "agentteams.update_report",
        "agentteams.user_regions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.s10_deprecation_gate": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/s10_deprecation_gate.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.action_ids",
        "agentteams.cli.decision_log",
        "agentteams.cli.decision_uses",
        "agentteams.cli.effect_classifier",
        "agentteams.cli.exception_registry",
        "agentteams.cli.s10_exempt_gate",
        "agentteams.cli.sandbox_relaxation_gate",
        "agentteams.cli.security_gate",
        "agentteams.cli.toolchain_group",
        "agentteams.manifest_format"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.s10_exempt_gate": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/s10_exempt_gate.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.clearance_binding",
        "agentteams.cli.decision_log",
        "agentteams.cli.effect_classifier",
        "agentteams.cli.exception_registry",
        "agentteams.cli.governance_redirect",
        "agentteams.cli.sandbox_relaxation_gate",
        "agentteams.cli.security_gate",
        "agentteams.cli.toolchain_group",
        "agentteams.frameworks._sandbox_emit",
        "agentteams.manifest_format",
        "agentteams.prompt_roots"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.sandbox_effects": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/sandbox_effects.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.sandbox_tokens"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.sandbox_relaxation_gate": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/sandbox_relaxation_gate.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.decision_expiry",
        "agentteams.cli.decision_log",
        "agentteams.cli.decision_uses",
        "agentteams.cli.effect_classifier",
        "agentteams.cli.exception_registry",
        "agentteams.cli.sandbox_effects",
        "agentteams.cli.security_gate",
        "agentteams.frameworks.registry",
        "agentteams.gate_policy",
        "agentteams.sandbox_state"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.schema_cache": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/schema_cache.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio"
      ],
      "external": [
        "jsonschema"
      ],
      "repo_local": []
    },
    "agentteams.cli.security_gate": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/security_gate.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.cli.action_ids",
        "agentteams.cli.decision_expiry",
        "agentteams.cli.decision_log",
        "agentteams.cli.decision_uses",
        "agentteams.cli.gates_only",
        "agentteams.cli.signed_ledger",
        "agentteams.cli.waiver_anchor"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.sign_decision_refusals": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/sign_decision_refusals.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.clearance_binding",
        "agentteams.cli.decision_expiry",
        "agentteams.cli.decision_log",
        "agentteams.cli.exception_registry"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.signed_authorization": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/signed_authorization.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.decision_log",
        "agentteams.cli.exception_registry",
        "agentteams.cli.governance_targets",
        "agentteams.cli.operator_signing",
        "agentteams.cli.signed_ledger",
        "agentteams.cli.toolchain_group",
        "agentteams.cli.trust_root_base",
        "agentteams.update_lock"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.signed_ledger": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/signed_ledger.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.capability_hints",
        "agentteams.cli.signer_location"
      ],
      "external": [
        "cryptography"
      ],
      "repo_local": []
    },
    "agentteams.cli.signer_location": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/signer_location.py",
      "is_package": false,
      "imports_internal": [
        "agentteams",
        "agentteams.git_exec"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.standalone_modes": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/standalone_modes.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.audit_types",
        "agentteams.budget",
        "agentteams.cli.adopt_only",
        "agentteams.cli.artifacts",
        "agentteams.cli.generate_helpers",
        "agentteams.cli.itest_tripwire",
        "agentteams.cli.security_gate",
        "agentteams.confinement",
        "agentteams.emit",
        "agentteams.frameworks._claude_egress_check",
        "agentteams.frameworks._claude_wiring_check",
        "agentteams.frameworks._goose_sandbox_emit",
        "agentteams.frameworks._grok_sandbox_emit",
        "agentteams.frameworks._sandbox_emit",
        "agentteams.frameworks._wasm_wiring",
        "agentteams.frameworks._write_roots",
        "agentteams.frameworks.claude",
        "agentteams.frameworks.goose_tool_scoping",
        "agentteams.gate_policy",
        "agentteams.proposal_policy",
        "agentteams.rank_conformance",
        "agentteams.runner_mcp",
        "agentteams.sandbox_projection",
        "agentteams.sandbox_state",
        "agentteams.scan",
        "agentteams.template_pins",
        "agentteams.wasm_config",
        "agentteams.wasm_enforcement",
        "agentteams.write_policy"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.sync_switch": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/sync_switch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.multi_sync",
        "agentteams.sync_hub_refresh"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.term_check": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/term_check.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.term_index",
        "agentteams.unfenced"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.toolchain_group": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/toolchain_group.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.clearance_binding",
        "agentteams.cli.decision_expiry",
        "agentteams.cli.decision_lineage",
        "agentteams.cli.decision_log",
        "agentteams.cli.exception_registry",
        "agentteams.cli.governance_targets",
        "agentteams.cli.operator_signing",
        "agentteams.cli.security_gate",
        "agentteams.cli.signed_authorization",
        "agentteams.cli.signed_ledger",
        "agentteams.manifest_format"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.toolchain_group_commands": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/toolchain_group_commands.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.analyze",
        "agentteams.cli.commands_output",
        "agentteams.cli.decision_log",
        "agentteams.cli.s10_exempt_gate",
        "agentteams.cli.toolchain_group",
        "agentteams.memory_index_surfaces"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.trust_root_base": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/trust_root_base.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.git_exec",
        "agentteams.ref_branch"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.update_notices": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/update_notices.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.routing_at_risk",
        "agentteams.drift",
        "agentteams.fence_baseline"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.waiver_anchor": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/waiver_anchor.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.decision_chain",
        "agentteams.cli.security_gate"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.wasm_agent_commands": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/wasm_agent_commands.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.cli.decision_log",
        "agentteams.cli.sandbox_effects",
        "agentteams.cli.sandbox_relaxation_gate",
        "agentteams.sandbox_state",
        "agentteams.wasm_agent.delegation",
        "agentteams.wasm_agent.launch",
        "agentteams.wasm_agent.team",
        "agentteams.wasm_agent.transcript",
        "agentteams.wasm_exec",
        "agentteams.wasm_runtime"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.wasm_commands": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/wasm_commands.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.wasm_runtime"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.wasm_sandbox_switch": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/wasm_sandbox_switch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._sandbox_profiles",
        "agentteams.frameworks._wasm_wiring",
        "agentteams.sandbox_projection",
        "agentteams.sandbox_state",
        "agentteams.wasm_config",
        "agentteams.wasm_enforcement",
        "agentteams.wasm_exec"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.write_policy_warning": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/write_policy_warning.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.audit",
        "agentteams.audit_agent_contract",
        "agentteams.audit_types",
        "agentteams.frameworks.goose_tool_scoping"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.cli.write_root_policy": {
      "package": "agentteams.cli",
      "path": "agentteams/cli/write_root_policy.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.sandbox_effects",
        "agentteams.cli.sandbox_relaxation_gate",
        "agentteams.frameworks._prompt_root_protect",
        "agentteams.frameworks._write_roots",
        "agentteams.sandbox_state"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.code_index": {
      "package": "agentteams",
      "path": "agentteams/code_index.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.code_sources": {
      "package": "agentteams",
      "path": "agentteams/code_sources.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.code_index"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.codex_mcp_emit": {
      "package": "agentteams",
      "path": "agentteams/codex_mcp_emit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.mcp_emit",
        "agentteams.team_dir_advisories",
        "agentteams.toml_write",
        "agentteams.wasm_mcp"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch": {
      "package": "agentteams",
      "path": "agentteams/collab_watch/__init__.py",
      "is_package": true,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.__main__": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/__main__.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.collab_watch.cli"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.activity": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/activity.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.config",
        "agentteams.collab_watch.fetch",
        "agentteams.collab_watch.sanitize"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.blockers": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/blockers.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.fetch"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.budget": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/budget.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.collab_watch.clock"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.cli": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/cli.py",
      "is_package": false,
      "imports_internal": [
        "agentteams",
        "agentteams.atomicio",
        "agentteams.cli.dev_merge",
        "agentteams.collab_watch.clock",
        "agentteams.collab_watch.config",
        "agentteams.collab_watch.drafts",
        "agentteams.collab_watch.fetch",
        "agentteams.collab_watch.health",
        "agentteams.collab_watch.install",
        "agentteams.collab_watch.outputs",
        "agentteams.collab_watch.poll",
        "agentteams.collab_watch.publish",
        "agentteams.collab_watch.respond",
        "agentteams.collab_watch.review_gate",
        "agentteams.collab_watch.reviewer",
        "agentteams.collab_watch.selftest",
        "agentteams.collab_watch.send",
        "agentteams.collab_watch.snapshot",
        "agentteams.collab_watch.state"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.clock": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/clock.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.config": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/config.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.collab_watch.providers",
        "agentteams.gitdirs",
        "agentteams.scan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.drafts": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/drafts.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.collab_watch.clock",
        "agentteams.collab_watch.config",
        "agentteams.collab_watch.sanitize",
        "agentteams.collab_watch.state",
        "agentteams.scan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.fetch": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/fetch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.config",
        "agentteams.collab_watch.proc",
        "agentteams.collab_watch.sanitize"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.health": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/health.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.collab_watch.clock"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.install": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/install.py",
      "is_package": false,
      "imports_internal": [
        "agentteams",
        "agentteams.atomicio",
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.config",
        "agentteams.collab_watch.pins",
        "agentteams.collab_watch.proc",
        "agentteams.collab_watch.respond_install",
        "agentteams.collab_watch.review_install",
        "agentteams.collab_watch.sanitize",
        "agentteams.collab_watch.snapshot",
        "agentteams.collab_watch.state",
        "agentteams.collab_watch.terminal",
        "agentteams.collab_watch.units",
        "agentteams.collab_watch.wheel_record"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.keystore": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/keystore.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.pins",
        "agentteams.collab_watch.proc",
        "agentteams.collab_watch.providers",
        "agentteams.collab_watch.terminal"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.outputs": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/outputs.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.cli.dev_merge",
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.config",
        "agentteams.collab_watch.fetch",
        "agentteams.collab_watch.sanitize",
        "agentteams.collab_watch.state",
        "agentteams.collab_watch.writes"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.pins": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/pins.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.collab_watch.config",
        "agentteams.collab_watch.proc",
        "agentteams.collab_watch.sanitize",
        "agentteams.scan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.poll": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/poll.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.collab_watch.activity",
        "agentteams.collab_watch.blockers",
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.clock",
        "agentteams.collab_watch.fetch",
        "agentteams.collab_watch.outputs",
        "agentteams.collab_watch.respond",
        "agentteams.collab_watch.sanitize",
        "agentteams.collab_watch.state"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.proc": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/proc.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.sanitize",
        "agentteams.scan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.providers": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/providers.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._wasm_pin_update"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.publish": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/publish.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.cli.collab_send_gate",
        "agentteams.collab_watch.activity",
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.clock",
        "agentteams.collab_watch.drafts",
        "agentteams.collab_watch.fetch",
        "agentteams.collab_watch.proc",
        "agentteams.collab_watch.publish_git",
        "agentteams.collab_watch.sanitize",
        "agentteams.collab_watch.state",
        "agentteams.collab_watch.terminal",
        "agentteams.collab_watch.workspace",
        "agentteams.collab_watch.writes",
        "agentteams.user_verify_keys"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.publish_git": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/publish_git.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.config",
        "agentteams.collab_watch.pins",
        "agentteams.collab_watch.proc",
        "agentteams.collab_watch.sanitize",
        "agentteams.collab_watch.workspace",
        "agentteams.scan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.respond": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/respond.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.collab_send_gate",
        "agentteams.cli.decision_log",
        "agentteams.cli.dev_merge",
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.clock",
        "agentteams.collab_watch.config",
        "agentteams.collab_watch.proc",
        "agentteams.collab_watch.publish",
        "agentteams.collab_watch.state",
        "agentteams.collab_watch.workspace"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.respond_install": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/respond_install.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.collab_send_gate",
        "agentteams.cli.decision_log",
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.config",
        "agentteams.collab_watch.pins",
        "agentteams.collab_watch.proc",
        "agentteams.collab_watch.respond"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.review_child": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/review_child.py",
      "is_package": false,
      "imports_internal": [
        "agentteams",
        "agentteams._sandbox_profiles",
        "agentteams.collab_watch.proc",
        "agentteams.collab_watch.providers",
        "agentteams.ollama_filter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.review_gate": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/review_gate.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._sandbox_profiles",
        "agentteams.atomicio",
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.keystore",
        "agentteams.collab_watch.proc",
        "agentteams.collab_watch.providers",
        "agentteams.collab_watch.review_child",
        "agentteams.collab_watch.sanitize"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.review_install": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/review_install.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.collab_watch.keystore",
        "agentteams.collab_watch.pins",
        "agentteams.collab_watch.proc",
        "agentteams.collab_watch.providers"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.reviewer": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/reviewer.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.collab_send_gate",
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.providers",
        "agentteams.collab_watch.review_child",
        "agentteams.collab_watch.review_gate",
        "agentteams.collab_watch.sanitize",
        "agentteams.collab_watch.state",
        "agentteams.scan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.sanitize": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/sanitize.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.selftest": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/selftest.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.keystore",
        "agentteams.collab_watch.proc",
        "agentteams.collab_watch.providers",
        "agentteams.collab_watch.review_child",
        "agentteams.collab_watch.review_gate",
        "agentteams.collab_watch.reviewer",
        "agentteams.collab_watch.state"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.send": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/send.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.collab_send_gate",
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.config",
        "agentteams.collab_watch.drafts",
        "agentteams.collab_watch.fetch",
        "agentteams.collab_watch.proc",
        "agentteams.collab_watch.sanitize",
        "agentteams.collab_watch.terminal",
        "agentteams.collab_watch.writes"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.snapshot": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/snapshot.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.collab_watch.proc",
        "agentteams.gitdirs"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.state": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/state.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.gitdirs"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.terminal": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/terminal.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.update_lock"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.units": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/units.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.wheel_record": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/wheel_record.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.collab_watch.snapshot"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.workspace": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/workspace.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.pins",
        "agentteams.collab_watch.proc"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.collab_watch.writes": {
      "package": "agentteams.collab_watch",
      "path": "agentteams/collab_watch/writes.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.config",
        "agentteams.collab_watch.fetch",
        "agentteams.collab_watch.proc"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.comm_graph": {
      "package": "agentteams",
      "path": "agentteams/comm_graph/__init__.py",
      "is_package": true,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.comm_graph.__main__": {
      "package": "agentteams.comm_graph",
      "path": "agentteams/comm_graph/__main__.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.comm_graph"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.confinement": {
      "package": "agentteams",
      "path": "agentteams/confinement.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._bwrap_survivors",
        "agentteams._sandbox_profiles",
        "agentteams.atomicio",
        "agentteams.frameworks._sandbox_emit",
        "agentteams.runner_wasm"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.control_plane_field": {
      "package": "agentteams",
      "path": "agentteams/control_plane_field.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.host_features",
        "agentteams.sandbox_state"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.control_plane_io": {
      "package": "agentteams",
      "path": "agentteams/control_plane_io.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._sandbox_emit",
        "agentteams.sandbox_state"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.convert": {
      "package": "agentteams",
      "path": "agentteams/convert.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._agents_md_ownership",
        "agentteams.frameworks._agents_md_slim",
        "agentteams.frameworks.base",
        "agentteams.frameworks.registry",
        "agentteams.handoff_sidecar",
        "agentteams.interop_grant_check",
        "agentteams.interop_helpers",
        "agentteams.interop_write_policy",
        "agentteams.wasm_enforcement"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.coord": {
      "package": "agentteams",
      "path": "agentteams/coord.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._bus_db_transfer",
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams._coord_crypto",
        "agentteams._coord_dispatch",
        "agentteams._coord_dual",
        "agentteams._coord_fleet",
        "agentteams._coord_keyring",
        "agentteams._coord_lifecycle",
        "agentteams._coord_notify",
        "agentteams._coord_runtime",
        "agentteams._coord_team_discovery",
        "agentteams.atomicio",
        "agentteams.coord_agy_hook",
        "agentteams.sandbox_handoff"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.coord_agy_hook": {
      "package": "agentteams",
      "path": "agentteams/coord_agy_hook.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_dispatch",
        "agentteams._coord_runtime",
        "agentteams._coord_team_discovery"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.coord_daemon": {
      "package": "agentteams",
      "path": "agentteams/coord_daemon.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._bus_db_transfer",
        "agentteams._coord_auto_spawn",
        "agentteams._coord_backend",
        "agentteams._coord_crypto",
        "agentteams._coord_daemon_receiver",
        "agentteams._coord_dispatch",
        "agentteams._coord_dual",
        "agentteams._coord_fallback_runner",
        "agentteams._coord_launchd",
        "agentteams._coord_lifecycle",
        "agentteams._coord_runtime",
        "agentteams._coord_stale_watchdog",
        "agentteams._coord_team_discovery",
        "agentteams._coord_threads"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.coord_dashboard": {
      "package": "agentteams",
      "path": "agentteams/coord_dashboard.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._bus_db_ops",
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams._coord_dashboard_ci",
        "agentteams._coord_dashboard_workflows",
        "agentteams._coord_stale_digest",
        "agentteams._coord_team_discovery",
        "agentteams._ide_launcher",
        "agentteams.coord_daemon"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.copilot_body_limit": {
      "package": "agentteams",
      "path": "agentteams/copilot_body_limit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.copilot_vscode",
        "agentteams.user_regions",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.data.agentteams-runner-mcp": {
      "package": "agentteams.data",
      "path": "agentteams/data/agentteams-runner-mcp.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.data.agentteams-wasm-mcp": {
      "package": "agentteams.data",
      "path": "agentteams/data/agentteams-wasm-mcp.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.data.codex-role-gate": {
      "package": "agentteams.data",
      "path": "agentteams/data/codex-role-gate.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.data.goose-coordination-mcp": {
      "package": "agentteams.data",
      "path": "agentteams/data/goose-coordination-mcp.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.data.goose-openrouter-route-proxy": {
      "package": "agentteams.data",
      "path": "agentteams/data/goose-openrouter-route-proxy.py",
      "is_package": false,
      "imports_internal": [],
      "external": [
        "PIL",
        "cv2",
        "numpy",
        "pytesseract"
      ],
      "repo_local": []
    },
    "agentteams.data.goose-readfs-mcp": {
      "package": "agentteams.data",
      "path": "agentteams/data/goose-readfs-mcp.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.data.goose-run-resilient": {
      "package": "agentteams.data",
      "path": "agentteams/data/goose-run-resilient.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.data.vulnscan_tools.egress_proxy": {
      "package": "agentteams.data.vulnscan_tools",
      "path": "agentteams/data/vulnscan_tools/egress_proxy.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.data.vulnscan_tools.selftest": {
      "package": "agentteams.data.vulnscan_tools",
      "path": "agentteams/data/vulnscan_tools/selftest.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.data.wasm_agent_guest": {
      "package": "agentteams.data",
      "path": "agentteams/data/wasm_agent_guest.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.data.wasm_probes.probe": {
      "package": "agentteams.data.wasm_probes",
      "path": "agentteams/data/wasm_probes/probe.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.data.x-discourse-worker": {
      "package": "agentteams.data",
      "path": "agentteams/data/x-discourse-worker.py",
      "is_package": false,
      "imports_internal": [],
      "external": [
        "httpx"
      ],
      "repo_local": []
    },
    "agentteams.descriptor_union": {
      "package": "agentteams",
      "path": "agentteams/descriptor_union.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.doc_overlap": {
      "package": "agentteams",
      "path": "agentteams/doc_overlap.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.doctor": {
      "package": "agentteams",
      "path": "agentteams/doctor.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._agent_stub_check",
        "agentteams._doctor_coord",
        "agentteams._doctor_sot",
        "agentteams._doctor_wasm",
        "agentteams.agent_runtime",
        "agentteams.audit",
        "agentteams.audit_agent_contract",
        "agentteams.backup",
        "agentteams.budget",
        "agentteams.cli.all_surfaces_switch",
        "agentteams.cli.enable_coord",
        "agentteams.control_plane_field",
        "agentteams.copilot_body_limit",
        "agentteams.env_hygiene",
        "agentteams.frameworks._claude_model",
        "agentteams.frameworks._claude_wiring_check",
        "agentteams.frameworks.goose_recipe_merge",
        "agentteams.frameworks.goose_recipe_read",
        "agentteams.frameworks.goose_tool_scoping",
        "agentteams.hygiene_rules",
        "agentteams.memory_index_surfaces",
        "agentteams.orphan_fences",
        "agentteams.prompt_roots",
        "agentteams.rules_projection",
        "agentteams.signing_switch",
        "agentteams.source_provenance",
        "agentteams.surface_matrix",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.drift": {
      "package": "agentteams",
      "path": "agentteams/drift.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.emit",
        "agentteams.frameworks.claude",
        "agentteams.frameworks.format_spec",
        "agentteams.frameworks.registry"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.emit": {
      "package": "agentteams",
      "path": "agentteams/emit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._emit_build_state",
        "agentteams._hardening_merge",
        "agentteams._retrieval_carry",
        "agentteams.atomicio",
        "agentteams.backup",
        "agentteams.budget",
        "agentteams.emit_report",
        "agentteams.fence_baseline",
        "agentteams.fence_inject",
        "agentteams.fence_twins",
        "agentteams.fences",
        "agentteams.frameworks.codex",
        "agentteams.frameworks.structural_merge",
        "agentteams.front_matter_baseline",
        "agentteams.front_matter_merge",
        "agentteams.learned_blocks",
        "agentteams.project_notes",
        "agentteams.project_text_carry",
        "agentteams.shrink_allow",
        "agentteams.stale_surface_paths",
        "agentteams.user_regions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.emit_report": {
      "package": "agentteams",
      "path": "agentteams/emit_report.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.agent_runtime",
        "agentteams.emit",
        "agentteams.front_matter_merge",
        "agentteams.placeholder_scan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.enrich": {
      "package": "agentteams",
      "path": "agentteams/enrich/__init__.py",
      "is_package": true,
      "imports_internal": [
        "agentteams.enrich._audit",
        "agentteams.enrich._enrich",
        "agentteams.enrich._models",
        "agentteams.enrich._tools"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.enrich._audit": {
      "package": "agentteams.enrich",
      "path": "agentteams/enrich/_audit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.enrich._fills",
        "agentteams.enrich._models",
        "agentteams.enrich._tools",
        "agentteams.placeholder_scan",
        "agentteams.tool_metadata_catalog"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.enrich._enrich": {
      "package": "agentteams.enrich",
      "path": "agentteams/enrich/_enrich.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.enrich._fills",
        "agentteams.enrich._models",
        "agentteams.enrich._notebooks",
        "agentteams.enrich._tools"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.enrich._fills": {
      "package": "agentteams.enrich",
      "path": "agentteams/enrich/_fills.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._archetype_placeholders",
        "agentteams.frameworks.registry"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.enrich._models": {
      "package": "agentteams.enrich",
      "path": "agentteams/enrich/_models.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.enrich._notebooks": {
      "package": "agentteams.enrich",
      "path": "agentteams/enrich/_notebooks.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.enrich._models",
        "agentteams.enrich._tools",
        "agentteams.tool_metadata_catalog"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.enrich._tools": {
      "package": "agentteams.enrich",
      "path": "agentteams/enrich/_tools.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.tool_metadata_catalog"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.env_hygiene": {
      "package": "agentteams",
      "path": "agentteams/env_hygiene.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.git_exec",
        "agentteams.scan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.errors": {
      "package": "agentteams",
      "path": "agentteams/errors.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.eval_adapters": {
      "package": "agentteams",
      "path": "agentteams/eval_adapters/__init__.py",
      "is_package": true,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.eval_adapters.inspect_ai": {
      "package": "agentteams.eval_adapters",
      "path": "agentteams/eval_adapters/inspect_ai.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.eval_adapters.openai_evals": {
      "package": "agentteams.eval_adapters",
      "path": "agentteams/eval_adapters/openai_evals.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.eval_suite": {
      "package": "agentteams",
      "path": "agentteams/eval_suite.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.redteam.workflow_spec"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.explorer_sync": {
      "package": "agentteams",
      "path": "agentteams/explorer_sync.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.feature_audit": {
      "package": "agentteams",
      "path": "agentteams/feature_audit.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.feature_catalog": {
      "package": "agentteams",
      "path": "agentteams/feature_catalog.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.fence_baseline": {
      "package": "agentteams",
      "path": "agentteams/fence_baseline.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.artifacts",
        "agentteams.drift",
        "agentteams.fences"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.fence_inject": {
      "package": "agentteams",
      "path": "agentteams/fence_inject.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.backup",
        "agentteams.emit",
        "agentteams.fences",
        "agentteams.frameworks.codex"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.fence_twin_acks": {
      "package": "agentteams",
      "path": "agentteams/fence_twin_acks.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.fence_twins": {
      "package": "agentteams",
      "path": "agentteams/fence_twins.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.fence_twin_acks",
        "agentteams.fences",
        "agentteams.frameworks.goose_recipe_merge",
        "agentteams.unfenced",
        "agentteams.user_regions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.fences": {
      "package": "agentteams",
      "path": "agentteams/fences.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.backup",
        "agentteams.fence_baseline",
        "agentteams.fence_twins",
        "agentteams.frameworks.goose_recipe_merge",
        "agentteams.front_matter_merge",
        "agentteams.shrink_allow",
        "agentteams.unfenced",
        "agentteams.whole_body_migration"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.fleet": {
      "package": "agentteams",
      "path": "agentteams/fleet.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._fleet_bridge",
        "agentteams._fleet_fences",
        "agentteams._fleet_grok",
        "agentteams._fleet_locks",
        "agentteams._fleet_report",
        "agentteams._fleet_shrink_grants",
        "agentteams._fleet_snapshot",
        "agentteams._fleet_twin_acks",
        "agentteams.backup",
        "agentteams.brief_schema",
        "agentteams.fence_twins",
        "agentteams.fences",
        "agentteams.front_matter_baseline",
        "agentteams.git_exec",
        "agentteams.projection_marker",
        "agentteams.signing_switch",
        "agentteams.vulnscan.project_policy",
        "agentteams.whole_body_migration"
      ],
      "external": [],
      "repo_local": [
        "build_team"
      ]
    },
    "agentteams.framework_conformance": {
      "package": "agentteams",
      "path": "agentteams/framework_conformance.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.framework_research"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.framework_freshness": {
      "package": "agentteams",
      "path": "agentteams/framework_freshness.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.drift"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.framework_research": {
      "package": "agentteams",
      "path": "agentteams/framework_research.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.format_spec"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks": {
      "package": "agentteams",
      "path": "agentteams/frameworks/__init__.py",
      "is_package": true,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._agents_dir_rewrite": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_agents_dir_rewrite.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._agents_md_ownership": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_agents_md_ownership.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.fences"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._agents_md_rules": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_agents_md_rules.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.render"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._agents_md_slim": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_agents_md_slim.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.fences",
        "agentteams.unfenced"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._claude_egress_check": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_claude_egress_check.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._claude_model": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_claude_model.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.agent_runtime",
        "agentteams.write_policy",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._claude_wiring_check": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_claude_wiring_check.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.agent_runtime",
        "agentteams.atomicio",
        "agentteams.cli.signed_authorization",
        "agentteams.frameworks._claude_egress_check",
        "agentteams.frameworks._claude_model",
        "agentteams.frameworks.claude"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._codex_role_gate_emit": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_codex_role_gate_emit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._codex_sandbox_emit",
        "agentteams.frameworks.goose_docs",
        "agentteams.frameworks.goose_tool_scoping",
        "agentteams.write_policy"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._codex_sandbox_emit": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_codex_sandbox_emit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._codex_role_gate_emit",
        "agentteams.frameworks._codex_wasm_gate",
        "agentteams.frameworks._control_plane_protect",
        "agentteams.frameworks._goose_sandbox_emit",
        "agentteams.frameworks._write_roots",
        "agentteams.frameworks.goose_tool_scoping",
        "agentteams.sandbox_state"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._codex_wasm_gate": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_codex_wasm_gate.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._codex_role_gate_emit",
        "agentteams.frameworks._codex_sandbox_emit",
        "agentteams.slugs",
        "agentteams.wasm_config",
        "agentteams.wasm_enforcement",
        "agentteams.write_policy"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._control_plane_protect": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_control_plane_protect.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.sandbox_effects",
        "agentteams.gate_policy",
        "agentteams.wasm_config"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._coord_hook_emit": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_coord_hook_emit.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._gate_firing_hook_emit": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_gate_firing_hook_emit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.claude"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._goose_egress": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_goose_egress.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._goose_sandbox_emit": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_goose_sandbox_emit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._control_plane_protect",
        "agentteams.frameworks._goose_egress",
        "agentteams.frameworks._linux_sandbox_emit",
        "agentteams.frameworks._sandbox_drift",
        "agentteams.frameworks._sandbox_emit",
        "agentteams.frameworks._write_roots",
        "agentteams.host_features",
        "agentteams.sandbox_state"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._grok_sandbox_emit": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_grok_sandbox_emit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._codex_sandbox_emit",
        "agentteams.frameworks._goose_sandbox_emit",
        "agentteams.frameworks._write_roots",
        "agentteams.frameworks.claude",
        "agentteams.grok_config_emit",
        "agentteams.sandbox_state"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._grok_tool_scoping": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_grok_tool_scoping.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._knowledge_hook_emit": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_knowledge_hook_emit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._coord_hook_emit",
        "agentteams.frameworks._gate_firing_hook_emit",
        "agentteams.frameworks.claude"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._linux_sandbox_emit": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_linux_sandbox_emit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.host_features",
        "agentteams.sandbox_state"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._prompt_root_protect": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_prompt_root_protect.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._sandbox_drift": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_sandbox_drift.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.sandbox_state"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._sandbox_emit": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_sandbox_emit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._control_plane_protect",
        "agentteams.frameworks._prompt_root_protect",
        "agentteams.frameworks._signing_key_paths",
        "agentteams.frameworks._write_roots",
        "agentteams.sandbox_state"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._signing_key_paths": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_signing_key_paths.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._wasm_team_docs": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_wasm_team_docs.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._sandbox_profiles",
        "agentteams.frameworks._write_roots",
        "agentteams.model_providers",
        "agentteams.sandbox_state",
        "agentteams.wasm_agent.team"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._wasm_tool_scoping": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_wasm_tool_scoping.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._wasm_wiring": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_wasm_wiring.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.codex_mcp_emit",
        "agentteams.frameworks._sandbox_emit",
        "agentteams.frameworks.goose_tool_scoping",
        "agentteams.sandbox_state",
        "agentteams.wasm_config",
        "agentteams.wasm_mcp"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._work_summary_hook_emit": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_work_summary_hook_emit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.claude"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks._write_roots": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/_write_roots.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.agents_md": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/agents_md.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._agents_dir_rewrite",
        "agentteams.frameworks._agents_md_ownership",
        "agentteams.frameworks._agents_md_rules",
        "agentteams.frameworks._agents_md_slim",
        "agentteams.frameworks.base",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.antigravity": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/antigravity.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.capability_map",
        "agentteams.frameworks._agents_md_ownership",
        "agentteams.frameworks._agents_md_rules",
        "agentteams.frameworks._coord_hook_emit",
        "agentteams.frameworks.agents_md",
        "agentteams.frameworks.base",
        "agentteams.frameworks.claude",
        "agentteams.frameworks.format_spec",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.base": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/base.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._coord_hook_emit",
        "agentteams.frameworks._knowledge_hook_emit",
        "agentteams.frameworks._linux_sandbox_emit",
        "agentteams.frameworks._sandbox_emit",
        "agentteams.frameworks._wasm_wiring",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.canonical_paths": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/canonical_paths.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.format_spec",
        "agentteams.frameworks.registry"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.claude": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/claude.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._claude_model",
        "agentteams.frameworks._claude_wiring_check",
        "agentteams.frameworks._control_plane_protect",
        "agentteams.frameworks._knowledge_hook_emit",
        "agentteams.frameworks._prompt_root_protect",
        "agentteams.frameworks._sandbox_drift",
        "agentteams.frameworks._sandbox_emit",
        "agentteams.frameworks._wasm_wiring",
        "agentteams.frameworks._work_summary_hook_emit",
        "agentteams.frameworks._write_roots",
        "agentteams.frameworks.base",
        "agentteams.gate_policy",
        "agentteams.runner_mcp",
        "agentteams.sandbox_state",
        "agentteams.wasm_enforcement",
        "agentteams.wasm_mcp",
        "agentteams.write_policy",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.codex": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/codex.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.agent_runtime",
        "agentteams.capability_map",
        "agentteams.fences",
        "agentteams.frameworks._agents_dir_rewrite",
        "agentteams.frameworks._agents_md_ownership",
        "agentteams.frameworks._agents_md_rules",
        "agentteams.frameworks._codex_role_gate_emit",
        "agentteams.frameworks._codex_sandbox_emit",
        "agentteams.frameworks._linux_sandbox_emit",
        "agentteams.frameworks.agents_md",
        "agentteams.frameworks.copilot_vscode",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.copilot_cli": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/copilot_cli.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.base",
        "agentteams.frameworks.copilot_vscode",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.copilot_vscode": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/copilot_vscode.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.agent_runtime",
        "agentteams.frameworks.base",
        "agentteams.frameworks.format_spec",
        "agentteams.slugs",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.format_spec": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/format_spec.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.goose": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/goose.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.bridge_subagents_goose",
        "agentteams.capability_map",
        "agentteams.frameworks._agents_md_ownership",
        "agentteams.frameworks._agents_md_rules",
        "agentteams.frameworks._agents_md_slim",
        "agentteams.frameworks._goose_sandbox_emit",
        "agentteams.frameworks.base",
        "agentteams.frameworks.goose_coordination",
        "agentteams.frameworks.goose_docs",
        "agentteams.frameworks.goose_recipe_emit",
        "agentteams.frameworks.goose_recipe_grants",
        "agentteams.frameworks.goose_recipe_read",
        "agentteams.frameworks.goose_recipe_validate",
        "agentteams.frameworks.goose_tool_scoping",
        "agentteams.runner_mcp",
        "agentteams.write_policy"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.goose_coordination": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/goose_coordination.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.goose"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.goose_docs": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/goose_docs.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.capability_hints",
        "agentteams.frameworks.goose_tool_scoping"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.goose_recipe_emit": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/goose_recipe_emit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.base",
        "agentteams.frameworks.goose_recipe_merge",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.goose_recipe_grants": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/goose_recipe_grants.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._wasm_wiring",
        "agentteams.frameworks.goose_coordination",
        "agentteams.frameworks.goose_recipe_emit",
        "agentteams.frameworks.goose_tool_scoping",
        "agentteams.runner_mcp",
        "agentteams.wasm_enforcement",
        "agentteams.wasm_mcp",
        "agentteams.write_policy"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.goose_recipe_merge": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/goose_recipe_merge.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.audit_agent_contract",
        "agentteams.frameworks.goose_recipe_read",
        "agentteams.frameworks.goose_recipe_validate",
        "agentteams.frameworks.goose_tool_scoping"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.goose_recipe_read": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/goose_recipe_read.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.goose_recipe_validate": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/goose_recipe_validate.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.goose_recipe_read"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.goose_tool_scoping": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/goose_tool_scoping.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._write_roots",
        "agentteams.frameworks.goose_recipe_emit",
        "agentteams.frameworks.goose_recipe_read"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.grok": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/grok.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.capability_map",
        "agentteams.frameworks._agents_md_ownership",
        "agentteams.frameworks._agents_md_rules",
        "agentteams.frameworks._grok_sandbox_emit",
        "agentteams.frameworks._grok_tool_scoping",
        "agentteams.frameworks.agents_md",
        "agentteams.frameworks.base",
        "agentteams.frameworks.claude",
        "agentteams.frameworks.format_spec",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.registry": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/registry.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.agents_md",
        "agentteams.frameworks.antigravity",
        "agentteams.frameworks.base",
        "agentteams.frameworks.claude",
        "agentteams.frameworks.codex",
        "agentteams.frameworks.copilot_cli",
        "agentteams.frameworks.copilot_vscode",
        "agentteams.frameworks.goose",
        "agentteams.frameworks.grok",
        "agentteams.frameworks.wasm"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.structural_merge": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/structural_merge.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.agent_runtime",
        "agentteams.agents_md_order",
        "agentteams.frameworks._agents_md_rules",
        "agentteams.frameworks._agents_md_slim",
        "agentteams.frameworks.goose_recipe_merge",
        "agentteams.learned_blocks",
        "agentteams.user_regions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frameworks.wasm": {
      "package": "agentteams.frameworks",
      "path": "agentteams/frameworks/wasm.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._agents_dir_rewrite",
        "agentteams.frameworks._agents_md_rules",
        "agentteams.frameworks._wasm_team_docs",
        "agentteams.frameworks._wasm_tool_scoping",
        "agentteams.frameworks.agents_md",
        "agentteams.frameworks.base",
        "agentteams.model_routing",
        "agentteams.sandbox_state",
        "agentteams.wasm_agent.team",
        "agentteams.wasm_config",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.front_matter_baseline": {
      "package": "agentteams",
      "path": "agentteams/front_matter_baseline.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.drift",
        "agentteams.front_matter_merge"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.front_matter_merge": {
      "package": "agentteams",
      "path": "agentteams/front_matter_merge.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.front_matter_reconcile": {
      "package": "agentteams",
      "path": "agentteams/front_matter_reconcile.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.reconcile_apply_gate",
        "agentteams.front_matter_merge",
        "agentteams.front_matter_widening",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.front_matter_widening": {
      "package": "agentteams",
      "path": "agentteams/front_matter_widening.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.front_matter_merge"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.frozen_team_spec": {
      "package": "agentteams",
      "path": "agentteams/frozen_team_spec.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.analyze",
        "agentteams.brief_schema",
        "agentteams.write_policy"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.gate_catch_ledger": {
      "package": "agentteams",
      "path": "agentteams/gate_catch_ledger.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.registry",
        "agentteams.liaison_logs",
        "agentteams.plan_paths",
        "agentteams.plan_steps"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.gate_policy": {
      "package": "agentteams",
      "path": "agentteams/gate_policy.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._write_roots"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.git_exec": {
      "package": "agentteams",
      "path": "agentteams/git_exec.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.git_hooks": {
      "package": "agentteams",
      "path": "agentteams/git_hooks.py",
      "is_package": false,
      "imports_internal": [
        "agentteams",
        "agentteams._hook_python",
        "agentteams._local_ci_pre_push",
        "agentteams.architecture",
        "agentteams.cli.artifacts",
        "agentteams.emit",
        "agentteams.errors",
        "agentteams.graph",
        "agentteams.knowledge_hooks",
        "agentteams.update_lock"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.gitdirs": {
      "package": "agentteams",
      "path": "agentteams/gitdirs.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.github_management": {
      "package": "agentteams",
      "path": "agentteams/github_management.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.dev_merge",
        "agentteams.cli.governance_targets",
        "agentteams.integrity",
        "agentteams.mcp_catalog",
        "agentteams.release_required_checks"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.goose_config": {
      "package": "agentteams",
      "path": "agentteams/goose_config.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.governance_log_repair": {
      "package": "agentteams",
      "path": "agentteams/governance_log_repair.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.backup",
        "agentteams.cli.decision_log_migrate",
        "agentteams.governance_logs"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.governance_logs": {
      "package": "agentteams",
      "path": "agentteams/governance_logs.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.decision_chain",
        "agentteams.cli.decision_log",
        "agentteams.cli.decision_log_migrate",
        "agentteams.governance_log_repair"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.graph": {
      "package": "agentteams",
      "path": "agentteams/graph.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.graph_inputs",
        "agentteams.svg_render"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.graph_inputs": {
      "package": "agentteams",
      "path": "agentteams/graph_inputs.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.grok_config_emit": {
      "package": "agentteams",
      "path": "agentteams/grok_config_emit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.codex_mcp_emit",
        "agentteams.frameworks._agents_md_ownership",
        "agentteams.frameworks._sandbox_emit",
        "agentteams.mcp_emit",
        "agentteams.toml_write",
        "agentteams.wasm_mcp"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.handoff_payloads": {
      "package": "agentteams",
      "path": "agentteams/handoff_payloads.py",
      "is_package": false,
      "imports_internal": [],
      "external": [
        "jsonschema"
      ],
      "repo_local": []
    },
    "agentteams.handoff_sidecar": {
      "package": "agentteams",
      "path": "agentteams/handoff_sidecar.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.base",
        "agentteams.frameworks.registry",
        "agentteams.interop_helpers"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.hook_guard": {
      "package": "agentteams",
      "path": "agentteams/hook_guard.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.hooks_emit": {
      "package": "agentteams",
      "path": "agentteams/hooks_emit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.cli.term_check"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.host_features": {
      "package": "agentteams",
      "path": "agentteams/host_features.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.hygiene": {
      "package": "agentteams",
      "path": "agentteams/hygiene.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.hygiene_rules": {
      "package": "agentteams",
      "path": "agentteams/hygiene_rules.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.fences",
        "agentteams.scan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.ide_android_studio": {
      "package": "agentteams",
      "path": "agentteams/ide_android_studio.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.ide_overlays": {
      "package": "agentteams",
      "path": "agentteams/ide_overlays.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.ide_android_studio"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.ingest": {
      "package": "agentteams",
      "path": "agentteams/ingest.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._ingest_authority",
        "agentteams._text_governance",
        "agentteams._utils",
        "agentteams.agent_runtime",
        "agentteams.analyze_tools",
        "agentteams.backup",
        "agentteams.brief_schema",
        "agentteams.tool_version_source"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.instructions_split": {
      "package": "agentteams",
      "path": "agentteams/instructions_split.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.integrity": {
      "package": "agentteams",
      "path": "agentteams/integrity.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.git_exec"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.interop": {
      "package": "agentteams",
      "path": "agentteams/interop.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._interop_grok",
        "agentteams.backup",
        "agentteams.canonical",
        "agentteams.capability_map",
        "agentteams.fences",
        "agentteams.frameworks._agents_md_ownership",
        "agentteams.frameworks._agents_md_slim",
        "agentteams.frameworks.base",
        "agentteams.frameworks.grok",
        "agentteams.frameworks.registry",
        "agentteams.handoff_sidecar",
        "agentteams.interop_grant_check",
        "agentteams.interop_helpers",
        "agentteams.interop_write_policy",
        "agentteams.mcp_emit",
        "agentteams.projection_marker",
        "agentteams.wasm_enforcement",
        "agentteams.write_policy",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.interop_grant_check": {
      "package": "agentteams",
      "path": "agentteams/interop_grant_check.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.capability_map",
        "agentteams.cli.decision_chain",
        "agentteams.cli.decision_log",
        "agentteams.frameworks._codex_role_gate_emit",
        "agentteams.frameworks.copilot_vscode",
        "agentteams.frameworks.goose_recipe_read",
        "agentteams.frameworks.goose_tool_scoping",
        "agentteams.frameworks.registry",
        "agentteams.governance_logs",
        "agentteams.runner_mcp",
        "agentteams.slugs",
        "agentteams.write_policy",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.interop_helpers": {
      "package": "agentteams",
      "path": "agentteams/interop_helpers.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.agent_runtime",
        "agentteams.backup",
        "agentteams.canonical",
        "agentteams.capability_map",
        "agentteams.fences",
        "agentteams.frameworks._agents_md_ownership",
        "agentteams.frameworks._grok_tool_scoping",
        "agentteams.frameworks.format_spec",
        "agentteams.frameworks.registry",
        "agentteams.mcp_emit",
        "agentteams.memory_index_surfaces",
        "agentteams.projection_marker",
        "agentteams.slugs",
        "agentteams.yaml_frontmatter"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.interop_write_policy": {
      "package": "agentteams",
      "path": "agentteams/interop_write_policy.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.audit_agent_contract",
        "agentteams.frameworks._codex_role_gate_emit",
        "agentteams.frameworks._codex_sandbox_emit",
        "agentteams.frameworks.goose_tool_scoping",
        "agentteams.proposal_policy",
        "agentteams.runner_mcp",
        "agentteams.write_policy"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.keystore": {
      "package": "agentteams",
      "path": "agentteams/keystore.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.collab_watch.budget",
        "agentteams.collab_watch.pins",
        "agentteams.collab_watch.proc",
        "agentteams.collab_watch.terminal"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.knowledge_hooks": {
      "package": "agentteams",
      "path": "agentteams/knowledge_hooks.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._hook_python",
        "agentteams.git_hooks"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.knowledge_refresh": {
      "package": "agentteams",
      "path": "agentteams/knowledge_refresh.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._api_impact_range",
        "agentteams.agent_doc_sync",
        "agentteams.drift",
        "agentteams.git_exec",
        "agentteams.git_hooks",
        "agentteams.knowledge_refs",
        "agentteams.knowledge_report",
        "agentteams.learned_blocks",
        "agentteams.living_doc",
        "agentteams.scan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.knowledge_refs": {
      "package": "agentteams",
      "path": "agentteams/knowledge_refs.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.knowledge_report": {
      "package": "agentteams",
      "path": "agentteams/knowledge_report.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.knowledge_refresh",
        "agentteams.knowledge_refs"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.knowledge_session": {
      "package": "agentteams",
      "path": "agentteams/knowledge_session.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.knowledge_refresh",
        "agentteams.knowledge_report",
        "agentteams.update_lock"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.launcher_lineage": {
      "package": "agentteams",
      "path": "agentteams/launcher_lineage.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.frameworks._linux_sandbox_emit"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.learned_blocks": {
      "package": "agentteams",
      "path": "agentteams/learned_blocks.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.fences",
        "agentteams.frameworks.codex",
        "agentteams.frameworks.goose_recipe_validate",
        "agentteams.scan",
        "agentteams.unfenced"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.liaison_logs": {
      "package": "agentteams",
      "path": "agentteams/liaison_logs.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.mcp_need"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.living_doc": {
      "package": "agentteams",
      "path": "agentteams/living_doc.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.knowledge_refs",
        "agentteams.learned_blocks"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.local_ci": {
      "package": "agentteams",
      "path": "agentteams/local_ci.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._local_ci_container",
        "agentteams.atomicio",
        "agentteams.explorer_sync",
        "agentteams.git_exec"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.man": {
      "package": "agentteams",
      "path": "agentteams/man.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": [
        "build_team"
      ]
    },
    "agentteams.manifest_format": {
      "package": "agentteams",
      "path": "agentteams/manifest_format.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.registry",
        "agentteams.wasm_config"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.mcp_catalog": {
      "package": "agentteams",
      "path": "agentteams/mcp_catalog.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.codex_mcp_emit",
        "agentteams.frameworks.goose",
        "agentteams.grok_config_emit",
        "agentteams.mcp_emit"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.mcp_detect": {
      "package": "agentteams",
      "path": "agentteams/mcp_detect.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.mcp_need",
        "agentteams.slugs",
        "agentteams.write_policy"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.mcp_direct_grants": {
      "package": "agentteams",
      "path": "agentteams/mcp_direct_grants.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.signed_ledger",
        "agentteams.confinement",
        "agentteams.frameworks._sandbox_emit",
        "agentteams.proposal_policy",
        "agentteams.proposals",
        "agentteams.runner_mcp",
        "agentteams.user_verify_keys"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.mcp_emit": {
      "package": "agentteams",
      "path": "agentteams/mcp_emit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio"
      ],
      "external": [
        "jsonschema"
      ],
      "repo_local": []
    },
    "agentteams.mcp_need": {
      "package": "agentteams",
      "path": "agentteams/mcp_need.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.mcp_need_report": {
      "package": "agentteams",
      "path": "agentteams/mcp_need_report.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.mcp_need"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.mcp_servers": {
      "package": "agentteams",
      "path": "agentteams/mcp_servers/__init__.py",
      "is_package": true,
      "imports_internal": [
        "agentteams.mcp_servers._stdio"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.mcp_servers._coord_pointer": {
      "package": "agentteams.mcp_servers",
      "path": "agentteams/mcp_servers/_coord_pointer.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_identity",
        "agentteams._coord_team_discovery",
        "agentteams.git_exec",
        "agentteams.mcp_servers._stdio"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.mcp_servers._coord_tools": {
      "package": "agentteams.mcp_servers",
      "path": "agentteams/mcp_servers/_coord_tools.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams._coord_crypto",
        "agentteams._coord_identity",
        "agentteams._coord_team_discovery",
        "agentteams._coord_threads",
        "agentteams.coord",
        "agentteams.mcp_servers._coord_pointer",
        "agentteams.mcp_servers._stdio"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.mcp_servers._stdio": {
      "package": "agentteams.mcp_servers",
      "path": "agentteams/mcp_servers/_stdio.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.mcp_servers.coord": {
      "package": "agentteams.mcp_servers",
      "path": "agentteams/mcp_servers/coord.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_backend",
        "agentteams._coord_bus",
        "agentteams._coord_crypto",
        "agentteams._coord_dispatch",
        "agentteams._coord_identity",
        "agentteams._coord_lifecycle",
        "agentteams._coord_team_discovery",
        "agentteams._coord_threads",
        "agentteams.coord",
        "agentteams.mcp_servers._coord_tools",
        "agentteams.mcp_servers._stdio"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.mcp_servers.gitread": {
      "package": "agentteams.mcp_servers",
      "path": "agentteams/mcp_servers/gitread.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.mcp_servers._stdio"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.mcp_servers.hub": {
      "package": "agentteams.mcp_servers",
      "path": "agentteams/mcp_servers/hub.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_backend",
        "agentteams.mcp_servers._stdio",
        "agentteams.mcp_servers.coord",
        "agentteams.mcp_servers.recall"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.mcp_servers.knowledge": {
      "package": "agentteams.mcp_servers",
      "path": "agentteams/mcp_servers/knowledge.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.knowledge_refresh",
        "agentteams.knowledge_report",
        "agentteams.mcp_servers._stdio"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.mcp_servers.recall": {
      "package": "agentteams.mcp_servers",
      "path": "agentteams/mcp_servers/recall.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._local_db_index",
        "agentteams.cli.schema_cache",
        "agentteams.code_index",
        "agentteams.errors",
        "agentteams.mcp_servers._stdio",
        "agentteams.memory_index",
        "agentteams.memory_index_store"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.memory_index": {
      "package": "agentteams",
      "path": "agentteams/memory_index.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.memory_index_incremental": {
      "package": "agentteams",
      "path": "agentteams/memory_index_incremental.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.memory_index"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.memory_index_query_log": {
      "package": "agentteams",
      "path": "agentteams/memory_index_query_log.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.scan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.memory_index_store": {
      "package": "agentteams",
      "path": "agentteams/memory_index_store.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.errors"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.memory_index_surfaces": {
      "package": "agentteams",
      "path": "agentteams/memory_index_surfaces.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._local_db",
        "agentteams.cli.frozen_surfaces",
        "agentteams.confinement",
        "agentteams.fleet",
        "agentteams.frameworks.registry",
        "agentteams.git_exec",
        "agentteams.memory_index"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.message_bus": {
      "package": "agentteams",
      "path": "agentteams/message_bus.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_backend",
        "agentteams._coord_crypto",
        "agentteams._coord_memory",
        "agentteams.auto_governance",
        "agentteams.coord"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.model_providers": {
      "package": "agentteams",
      "path": "agentteams/model_providers/__init__.py",
      "is_package": true,
      "imports_internal": [
        "agentteams.model_providers._anthropic",
        "agentteams.model_providers._common",
        "agentteams.model_providers._config",
        "agentteams.model_providers._gemini",
        "agentteams.model_providers._openai",
        "agentteams.model_providers._stub",
        "agentteams.model_providers._transport",
        "agentteams.model_providers._validate"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.model_providers._anthropic": {
      "package": "agentteams.model_providers",
      "path": "agentteams/model_providers/_anthropic.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.model_providers._common",
        "agentteams.model_providers._config",
        "agentteams.vulnscan.gateway_dialects"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.model_providers._common": {
      "package": "agentteams.model_providers",
      "path": "agentteams/model_providers/_common.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.gateway_dialects"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.model_providers._config": {
      "package": "agentteams.model_providers",
      "path": "agentteams/model_providers/_config.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.model_providers._common",
        "agentteams.model_providers._stub"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.model_providers._gemini": {
      "package": "agentteams.model_providers",
      "path": "agentteams/model_providers/_gemini.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.model_providers._common",
        "agentteams.model_providers._config"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.model_providers._openai": {
      "package": "agentteams.model_providers",
      "path": "agentteams/model_providers/_openai.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.model_providers._common",
        "agentteams.model_providers._config"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.model_providers._stub": {
      "package": "agentteams.model_providers",
      "path": "agentteams/model_providers/_stub.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.model_providers._common"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.model_providers._transport": {
      "package": "agentteams.model_providers",
      "path": "agentteams/model_providers/_transport.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.model_providers._common",
        "agentteams.model_providers._config"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.model_providers._validate": {
      "package": "agentteams.model_providers",
      "path": "agentteams/model_providers/_validate.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.model_providers._anthropic",
        "agentteams.model_providers._common",
        "agentteams.model_providers._gemini"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.model_routing": {
      "package": "agentteams",
      "path": "agentteams/model_routing.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.multi_sync": {
      "package": "agentteams",
      "path": "agentteams/multi_sync.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._agent_stub_check",
        "agentteams.backup",
        "agentteams.canonical",
        "agentteams.cli.os_sandbox_switch",
        "agentteams.cli.sandbox_relaxation_gate",
        "agentteams.cli.write_root_policy",
        "agentteams.control_plane_field",
        "agentteams.control_plane_io",
        "agentteams.frameworks._control_plane_protect",
        "agentteams.frameworks._goose_egress",
        "agentteams.frameworks._sandbox_emit",
        "agentteams.frameworks._write_roots",
        "agentteams.frameworks.claude",
        "agentteams.frameworks.registry",
        "agentteams.git_exec",
        "agentteams.handoff_sidecar",
        "agentteams.host_features",
        "agentteams.interop",
        "agentteams.interop_grant_check",
        "agentteams.interop_helpers",
        "agentteams.memory_index_surfaces",
        "agentteams.sandbox_projection",
        "agentteams.sandbox_state",
        "agentteams.sync_baseline",
        "agentteams.sync_classifier",
        "agentteams.sync_hub_refresh",
        "agentteams.sync_pin",
        "agentteams.sync_roster",
        "agentteams.wasm_config"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.ollama_filter": {
      "package": "agentteams",
      "path": "agentteams/ollama_filter.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.onboard": {
      "package": "agentteams",
      "path": "agentteams/onboard.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._coord_team_discovery",
        "agentteams.cli.coord_provision",
        "agentteams.cli.enable_coord",
        "agentteams.feature_catalog",
        "agentteams.ingest"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.operator_script_check": {
      "package": "agentteams",
      "path": "agentteams/operator_script_check.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.orphan_advisory": {
      "package": "agentteams",
      "path": "agentteams/orphan_advisory.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.bridge_subagents_goose",
        "agentteams.cli.adopt_merge_gate"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.orphan_fences": {
      "package": "agentteams",
      "path": "agentteams/orphan_fences.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.backup",
        "agentteams.frameworks._agents_md_ownership",
        "agentteams.frameworks.registry",
        "agentteams.multi_sync",
        "agentteams.sync_pin"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.output_plan": {
      "package": "agentteams",
      "path": "agentteams/output_plan.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.analyze",
        "agentteams.frameworks.base",
        "agentteams.frameworks.format_spec",
        "agentteams.frameworks.registry"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.parallel_plan": {
      "package": "agentteams",
      "path": "agentteams/parallel_plan.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.plan_priority",
        "agentteams.plan_steps"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.placeholder_scan": {
      "package": "agentteams",
      "path": "agentteams/placeholder_scan.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.render"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.plan_header": {
      "package": "agentteams",
      "path": "agentteams/plan_header.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.plan_paths",
        "agentteams.sandbox_handoff"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.plan_paths": {
      "package": "agentteams",
      "path": "agentteams/plan_paths.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.plan_priority": {
      "package": "agentteams",
      "path": "agentteams/plan_priority.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.parallel_plan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.plan_scan": {
      "package": "agentteams",
      "path": "agentteams/plan_scan.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.git_exec",
        "agentteams.plan_paths",
        "agentteams.scan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.plan_steps": {
      "package": "agentteams",
      "path": "agentteams/plan_steps.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.plan_steps_todo": {
      "package": "agentteams",
      "path": "agentteams/plan_steps_todo.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.plan_steps"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.pr_management": {
      "package": "agentteams",
      "path": "agentteams/pr_management.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.project_notes": {
      "package": "agentteams",
      "path": "agentteams/project_notes.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.fences",
        "agentteams.user_regions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.project_text_carry": {
      "package": "agentteams",
      "path": "agentteams/project_text_carry.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.fence_baseline",
        "agentteams.fences",
        "agentteams.frameworks.registry",
        "agentteams.hygiene_rules",
        "agentteams.scan",
        "agentteams.unfenced"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.projection_marker": {
      "package": "agentteams",
      "path": "agentteams/projection_marker.py",
      "is_package": false,
      "imports_internal": [
        "agentteams",
        "agentteams.control_plane_io",
        "agentteams.frameworks._sandbox_emit",
        "agentteams.signing_switch"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.prompt_roots": {
      "package": "agentteams",
      "path": "agentteams/prompt_roots.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.fences"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.proposal_policy": {
      "package": "agentteams",
      "path": "agentteams/proposal_policy.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.confinement",
        "agentteams.frameworks._write_roots"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.proposal_run": {
      "package": "agentteams",
      "path": "agentteams/proposal_run.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.proposal_policy",
        "agentteams.proposals",
        "agentteams.runner_wasm"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.proposal_runner": {
      "package": "agentteams",
      "path": "agentteams/proposal_runner.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.confinement",
        "agentteams.frameworks.goose_tool_scoping",
        "agentteams.mcp_direct_grants",
        "agentteams.proposal_staging",
        "agentteams.proposals",
        "agentteams.runner_mcp",
        "agentteams.runner_wasm",
        "agentteams.sealed_result"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.proposal_staging": {
      "package": "agentteams",
      "path": "agentteams/proposal_staging.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.mcp_direct_grants",
        "agentteams.proposal_policy",
        "agentteams.proposals"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.proposals": {
      "package": "agentteams",
      "path": "agentteams/proposals.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.cli.signed_ledger",
        "agentteams.confinement",
        "agentteams.frameworks._write_roots",
        "agentteams.git_exec",
        "agentteams.proposal_policy",
        "agentteams.proposal_run",
        "agentteams.proposal_staging"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.prose_metrics": {
      "package": "agentteams",
      "path": "agentteams/prose_metrics.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.provenance": {
      "package": "agentteams",
      "path": "agentteams/provenance.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.rank_conformance": {
      "package": "agentteams",
      "path": "agentteams/rank_conformance.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.analyze",
        "agentteams.audit_types",
        "agentteams.capability_map"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.recipe_fields": {
      "package": "agentteams",
      "path": "agentteams/recipe_fields.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam": {
      "package": "agentteams",
      "path": "agentteams/redteam/__init__.py",
      "is_package": true,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.budget": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/budget.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.checks_report": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/checks_report.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.redteam.registry"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.checks_static": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/checks_static.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.integrity",
        "agentteams.redteam.registry"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.conformance_report": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/conformance_report.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.redteam.workflow_spec"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.corpus": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/corpus.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.scan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.coverage": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/coverage.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.redteam.registry"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.cycle": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/cycle.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.redteam.checks_report",
        "agentteams.redteam.kev_correlation",
        "agentteams.redteam.realcopy",
        "agentteams.redteam.registry",
        "agentteams.redteam.report",
        "agentteams.redteam.runner",
        "agentteams.redteam.selfaudit"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.findings_ledger": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/findings_ledger.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.freshness": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/freshness.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.research.search"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.instantiate": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/instantiate.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.bridge_sources",
        "agentteams.frameworks.registry"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.kev_correlation": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/kev_correlation.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.realcopy": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/realcopy.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.fleet"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.registry": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/registry.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.report": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/report.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.redteam.registry",
        "agentteams.redteam.runner",
        "agentteams.redteam.selfaudit"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.runner": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/runner.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.integrity",
        "agentteams.redteam.corpus",
        "agentteams.redteam.registry"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.selfaudit": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/selfaudit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.redteam.checks_report",
        "agentteams.redteam.checks_static",
        "agentteams.redteam.registry"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.stage_markers": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/stage_markers.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.sweep": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/sweep.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.registry"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.workflow_score": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/workflow_score.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.redteam.stage_markers",
        "agentteams.redteam.workflow_spec",
        "agentteams.redteam.workflow_trace"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.workflow_spec": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/workflow_spec.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.unfenced"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.redteam.workflow_trace": {
      "package": "agentteams.redteam",
      "path": "agentteams/redteam/workflow_trace.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.plan_paths",
        "agentteams.sandbox_handoff"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.ref_branch": {
      "package": "agentteams",
      "path": "agentteams/ref_branch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.git_exec"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.release_required_checks": {
      "package": "agentteams",
      "path": "agentteams/release_required_checks.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.branch_model"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.remediate": {
      "package": "agentteams",
      "path": "agentteams/remediate.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.render": {
      "package": "agentteams",
      "path": "agentteams/render.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.registry",
        "agentteams.manifest_format",
        "agentteams.plan_paths",
        "agentteams.tool_version_source"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.research": {
      "package": "agentteams",
      "path": "agentteams/research/__init__.py",
      "is_package": true,
      "imports_internal": [
        "agentteams.research.backends",
        "agentteams.research.briefing",
        "agentteams.research.news",
        "agentteams.research.reputable",
        "agentteams.research.scholarly",
        "agentteams.research.screen",
        "agentteams.research.search",
        "agentteams.research.verify"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.research.__main__": {
      "package": "agentteams.research",
      "path": "agentteams/research/__main__.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.research.browser",
        "agentteams.research.scholarly",
        "agentteams.research.search"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.research.backends": {
      "package": "agentteams.research",
      "path": "agentteams/research/backends.py",
      "is_package": false,
      "imports_internal": [],
      "external": [
        "httpx"
      ],
      "repo_local": []
    },
    "agentteams.research.briefing": {
      "package": "agentteams.research",
      "path": "agentteams/research/briefing.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.memory_index",
        "agentteams.research.news",
        "agentteams.research.reputable",
        "agentteams.research.scholarly",
        "agentteams.research.screen",
        "agentteams.research.search",
        "agentteams.research.verify"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.research.browser": {
      "package": "agentteams.research",
      "path": "agentteams/research/browser.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.research.search"
      ],
      "external": [
        "playwright"
      ],
      "repo_local": []
    },
    "agentteams.research.cache": {
      "package": "agentteams.research",
      "path": "agentteams/research/cache.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.git_exec"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.research.news": {
      "package": "agentteams.research",
      "path": "agentteams/research/news.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.research.reputable",
        "agentteams.research.search"
      ],
      "external": [
        "httpx"
      ],
      "repo_local": []
    },
    "agentteams.research.reputable": {
      "package": "agentteams.research",
      "path": "agentteams/research/reputable.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.research.search"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.research.scholarly": {
      "package": "agentteams.research",
      "path": "agentteams/research/scholarly.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.research.cache"
      ],
      "external": [
        "httpx"
      ],
      "repo_local": []
    },
    "agentteams.research.screen": {
      "package": "agentteams.research",
      "path": "agentteams/research/screen.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.scan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.research.search": {
      "package": "agentteams.research",
      "path": "agentteams/research/search.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.research.backends",
        "agentteams.research.cache"
      ],
      "external": [
        "httpx",
        "pypdf"
      ],
      "repo_local": []
    },
    "agentteams.research.verify": {
      "package": "agentteams.research",
      "path": "agentteams/research/verify.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.memory_index"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.rules_projection": {
      "package": "agentteams",
      "path": "agentteams/rules_projection.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._agents_md_reference_projection",
        "agentteams.cli.frozen_surfaces",
        "agentteams.user_regions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.runner_mcp": {
      "package": "agentteams",
      "path": "agentteams/runner_mcp.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.backup"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.runner_wasm": {
      "package": "agentteams",
      "path": "agentteams/runner_wasm.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._sandbox_profiles",
        "agentteams.cli.sandbox_effects",
        "agentteams.cli.sandbox_relaxation_gate",
        "agentteams.confinement",
        "agentteams.frameworks.registry",
        "agentteams.proposal_policy",
        "agentteams.sandbox_state",
        "agentteams.wasm_config",
        "agentteams.wasm_exec",
        "agentteams.wasm_guests",
        "agentteams.wasm_runtime"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.sandbox_handoff": {
      "package": "agentteams",
      "path": "agentteams/sandbox_handoff.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.cli.governance_targets",
        "agentteams.operator_script_check",
        "agentteams.scan",
        "agentteams.slugs"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.sandbox_projection": {
      "package": "agentteams",
      "path": "agentteams/sandbox_projection.py",
      "is_package": false,
      "imports_internal": [
        "agentteams",
        "agentteams.atomicio",
        "agentteams.frameworks._sandbox_emit",
        "agentteams.sandbox_state",
        "agentteams.wasm_config"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.sandbox_state": {
      "package": "agentteams",
      "path": "agentteams/sandbox_state.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._sandbox_profiles",
        "agentteams.codex_mcp_emit",
        "agentteams.frameworks._write_roots",
        "agentteams.gate_policy",
        "agentteams.sandbox_tokens",
        "agentteams.signing_switch",
        "agentteams.slugs",
        "agentteams.wasm_config",
        "agentteams.wasm_exec"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.sandbox_tokens": {
      "package": "agentteams",
      "path": "agentteams/sandbox_tokens.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.slugs"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.scan": {
      "package": "agentteams",
      "path": "agentteams/scan.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._scan_public_hashes",
        "agentteams.scan_operational"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.scan_operational": {
      "package": "agentteams",
      "path": "agentteams/scan_operational.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.schedule_emit": {
      "package": "agentteams",
      "path": "agentteams/schedule_emit.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.script_census": {
      "package": "agentteams",
      "path": "agentteams/script_census.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.backup",
        "agentteams.git_exec",
        "agentteams.ingest",
        "agentteams.script_census_check",
        "agentteams.script_census_rules"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.script_census_check": {
      "package": "agentteams",
      "path": "agentteams/script_census_check.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.scan",
        "agentteams.script_census",
        "agentteams.script_census_rules"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.script_census_rules": {
      "package": "agentteams",
      "path": "agentteams/script_census_rules.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.api_impact",
        "agentteams.handoff_payloads",
        "agentteams.script_census"
      ],
      "external": [
        "jsonschema"
      ],
      "repo_local": []
    },
    "agentteams.sealed_result": {
      "package": "agentteams",
      "path": "agentteams/sealed_result.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.security_feed_render": {
      "package": "agentteams",
      "path": "agentteams/security_feed_render.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.security_refs": {
      "package": "agentteams",
      "path": "agentteams/security_refs.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._ssl_context",
        "agentteams.cli.schema_cache",
        "agentteams.cli.security_gate",
        "agentteams.security_feed_render",
        "agentteams.security_refs_data"
      ],
      "external": [
        "jsonschema"
      ],
      "repo_local": []
    },
    "agentteams.security_refs_data": {
      "package": "agentteams",
      "path": "agentteams/security_refs_data.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.session_scan": {
      "package": "agentteams",
      "path": "agentteams/session_scan.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.plan_paths",
        "agentteams.plan_steps"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.shrink_allow": {
      "package": "agentteams",
      "path": "agentteams/shrink_allow.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.fences"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.signing_switch": {
      "package": "agentteams",
      "path": "agentteams/signing_switch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.cli.decision_log",
        "agentteams.drift",
        "agentteams.frameworks._sandbox_emit",
        "agentteams.git_exec"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.slugs": {
      "package": "agentteams",
      "path": "agentteams/slugs.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.source_provenance": {
      "package": "agentteams",
      "path": "agentteams/source_provenance.py",
      "is_package": false,
      "imports_internal": [
        "agentteams",
        "agentteams.git_exec"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.stale_detector": {
      "package": "agentteams",
      "path": "agentteams/stale_detector.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.backup",
        "agentteams.bridge",
        "agentteams.drift",
        "agentteams.fleet",
        "agentteams.frameworks.registry",
        "agentteams.knowledge_refresh",
        "agentteams.multi_sync",
        "agentteams.sync_pin"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.stale_remediate": {
      "package": "agentteams",
      "path": "agentteams/stale_remediate.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.backup",
        "agentteams.cli.commands",
        "agentteams.fleet",
        "agentteams.stale_detector"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.stale_surface_paths": {
      "package": "agentteams",
      "path": "agentteams/stale_surface_paths.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.registry",
        "agentteams.unfenced",
        "agentteams.user_regions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.surface_matrix": {
      "package": "agentteams",
      "path": "agentteams/surface_matrix.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.confinement",
        "agentteams.user_regions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.svg_render": {
      "package": "agentteams",
      "path": "agentteams/svg_render.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.sync_baseline": {
      "package": "agentteams",
      "path": "agentteams/sync_baseline.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.sync_classifier": {
      "package": "agentteams",
      "path": "agentteams/sync_classifier.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.front_matter_merge"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.sync_hub_refresh": {
      "package": "agentteams",
      "path": "agentteams/sync_hub_refresh.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.backup",
        "agentteams.canonical",
        "agentteams.fences",
        "agentteams.frameworks._agents_md_slim",
        "agentteams.frameworks.registry",
        "agentteams.interop",
        "agentteams.interop_helpers",
        "agentteams.sync_pin"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.sync_pin": {
      "package": "agentteams",
      "path": "agentteams/sync_pin.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.sync_roster": {
      "package": "agentteams",
      "path": "agentteams/sync_roster.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.backup",
        "agentteams.git_exec"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.team_dir_advisories": {
      "package": "agentteams",
      "path": "agentteams/team_dir_advisories.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.team_package": {
      "package": "agentteams",
      "path": "agentteams/team_package.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.bridge",
        "agentteams.canonical",
        "agentteams.interop"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.template_pins": {
      "package": "agentteams",
      "path": "agentteams/template_pins.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.errors",
        "agentteams.render"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.term_governance": {
      "package": "agentteams",
      "path": "agentteams/term_governance.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._term_text",
        "agentteams.term_index",
        "agentteams.unfenced"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.term_index": {
      "package": "agentteams",
      "path": "agentteams/term_index.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._term_text"
      ],
      "external": [
        "_term_text"
      ],
      "repo_local": []
    },
    "agentteams.toml_write": {
      "package": "agentteams",
      "path": "agentteams/toml_write.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.tool_metadata_catalog": {
      "package": "agentteams",
      "path": "agentteams/tool_metadata_catalog.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.tool_version_source": {
      "package": "agentteams",
      "path": "agentteams/tool_version_source.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.unfenced": {
      "package": "agentteams",
      "path": "agentteams/unfenced.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.front_matter_merge"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.update_lock": {
      "package": "agentteams",
      "path": "agentteams/update_lock.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.cli.parser",
        "agentteams.gitdirs"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.update_report": {
      "package": "agentteams",
      "path": "agentteams/update_report.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.user_regions": {
      "package": "agentteams",
      "path": "agentteams/user_regions.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.project_notes"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.user_verify_keys": {
      "package": "agentteams",
      "path": "agentteams/user_verify_keys.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.carveouts",
        "agentteams.cli.clearance_binding",
        "agentteams.cli.key_retirement",
        "agentteams.cli.signed_ledger",
        "agentteams.mcp_direct_grants"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vscode_tasks": {
      "package": "agentteams",
      "path": "agentteams/vscode_tasks.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._makefile_screen"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan": {
      "package": "agentteams",
      "path": "agentteams/vulnscan/__init__.py",
      "is_package": true,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.__main__": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/__main__.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.agent_run",
        "agentteams.vulnscan.daily",
        "agentteams.vulnscan.docker_readiness",
        "agentteams.vulnscan.engine",
        "agentteams.vulnscan.executor",
        "agentteams.vulnscan.fix",
        "agentteams.vulnscan.grant",
        "agentteams.vulnscan.handoff",
        "agentteams.vulnscan.host_change",
        "agentteams.vulnscan.infra_retry",
        "agentteams.vulnscan.kev",
        "agentteams.vulnscan.known_cli",
        "agentteams.vulnscan.operator_cli",
        "agentteams.vulnscan.ops",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.project_cli",
        "agentteams.vulnscan.remediation_report",
        "agentteams.vulnscan.report",
        "agentteams.vulnscan.review",
        "agentteams.vulnscan.scan_mirror",
        "agentteams.vulnscan.schedule",
        "agentteams.vulnscan.tools_image",
        "agentteams.vulnscan.verify"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan._http": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/_http.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._ssl_context"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.actions": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/actions.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.manifests",
        "agentteams.vulnscan.report"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.agent_driver_base": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/agent_driver_base.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.agent_drivers": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/agent_drivers.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.agent_driver_base",
        "agentteams.vulnscan.agent_drivers_codex",
        "agentteams.vulnscan.agent_drivers_copilot",
        "agentteams.vulnscan.agent_recipe",
        "agentteams.vulnscan.agent_upstreams",
        "agentteams.vulnscan.gateway_dialects",
        "agentteams.vulnscan.selftest_probe"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.agent_drivers_codex": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/agent_drivers_codex.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.agent_driver_base",
        "agentteams.vulnscan.mcp"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.agent_drivers_copilot": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/agent_drivers_copilot.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.agent_driver_base",
        "agentteams.vulnscan.agent_recipe",
        "agentteams.vulnscan.agent_upstreams",
        "agentteams.vulnscan.mcp"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.agent_recipe": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/agent_recipe.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks.goose_recipe_emit",
        "agentteams.vulnscan.agent_driver_base"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.agent_run": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/agent_run.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.agent_drivers",
        "agentteams.vulnscan.agent_recipe",
        "agentteams.vulnscan.agent_settings",
        "agentteams.vulnscan.agent_upstreams",
        "agentteams.vulnscan.docker_mode",
        "agentteams.vulnscan.docker_readiness",
        "agentteams.vulnscan.executor",
        "agentteams.vulnscan.executor_guard",
        "agentteams.vulnscan.executor_serve",
        "agentteams.vulnscan.gateway_context",
        "agentteams.vulnscan.ledger",
        "agentteams.vulnscan.notes",
        "agentteams.vulnscan.notify",
        "agentteams.vulnscan.npm_ops",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.report_store",
        "agentteams.vulnscan.run_records",
        "agentteams.vulnscan.selftest_probe",
        "agentteams.vulnscan.team_dir"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.agent_settings": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/agent_settings.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.agent_drivers",
        "agentteams.vulnscan.debrief",
        "agentteams.vulnscan.gateway_context"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.agent_upstreams": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/agent_upstreams.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.gateway_dialects"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.cargo_fix": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/cargo_fix.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan._http",
        "agentteams.vulnscan.executor_env",
        "agentteams.vulnscan.fix",
        "agentteams.vulnscan.manifests",
        "agentteams.vulnscan.npm_ops",
        "agentteams.vulnscan.osv",
        "agentteams.vulnscan.project_policy",
        "agentteams.vulnscan.subproc_confine",
        "agentteams.vulnscan.versions",
        "agentteams.vulnscan.writer_prs"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.checkout_freshness": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/checkout_freshness.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.daily",
        "agentteams.vulnscan.manifests",
        "agentteams.vulnscan.publish",
        "agentteams.vulnscan.report"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.coverage": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/coverage.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.grant",
        "agentteams.vulnscan.manifests",
        "agentteams.vulnscan.project_policy",
        "agentteams.vulnscan.registry",
        "agentteams.vulnscan.report"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.cvss": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/cvss.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.daily": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/daily.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.agent_run",
        "agentteams.vulnscan.checkout_freshness",
        "agentteams.vulnscan.coverage",
        "agentteams.vulnscan.docker_readiness",
        "agentteams.vulnscan.effectiveness",
        "agentteams.vulnscan.engine",
        "agentteams.vulnscan.executor",
        "agentteams.vulnscan.fix",
        "agentteams.vulnscan.handoff",
        "agentteams.vulnscan.infra_retry",
        "agentteams.vulnscan.kev",
        "agentteams.vulnscan.known_report",
        "agentteams.vulnscan.manifests",
        "agentteams.vulnscan.merge_digest",
        "agentteams.vulnscan.notify",
        "agentteams.vulnscan.osv",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.publish",
        "agentteams.vulnscan.registry",
        "agentteams.vulnscan.remediation_status",
        "agentteams.vulnscan.repo_alias",
        "agentteams.vulnscan.report",
        "agentteams.vulnscan.report_store",
        "agentteams.vulnscan.review",
        "agentteams.vulnscan.scan_mirror",
        "agentteams.vulnscan.server_fixplan",
        "agentteams.vulnscan.subproc_confine",
        "agentteams.vulnscan.subproc_confine_ssh",
        "agentteams.vulnscan.worktree_fixes"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.debrief": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/debrief.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.agent_drivers",
        "agentteams.vulnscan.agent_run",
        "agentteams.vulnscan.agent_upstreams",
        "agentteams.vulnscan.docker_mode",
        "agentteams.vulnscan.executor",
        "agentteams.vulnscan.gateway_context",
        "agentteams.vulnscan.paths"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.distro_verdict": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/distro_verdict.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan._http",
        "agentteams.vulnscan.osv",
        "agentteams.vulnscan.report",
        "agentteams.vulnscan.versions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.docker_mode": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/docker_mode.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.docker_readiness": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/docker_readiness.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.agent_run",
        "agentteams.vulnscan.daily",
        "agentteams.vulnscan.grant",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.subproc_confine",
        "agentteams.vulnscan.tools_image"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.effectiveness": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/effectiveness.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.engine",
        "agentteams.vulnscan.executor",
        "agentteams.vulnscan.ledger",
        "agentteams.vulnscan.merge_digest",
        "agentteams.vulnscan.notify",
        "agentteams.vulnscan.ops",
        "agentteams.vulnscan.osv",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.publish",
        "agentteams.vulnscan.report",
        "agentteams.vulnscan.retry_guard"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.engine": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/engine.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan._http",
        "agentteams.vulnscan.actions",
        "agentteams.vulnscan.distro_verdict",
        "agentteams.vulnscan.images",
        "agentteams.vulnscan.manifests",
        "agentteams.vulnscan.offnpm_sources",
        "agentteams.vulnscan.osv",
        "agentteams.vulnscan.private_sources",
        "agentteams.vulnscan.project_policy",
        "agentteams.vulnscan.report",
        "agentteams.vulnscan.runtimes",
        "agentteams.vulnscan.specifiers",
        "agentteams.vulnscan.versions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.escalations": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/escalations.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.signed_ledger",
        "agentteams.vulnscan.grant",
        "agentteams.vulnscan.ledger"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.executor": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/executor.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.decision_log",
        "agentteams.vulnscan.cargo_fix",
        "agentteams.vulnscan.engine",
        "agentteams.vulnscan.escalations",
        "agentteams.vulnscan.executor_env",
        "agentteams.vulnscan.executor_guard",
        "agentteams.vulnscan.executor_pr",
        "agentteams.vulnscan.executor_serve",
        "agentteams.vulnscan.executor_supersede",
        "agentteams.vulnscan.fix",
        "agentteams.vulnscan.grant",
        "agentteams.vulnscan.grant_v2",
        "agentteams.vulnscan.handoff",
        "agentteams.vulnscan.handoff_lapse",
        "agentteams.vulnscan.image_fix",
        "agentteams.vulnscan.ledger",
        "agentteams.vulnscan.manifests",
        "agentteams.vulnscan.notify",
        "agentteams.vulnscan.npm_major",
        "agentteams.vulnscan.open_prs",
        "agentteams.vulnscan.ops",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.repo_alias",
        "agentteams.vulnscan.report_store",
        "agentteams.vulnscan.retry_guard",
        "agentteams.vulnscan.runtime_patch",
        "agentteams.vulnscan.server_apply",
        "agentteams.vulnscan.subproc_confine",
        "agentteams.vulnscan.subproc_confine_ssh",
        "agentteams.vulnscan.writer_prs"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.executor_env": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/executor_env.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.paths"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.executor_guard": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/executor_guard.py",
      "is_package": false,
      "imports_internal": [
        "agentteams",
        "agentteams.branch_model",
        "agentteams.cli.signed_ledger",
        "agentteams.vulnscan.executor",
        "agentteams.vulnscan.grant",
        "agentteams.vulnscan.ledger",
        "agentteams.vulnscan.manifests",
        "agentteams.vulnscan.mcp",
        "agentteams.vulnscan.npm_major",
        "agentteams.vulnscan.npm_ops",
        "agentteams.vulnscan.ops",
        "agentteams.vulnscan.project_policy",
        "agentteams.vulnscan.publish",
        "agentteams.vulnscan.registry",
        "agentteams.vulnscan.repo_alias",
        "agentteams.vulnscan.retry_guard"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.executor_pr": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/executor_pr.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.executor_env",
        "agentteams.vulnscan.publish"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.executor_serve": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/executor_serve.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.docker_readiness",
        "agentteams.vulnscan.escalations",
        "agentteams.vulnscan.executor",
        "agentteams.vulnscan.grant",
        "agentteams.vulnscan.grant_v2",
        "agentteams.vulnscan.ledger",
        "agentteams.vulnscan.notify",
        "agentteams.vulnscan.ops",
        "agentteams.vulnscan.retry_guard",
        "agentteams.vulnscan.subproc_confine"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.executor_supersede": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/executor_supersede.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.executor",
        "agentteams.vulnscan.ledger",
        "agentteams.vulnscan.ops",
        "agentteams.vulnscan.publish"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.fix": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/fix.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan._http",
        "agentteams.vulnscan.cargo_fix",
        "agentteams.vulnscan.executor",
        "agentteams.vulnscan.executor_env",
        "agentteams.vulnscan.image_fix",
        "agentteams.vulnscan.images",
        "agentteams.vulnscan.lockfiles",
        "agentteams.vulnscan.manifests",
        "agentteams.vulnscan.npm_groups",
        "agentteams.vulnscan.npm_kept",
        "agentteams.vulnscan.npm_major",
        "agentteams.vulnscan.npm_ops",
        "agentteams.vulnscan.osv",
        "agentteams.vulnscan.private_sources",
        "agentteams.vulnscan.project_policy",
        "agentteams.vulnscan.subproc_confine",
        "agentteams.vulnscan.versions",
        "agentteams.vulnscan.writer_prs"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.gateway": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/gateway.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.gateway_dialects",
        "agentteams.vulnscan.gateway_dlp",
        "agentteams.vulnscan.gateway_peer"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.gateway_context": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/gateway_context.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.agent_upstreams",
        "agentteams.vulnscan.gateway_dlp",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.project_policy",
        "agentteams.vulnscan.registry",
        "agentteams.vulnscan.subproc_confine",
        "agentteams.vulnscan.subproc_confine_ssh"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.gateway_dialects": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/gateway_dialects.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.gateway_dlp": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/gateway_dlp.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.gateway_dialects"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.gateway_peer": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/gateway_peer.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.grant": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/grant.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.operator_signing",
        "agentteams.cli.signed_ledger",
        "agentteams.user_verify_keys",
        "agentteams.vulnscan.daily",
        "agentteams.vulnscan.executor_guard",
        "agentteams.vulnscan.grant_v2",
        "agentteams.vulnscan.ops",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.registry"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.grant_v2": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/grant_v2.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.host_plan"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.handoff": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/handoff.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.management_directives",
        "agentteams.launcher_lineage",
        "agentteams.vulnscan.executor",
        "agentteams.vulnscan.handoff_lapse",
        "agentteams.vulnscan.handoff_stale",
        "agentteams.vulnscan.ledger",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.project_policy"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.handoff_lapse": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/handoff_lapse.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.executor",
        "agentteams.vulnscan.executor_env",
        "agentteams.vulnscan.handoff",
        "agentteams.vulnscan.ledger",
        "agentteams.vulnscan.open_prs",
        "agentteams.vulnscan.retry_guard"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.handoff_stale": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/handoff_stale.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.handoff",
        "agentteams.vulnscan.ledger"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.host_change": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/host_change.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.executor_env",
        "agentteams.vulnscan.host_plan",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.runtime_patch",
        "agentteams.vulnscan.server_apply",
        "agentteams.vulnscan.subproc_confine"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.host_plan": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/host_plan.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.image_fix": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/image_fix.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.fix",
        "agentteams.vulnscan.images",
        "agentteams.vulnscan.manifests",
        "agentteams.vulnscan.npm_ops",
        "agentteams.vulnscan.open_prs",
        "agentteams.vulnscan.project_policy",
        "agentteams.vulnscan.report",
        "agentteams.vulnscan.retry_guard",
        "agentteams.vulnscan.runtimes",
        "agentteams.vulnscan.versions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.images": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/images.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.manifests",
        "agentteams.vulnscan.report",
        "agentteams.vulnscan.runtimes"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.infra_retry": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/infra_retry.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.daily",
        "agentteams.vulnscan.docker_readiness",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.report",
        "agentteams.vulnscan.subproc_confine",
        "agentteams.vulnscan.subproc_confine_ssh"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.kev": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/kev.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan._http",
        "agentteams.vulnscan.osv",
        "agentteams.vulnscan.report"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.known": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/known.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.effect_classifier",
        "agentteams.cli.governance_targets",
        "agentteams.cli.signed_ledger",
        "agentteams.vulnscan.grant",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.report"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.known_cli": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/known_cli.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.known",
        "agentteams.vulnscan.known_report",
        "agentteams.vulnscan.notes",
        "agentteams.vulnscan.operator_cli",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.report"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.known_report": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/known_report.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.decision_expiry",
        "agentteams.cli.decision_log",
        "agentteams.git_exec",
        "agentteams.vulnscan.grant",
        "agentteams.vulnscan.known",
        "agentteams.vulnscan.osv",
        "agentteams.vulnscan.report"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.ledger": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/ledger.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.paths"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.lockfiles": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/lockfiles.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.manifests": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/manifests.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.lockfiles",
        "agentteams.vulnscan.npm_major",
        "agentteams.vulnscan.versions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.mcp": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/mcp.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.ops",
        "agentteams.vulnscan.repo_alias",
        "agentteams.vulnscan.report_store"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.merge_digest": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/merge_digest.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.notes": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/notes.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.executor",
        "agentteams.vulnscan.paths"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.notify": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/notify.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.escalations"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.npm_groups": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/npm_groups.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.manifests"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.npm_kept": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/npm_kept.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.manifests"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.npm_major": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/npm_major.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.npm_ops": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/npm_ops.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.vulnscan._http",
        "agentteams.vulnscan.manifests",
        "agentteams.vulnscan.npm_groups",
        "agentteams.vulnscan.npm_major",
        "agentteams.vulnscan.osv",
        "agentteams.vulnscan.project_policy",
        "agentteams.vulnscan.subproc_confine"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.offnpm_sources": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/offnpm_sources.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.osv",
        "agentteams.vulnscan.specifiers",
        "agentteams.vulnscan.versions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.open_prs": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/open_prs.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.executor_env"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.operator_cli": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/operator_cli.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.decision_log",
        "agentteams.vulnscan.daily",
        "agentteams.vulnscan.debrief",
        "agentteams.vulnscan.escalations",
        "agentteams.vulnscan.executor",
        "agentteams.vulnscan.grant",
        "agentteams.vulnscan.notes",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.publish"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.ops": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/ops.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.osv": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/osv.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan._http",
        "agentteams.vulnscan.cvss",
        "agentteams.vulnscan.specifiers",
        "agentteams.vulnscan.versions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.paths": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/paths.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.private_sources": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/private_sources.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.project_cli": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/project_cli.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.launcher_lineage",
        "agentteams.vulnscan.coverage",
        "agentteams.vulnscan.daily",
        "agentteams.vulnscan.grant",
        "agentteams.vulnscan.ledger",
        "agentteams.vulnscan.ops",
        "agentteams.vulnscan.osv",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.project_policy",
        "agentteams.vulnscan.registry",
        "agentteams.vulnscan.report"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.project_policy": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/project_policy.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.fleet"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.publish": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/publish.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.decision_log",
        "agentteams.cli.signed_ledger",
        "agentteams.scan",
        "agentteams.vulnscan.executor",
        "agentteams.vulnscan.grant",
        "agentteams.vulnscan.ledger",
        "agentteams.vulnscan.paths"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.registry": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/registry.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.fleet",
        "agentteams.vulnscan.grant",
        "agentteams.vulnscan.paths"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.remediation_report": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/remediation_report.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.remediation_status": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/remediation_status.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.docker_readiness",
        "agentteams.vulnscan.escalations",
        "agentteams.vulnscan.grant",
        "agentteams.vulnscan.notify",
        "agentteams.vulnscan.schedule",
        "agentteams.vulnscan.subproc_confine"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.repo_alias": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/repo_alias.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.report": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/report.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan",
        "agentteams.vulnscan.osv",
        "agentteams.vulnscan.versions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.report_store": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/report_store.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.agent_run"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.retry_guard": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/retry_guard.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.daily",
        "agentteams.vulnscan.engine",
        "agentteams.vulnscan.ops",
        "agentteams.vulnscan.paths"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.review": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/review.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.agent_settings",
        "agentteams.vulnscan.coverage",
        "agentteams.vulnscan.daily",
        "agentteams.vulnscan.escalations",
        "agentteams.vulnscan.gateway_context",
        "agentteams.vulnscan.grant",
        "agentteams.vulnscan.ledger",
        "agentteams.vulnscan.notes",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.publish",
        "agentteams.vulnscan.report",
        "agentteams.vulnscan.report_store",
        "agentteams.vulnscan.run_records",
        "agentteams.vulnscan.subproc_confine"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.run_records": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/run_records.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.report_store"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.runtime_patch": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/runtime_patch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.engine",
        "agentteams.vulnscan.escalations",
        "agentteams.vulnscan.executor",
        "agentteams.vulnscan.executor_env",
        "agentteams.vulnscan.grant",
        "agentteams.vulnscan.grant_v2",
        "agentteams.vulnscan.host_plan",
        "agentteams.vulnscan.ledger",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.runtimes"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.runtimes": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/runtimes.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan._http",
        "agentteams.vulnscan.osv",
        "agentteams.vulnscan.versions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.scan_mirror": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/scan_mirror.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.gitdirs",
        "agentteams.vulnscan.coverage",
        "agentteams.vulnscan.engine",
        "agentteams.vulnscan.executor",
        "agentteams.vulnscan.fix",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.registry",
        "agentteams.vulnscan.report"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.schedule": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/schedule.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.paths"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.selftest_canary": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/selftest_canary.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.gateway_dialects",
        "agentteams.vulnscan.mcp"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.selftest_cli": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/selftest_cli.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.agent_drivers_codex",
        "agentteams.vulnscan.agent_drivers_copilot",
        "agentteams.vulnscan.agent_recipe",
        "agentteams.vulnscan.selftest_canary"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.selftest_probe": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/selftest_probe.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.server_apply": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/server_apply.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.security_gate",
        "agentteams.vulnscan.engine",
        "agentteams.vulnscan.escalations",
        "agentteams.vulnscan.executor",
        "agentteams.vulnscan.executor_env",
        "agentteams.vulnscan.grant",
        "agentteams.vulnscan.grant_v2",
        "agentteams.vulnscan.host_plan",
        "agentteams.vulnscan.ledger",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.subproc_confine",
        "agentteams.vulnscan.subproc_confine_ssh"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.server_fixplan": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/server_fixplan.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.report"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.specifiers": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/specifiers.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.versions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.subproc_confine": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/subproc_confine.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.docker_readiness",
        "agentteams.vulnscan.paths"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.subproc_confine_ssh": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/subproc_confine_ssh.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.subproc_confine"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.team_dir": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/team_dir.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._write_roots",
        "agentteams.vulnscan.agent_upstreams",
        "agentteams.vulnscan.paths"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.tools_image": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/tools_image.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.subproc_confine"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.verify": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/verify.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.coverage",
        "agentteams.vulnscan.daily",
        "agentteams.vulnscan.effectiveness",
        "agentteams.vulnscan.ledger",
        "agentteams.vulnscan.paths",
        "agentteams.vulnscan.registry",
        "agentteams.vulnscan.report",
        "agentteams.vulnscan.scan_mirror",
        "agentteams.vulnscan.subproc_confine"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.versions": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/versions.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.worktree_fixes": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/worktree_fixes.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan.daily",
        "agentteams.vulnscan.executor",
        "agentteams.vulnscan.fix",
        "agentteams.vulnscan.manifests",
        "agentteams.vulnscan.subproc_confine"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.vulnscan.writer_prs": {
      "package": "agentteams.vulnscan",
      "path": "agentteams/vulnscan/writer_prs.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.vulnscan._http",
        "agentteams.vulnscan.executor_env",
        "agentteams.vulnscan.ledger",
        "agentteams.vulnscan.manifests",
        "agentteams.vulnscan.npm_groups",
        "agentteams.vulnscan.open_prs",
        "agentteams.vulnscan.osv",
        "agentteams.vulnscan.versions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_agent": {
      "package": "agentteams",
      "path": "agentteams/wasm_agent/__init__.py",
      "is_package": true,
      "imports_internal": [
        "agentteams.wasm_agent.budget",
        "agentteams.wasm_agent.host",
        "agentteams.wasm_agent.launch",
        "agentteams.wasm_agent.protocol",
        "agentteams.wasm_agent.transcript"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_agent.broker": {
      "package": "agentteams.wasm_agent",
      "path": "agentteams/wasm_agent/broker.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.wasm_agent.protocol",
        "agentteams.wasm_agent.tools"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_agent.budget": {
      "package": "agentteams.wasm_agent",
      "path": "agentteams/wasm_agent/budget.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_agent.child_runs": {
      "package": "agentteams.wasm_agent",
      "path": "agentteams/wasm_agent/child_runs.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.wasm_agent.broker",
        "agentteams.wasm_agent.delegation",
        "agentteams.wasm_agent.team",
        "agentteams.wasm_agent.transcript",
        "agentteams.wasm_exec"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_agent.delegation": {
      "package": "agentteams.wasm_agent",
      "path": "agentteams/wasm_agent/delegation.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._wasm_tool_scoping",
        "agentteams.wasm_agent.broker",
        "agentteams.wasm_agent.budget",
        "agentteams.wasm_agent.host",
        "agentteams.wasm_agent.protocol",
        "agentteams.wasm_agent.stage1",
        "agentteams.wasm_agent.team",
        "agentteams.wasm_agent.tools",
        "agentteams.wasm_agent.transcript",
        "agentteams.wasm_exec"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_agent.guest_source": {
      "package": "agentteams.wasm_agent",
      "path": "agentteams/wasm_agent/guest_source.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_agent.host": {
      "package": "agentteams.wasm_agent",
      "path": "agentteams/wasm_agent/host.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.model_providers",
        "agentteams.wasm_agent.broker",
        "agentteams.wasm_agent.budget",
        "agentteams.wasm_agent.delegation",
        "agentteams.wasm_agent.mediation",
        "agentteams.wasm_agent.protocol",
        "agentteams.wasm_agent.tools",
        "agentteams.wasm_agent.transcript"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_agent.launch": {
      "package": "agentteams.wasm_agent",
      "path": "agentteams/wasm_agent/launch.py",
      "is_package": false,
      "imports_internal": [
        "agentteams",
        "agentteams._sandbox_profiles",
        "agentteams.model_providers",
        "agentteams.vulnscan.gateway_dlp",
        "agentteams.wasm_agent.broker",
        "agentteams.wasm_agent.budget",
        "agentteams.wasm_agent.child_runs",
        "agentteams.wasm_agent.delegation",
        "agentteams.wasm_agent.guest_source",
        "agentteams.wasm_agent.host",
        "agentteams.wasm_agent.protocol",
        "agentteams.wasm_agent.transcript",
        "agentteams.wasm_exec",
        "agentteams.wasm_guests",
        "agentteams.wasm_runtime"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_agent.mediation": {
      "package": "agentteams.wasm_agent",
      "path": "agentteams/wasm_agent/mediation.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.model_providers",
        "agentteams.vulnscan.gateway_dialects",
        "agentteams.vulnscan.gateway_dlp",
        "agentteams.wasm_agent.budget",
        "agentteams.wasm_agent.protocol",
        "agentteams.wasm_agent.transcript"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_agent.protocol": {
      "package": "agentteams.wasm_agent",
      "path": "agentteams/wasm_agent/protocol.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_agent.stage1": {
      "package": "agentteams.wasm_agent",
      "path": "agentteams/wasm_agent/stage1.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.model_providers",
        "agentteams.wasm_agent.broker",
        "agentteams.wasm_agent.budget",
        "agentteams.wasm_agent.delegation",
        "agentteams.wasm_agent.host",
        "agentteams.wasm_agent.protocol",
        "agentteams.wasm_agent.transcript",
        "agentteams.wasm_exec"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_agent.team": {
      "package": "agentteams.wasm_agent",
      "path": "agentteams/wasm_agent/team.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._sandbox_profiles",
        "agentteams.atomicio",
        "agentteams.frameworks._wasm_tool_scoping",
        "agentteams.model_providers",
        "agentteams.sandbox_state",
        "agentteams.sandbox_tokens",
        "agentteams.slugs",
        "agentteams.vulnscan.gateway_dialects",
        "agentteams.wasm_agent.budget",
        "agentteams.wasm_agent.delegation",
        "agentteams.wasm_agent.guest_source",
        "agentteams.wasm_agent.host",
        "agentteams.wasm_agent.tools",
        "agentteams.wasm_agent.transcript",
        "agentteams.wasm_exec"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_agent.tools": {
      "package": "agentteams.wasm_agent",
      "path": "agentteams/wasm_agent/tools.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.model_providers",
        "agentteams.wasm_agent.protocol"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_agent.transcript": {
      "package": "agentteams.wasm_agent",
      "path": "agentteams/wasm_agent/transcript.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.atomicio",
        "agentteams.wasm_agent.protocol"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_config": {
      "package": "agentteams",
      "path": "agentteams/wasm_config.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._sandbox_profiles",
        "agentteams.capability_map",
        "agentteams.cli.governance_targets",
        "agentteams.cli.sandbox_effects",
        "agentteams.frameworks._write_roots",
        "agentteams.host_features",
        "agentteams.sandbox_state",
        "agentteams.slugs",
        "agentteams.wasm_exec",
        "agentteams.wasm_guests"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_enforcement": {
      "package": "agentteams",
      "path": "agentteams/wasm_enforcement.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.render_pipeline",
        "agentteams.frameworks._codex_role_gate_emit",
        "agentteams.frameworks._codex_sandbox_emit",
        "agentteams.frameworks._codex_wasm_gate",
        "agentteams.frameworks._control_plane_protect",
        "agentteams.frameworks._sandbox_drift",
        "agentteams.frameworks._wasm_wiring",
        "agentteams.frameworks._write_roots",
        "agentteams.frameworks.claude",
        "agentteams.frameworks.goose_recipe_read",
        "agentteams.frameworks.goose_tool_scoping",
        "agentteams.sandbox_state",
        "agentteams.wasm_config",
        "agentteams.wasm_mcp",
        "agentteams.write_policy"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_exec": {
      "package": "agentteams",
      "path": "agentteams/wasm_exec.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_guests": {
      "package": "agentteams",
      "path": "agentteams/wasm_guests.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_mcp": {
      "package": "agentteams",
      "path": "agentteams/wasm_mcp.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.frameworks._control_plane_protect",
        "agentteams.frameworks._sandbox_drift",
        "agentteams.frameworks._wasm_wiring",
        "agentteams.runner_mcp",
        "agentteams.sandbox_state",
        "agentteams.wasm_config",
        "agentteams.wasm_exec",
        "agentteams.wasm_runtime"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_pins": {
      "package": "agentteams",
      "path": "agentteams/wasm_pins.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_policy": {
      "package": "agentteams",
      "path": "agentteams/wasm_policy.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.cli.sandbox_effects",
        "agentteams.frameworks._wasm_wiring",
        "agentteams.wasm_config",
        "agentteams.wasm_mcp"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_runtime": {
      "package": "agentteams",
      "path": "agentteams/wasm_runtime.py",
      "is_package": false,
      "imports_internal": [
        "agentteams._wasm_archive",
        "agentteams._wasm_pin_update",
        "agentteams.git_exec",
        "agentteams.wasm_pins"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.wasm_session": {
      "package": "agentteams",
      "path": "agentteams/wasm_session.py",
      "is_package": false,
      "imports_internal": [
        "agentteams",
        "agentteams._sandbox_profiles",
        "agentteams._wasm_session_bench",
        "agentteams.update_lock",
        "agentteams.wasm_exec",
        "agentteams.wasm_runtime"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.whole_body_migration": {
      "package": "agentteams",
      "path": "agentteams/whole_body_migration.py",
      "is_package": false,
      "imports_internal": [
        "agentteams.fence_twins",
        "agentteams.fences",
        "agentteams.scan",
        "agentteams.unfenced",
        "agentteams.user_regions"
      ],
      "external": [],
      "repo_local": []
    },
    "agentteams.write_policy": {
      "package": "agentteams",
      "path": "agentteams/write_policy.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    },
    "agentteams.yaml_frontmatter": {
      "package": "agentteams",
      "path": "agentteams/yaml_frontmatter.py",
      "is_package": false,
      "imports_internal": [],
      "external": [],
      "repo_local": []
    }
  },
  "package_edges": [
    {
      "source": "agentteams",
      "target": "agentteams.cli"
    },
    {
      "source": "agentteams",
      "target": "agentteams.collab_watch"
    },
    {
      "source": "agentteams",
      "target": "agentteams.enrich"
    },
    {
      "source": "agentteams",
      "target": "agentteams.frameworks"
    },
    {
      "source": "agentteams",
      "target": "agentteams.mcp_servers"
    },
    {
      "source": "agentteams",
      "target": "agentteams.model_providers"
    },
    {
      "source": "agentteams",
      "target": "agentteams.redteam"
    },
    {
      "source": "agentteams",
      "target": "agentteams.research"
    },
    {
      "source": "agentteams",
      "target": "agentteams.vulnscan"
    },
    {
      "source": "agentteams",
      "target": "agentteams.wasm_agent"
    },
    {
      "source": "agentteams.cli",
      "target": "agentteams"
    },
    {
      "source": "agentteams.cli",
      "target": "agentteams.frameworks"
    },
    {
      "source": "agentteams.cli",
      "target": "agentteams.redteam"
    },
    {
      "source": "agentteams.cli",
      "target": "agentteams.vulnscan"
    },
    {
      "source": "agentteams.cli",
      "target": "agentteams.wasm_agent"
    },
    {
      "source": "agentteams.collab_watch",
      "target": "agentteams"
    },
    {
      "source": "agentteams.collab_watch",
      "target": "agentteams.cli"
    },
    {
      "source": "agentteams.comm_graph",
      "target": "agentteams"
    },
    {
      "source": "agentteams.enrich",
      "target": "agentteams"
    },
    {
      "source": "agentteams.enrich",
      "target": "agentteams.frameworks"
    },
    {
      "source": "agentteams.frameworks",
      "target": "agentteams"
    },
    {
      "source": "agentteams.frameworks",
      "target": "agentteams.cli"
    },
    {
      "source": "agentteams.frameworks",
      "target": "agentteams.wasm_agent"
    },
    {
      "source": "agentteams.mcp_servers",
      "target": "agentteams"
    },
    {
      "source": "agentteams.mcp_servers",
      "target": "agentteams.cli"
    },
    {
      "source": "agentteams.model_providers",
      "target": "agentteams"
    },
    {
      "source": "agentteams.model_providers",
      "target": "agentteams.vulnscan"
    },
    {
      "source": "agentteams.redteam",
      "target": "agentteams"
    },
    {
      "source": "agentteams.redteam",
      "target": "agentteams.frameworks"
    },
    {
      "source": "agentteams.redteam",
      "target": "agentteams.research"
    },
    {
      "source": "agentteams.research",
      "target": "agentteams"
    },
    {
      "source": "agentteams.vulnscan",
      "target": "agentteams"
    },
    {
      "source": "agentteams.vulnscan",
      "target": "agentteams.cli"
    },
    {
      "source": "agentteams.vulnscan",
      "target": "agentteams.frameworks"
    },
    {
      "source": "agentteams.wasm_agent",
      "target": "agentteams"
    },
    {
      "source": "agentteams.wasm_agent",
      "target": "agentteams.frameworks"
    },
    {
      "source": "agentteams.wasm_agent",
      "target": "agentteams.vulnscan"
    }
  ],
  "module_edges": [
    {
      "source": "agentteams._agent_stub_check",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams._agent_stub_check",
      "target": "agentteams.sync_pin"
    },
    {
      "source": "agentteams._agents_md_reference_projection",
      "target": "agentteams.agents_md_order"
    },
    {
      "source": "agentteams._agents_md_reference_projection",
      "target": "agentteams.frameworks._agents_md_ownership"
    },
    {
      "source": "agentteams._agents_md_reference_projection",
      "target": "agentteams.rules_projection"
    },
    {
      "source": "agentteams._agents_md_reference_projection",
      "target": "agentteams.unfenced"
    },
    {
      "source": "agentteams._agents_md_reference_projection",
      "target": "agentteams.user_regions"
    },
    {
      "source": "agentteams._api_impact_categories",
      "target": "agentteams._api_surface"
    },
    {
      "source": "agentteams._api_impact_categories",
      "target": "agentteams.api_impact"
    },
    {
      "source": "agentteams._application_tester",
      "target": "agentteams._application_tester_contracts"
    },
    {
      "source": "agentteams._build_meta",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams._bus_db",
      "target": "agentteams._bus_db_ops"
    },
    {
      "source": "agentteams._bus_db",
      "target": "agentteams._bus_db_rows"
    },
    {
      "source": "agentteams._bus_db",
      "target": "agentteams._bus_db_schema"
    },
    {
      "source": "agentteams._bus_db",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._bus_db",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams._bus_db",
      "target": "agentteams._coord_identity"
    },
    {
      "source": "agentteams._bus_db",
      "target": "agentteams._coord_notify"
    },
    {
      "source": "agentteams._bus_db",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams._bus_db",
      "target": "agentteams._local_db"
    },
    {
      "source": "agentteams._bus_db",
      "target": "agentteams.coord"
    },
    {
      "source": "agentteams._bus_db_ops",
      "target": "agentteams._bus_db"
    },
    {
      "source": "agentteams._bus_db_ops",
      "target": "agentteams._bus_db_rows"
    },
    {
      "source": "agentteams._bus_db_ops",
      "target": "agentteams._bus_db_schema"
    },
    {
      "source": "agentteams._bus_db_ops",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._bus_db_ops",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams._bus_db_ops",
      "target": "agentteams._coord_busdb_backend"
    },
    {
      "source": "agentteams._bus_db_ops",
      "target": "agentteams._coord_dual"
    },
    {
      "source": "agentteams._bus_db_ops",
      "target": "agentteams._coord_identity"
    },
    {
      "source": "agentteams._bus_db_ops",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams._bus_db_rows",
      "target": "agentteams._coord_identity"
    },
    {
      "source": "agentteams._bus_db_transfer",
      "target": "agentteams._bus_db"
    },
    {
      "source": "agentteams._bus_db_transfer",
      "target": "agentteams._bus_db_ops"
    },
    {
      "source": "agentteams._bus_db_transfer",
      "target": "agentteams._bus_db_rows"
    },
    {
      "source": "agentteams._bus_db_transfer",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._bus_db_transfer",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams._bus_db_transfer",
      "target": "agentteams._coord_dual"
    },
    {
      "source": "agentteams._bus_db_transfer",
      "target": "agentteams._coord_notify"
    },
    {
      "source": "agentteams._bus_db_transfer",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams._bwrap_survivors",
      "target": "agentteams._sandbox_profiles"
    },
    {
      "source": "agentteams._coord_auto_spawn",
      "target": "agentteams._coord_identity"
    },
    {
      "source": "agentteams._coord_auto_spawn",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams._coord_auto_spawn",
      "target": "agentteams._coord_worker_sandbox"
    },
    {
      "source": "agentteams._coord_auto_spawn",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams._coord_auto_spawn",
      "target": "agentteams.cli._directive_paths"
    },
    {
      "source": "agentteams._coord_auto_spawn",
      "target": "agentteams.cli.artifacts"
    },
    {
      "source": "agentteams._coord_auto_spawn",
      "target": "agentteams.cli.management_directives"
    },
    {
      "source": "agentteams._coord_backend",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams._coord_backend",
      "target": "agentteams._coord_busdb_backend"
    },
    {
      "source": "agentteams._coord_backend",
      "target": "agentteams._coord_dual"
    },
    {
      "source": "agentteams._coord_backend",
      "target": "agentteams._coord_identity"
    },
    {
      "source": "agentteams._coord_backend",
      "target": "agentteams._coord_notify"
    },
    {
      "source": "agentteams._coord_backend",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams._coord_backend",
      "target": "agentteams.coord"
    },
    {
      "source": "agentteams._coord_backend",
      "target": "agentteams.sandbox_handoff"
    },
    {
      "source": "agentteams._coord_bus",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._coord_bus",
      "target": "agentteams._coord_crypto"
    },
    {
      "source": "agentteams._coord_bus",
      "target": "agentteams._coord_identity"
    },
    {
      "source": "agentteams._coord_bus",
      "target": "agentteams._coord_quarantine"
    },
    {
      "source": "agentteams._coord_bus",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams._coord_bus",
      "target": "agentteams.coord"
    },
    {
      "source": "agentteams._coord_busdb_backend",
      "target": "agentteams._bus_db"
    },
    {
      "source": "agentteams._coord_busdb_backend",
      "target": "agentteams._bus_db_ops"
    },
    {
      "source": "agentteams._coord_busdb_backend",
      "target": "agentteams._bus_db_transfer"
    },
    {
      "source": "agentteams._coord_busdb_backend",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._coord_busdb_backend",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams._coord_busdb_backend",
      "target": "agentteams._coord_crypto"
    },
    {
      "source": "agentteams._coord_busdb_backend",
      "target": "agentteams._coord_identity"
    },
    {
      "source": "agentteams._coord_busdb_backend",
      "target": "agentteams._coord_notify"
    },
    {
      "source": "agentteams._coord_busdb_backend",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams._coord_busdb_backend",
      "target": "agentteams._local_db"
    },
    {
      "source": "agentteams._coord_busdb_backend",
      "target": "agentteams.coord"
    },
    {
      "source": "agentteams._coord_crypto",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams._coord_crypto",
      "target": "agentteams._coord_keyring"
    },
    {
      "source": "agentteams._coord_crypto",
      "target": "agentteams.coord"
    },
    {
      "source": "agentteams._coord_daemon_receiver",
      "target": "agentteams._coord_dispatch"
    },
    {
      "source": "agentteams._coord_daemon_receiver",
      "target": "agentteams._coord_mode2b"
    },
    {
      "source": "agentteams._coord_daemon_receiver",
      "target": "agentteams._coord_mode2b_supervisor"
    },
    {
      "source": "agentteams._coord_daemon_receiver",
      "target": "agentteams._coord_receiver"
    },
    {
      "source": "agentteams._coord_daemon_receiver",
      "target": "agentteams._coord_router"
    },
    {
      "source": "agentteams._coord_daemon_receiver",
      "target": "agentteams._coord_runtime"
    },
    {
      "source": "agentteams._coord_dashboard_ci",
      "target": "agentteams.local_ci"
    },
    {
      "source": "agentteams._coord_dashboard_workflows",
      "target": "agentteams._bus_db_ops"
    },
    {
      "source": "agentteams._coord_dashboard_workflows",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._coord_dashboard_workflows",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams._coord_dashboard_workflows",
      "target": "agentteams._coord_dashboard_workflows_ui"
    },
    {
      "source": "agentteams._coord_dashboard_workflows",
      "target": "agentteams._coord_keyring"
    },
    {
      "source": "agentteams._coord_dashboard_workflows",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams._coord_dashboard_workflows",
      "target": "agentteams._coord_threads"
    },
    {
      "source": "agentteams._coord_dashboard_workflows",
      "target": "agentteams.comm_graph"
    },
    {
      "source": "agentteams._coord_dispatch",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._coord_dispatch",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams._coord_dispatch",
      "target": "agentteams._coord_crypto"
    },
    {
      "source": "agentteams._coord_dispatch",
      "target": "agentteams._coord_fallback_runner"
    },
    {
      "source": "agentteams._coord_dispatch",
      "target": "agentteams._coord_identity"
    },
    {
      "source": "agentteams._coord_dispatch",
      "target": "agentteams._coord_lifecycle"
    },
    {
      "source": "agentteams._coord_dispatch",
      "target": "agentteams._coord_notify"
    },
    {
      "source": "agentteams._coord_dispatch",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams._coord_dispatch",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams._coord_dispatch",
      "target": "agentteams.cli._directive_paths"
    },
    {
      "source": "agentteams._coord_dispatch",
      "target": "agentteams.cli.management_directives"
    },
    {
      "source": "agentteams._coord_dispatch",
      "target": "agentteams.coord"
    },
    {
      "source": "agentteams._coord_dual",
      "target": "agentteams._bus_db"
    },
    {
      "source": "agentteams._coord_dual",
      "target": "agentteams._bus_db_ops"
    },
    {
      "source": "agentteams._coord_dual",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._coord_dual",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams._coord_dual",
      "target": "agentteams._local_db"
    },
    {
      "source": "agentteams._coord_fallback_runner",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._coord_fallback_runner",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams._coord_fallback_runner",
      "target": "agentteams._coord_crypto"
    },
    {
      "source": "agentteams._coord_fallback_runner",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams._coord_fallback_runner",
      "target": "agentteams._coord_threads"
    },
    {
      "source": "agentteams._coord_fallback_runner",
      "target": "agentteams._coord_worker_sandbox"
    },
    {
      "source": "agentteams._coord_fallback_runner",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams._coord_fallback_runner",
      "target": "agentteams.coord"
    },
    {
      "source": "agentteams._coord_fleet",
      "target": "agentteams._bus_db_ops"
    },
    {
      "source": "agentteams._coord_fleet",
      "target": "agentteams._bus_db_transfer"
    },
    {
      "source": "agentteams._coord_fleet",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._coord_fleet",
      "target": "agentteams._coord_crypto"
    },
    {
      "source": "agentteams._coord_fleet",
      "target": "agentteams._coord_fallback_runner"
    },
    {
      "source": "agentteams._coord_fleet",
      "target": "agentteams._coord_runtime"
    },
    {
      "source": "agentteams._coord_fleet",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams._coord_fleet",
      "target": "agentteams.coord_daemon"
    },
    {
      "source": "agentteams._coord_identity",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams._coord_identity",
      "target": "agentteams.coord"
    },
    {
      "source": "agentteams._coord_identity",
      "target": "agentteams.sandbox_handoff"
    },
    {
      "source": "agentteams._coord_keyring",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams._coord_keyring",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams._coord_keyring",
      "target": "agentteams.coord"
    },
    {
      "source": "agentteams._coord_launchd",
      "target": "agentteams._coord_crypto"
    },
    {
      "source": "agentteams._coord_launchd",
      "target": "agentteams._coord_mode2b"
    },
    {
      "source": "agentteams._coord_launchd",
      "target": "agentteams._coord_receiver"
    },
    {
      "source": "agentteams._coord_launchd",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams._coord_launchd",
      "target": "agentteams._coord_worker_sandbox"
    },
    {
      "source": "agentteams._coord_lifecycle",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._coord_lifecycle",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams._coord_lifecycle",
      "target": "agentteams._coord_crypto"
    },
    {
      "source": "agentteams._coord_lifecycle",
      "target": "agentteams._coord_identity"
    },
    {
      "source": "agentteams._coord_lifecycle",
      "target": "agentteams._coord_notify"
    },
    {
      "source": "agentteams._coord_lifecycle",
      "target": "agentteams._coord_receiver"
    },
    {
      "source": "agentteams._coord_lifecycle",
      "target": "agentteams._coord_router"
    },
    {
      "source": "agentteams._coord_lifecycle",
      "target": "agentteams._coord_runtime"
    },
    {
      "source": "agentteams._coord_lifecycle",
      "target": "agentteams._coord_threads"
    },
    {
      "source": "agentteams._coord_lifecycle",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams._coord_lifecycle",
      "target": "agentteams.coord"
    },
    {
      "source": "agentteams._coord_lifecycle",
      "target": "agentteams.coord_agy_hook"
    },
    {
      "source": "agentteams._coord_memory",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._coord_memory",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams._coord_memory",
      "target": "agentteams.coord"
    },
    {
      "source": "agentteams._coord_mode2b",
      "target": "agentteams._coord_router"
    },
    {
      "source": "agentteams._coord_mode2b",
      "target": "agentteams._coord_threads"
    },
    {
      "source": "agentteams._coord_mode2b",
      "target": "agentteams._coord_worker_sandbox"
    },
    {
      "source": "agentteams._coord_mode2b",
      "target": "agentteams._sandbox_profiles"
    },
    {
      "source": "agentteams._coord_mode2b_supervisor",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._coord_mode2b_supervisor",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams._coord_mode2b_supervisor",
      "target": "agentteams._coord_crypto"
    },
    {
      "source": "agentteams._coord_mode2b_supervisor",
      "target": "agentteams._coord_keyring"
    },
    {
      "source": "agentteams._coord_mode2b_supervisor",
      "target": "agentteams._coord_launchd"
    },
    {
      "source": "agentteams._coord_mode2b_supervisor",
      "target": "agentteams._coord_lifecycle"
    },
    {
      "source": "agentteams._coord_mode2b_supervisor",
      "target": "agentteams._coord_mode2b"
    },
    {
      "source": "agentteams._coord_mode2b_supervisor",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams._coord_mode2b_supervisor",
      "target": "agentteams._coord_threads"
    },
    {
      "source": "agentteams._coord_mode2b_supervisor",
      "target": "agentteams._coord_worker_sandbox"
    },
    {
      "source": "agentteams._coord_mode2b_supervisor",
      "target": "agentteams._sandbox_profiles"
    },
    {
      "source": "agentteams._coord_mode2b_supervisor",
      "target": "agentteams.coord"
    },
    {
      "source": "agentteams._coord_mode2b_supervisor",
      "target": "agentteams.mcp_servers._coord_pointer"
    },
    {
      "source": "agentteams._coord_notify",
      "target": "agentteams._bus_db"
    },
    {
      "source": "agentteams._coord_notify",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._coord_notify",
      "target": "agentteams._coord_dual"
    },
    {
      "source": "agentteams._coord_notify",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams._coord_notify",
      "target": "agentteams._local_db"
    },
    {
      "source": "agentteams._coord_postprod_validate",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._coord_postprod_validate",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams._coord_postprod_validate",
      "target": "agentteams._coord_crypto"
    },
    {
      "source": "agentteams._coord_postprod_validate",
      "target": "agentteams._coord_stale_watchdog"
    },
    {
      "source": "agentteams._coord_postprod_validate",
      "target": "agentteams._coord_threads"
    },
    {
      "source": "agentteams._coord_postprod_validate",
      "target": "agentteams.coord_daemon"
    },
    {
      "source": "agentteams._coord_postprod_validate",
      "target": "agentteams.mcp_servers._coord_tools"
    },
    {
      "source": "agentteams._coord_postprod_validate",
      "target": "agentteams.mcp_servers.coord"
    },
    {
      "source": "agentteams._coord_quarantine",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._coord_quarantine",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams._coord_quarantine",
      "target": "agentteams._coord_notify"
    },
    {
      "source": "agentteams._coord_quarantine",
      "target": "agentteams.coord"
    },
    {
      "source": "agentteams._coord_receiver",
      "target": "agentteams._coord_fallback_runner"
    },
    {
      "source": "agentteams._coord_receiver",
      "target": "agentteams._coord_router"
    },
    {
      "source": "agentteams._coord_receiver",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams._coord_receiver",
      "target": "agentteams._coord_threads"
    },
    {
      "source": "agentteams._coord_receiver",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams._coord_receiver",
      "target": "agentteams.cli.enable_coord"
    },
    {
      "source": "agentteams._coord_receiver",
      "target": "agentteams.cli.management_directives"
    },
    {
      "source": "agentteams._coord_router",
      "target": "agentteams._coord_crypto"
    },
    {
      "source": "agentteams._coord_router",
      "target": "agentteams._coord_dispatch"
    },
    {
      "source": "agentteams._coord_router",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams._coord_router",
      "target": "agentteams._coord_threads"
    },
    {
      "source": "agentteams._coord_runtime",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._coord_runtime",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams._coord_runtime",
      "target": "agentteams._coord_crypto"
    },
    {
      "source": "agentteams._coord_runtime",
      "target": "agentteams._coord_identity"
    },
    {
      "source": "agentteams._coord_runtime",
      "target": "agentteams._coord_launchd"
    },
    {
      "source": "agentteams._coord_runtime",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams._coord_runtime",
      "target": "agentteams._coord_team_projects"
    },
    {
      "source": "agentteams._coord_stale_triage",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._coord_stale_triage",
      "target": "agentteams._coord_runtime"
    },
    {
      "source": "agentteams._coord_stale_triage",
      "target": "agentteams._coord_threads"
    },
    {
      "source": "agentteams._coord_stale_triage",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams._coord_stale_triage",
      "target": "agentteams.coord_daemon"
    },
    {
      "source": "agentteams._coord_stale_watchdog",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._coord_stale_watchdog",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams._coord_stale_watchdog",
      "target": "agentteams._coord_identity"
    },
    {
      "source": "agentteams._coord_stale_watchdog",
      "target": "agentteams._coord_runtime"
    },
    {
      "source": "agentteams._coord_stale_watchdog",
      "target": "agentteams._coord_stale_triage"
    },
    {
      "source": "agentteams._coord_stale_watchdog",
      "target": "agentteams._coord_threads"
    },
    {
      "source": "agentteams._coord_stale_watchdog",
      "target": "agentteams.coord_daemon"
    },
    {
      "source": "agentteams._coord_team_projects",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams._coord_threads",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams._coord_threads",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams._coord_threads",
      "target": "agentteams._coord_identity"
    },
    {
      "source": "agentteams._coord_worker_sandbox",
      "target": "agentteams"
    },
    {
      "source": "agentteams._coord_worker_sandbox",
      "target": "agentteams._coord_fallback_runner"
    },
    {
      "source": "agentteams._coord_worker_sandbox",
      "target": "agentteams._coord_mode2b"
    },
    {
      "source": "agentteams._coord_worker_sandbox",
      "target": "agentteams._sandbox_profiles"
    },
    {
      "source": "agentteams._doctor_coord",
      "target": "agentteams.memory_index_surfaces"
    },
    {
      "source": "agentteams._doctor_sot",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams._doctor_sot",
      "target": "agentteams.liaison_logs"
    },
    {
      "source": "agentteams._doctor_sot",
      "target": "agentteams.plan_paths"
    },
    {
      "source": "agentteams._doctor_sot",
      "target": "agentteams.prompt_roots"
    },
    {
      "source": "agentteams._doctor_wasm",
      "target": "agentteams.wasm_pins"
    },
    {
      "source": "agentteams._doctor_wasm",
      "target": "agentteams.wasm_runtime"
    },
    {
      "source": "agentteams._emit_build_state",
      "target": "agentteams.drift"
    },
    {
      "source": "agentteams._fleet_bridge",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams._fleet_fences",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams._fleet_grok",
      "target": "agentteams.frameworks._agents_md_ownership"
    },
    {
      "source": "agentteams._fleet_grok",
      "target": "agentteams.projection_marker"
    },
    {
      "source": "agentteams._fleet_report",
      "target": "agentteams._fleet_shrink_grants"
    },
    {
      "source": "agentteams._fleet_report",
      "target": "agentteams._fleet_snapshot"
    },
    {
      "source": "agentteams._fleet_report",
      "target": "agentteams.user_regions"
    },
    {
      "source": "agentteams._fleet_report",
      "target": "agentteams.vulnscan.project_policy"
    },
    {
      "source": "agentteams._fleet_snapshot",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams._fleet_snapshot",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams._fleet_twin_acks",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams._fleet_twin_acks",
      "target": "agentteams.fence_twins"
    },
    {
      "source": "agentteams._fleet_twin_acks",
      "target": "agentteams.fleet"
    },
    {
      "source": "agentteams._fleet_twin_acks",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams._hardening_merge",
      "target": "agentteams.frameworks.goose_recipe_merge"
    },
    {
      "source": "agentteams._interop_grok",
      "target": "agentteams.capability_map"
    },
    {
      "source": "agentteams._interop_grok",
      "target": "agentteams.frameworks._agents_md_ownership"
    },
    {
      "source": "agentteams._interop_grok",
      "target": "agentteams.frameworks._agents_md_slim"
    },
    {
      "source": "agentteams._interop_grok",
      "target": "agentteams.frameworks.base"
    },
    {
      "source": "agentteams._interop_grok",
      "target": "agentteams.frameworks.grok"
    },
    {
      "source": "agentteams._interop_grok",
      "target": "agentteams.interop"
    },
    {
      "source": "agentteams._interop_grok",
      "target": "agentteams.interop_helpers"
    },
    {
      "source": "agentteams._local_ci_pre_push",
      "target": "agentteams.branch_model"
    },
    {
      "source": "agentteams._local_ci_pre_push",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams._local_ci_pre_push",
      "target": "agentteams.local_ci"
    },
    {
      "source": "agentteams._local_db_index",
      "target": "agentteams._local_db"
    },
    {
      "source": "agentteams._local_db_index",
      "target": "agentteams._local_db_quarantine"
    },
    {
      "source": "agentteams._local_db_index",
      "target": "agentteams.cli.artifacts"
    },
    {
      "source": "agentteams._local_db_index",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams._local_db_index",
      "target": "agentteams.memory_index"
    },
    {
      "source": "agentteams._local_db_index",
      "target": "agentteams.memory_index_surfaces"
    },
    {
      "source": "agentteams._local_db_quarantine",
      "target": "agentteams._local_db"
    },
    {
      "source": "agentteams._prune_guard",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams._prune_guard",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams._prune_guard",
      "target": "agentteams.emit"
    },
    {
      "source": "agentteams._prune_guard",
      "target": "agentteams.unfenced"
    },
    {
      "source": "agentteams._retrieval_carry",
      "target": "agentteams.fence_baseline"
    },
    {
      "source": "agentteams._retrieval_carry",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams._retrieval_carry",
      "target": "agentteams.project_text_carry"
    },
    {
      "source": "agentteams._retrieval_carry",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams._retrieval_carry",
      "target": "agentteams.user_regions"
    },
    {
      "source": "agentteams._wasm_archive",
      "target": "agentteams.wasm_pins"
    },
    {
      "source": "agentteams._wasm_pin_update",
      "target": "agentteams._wasm_archive"
    },
    {
      "source": "agentteams._wasm_pin_update",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams._wasm_pin_update",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams._wasm_pin_update",
      "target": "agentteams.wasm_pins"
    },
    {
      "source": "agentteams._wasm_pin_update",
      "target": "agentteams.wasm_runtime"
    },
    {
      "source": "agentteams._wasm_session_bench",
      "target": "agentteams.wasm_exec"
    },
    {
      "source": "agentteams._wasm_session_bench",
      "target": "agentteams.wasm_session"
    },
    {
      "source": "agentteams._x_discourse",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams._x_discourse",
      "target": "agentteams.render"
    },
    {
      "source": "agentteams.adopted_agents",
      "target": "agentteams.manifest_format"
    },
    {
      "source": "agentteams.adopted_agents",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.agent_doc_sync",
      "target": "agentteams.learned_blocks"
    },
    {
      "source": "agentteams.agent_doc_sync",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.agent_runtime",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.agents_md_order",
      "target": "agentteams.frameworks._agents_md_ownership"
    },
    {
      "source": "agentteams.agents_md_order",
      "target": "agentteams.orphan_fences"
    },
    {
      "source": "agentteams.agents_md_order",
      "target": "agentteams.project_notes"
    },
    {
      "source": "agentteams.agents_md_order",
      "target": "agentteams.rules_projection"
    },
    {
      "source": "agentteams.agents_md_order",
      "target": "agentteams.unfenced"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams._application_tester"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams._text_governance"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams._utils"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams._ux_auditor"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams._x_discourse"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.adopted_agents"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.agent_refactor_codes"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.agent_runtime"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.analyze_tools"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.branch_model"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.control_plane_field"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.coord"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.frameworks._goose_egress"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.frameworks.canonical_paths"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.github_management"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.host_features"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.manifest_format"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.mcp_catalog"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.mcp_detect"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.mcp_emit"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.output_plan"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.plan_paths"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.recipe_fields"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.tool_metadata_catalog"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.wasm_agent.team"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.wasm_policy"
    },
    {
      "source": "agentteams.analyze",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.analyze_tools",
      "target": "agentteams._utils"
    },
    {
      "source": "agentteams.analyze_tools",
      "target": "agentteams.tool_metadata_catalog"
    },
    {
      "source": "agentteams.api_impact",
      "target": "agentteams._api_impact_categories"
    },
    {
      "source": "agentteams.api_impact",
      "target": "agentteams._api_impact_checklist"
    },
    {
      "source": "agentteams.api_impact",
      "target": "agentteams._api_impact_range"
    },
    {
      "source": "agentteams.api_impact",
      "target": "agentteams._api_surface"
    },
    {
      "source": "agentteams.api_impact",
      "target": "agentteams._hook_python"
    },
    {
      "source": "agentteams.api_impact",
      "target": "agentteams.ref_branch"
    },
    {
      "source": "agentteams.app_tester_runner",
      "target": "agentteams._application_tester"
    },
    {
      "source": "agentteams.app_tester_runner",
      "target": "agentteams._application_tester_contracts"
    },
    {
      "source": "agentteams.architecture",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.architecture",
      "target": "agentteams.svg_render"
    },
    {
      "source": "agentteams.audit",
      "target": "agentteams.audit_agent_contract"
    },
    {
      "source": "agentteams.audit",
      "target": "agentteams.audit_types"
    },
    {
      "source": "agentteams.audit",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.audit",
      "target": "agentteams.frameworks.format_spec"
    },
    {
      "source": "agentteams.audit",
      "target": "agentteams.frameworks.goose"
    },
    {
      "source": "agentteams.audit",
      "target": "agentteams.frameworks.goose_tool_scoping"
    },
    {
      "source": "agentteams.audit",
      "target": "agentteams.living_doc"
    },
    {
      "source": "agentteams.audit",
      "target": "agentteams.placeholder_scan"
    },
    {
      "source": "agentteams.audit_agent_contract",
      "target": "agentteams.audit_types"
    },
    {
      "source": "agentteams.audit_agent_contract",
      "target": "agentteams.frameworks.goose_recipe_read"
    },
    {
      "source": "agentteams.audit_agent_contract",
      "target": "agentteams.frameworks.goose_recipe_validate"
    },
    {
      "source": "agentteams.audit_agent_contract",
      "target": "agentteams.frameworks.goose_tool_scoping"
    },
    {
      "source": "agentteams.audit_agent_contract",
      "target": "agentteams.front_matter_merge"
    },
    {
      "source": "agentteams.audit_agent_contract",
      "target": "agentteams.runner_mcp"
    },
    {
      "source": "agentteams.audit_agent_contract",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.audit_types",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.auto_governance",
      "target": "agentteams.frameworks._control_plane_protect"
    },
    {
      "source": "agentteams.auto_governance",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.backup",
      "target": "agentteams"
    },
    {
      "source": "agentteams.backup",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.backup",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.backup",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.backup",
      "target": "agentteams.liaison_logs"
    },
    {
      "source": "agentteams.backup",
      "target": "agentteams.prompt_roots"
    },
    {
      "source": "agentteams.behavioral_drift",
      "target": "agentteams.handoff_payloads"
    },
    {
      "source": "agentteams.branch_cleanup",
      "target": "agentteams._utils"
    },
    {
      "source": "agentteams.branch_cleanup",
      "target": "agentteams.branch_inventory"
    },
    {
      "source": "agentteams.branch_cleanup",
      "target": "agentteams.cli.grants"
    },
    {
      "source": "agentteams.branch_cleanup",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.branch_inventory",
      "target": "agentteams.branch_model"
    },
    {
      "source": "agentteams.branch_model",
      "target": "agentteams.memory_index_surfaces"
    },
    {
      "source": "agentteams.branch_model",
      "target": "agentteams.vulnscan.project_policy"
    },
    {
      "source": "agentteams.bridge",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.bridge",
      "target": "agentteams.bridge_pair_docs"
    },
    {
      "source": "agentteams.bridge",
      "target": "agentteams.bridge_refresh"
    },
    {
      "source": "agentteams.bridge",
      "target": "agentteams.bridge_skills"
    },
    {
      "source": "agentteams.bridge",
      "target": "agentteams.bridge_sources"
    },
    {
      "source": "agentteams.bridge",
      "target": "agentteams.bridge_subagents"
    },
    {
      "source": "agentteams.bridge",
      "target": "agentteams.bridge_subagents_goose"
    },
    {
      "source": "agentteams.bridge",
      "target": "agentteams.canonical"
    },
    {
      "source": "agentteams.bridge",
      "target": "agentteams.capability_hints"
    },
    {
      "source": "agentteams.bridge",
      "target": "agentteams.frameworks.goose"
    },
    {
      "source": "agentteams.bridge",
      "target": "agentteams.hooks_emit"
    },
    {
      "source": "agentteams.bridge",
      "target": "agentteams.instructions_split"
    },
    {
      "source": "agentteams.bridge",
      "target": "agentteams.interop"
    },
    {
      "source": "agentteams.bridge",
      "target": "agentteams.interop_write_policy"
    },
    {
      "source": "agentteams.bridge",
      "target": "agentteams.parallel_plan"
    },
    {
      "source": "agentteams.bridge",
      "target": "agentteams.plan_steps_todo"
    },
    {
      "source": "agentteams.bridge",
      "target": "agentteams.projection_marker"
    },
    {
      "source": "agentteams.bridge",
      "target": "agentteams.schedule_emit"
    },
    {
      "source": "agentteams.bridge_pair_docs",
      "target": "agentteams.canonical"
    },
    {
      "source": "agentteams.bridge_refresh",
      "target": "agentteams.bridge"
    },
    {
      "source": "agentteams.bridge_sources",
      "target": "agentteams.canonical"
    },
    {
      "source": "agentteams.bridge_sources",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.bridge_subagents",
      "target": "agentteams.frameworks._claude_model"
    },
    {
      "source": "agentteams.bridge_subagents",
      "target": "agentteams.frameworks.claude"
    },
    {
      "source": "agentteams.bridge_subagents_goose",
      "target": "agentteams.bridge_subagents"
    },
    {
      "source": "agentteams.bridge_subagents_goose",
      "target": "agentteams.frameworks.goose"
    },
    {
      "source": "agentteams.budget",
      "target": "agentteams.agents_md_order"
    },
    {
      "source": "agentteams.budget",
      "target": "agentteams.rules_projection"
    },
    {
      "source": "agentteams.budget",
      "target": "agentteams.unfenced"
    },
    {
      "source": "agentteams.canonical",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.canonical",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.canonical",
      "target": "agentteams.interop"
    },
    {
      "source": "agentteams.canonical",
      "target": "agentteams.interop_helpers"
    },
    {
      "source": "agentteams.canonical",
      "target": "agentteams.slugs"
    },
    {
      "source": "agentteams.canonical",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.capability_hints",
      "target": "agentteams"
    },
    {
      "source": "agentteams.capability_map",
      "target": "agentteams.frameworks._grok_tool_scoping"
    },
    {
      "source": "agentteams.capability_map",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.carveout_checks",
      "target": "agentteams.carveouts"
    },
    {
      "source": "agentteams.carveout_checks",
      "target": "agentteams.cli.clearance_binding"
    },
    {
      "source": "agentteams.carveout_checks",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.carveout_checks",
      "target": "agentteams.cli.exception_registry"
    },
    {
      "source": "agentteams.carveouts",
      "target": "agentteams._utils"
    },
    {
      "source": "agentteams.carveouts",
      "target": "agentteams.branch_inventory"
    },
    {
      "source": "agentteams.carveouts",
      "target": "agentteams.carveout_checks"
    },
    {
      "source": "agentteams.carveouts",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.carveouts",
      "target": "agentteams.cli.effect_classifier"
    },
    {
      "source": "agentteams.carveouts",
      "target": "agentteams.cli.governance_targets"
    },
    {
      "source": "agentteams.carveouts",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.carveouts",
      "target": "agentteams.memory_index_surfaces"
    },
    {
      "source": "agentteams.carveouts",
      "target": "agentteams.rules_projection"
    },
    {
      "source": "agentteams.carveouts",
      "target": "agentteams.user_regions"
    },
    {
      "source": "agentteams.cli.action_ids",
      "target": "agentteams.cli.decision_chain"
    },
    {
      "source": "agentteams.cli.action_ids",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.action_ids",
      "target": "agentteams.cli.sandbox_effects"
    },
    {
      "source": "agentteams.cli.adopt_merge_gate",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.cli.adopt_merge_gate",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.cli.adopt_merge_gate",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.adopt_merge_gate",
      "target": "agentteams.cli.exception_registry"
    },
    {
      "source": "agentteams.cli.adopt_merge_gate",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.cli.adopt_merge_gate",
      "target": "agentteams.slugs"
    },
    {
      "source": "agentteams.cli.adopt_only",
      "target": "agentteams.adopted_agents"
    },
    {
      "source": "agentteams.cli.adopt_only",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.cli.adopt_only",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.cli.adopt_only",
      "target": "agentteams.capability_map"
    },
    {
      "source": "agentteams.cli.adopt_only",
      "target": "agentteams.cli.adopt_merge_gate"
    },
    {
      "source": "agentteams.cli.adopt_only",
      "target": "agentteams.cli.json_mode"
    },
    {
      "source": "agentteams.cli.adopt_only",
      "target": "agentteams.cli.output_target"
    },
    {
      "source": "agentteams.cli.adopt_only",
      "target": "agentteams.fleet"
    },
    {
      "source": "agentteams.cli.adopt_only",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.cli.adopt_only",
      "target": "agentteams.memory_index_surfaces"
    },
    {
      "source": "agentteams.cli.adopt_only",
      "target": "agentteams.slugs"
    },
    {
      "source": "agentteams.cli.adopt_only",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.cli.adopt_step",
      "target": "agentteams._x_discourse"
    },
    {
      "source": "agentteams.cli.adopt_step",
      "target": "agentteams.adopted_agents"
    },
    {
      "source": "agentteams.cli.adopt_step",
      "target": "agentteams.analyze"
    },
    {
      "source": "agentteams.cli.adopt_step",
      "target": "agentteams.cli.adopt_merge_gate"
    },
    {
      "source": "agentteams.cli.adopt_step",
      "target": "agentteams.cli.json_mode"
    },
    {
      "source": "agentteams.cli.adopt_step",
      "target": "agentteams.cli.routing_at_risk"
    },
    {
      "source": "agentteams.cli.adopt_step",
      "target": "agentteams.emit"
    },
    {
      "source": "agentteams.cli.agent_doc_sync_switch",
      "target": "agentteams.agent_doc_sync"
    },
    {
      "source": "agentteams.cli.all_surfaces_switch",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.cli.all_surfaces_switch",
      "target": "agentteams.ingest"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams._bus_db_transfer"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams._coord_dual"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.agents_md_order"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.baseline"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.adopt_only"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.agent_doc_sync_switch"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.all_surfaces_switch"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.artifacts"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.branch_switch"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.carveout_commands"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.commands"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.decision_log_migrate"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.dev_merge_commands"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.docs_sync_switch"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.enable_coord"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.generate"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.goose_switch"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.json_mode"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.key_retirement_verb"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.knowledge_switch"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.local_ci_switch"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.managed_merge_commands"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.mcp_grant_commands"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.package_switch"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.parser"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.post_build"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.proposal_commands"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.recipe_check"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.render_pipeline"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.sync_switch"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.term_check"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.toolchain_group_commands"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.wasm_agent_commands"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.cli.wasm_commands"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.coord"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.coord_dashboard"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.doctor"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.feature_catalog"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.fence_inject"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.fleet"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.frameworks._claude_wiring_check"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.frameworks.goose"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.git_hooks"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.host_features"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.hygiene"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.ide_overlays"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.ingest"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.interop_write_policy"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.mcp_need_report"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.mcp_servers"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.memory_index_surfaces"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.onboard"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.orphan_fences"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.signing_switch"
    },
    {
      "source": "agentteams.cli.app",
      "target": "agentteams.vulnscan.project_policy"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams._x_discourse"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.cli.code_index_artifacts"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.cli.coord_provision"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.cli.grants"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.cli.local_db_commands"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.cli.management_directives"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.cli.os_sandbox_switch"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.cli.sandbox_relaxation_gate"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.cli.schema_cache"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.cli.wasm_sandbox_switch"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.cli.write_root_policy"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.codex_mcp_emit"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.drift"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.errors"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.eval_suite"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.framework_conformance"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.frameworks._wasm_wiring"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.frameworks.claude"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.front_matter_baseline"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.gate_policy"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.grok_config_emit"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.host_features"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.mcp_catalog"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.mcp_emit"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.memory_index"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.memory_index_incremental"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.memory_index_query_log"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.memory_index_store"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.memory_index_surfaces"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.model_routing"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.plan_paths"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.sandbox_projection"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.signing_switch"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.wasm_mcp"
    },
    {
      "source": "agentteams.cli.artifacts",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.cli.backup_switch",
      "target": "agentteams.emit"
    },
    {
      "source": "agentteams.cli.branch_switch",
      "target": "agentteams.branch_cleanup"
    },
    {
      "source": "agentteams.cli.branch_switch",
      "target": "agentteams.branch_inventory"
    },
    {
      "source": "agentteams.cli.carveout_commands",
      "target": "agentteams.carveout_checks"
    },
    {
      "source": "agentteams.cli.carveout_commands",
      "target": "agentteams.carveouts"
    },
    {
      "source": "agentteams.cli.carveout_commands",
      "target": "agentteams.cli.clearance_binding"
    },
    {
      "source": "agentteams.cli.carveout_commands",
      "target": "agentteams.cli.operator_signing"
    },
    {
      "source": "agentteams.cli.carveout_commands",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.cli.carveout_commands",
      "target": "agentteams.memory_index_surfaces"
    },
    {
      "source": "agentteams.cli.clearance_binding",
      "target": "agentteams.carveouts"
    },
    {
      "source": "agentteams.cli.clearance_binding",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.clearance_binding",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.cli.code_index_artifacts",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.cli.code_index_artifacts",
      "target": "agentteams.cli.schema_cache"
    },
    {
      "source": "agentteams.cli.code_index_artifacts",
      "target": "agentteams.code_index"
    },
    {
      "source": "agentteams.cli.code_index_artifacts",
      "target": "agentteams.code_sources"
    },
    {
      "source": "agentteams.cli.code_index_artifacts",
      "target": "agentteams.errors"
    },
    {
      "source": "agentteams.cli.code_index_artifacts",
      "target": "agentteams.memory_index"
    },
    {
      "source": "agentteams.cli.collab_send_gate",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.collab_send_gate",
      "target": "agentteams.cli.effect_classifier"
    },
    {
      "source": "agentteams.cli.collab_send_gate",
      "target": "agentteams.cli.exception_registry"
    },
    {
      "source": "agentteams.cli.collab_send_gate",
      "target": "agentteams.cli.sandbox_relaxation_gate"
    },
    {
      "source": "agentteams.cli.collab_send_gate",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.bridge"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.canonical"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.capability_hints"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.cli.action_ids"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.cli.commands_output"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.cli.decision_chain"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.cli.decision_text"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.cli.exception_registry"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.cli.grant_commands"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.cli.key_retirement"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.cli.management_directives"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.cli.operator_signing"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.cli.render_pipeline"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.convert"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.drift"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.emit"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.framework_freshness"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.governance_logs"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.integrity"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.interop"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.redteam.cycle"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.redteam.freshness"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.research"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.sandbox_projection"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.security_refs"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.stale_detector"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.stale_remediate"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.sync_baseline"
    },
    {
      "source": "agentteams.cli.commands",
      "target": "agentteams.sync_classifier"
    },
    {
      "source": "agentteams.cli.coord_provision",
      "target": "agentteams._coord_launchd"
    },
    {
      "source": "agentteams.cli.coord_provision",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams.cli.coord_provision",
      "target": "agentteams.cli._directive_paths"
    },
    {
      "source": "agentteams.cli.coord_provision",
      "target": "agentteams.cli.enable_coord"
    },
    {
      "source": "agentteams.cli.coord_provision",
      "target": "agentteams.cli.management_directives"
    },
    {
      "source": "agentteams.cli.coord_provision",
      "target": "agentteams.coord_daemon"
    },
    {
      "source": "agentteams.cli.decision_chain",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.decision_chain",
      "target": "agentteams.cli.decision_uses"
    },
    {
      "source": "agentteams.cli.decision_log",
      "target": "agentteams.cli.action_ids"
    },
    {
      "source": "agentteams.cli.decision_log",
      "target": "agentteams.cli.clearance_binding"
    },
    {
      "source": "agentteams.cli.decision_log",
      "target": "agentteams.cli.decision_authors"
    },
    {
      "source": "agentteams.cli.decision_log",
      "target": "agentteams.cli.decision_chain"
    },
    {
      "source": "agentteams.cli.decision_log",
      "target": "agentteams.cli.decision_expiry"
    },
    {
      "source": "agentteams.cli.decision_log",
      "target": "agentteams.cli.decision_lineage"
    },
    {
      "source": "agentteams.cli.decision_log",
      "target": "agentteams.cli.decision_text"
    },
    {
      "source": "agentteams.cli.decision_log",
      "target": "agentteams.cli.decision_uses"
    },
    {
      "source": "agentteams.cli.decision_log",
      "target": "agentteams.cli.effect_classifier"
    },
    {
      "source": "agentteams.cli.decision_log",
      "target": "agentteams.cli.gates_only"
    },
    {
      "source": "agentteams.cli.decision_log",
      "target": "agentteams.cli.grants"
    },
    {
      "source": "agentteams.cli.decision_log",
      "target": "agentteams.cli.key_retirement"
    },
    {
      "source": "agentteams.cli.decision_log",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.cli.decision_log",
      "target": "agentteams.governance_logs"
    },
    {
      "source": "agentteams.cli.decision_log",
      "target": "agentteams.signing_switch"
    },
    {
      "source": "agentteams.cli.decision_log_migrate",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.cli.decision_log_migrate",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.cli.decision_log_migrate",
      "target": "agentteams.cli.action_ids"
    },
    {
      "source": "agentteams.cli.decision_log_migrate",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.decision_log_migrate",
      "target": "agentteams.cli.decision_uses"
    },
    {
      "source": "agentteams.cli.decision_log_migrate",
      "target": "agentteams.cli.json_mode"
    },
    {
      "source": "agentteams.cli.decision_log_migrate",
      "target": "agentteams.cli.output_target"
    },
    {
      "source": "agentteams.cli.decision_log_migrate",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.cli.decision_log_migrate",
      "target": "agentteams.governance_log_repair"
    },
    {
      "source": "agentteams.cli.decision_log_migrate",
      "target": "agentteams.ingest"
    },
    {
      "source": "agentteams.cli.decision_text",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.decision_uses",
      "target": "agentteams.cli.decision_authors"
    },
    {
      "source": "agentteams.cli.decision_uses",
      "target": "agentteams.cli.decision_chain"
    },
    {
      "source": "agentteams.cli.decision_uses",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.decision_uses",
      "target": "agentteams.governance_logs"
    },
    {
      "source": "agentteams.cli.dev_merge",
      "target": "agentteams.branch_model"
    },
    {
      "source": "agentteams.cli.dev_merge",
      "target": "agentteams.cli.dev_merge_release"
    },
    {
      "source": "agentteams.cli.dev_merge",
      "target": "agentteams.cli.exception_registry"
    },
    {
      "source": "agentteams.cli.dev_merge",
      "target": "agentteams.cli.governance_targets"
    },
    {
      "source": "agentteams.cli.dev_merge",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.cli.dev_merge",
      "target": "agentteams.cli.signed_authorization"
    },
    {
      "source": "agentteams.cli.dev_merge",
      "target": "agentteams.cli.toolchain_group"
    },
    {
      "source": "agentteams.cli.dev_merge",
      "target": "agentteams.integrity"
    },
    {
      "source": "agentteams.cli.dev_merge",
      "target": "agentteams.manifest_format"
    },
    {
      "source": "agentteams.cli.dev_merge_commands",
      "target": "agentteams.branch_model"
    },
    {
      "source": "agentteams.cli.dev_merge_commands",
      "target": "agentteams.cli.commands_output"
    },
    {
      "source": "agentteams.cli.dev_merge_commands",
      "target": "agentteams.cli.dev_merge"
    },
    {
      "source": "agentteams.cli.dev_merge_commands",
      "target": "agentteams.cli.toolchain_group_commands"
    },
    {
      "source": "agentteams.cli.docs_sync_switch",
      "target": "agentteams.explorer_sync"
    },
    {
      "source": "agentteams.cli.effect_classifier",
      "target": "agentteams.cli.frozen_surfaces"
    },
    {
      "source": "agentteams.cli.effect_classifier",
      "target": "agentteams.cli.governance_targets"
    },
    {
      "source": "agentteams.cli.effect_classifier",
      "target": "agentteams.cli.management_directives"
    },
    {
      "source": "agentteams.cli.effect_classifier",
      "target": "agentteams.cli.sandbox_effects"
    },
    {
      "source": "agentteams.cli.enable_coord",
      "target": "agentteams._coord_crypto"
    },
    {
      "source": "agentteams.cli.enable_coord",
      "target": "agentteams._coord_dispatch"
    },
    {
      "source": "agentteams.cli.enable_coord",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams.cli.enable_coord",
      "target": "agentteams._coord_team_projects"
    },
    {
      "source": "agentteams.cli.enable_coord",
      "target": "agentteams.cli.coord_provision"
    },
    {
      "source": "agentteams.cli.enable_coord",
      "target": "agentteams.frameworks._coord_hook_emit"
    },
    {
      "source": "agentteams.cli.entry",
      "target": "agentteams.cli.keystore_commands"
    },
    {
      "source": "agentteams.cli.entry",
      "target": "agentteams.cli.merge_pr_main"
    },
    {
      "source": "agentteams.cli.exception_registry",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.cli.exception_registry",
      "target": "agentteams.carveout_checks"
    },
    {
      "source": "agentteams.cli.exception_registry",
      "target": "agentteams.carveouts"
    },
    {
      "source": "agentteams.cli.exception_registry",
      "target": "agentteams.cli.action_ids"
    },
    {
      "source": "agentteams.cli.exception_registry",
      "target": "agentteams.cli.decision_expiry"
    },
    {
      "source": "agentteams.cli.exception_registry",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.exception_registry",
      "target": "agentteams.cli.effect_classifier"
    },
    {
      "source": "agentteams.cli.exception_registry",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.cli.exit_codes",
      "target": "agentteams.emit"
    },
    {
      "source": "agentteams.cli.frozen_render",
      "target": "agentteams.cli.frozen_surfaces"
    },
    {
      "source": "agentteams.cli.frozen_render",
      "target": "agentteams.cli.post_build"
    },
    {
      "source": "agentteams.cli.gates_only",
      "target": "agentteams.cli.clearance_binding"
    },
    {
      "source": "agentteams.cli.gates_only",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.cli.gates_only",
      "target": "agentteams.signing_switch"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.ai_bad_habits"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.analyze"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.audit"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.adopt_step"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.agent_runtime_switch"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.artifacts"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.coord_provision"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.exit_codes"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.frozen_render"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.generate_helpers"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.json_mode"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.output_target"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.post_build"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.post_emit_checks"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.render_pipeline"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.retire_handoff_sidecar"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.routing_at_risk"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.s10_deprecation_gate"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.s10_exempt_gate"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.standalone_modes"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.update_notices"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.cli.write_policy_warning"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.descriptor_union"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.drift"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.emit"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.enrich"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.errors"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.framework_research"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.frameworks.goose_tool_scoping"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.front_matter_reconcile"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.git_hooks"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.github_management"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.graph"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.handoff_sidecar"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.ingest"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.liaison_logs"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.mcp_need"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.render"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.security_refs"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.shrink_allow"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.template_pins"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.update_lock"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.update_report"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.vulnscan.project_policy"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.wasm_config"
    },
    {
      "source": "agentteams.cli.generate",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.cli.artifacts"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.cli.frozen_render"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.cli.management_directives"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.cli.post_build"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.cli.render_pipeline"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.control_plane_io"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.copilot_body_limit"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.drift"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.emit"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.frameworks._claude_wiring_check"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.frameworks._goose_sandbox_emit"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.frameworks._linux_sandbox_emit"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.frameworks._prompt_root_protect"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.frameworks._sandbox_emit"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.frameworks._write_roots"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.frameworks.claude"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.frameworks.goose_tool_scoping"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.frameworks.wasm"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.front_matter_reconcile"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.handoff_sidecar"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.integrity"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.projection_marker"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.prompt_roots"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.signing_switch"
    },
    {
      "source": "agentteams.cli.generate_helpers",
      "target": "agentteams.team_dir_advisories"
    },
    {
      "source": "agentteams.cli.goose_switch",
      "target": "agentteams.goose_config"
    },
    {
      "source": "agentteams.cli.governance_redirect",
      "target": "agentteams.cli.clearance_binding"
    },
    {
      "source": "agentteams.cli.governance_redirect",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.governance_redirect",
      "target": "agentteams.cli.exception_registry"
    },
    {
      "source": "agentteams.cli.governance_redirect",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.cli.governance_redirect",
      "target": "agentteams.cli.signed_authorization"
    },
    {
      "source": "agentteams.cli.governance_redirect",
      "target": "agentteams.frameworks._sandbox_emit"
    },
    {
      "source": "agentteams.cli.governance_redirect",
      "target": "agentteams.prompt_roots"
    },
    {
      "source": "agentteams.cli.grant_commands",
      "target": "agentteams.cli.commands_output"
    },
    {
      "source": "agentteams.cli.grant_commands",
      "target": "agentteams.cli.grants"
    },
    {
      "source": "agentteams.cli.grant_commands",
      "target": "agentteams.cli.operator_signing"
    },
    {
      "source": "agentteams.cli.grant_commands",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.cli.grants",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.cli.grants",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.grants",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.cli.key_retirement",
      "target": "agentteams._utils"
    },
    {
      "source": "agentteams.cli.key_retirement",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.cli.key_retirement",
      "target": "agentteams.carveouts"
    },
    {
      "source": "agentteams.cli.key_retirement",
      "target": "agentteams.cli.clearance_binding"
    },
    {
      "source": "agentteams.cli.key_retirement",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.key_retirement",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.cli.key_retirement",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.cli.key_retirement_verb",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.cli.key_retirement_verb",
      "target": "agentteams.carveouts"
    },
    {
      "source": "agentteams.cli.key_retirement_verb",
      "target": "agentteams.cli.clearance_binding"
    },
    {
      "source": "agentteams.cli.key_retirement_verb",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.key_retirement_verb",
      "target": "agentteams.cli.dev_merge"
    },
    {
      "source": "agentteams.cli.key_retirement_verb",
      "target": "agentteams.cli.grants"
    },
    {
      "source": "agentteams.cli.key_retirement_verb",
      "target": "agentteams.cli.key_retirement"
    },
    {
      "source": "agentteams.cli.key_retirement_verb",
      "target": "agentteams.cli.operator_signing"
    },
    {
      "source": "agentteams.cli.key_retirement_verb",
      "target": "agentteams.cli.sign_decision_refusals"
    },
    {
      "source": "agentteams.cli.key_retirement_verb",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.cli.key_retirement_verb",
      "target": "agentteams.cli.toolchain_group"
    },
    {
      "source": "agentteams.cli.key_retirement_verb",
      "target": "agentteams.user_verify_keys"
    },
    {
      "source": "agentteams.cli.keystore_commands",
      "target": "agentteams.keystore"
    },
    {
      "source": "agentteams.cli.knowledge_switch",
      "target": "agentteams.knowledge_refresh"
    },
    {
      "source": "agentteams.cli.knowledge_switch",
      "target": "agentteams.knowledge_report"
    },
    {
      "source": "agentteams.cli.knowledge_switch",
      "target": "agentteams.knowledge_session"
    },
    {
      "source": "agentteams.cli.local_ci_switch",
      "target": "agentteams.local_ci"
    },
    {
      "source": "agentteams.cli.local_db_commands",
      "target": "agentteams._local_db_index"
    },
    {
      "source": "agentteams.cli.local_db_commands",
      "target": "agentteams.cli.artifacts"
    },
    {
      "source": "agentteams.cli.managed_merge",
      "target": "agentteams.cli.decision_authors"
    },
    {
      "source": "agentteams.cli.managed_merge",
      "target": "agentteams.cli.decision_expiry"
    },
    {
      "source": "agentteams.cli.managed_merge",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.managed_merge",
      "target": "agentteams.cli.dev_merge"
    },
    {
      "source": "agentteams.cli.managed_merge",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.cli.managed_merge",
      "target": "agentteams.cli.signed_authorization"
    },
    {
      "source": "agentteams.cli.managed_merge",
      "target": "agentteams.cli.toolchain_group"
    },
    {
      "source": "agentteams.cli.managed_merge",
      "target": "agentteams.manifest_format"
    },
    {
      "source": "agentteams.cli.managed_merge_commands",
      "target": "agentteams.cli.commands_output"
    },
    {
      "source": "agentteams.cli.managed_merge_commands",
      "target": "agentteams.cli.managed_merge"
    },
    {
      "source": "agentteams.cli.managed_merge_commands",
      "target": "agentteams.cli.toolchain_group_commands"
    },
    {
      "source": "agentteams.cli.management_directives",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.cli.management_directives",
      "target": "agentteams.cli._directive_paths"
    },
    {
      "source": "agentteams.cli.management_directives",
      "target": "agentteams.cli.frozen_surfaces"
    },
    {
      "source": "agentteams.cli.management_directives",
      "target": "agentteams.cli.governance_targets"
    },
    {
      "source": "agentteams.cli.management_directives",
      "target": "agentteams.cli.sandbox_effects"
    },
    {
      "source": "agentteams.cli.management_directives",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.cli.mcp_grant_commands",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.cli.mcp_grant_commands",
      "target": "agentteams.cli.operator_signing"
    },
    {
      "source": "agentteams.cli.mcp_grant_commands",
      "target": "agentteams.ingest"
    },
    {
      "source": "agentteams.cli.mcp_grant_commands",
      "target": "agentteams.mcp_direct_grants"
    },
    {
      "source": "agentteams.cli.mcp_grant_commands",
      "target": "agentteams.proposal_policy"
    },
    {
      "source": "agentteams.cli.mcp_grant_commands",
      "target": "agentteams.user_verify_keys"
    },
    {
      "source": "agentteams.cli.merge_authorization_switch",
      "target": "agentteams.cli.dev_merge_switch"
    },
    {
      "source": "agentteams.cli.merge_pr_main",
      "target": "agentteams.cli.dev_merge_commands"
    },
    {
      "source": "agentteams.cli.open_halts",
      "target": "agentteams.cli.action_ids"
    },
    {
      "source": "agentteams.cli.open_halts",
      "target": "agentteams.cli.decision_lineage"
    },
    {
      "source": "agentteams.cli.open_halts",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.operator_signing",
      "target": "agentteams"
    },
    {
      "source": "agentteams.cli.operator_signing",
      "target": "agentteams.cli.decision_chain"
    },
    {
      "source": "agentteams.cli.operator_signing",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.operator_signing",
      "target": "agentteams.cli.decision_text"
    },
    {
      "source": "agentteams.cli.operator_signing",
      "target": "agentteams.cli.dev_merge"
    },
    {
      "source": "agentteams.cli.operator_signing",
      "target": "agentteams.cli.effect_classifier"
    },
    {
      "source": "agentteams.cli.operator_signing",
      "target": "agentteams.cli.grants"
    },
    {
      "source": "agentteams.cli.operator_signing",
      "target": "agentteams.cli.key_retirement"
    },
    {
      "source": "agentteams.cli.operator_signing",
      "target": "agentteams.cli.managed_merge"
    },
    {
      "source": "agentteams.cli.operator_signing",
      "target": "agentteams.cli.sign_decision_refusals"
    },
    {
      "source": "agentteams.cli.operator_signing",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.cli.operator_signing",
      "target": "agentteams.cli.signer_location"
    },
    {
      "source": "agentteams.cli.operator_signing",
      "target": "agentteams.cli.toolchain_group"
    },
    {
      "source": "agentteams.cli.operator_signing",
      "target": "agentteams.frameworks._sandbox_emit"
    },
    {
      "source": "agentteams.cli.operator_signing",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.cli.operator_signing",
      "target": "agentteams.integrity"
    },
    {
      "source": "agentteams.cli.operator_signing",
      "target": "agentteams.mcp_direct_grants"
    },
    {
      "source": "agentteams.cli.os_sandbox_switch",
      "target": "agentteams._sandbox_profiles"
    },
    {
      "source": "agentteams.cli.os_sandbox_switch",
      "target": "agentteams.cli.sandbox_relaxation_gate"
    },
    {
      "source": "agentteams.cli.os_sandbox_switch",
      "target": "agentteams.cli.write_root_policy"
    },
    {
      "source": "agentteams.cli.os_sandbox_switch",
      "target": "agentteams.frameworks._control_plane_protect"
    },
    {
      "source": "agentteams.cli.os_sandbox_switch",
      "target": "agentteams.frameworks.claude"
    },
    {
      "source": "agentteams.cli.os_sandbox_switch",
      "target": "agentteams.gate_policy"
    },
    {
      "source": "agentteams.cli.os_sandbox_switch",
      "target": "agentteams.host_features"
    },
    {
      "source": "agentteams.cli.os_sandbox_switch",
      "target": "agentteams.runner_wasm"
    },
    {
      "source": "agentteams.cli.os_sandbox_switch",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.cli.os_sandbox_switch",
      "target": "agentteams.signing_switch"
    },
    {
      "source": "agentteams.cli.os_sandbox_switch",
      "target": "agentteams.wasm_config"
    },
    {
      "source": "agentteams.cli.os_sandbox_switch",
      "target": "agentteams.wasm_enforcement"
    },
    {
      "source": "agentteams.cli.output_target",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.cli.output_target",
      "target": "agentteams.drift"
    },
    {
      "source": "agentteams.cli.package_switch",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.cli.package_switch",
      "target": "agentteams.security_refs"
    },
    {
      "source": "agentteams.cli.package_switch",
      "target": "agentteams.team_package"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.capability_hints"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.cli.agent_doc_sync_switch"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.cli.agent_runtime_switch"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.cli.all_surfaces_switch"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.cli.backup_switch"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.cli.branch_switch"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.cli.docs_sync_switch"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.cli.fleet_switch"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.cli.goose_switch"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.cli.key_retirement_verb"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.cli.knowledge_switch"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.cli.local_ci_switch"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.cli.merge_authorization_switch"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.cli.package_switch"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.cli.parser_validate"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.cli.sync_switch"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.emit"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.mcp_servers"
    },
    {
      "source": "agentteams.cli.parser",
      "target": "agentteams.source_provenance"
    },
    {
      "source": "agentteams.cli.parser_validate",
      "target": "agentteams.cli.agent_doc_sync_switch"
    },
    {
      "source": "agentteams.cli.parser_validate",
      "target": "agentteams.cli.branch_switch"
    },
    {
      "source": "agentteams.cli.parser_validate",
      "target": "agentteams.cli.docs_sync_switch"
    },
    {
      "source": "agentteams.cli.parser_validate",
      "target": "agentteams.cli.knowledge_switch"
    },
    {
      "source": "agentteams.cli.parser_validate",
      "target": "agentteams.cli.local_ci_switch"
    },
    {
      "source": "agentteams.cli.parser_validate",
      "target": "agentteams.cli.routing_at_risk"
    },
    {
      "source": "agentteams.cli.post_build",
      "target": "agentteams.cli.artifacts"
    },
    {
      "source": "agentteams.cli.post_build",
      "target": "agentteams.cli.carveout_commands"
    },
    {
      "source": "agentteams.cli.post_build",
      "target": "agentteams.memory_index_surfaces"
    },
    {
      "source": "agentteams.cli.post_build",
      "target": "agentteams.prompt_roots"
    },
    {
      "source": "agentteams.cli.post_build",
      "target": "agentteams.rules_projection"
    },
    {
      "source": "agentteams.cli.post_build",
      "target": "agentteams.surface_matrix"
    },
    {
      "source": "agentteams.cli.post_emit_checks",
      "target": "agentteams.emit"
    },
    {
      "source": "agentteams.cli.post_emit_checks",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.cli.proposal_commands",
      "target": "agentteams.confinement"
    },
    {
      "source": "agentteams.cli.proposal_commands",
      "target": "agentteams.ingest"
    },
    {
      "source": "agentteams.cli.proposal_commands",
      "target": "agentteams.proposal_policy"
    },
    {
      "source": "agentteams.cli.proposal_commands",
      "target": "agentteams.proposal_runner"
    },
    {
      "source": "agentteams.cli.proposal_commands",
      "target": "agentteams.proposals"
    },
    {
      "source": "agentteams.cli.proposal_commands",
      "target": "agentteams.runner_wasm"
    },
    {
      "source": "agentteams.cli.recipe_check",
      "target": "agentteams.frameworks.goose"
    },
    {
      "source": "agentteams.cli.reconcile_apply_gate",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.reconcile_apply_gate",
      "target": "agentteams.cli.exception_registry"
    },
    {
      "source": "agentteams.cli.reconcile_apply_gate",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams._archetype_placeholders"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.branch_model"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.emit"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.fence_twin_acks"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.fence_twins"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.frameworks._agents_md_slim"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.frameworks.agents_md"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.frameworks.base"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.frameworks.claude"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.frameworks.copilot_cli"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.frameworks.copilot_vscode"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.frameworks.goose"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.graph"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.mcp_need"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.onboard"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.placeholder_scan"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.render"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.user_regions"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.vscode_tasks"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.wasm_enforcement"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.wasm_policy"
    },
    {
      "source": "agentteams.cli.render_pipeline",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.cli.retire_handoff_sidecar",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.cli.retire_handoff_sidecar",
      "target": "agentteams.cli.frozen_render"
    },
    {
      "source": "agentteams.cli.retire_handoff_sidecar",
      "target": "agentteams.cli.post_build"
    },
    {
      "source": "agentteams.cli.retire_handoff_sidecar",
      "target": "agentteams.frameworks._agents_md_ownership"
    },
    {
      "source": "agentteams.cli.retire_handoff_sidecar",
      "target": "agentteams.frameworks.base"
    },
    {
      "source": "agentteams.cli.retire_handoff_sidecar",
      "target": "agentteams.handoff_sidecar"
    },
    {
      "source": "agentteams.cli.routing_at_risk",
      "target": "agentteams.cli.frozen_render"
    },
    {
      "source": "agentteams.cli.routing_at_risk",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.cli.routing_at_risk",
      "target": "agentteams.emit"
    },
    {
      "source": "agentteams.cli.routing_at_risk",
      "target": "agentteams.update_report"
    },
    {
      "source": "agentteams.cli.routing_at_risk",
      "target": "agentteams.user_regions"
    },
    {
      "source": "agentteams.cli.s10_deprecation_gate",
      "target": "agentteams.cli.action_ids"
    },
    {
      "source": "agentteams.cli.s10_deprecation_gate",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.s10_deprecation_gate",
      "target": "agentteams.cli.decision_uses"
    },
    {
      "source": "agentteams.cli.s10_deprecation_gate",
      "target": "agentteams.cli.effect_classifier"
    },
    {
      "source": "agentteams.cli.s10_deprecation_gate",
      "target": "agentteams.cli.exception_registry"
    },
    {
      "source": "agentteams.cli.s10_deprecation_gate",
      "target": "agentteams.cli.s10_exempt_gate"
    },
    {
      "source": "agentteams.cli.s10_deprecation_gate",
      "target": "agentteams.cli.sandbox_relaxation_gate"
    },
    {
      "source": "agentteams.cli.s10_deprecation_gate",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.cli.s10_deprecation_gate",
      "target": "agentteams.cli.toolchain_group"
    },
    {
      "source": "agentteams.cli.s10_deprecation_gate",
      "target": "agentteams.manifest_format"
    },
    {
      "source": "agentteams.cli.s10_exempt_gate",
      "target": "agentteams.cli.clearance_binding"
    },
    {
      "source": "agentteams.cli.s10_exempt_gate",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.s10_exempt_gate",
      "target": "agentteams.cli.effect_classifier"
    },
    {
      "source": "agentteams.cli.s10_exempt_gate",
      "target": "agentteams.cli.exception_registry"
    },
    {
      "source": "agentteams.cli.s10_exempt_gate",
      "target": "agentteams.cli.governance_redirect"
    },
    {
      "source": "agentteams.cli.s10_exempt_gate",
      "target": "agentteams.cli.sandbox_relaxation_gate"
    },
    {
      "source": "agentteams.cli.s10_exempt_gate",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.cli.s10_exempt_gate",
      "target": "agentteams.cli.toolchain_group"
    },
    {
      "source": "agentteams.cli.s10_exempt_gate",
      "target": "agentteams.frameworks._sandbox_emit"
    },
    {
      "source": "agentteams.cli.s10_exempt_gate",
      "target": "agentteams.manifest_format"
    },
    {
      "source": "agentteams.cli.s10_exempt_gate",
      "target": "agentteams.prompt_roots"
    },
    {
      "source": "agentteams.cli.sandbox_effects",
      "target": "agentteams.sandbox_tokens"
    },
    {
      "source": "agentteams.cli.sandbox_relaxation_gate",
      "target": "agentteams.cli.decision_expiry"
    },
    {
      "source": "agentteams.cli.sandbox_relaxation_gate",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.sandbox_relaxation_gate",
      "target": "agentteams.cli.decision_uses"
    },
    {
      "source": "agentteams.cli.sandbox_relaxation_gate",
      "target": "agentteams.cli.effect_classifier"
    },
    {
      "source": "agentteams.cli.sandbox_relaxation_gate",
      "target": "agentteams.cli.exception_registry"
    },
    {
      "source": "agentteams.cli.sandbox_relaxation_gate",
      "target": "agentteams.cli.sandbox_effects"
    },
    {
      "source": "agentteams.cli.sandbox_relaxation_gate",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.cli.sandbox_relaxation_gate",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.cli.sandbox_relaxation_gate",
      "target": "agentteams.gate_policy"
    },
    {
      "source": "agentteams.cli.sandbox_relaxation_gate",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.cli.schema_cache",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.cli.security_gate",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.cli.security_gate",
      "target": "agentteams.cli.action_ids"
    },
    {
      "source": "agentteams.cli.security_gate",
      "target": "agentteams.cli.decision_expiry"
    },
    {
      "source": "agentteams.cli.security_gate",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.security_gate",
      "target": "agentteams.cli.decision_uses"
    },
    {
      "source": "agentteams.cli.security_gate",
      "target": "agentteams.cli.gates_only"
    },
    {
      "source": "agentteams.cli.security_gate",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.cli.security_gate",
      "target": "agentteams.cli.waiver_anchor"
    },
    {
      "source": "agentteams.cli.sign_decision_refusals",
      "target": "agentteams.cli.clearance_binding"
    },
    {
      "source": "agentteams.cli.sign_decision_refusals",
      "target": "agentteams.cli.decision_expiry"
    },
    {
      "source": "agentteams.cli.sign_decision_refusals",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.sign_decision_refusals",
      "target": "agentteams.cli.exception_registry"
    },
    {
      "source": "agentteams.cli.signed_authorization",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.signed_authorization",
      "target": "agentteams.cli.exception_registry"
    },
    {
      "source": "agentteams.cli.signed_authorization",
      "target": "agentteams.cli.governance_targets"
    },
    {
      "source": "agentteams.cli.signed_authorization",
      "target": "agentteams.cli.operator_signing"
    },
    {
      "source": "agentteams.cli.signed_authorization",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.cli.signed_authorization",
      "target": "agentteams.cli.toolchain_group"
    },
    {
      "source": "agentteams.cli.signed_authorization",
      "target": "agentteams.cli.trust_root_base"
    },
    {
      "source": "agentteams.cli.signed_authorization",
      "target": "agentteams.update_lock"
    },
    {
      "source": "agentteams.cli.signed_ledger",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.cli.signed_ledger",
      "target": "agentteams.capability_hints"
    },
    {
      "source": "agentteams.cli.signed_ledger",
      "target": "agentteams.cli.signer_location"
    },
    {
      "source": "agentteams.cli.signer_location",
      "target": "agentteams"
    },
    {
      "source": "agentteams.cli.signer_location",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.audit_types"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.budget"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.cli.adopt_only"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.cli.artifacts"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.cli.generate_helpers"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.cli.itest_tripwire"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.confinement"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.emit"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.frameworks._claude_egress_check"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.frameworks._claude_wiring_check"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.frameworks._goose_sandbox_emit"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.frameworks._grok_sandbox_emit"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.frameworks._sandbox_emit"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.frameworks._wasm_wiring"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.frameworks._write_roots"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.frameworks.claude"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.frameworks.goose_tool_scoping"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.gate_policy"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.proposal_policy"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.rank_conformance"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.runner_mcp"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.sandbox_projection"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.template_pins"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.wasm_config"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.wasm_enforcement"
    },
    {
      "source": "agentteams.cli.standalone_modes",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.cli.sync_switch",
      "target": "agentteams.multi_sync"
    },
    {
      "source": "agentteams.cli.sync_switch",
      "target": "agentteams.sync_hub_refresh"
    },
    {
      "source": "agentteams.cli.term_check",
      "target": "agentteams.term_index"
    },
    {
      "source": "agentteams.cli.term_check",
      "target": "agentteams.unfenced"
    },
    {
      "source": "agentteams.cli.toolchain_group",
      "target": "agentteams.cli.clearance_binding"
    },
    {
      "source": "agentteams.cli.toolchain_group",
      "target": "agentteams.cli.decision_expiry"
    },
    {
      "source": "agentteams.cli.toolchain_group",
      "target": "agentteams.cli.decision_lineage"
    },
    {
      "source": "agentteams.cli.toolchain_group",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.toolchain_group",
      "target": "agentteams.cli.exception_registry"
    },
    {
      "source": "agentteams.cli.toolchain_group",
      "target": "agentteams.cli.governance_targets"
    },
    {
      "source": "agentteams.cli.toolchain_group",
      "target": "agentteams.cli.operator_signing"
    },
    {
      "source": "agentteams.cli.toolchain_group",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.cli.toolchain_group",
      "target": "agentteams.cli.signed_authorization"
    },
    {
      "source": "agentteams.cli.toolchain_group",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.cli.toolchain_group",
      "target": "agentteams.manifest_format"
    },
    {
      "source": "agentteams.cli.toolchain_group_commands",
      "target": "agentteams.analyze"
    },
    {
      "source": "agentteams.cli.toolchain_group_commands",
      "target": "agentteams.cli.commands_output"
    },
    {
      "source": "agentteams.cli.toolchain_group_commands",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.toolchain_group_commands",
      "target": "agentteams.cli.s10_exempt_gate"
    },
    {
      "source": "agentteams.cli.toolchain_group_commands",
      "target": "agentteams.cli.toolchain_group"
    },
    {
      "source": "agentteams.cli.toolchain_group_commands",
      "target": "agentteams.memory_index_surfaces"
    },
    {
      "source": "agentteams.cli.trust_root_base",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.cli.trust_root_base",
      "target": "agentteams.ref_branch"
    },
    {
      "source": "agentteams.cli.update_notices",
      "target": "agentteams.cli.routing_at_risk"
    },
    {
      "source": "agentteams.cli.update_notices",
      "target": "agentteams.drift"
    },
    {
      "source": "agentteams.cli.update_notices",
      "target": "agentteams.fence_baseline"
    },
    {
      "source": "agentteams.cli.waiver_anchor",
      "target": "agentteams.cli.decision_chain"
    },
    {
      "source": "agentteams.cli.waiver_anchor",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.cli.wasm_agent_commands",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.cli.wasm_agent_commands",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.cli.wasm_agent_commands",
      "target": "agentteams.cli.sandbox_effects"
    },
    {
      "source": "agentteams.cli.wasm_agent_commands",
      "target": "agentteams.cli.sandbox_relaxation_gate"
    },
    {
      "source": "agentteams.cli.wasm_agent_commands",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.cli.wasm_agent_commands",
      "target": "agentteams.wasm_agent.delegation"
    },
    {
      "source": "agentteams.cli.wasm_agent_commands",
      "target": "agentteams.wasm_agent.launch"
    },
    {
      "source": "agentteams.cli.wasm_agent_commands",
      "target": "agentteams.wasm_agent.team"
    },
    {
      "source": "agentteams.cli.wasm_agent_commands",
      "target": "agentteams.wasm_agent.transcript"
    },
    {
      "source": "agentteams.cli.wasm_agent_commands",
      "target": "agentteams.wasm_exec"
    },
    {
      "source": "agentteams.cli.wasm_agent_commands",
      "target": "agentteams.wasm_runtime"
    },
    {
      "source": "agentteams.cli.wasm_commands",
      "target": "agentteams.wasm_runtime"
    },
    {
      "source": "agentteams.cli.wasm_sandbox_switch",
      "target": "agentteams._sandbox_profiles"
    },
    {
      "source": "agentteams.cli.wasm_sandbox_switch",
      "target": "agentteams.frameworks._wasm_wiring"
    },
    {
      "source": "agentteams.cli.wasm_sandbox_switch",
      "target": "agentteams.sandbox_projection"
    },
    {
      "source": "agentteams.cli.wasm_sandbox_switch",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.cli.wasm_sandbox_switch",
      "target": "agentteams.wasm_config"
    },
    {
      "source": "agentteams.cli.wasm_sandbox_switch",
      "target": "agentteams.wasm_enforcement"
    },
    {
      "source": "agentteams.cli.wasm_sandbox_switch",
      "target": "agentteams.wasm_exec"
    },
    {
      "source": "agentteams.cli.write_policy_warning",
      "target": "agentteams.audit"
    },
    {
      "source": "agentteams.cli.write_policy_warning",
      "target": "agentteams.audit_agent_contract"
    },
    {
      "source": "agentteams.cli.write_policy_warning",
      "target": "agentteams.audit_types"
    },
    {
      "source": "agentteams.cli.write_policy_warning",
      "target": "agentteams.frameworks.goose_tool_scoping"
    },
    {
      "source": "agentteams.cli.write_root_policy",
      "target": "agentteams.cli.sandbox_effects"
    },
    {
      "source": "agentteams.cli.write_root_policy",
      "target": "agentteams.cli.sandbox_relaxation_gate"
    },
    {
      "source": "agentteams.cli.write_root_policy",
      "target": "agentteams.frameworks._prompt_root_protect"
    },
    {
      "source": "agentteams.cli.write_root_policy",
      "target": "agentteams.frameworks._write_roots"
    },
    {
      "source": "agentteams.cli.write_root_policy",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.code_sources",
      "target": "agentteams.code_index"
    },
    {
      "source": "agentteams.codex_mcp_emit",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.codex_mcp_emit",
      "target": "agentteams.mcp_emit"
    },
    {
      "source": "agentteams.codex_mcp_emit",
      "target": "agentteams.team_dir_advisories"
    },
    {
      "source": "agentteams.codex_mcp_emit",
      "target": "agentteams.toml_write"
    },
    {
      "source": "agentteams.codex_mcp_emit",
      "target": "agentteams.wasm_mcp"
    },
    {
      "source": "agentteams.collab_watch.__main__",
      "target": "agentteams.collab_watch.cli"
    },
    {
      "source": "agentteams.collab_watch.activity",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.collab_watch.activity",
      "target": "agentteams.collab_watch.config"
    },
    {
      "source": "agentteams.collab_watch.activity",
      "target": "agentteams.collab_watch.fetch"
    },
    {
      "source": "agentteams.collab_watch.activity",
      "target": "agentteams.collab_watch.sanitize"
    },
    {
      "source": "agentteams.collab_watch.blockers",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.collab_watch.blockers",
      "target": "agentteams.collab_watch.fetch"
    },
    {
      "source": "agentteams.collab_watch.budget",
      "target": "agentteams.collab_watch.clock"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams.cli.dev_merge"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams.collab_watch.clock"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams.collab_watch.config"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams.collab_watch.drafts"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams.collab_watch.fetch"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams.collab_watch.health"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams.collab_watch.install"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams.collab_watch.outputs"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams.collab_watch.poll"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams.collab_watch.publish"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams.collab_watch.respond"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams.collab_watch.review_gate"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams.collab_watch.reviewer"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams.collab_watch.selftest"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams.collab_watch.send"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams.collab_watch.snapshot"
    },
    {
      "source": "agentteams.collab_watch.cli",
      "target": "agentteams.collab_watch.state"
    },
    {
      "source": "agentteams.collab_watch.config",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.collab_watch.config",
      "target": "agentteams.collab_watch.providers"
    },
    {
      "source": "agentteams.collab_watch.config",
      "target": "agentteams.gitdirs"
    },
    {
      "source": "agentteams.collab_watch.config",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.collab_watch.drafts",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.collab_watch.drafts",
      "target": "agentteams.collab_watch.clock"
    },
    {
      "source": "agentteams.collab_watch.drafts",
      "target": "agentteams.collab_watch.config"
    },
    {
      "source": "agentteams.collab_watch.drafts",
      "target": "agentteams.collab_watch.sanitize"
    },
    {
      "source": "agentteams.collab_watch.drafts",
      "target": "agentteams.collab_watch.state"
    },
    {
      "source": "agentteams.collab_watch.drafts",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.collab_watch.fetch",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.collab_watch.fetch",
      "target": "agentteams.collab_watch.config"
    },
    {
      "source": "agentteams.collab_watch.fetch",
      "target": "agentteams.collab_watch.proc"
    },
    {
      "source": "agentteams.collab_watch.fetch",
      "target": "agentteams.collab_watch.sanitize"
    },
    {
      "source": "agentteams.collab_watch.health",
      "target": "agentteams.collab_watch.clock"
    },
    {
      "source": "agentteams.collab_watch.install",
      "target": "agentteams"
    },
    {
      "source": "agentteams.collab_watch.install",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.collab_watch.install",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.collab_watch.install",
      "target": "agentteams.collab_watch.config"
    },
    {
      "source": "agentteams.collab_watch.install",
      "target": "agentteams.collab_watch.pins"
    },
    {
      "source": "agentteams.collab_watch.install",
      "target": "agentteams.collab_watch.proc"
    },
    {
      "source": "agentteams.collab_watch.install",
      "target": "agentteams.collab_watch.respond_install"
    },
    {
      "source": "agentteams.collab_watch.install",
      "target": "agentteams.collab_watch.review_install"
    },
    {
      "source": "agentteams.collab_watch.install",
      "target": "agentteams.collab_watch.sanitize"
    },
    {
      "source": "agentteams.collab_watch.install",
      "target": "agentteams.collab_watch.snapshot"
    },
    {
      "source": "agentteams.collab_watch.install",
      "target": "agentteams.collab_watch.state"
    },
    {
      "source": "agentteams.collab_watch.install",
      "target": "agentteams.collab_watch.terminal"
    },
    {
      "source": "agentteams.collab_watch.install",
      "target": "agentteams.collab_watch.units"
    },
    {
      "source": "agentteams.collab_watch.install",
      "target": "agentteams.collab_watch.wheel_record"
    },
    {
      "source": "agentteams.collab_watch.keystore",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.collab_watch.keystore",
      "target": "agentteams.collab_watch.pins"
    },
    {
      "source": "agentteams.collab_watch.keystore",
      "target": "agentteams.collab_watch.proc"
    },
    {
      "source": "agentteams.collab_watch.keystore",
      "target": "agentteams.collab_watch.providers"
    },
    {
      "source": "agentteams.collab_watch.keystore",
      "target": "agentteams.collab_watch.terminal"
    },
    {
      "source": "agentteams.collab_watch.outputs",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.collab_watch.outputs",
      "target": "agentteams.cli.dev_merge"
    },
    {
      "source": "agentteams.collab_watch.outputs",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.collab_watch.outputs",
      "target": "agentteams.collab_watch.config"
    },
    {
      "source": "agentteams.collab_watch.outputs",
      "target": "agentteams.collab_watch.fetch"
    },
    {
      "source": "agentteams.collab_watch.outputs",
      "target": "agentteams.collab_watch.sanitize"
    },
    {
      "source": "agentteams.collab_watch.outputs",
      "target": "agentteams.collab_watch.state"
    },
    {
      "source": "agentteams.collab_watch.outputs",
      "target": "agentteams.collab_watch.writes"
    },
    {
      "source": "agentteams.collab_watch.pins",
      "target": "agentteams.collab_watch.config"
    },
    {
      "source": "agentteams.collab_watch.pins",
      "target": "agentteams.collab_watch.proc"
    },
    {
      "source": "agentteams.collab_watch.pins",
      "target": "agentteams.collab_watch.sanitize"
    },
    {
      "source": "agentteams.collab_watch.pins",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.collab_watch.poll",
      "target": "agentteams.collab_watch.activity"
    },
    {
      "source": "agentteams.collab_watch.poll",
      "target": "agentteams.collab_watch.blockers"
    },
    {
      "source": "agentteams.collab_watch.poll",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.collab_watch.poll",
      "target": "agentteams.collab_watch.clock"
    },
    {
      "source": "agentteams.collab_watch.poll",
      "target": "agentteams.collab_watch.fetch"
    },
    {
      "source": "agentteams.collab_watch.poll",
      "target": "agentteams.collab_watch.outputs"
    },
    {
      "source": "agentteams.collab_watch.poll",
      "target": "agentteams.collab_watch.respond"
    },
    {
      "source": "agentteams.collab_watch.poll",
      "target": "agentteams.collab_watch.sanitize"
    },
    {
      "source": "agentteams.collab_watch.poll",
      "target": "agentteams.collab_watch.state"
    },
    {
      "source": "agentteams.collab_watch.proc",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.collab_watch.proc",
      "target": "agentteams.collab_watch.sanitize"
    },
    {
      "source": "agentteams.collab_watch.proc",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.collab_watch.providers",
      "target": "agentteams._wasm_pin_update"
    },
    {
      "source": "agentteams.collab_watch.publish",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.collab_watch.publish",
      "target": "agentteams.cli.collab_send_gate"
    },
    {
      "source": "agentteams.collab_watch.publish",
      "target": "agentteams.collab_watch.activity"
    },
    {
      "source": "agentteams.collab_watch.publish",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.collab_watch.publish",
      "target": "agentteams.collab_watch.clock"
    },
    {
      "source": "agentteams.collab_watch.publish",
      "target": "agentteams.collab_watch.drafts"
    },
    {
      "source": "agentteams.collab_watch.publish",
      "target": "agentteams.collab_watch.fetch"
    },
    {
      "source": "agentteams.collab_watch.publish",
      "target": "agentteams.collab_watch.proc"
    },
    {
      "source": "agentteams.collab_watch.publish",
      "target": "agentteams.collab_watch.publish_git"
    },
    {
      "source": "agentteams.collab_watch.publish",
      "target": "agentteams.collab_watch.sanitize"
    },
    {
      "source": "agentteams.collab_watch.publish",
      "target": "agentteams.collab_watch.state"
    },
    {
      "source": "agentteams.collab_watch.publish",
      "target": "agentteams.collab_watch.terminal"
    },
    {
      "source": "agentteams.collab_watch.publish",
      "target": "agentteams.collab_watch.workspace"
    },
    {
      "source": "agentteams.collab_watch.publish",
      "target": "agentteams.collab_watch.writes"
    },
    {
      "source": "agentteams.collab_watch.publish",
      "target": "agentteams.user_verify_keys"
    },
    {
      "source": "agentteams.collab_watch.publish_git",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.collab_watch.publish_git",
      "target": "agentteams.collab_watch.config"
    },
    {
      "source": "agentteams.collab_watch.publish_git",
      "target": "agentteams.collab_watch.pins"
    },
    {
      "source": "agentteams.collab_watch.publish_git",
      "target": "agentteams.collab_watch.proc"
    },
    {
      "source": "agentteams.collab_watch.publish_git",
      "target": "agentteams.collab_watch.sanitize"
    },
    {
      "source": "agentteams.collab_watch.publish_git",
      "target": "agentteams.collab_watch.workspace"
    },
    {
      "source": "agentteams.collab_watch.publish_git",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.collab_watch.respond",
      "target": "agentteams.cli.collab_send_gate"
    },
    {
      "source": "agentteams.collab_watch.respond",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.collab_watch.respond",
      "target": "agentteams.cli.dev_merge"
    },
    {
      "source": "agentteams.collab_watch.respond",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.collab_watch.respond",
      "target": "agentteams.collab_watch.clock"
    },
    {
      "source": "agentteams.collab_watch.respond",
      "target": "agentteams.collab_watch.config"
    },
    {
      "source": "agentteams.collab_watch.respond",
      "target": "agentteams.collab_watch.proc"
    },
    {
      "source": "agentteams.collab_watch.respond",
      "target": "agentteams.collab_watch.publish"
    },
    {
      "source": "agentteams.collab_watch.respond",
      "target": "agentteams.collab_watch.state"
    },
    {
      "source": "agentteams.collab_watch.respond",
      "target": "agentteams.collab_watch.workspace"
    },
    {
      "source": "agentteams.collab_watch.respond_install",
      "target": "agentteams.cli.collab_send_gate"
    },
    {
      "source": "agentteams.collab_watch.respond_install",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.collab_watch.respond_install",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.collab_watch.respond_install",
      "target": "agentteams.collab_watch.config"
    },
    {
      "source": "agentteams.collab_watch.respond_install",
      "target": "agentteams.collab_watch.pins"
    },
    {
      "source": "agentteams.collab_watch.respond_install",
      "target": "agentteams.collab_watch.proc"
    },
    {
      "source": "agentteams.collab_watch.respond_install",
      "target": "agentteams.collab_watch.respond"
    },
    {
      "source": "agentteams.collab_watch.review_child",
      "target": "agentteams"
    },
    {
      "source": "agentteams.collab_watch.review_child",
      "target": "agentteams._sandbox_profiles"
    },
    {
      "source": "agentteams.collab_watch.review_child",
      "target": "agentteams.collab_watch.proc"
    },
    {
      "source": "agentteams.collab_watch.review_child",
      "target": "agentteams.collab_watch.providers"
    },
    {
      "source": "agentteams.collab_watch.review_child",
      "target": "agentteams.ollama_filter"
    },
    {
      "source": "agentteams.collab_watch.review_gate",
      "target": "agentteams._sandbox_profiles"
    },
    {
      "source": "agentteams.collab_watch.review_gate",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.collab_watch.review_gate",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.collab_watch.review_gate",
      "target": "agentteams.collab_watch.keystore"
    },
    {
      "source": "agentteams.collab_watch.review_gate",
      "target": "agentteams.collab_watch.proc"
    },
    {
      "source": "agentteams.collab_watch.review_gate",
      "target": "agentteams.collab_watch.providers"
    },
    {
      "source": "agentteams.collab_watch.review_gate",
      "target": "agentteams.collab_watch.review_child"
    },
    {
      "source": "agentteams.collab_watch.review_gate",
      "target": "agentteams.collab_watch.sanitize"
    },
    {
      "source": "agentteams.collab_watch.review_install",
      "target": "agentteams.collab_watch.keystore"
    },
    {
      "source": "agentteams.collab_watch.review_install",
      "target": "agentteams.collab_watch.pins"
    },
    {
      "source": "agentteams.collab_watch.review_install",
      "target": "agentteams.collab_watch.proc"
    },
    {
      "source": "agentteams.collab_watch.review_install",
      "target": "agentteams.collab_watch.providers"
    },
    {
      "source": "agentteams.collab_watch.reviewer",
      "target": "agentteams.cli.collab_send_gate"
    },
    {
      "source": "agentteams.collab_watch.reviewer",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.collab_watch.reviewer",
      "target": "agentteams.collab_watch.providers"
    },
    {
      "source": "agentteams.collab_watch.reviewer",
      "target": "agentteams.collab_watch.review_child"
    },
    {
      "source": "agentteams.collab_watch.reviewer",
      "target": "agentteams.collab_watch.review_gate"
    },
    {
      "source": "agentteams.collab_watch.reviewer",
      "target": "agentteams.collab_watch.sanitize"
    },
    {
      "source": "agentteams.collab_watch.reviewer",
      "target": "agentteams.collab_watch.state"
    },
    {
      "source": "agentteams.collab_watch.reviewer",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.collab_watch.selftest",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.collab_watch.selftest",
      "target": "agentteams.collab_watch.keystore"
    },
    {
      "source": "agentteams.collab_watch.selftest",
      "target": "agentteams.collab_watch.proc"
    },
    {
      "source": "agentteams.collab_watch.selftest",
      "target": "agentteams.collab_watch.providers"
    },
    {
      "source": "agentteams.collab_watch.selftest",
      "target": "agentteams.collab_watch.review_child"
    },
    {
      "source": "agentteams.collab_watch.selftest",
      "target": "agentteams.collab_watch.review_gate"
    },
    {
      "source": "agentteams.collab_watch.selftest",
      "target": "agentteams.collab_watch.reviewer"
    },
    {
      "source": "agentteams.collab_watch.selftest",
      "target": "agentteams.collab_watch.state"
    },
    {
      "source": "agentteams.collab_watch.send",
      "target": "agentteams.cli.collab_send_gate"
    },
    {
      "source": "agentteams.collab_watch.send",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.collab_watch.send",
      "target": "agentteams.collab_watch.config"
    },
    {
      "source": "agentteams.collab_watch.send",
      "target": "agentteams.collab_watch.drafts"
    },
    {
      "source": "agentteams.collab_watch.send",
      "target": "agentteams.collab_watch.fetch"
    },
    {
      "source": "agentteams.collab_watch.send",
      "target": "agentteams.collab_watch.proc"
    },
    {
      "source": "agentteams.collab_watch.send",
      "target": "agentteams.collab_watch.sanitize"
    },
    {
      "source": "agentteams.collab_watch.send",
      "target": "agentteams.collab_watch.terminal"
    },
    {
      "source": "agentteams.collab_watch.send",
      "target": "agentteams.collab_watch.writes"
    },
    {
      "source": "agentteams.collab_watch.snapshot",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.collab_watch.snapshot",
      "target": "agentteams.collab_watch.proc"
    },
    {
      "source": "agentteams.collab_watch.snapshot",
      "target": "agentteams.gitdirs"
    },
    {
      "source": "agentteams.collab_watch.state",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.collab_watch.state",
      "target": "agentteams.gitdirs"
    },
    {
      "source": "agentteams.collab_watch.terminal",
      "target": "agentteams.update_lock"
    },
    {
      "source": "agentteams.collab_watch.wheel_record",
      "target": "agentteams.collab_watch.snapshot"
    },
    {
      "source": "agentteams.collab_watch.workspace",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.collab_watch.workspace",
      "target": "agentteams.collab_watch.pins"
    },
    {
      "source": "agentteams.collab_watch.workspace",
      "target": "agentteams.collab_watch.proc"
    },
    {
      "source": "agentteams.collab_watch.writes",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.collab_watch.writes",
      "target": "agentteams.collab_watch.config"
    },
    {
      "source": "agentteams.collab_watch.writes",
      "target": "agentteams.collab_watch.fetch"
    },
    {
      "source": "agentteams.collab_watch.writes",
      "target": "agentteams.collab_watch.proc"
    },
    {
      "source": "agentteams.comm_graph.__main__",
      "target": "agentteams.comm_graph"
    },
    {
      "source": "agentteams.confinement",
      "target": "agentteams._bwrap_survivors"
    },
    {
      "source": "agentteams.confinement",
      "target": "agentteams._sandbox_profiles"
    },
    {
      "source": "agentteams.confinement",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.confinement",
      "target": "agentteams.frameworks._sandbox_emit"
    },
    {
      "source": "agentteams.confinement",
      "target": "agentteams.runner_wasm"
    },
    {
      "source": "agentteams.control_plane_field",
      "target": "agentteams.host_features"
    },
    {
      "source": "agentteams.control_plane_field",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.control_plane_io",
      "target": "agentteams.frameworks._sandbox_emit"
    },
    {
      "source": "agentteams.control_plane_io",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.convert",
      "target": "agentteams.frameworks._agents_md_ownership"
    },
    {
      "source": "agentteams.convert",
      "target": "agentteams.frameworks._agents_md_slim"
    },
    {
      "source": "agentteams.convert",
      "target": "agentteams.frameworks.base"
    },
    {
      "source": "agentteams.convert",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.convert",
      "target": "agentteams.handoff_sidecar"
    },
    {
      "source": "agentteams.convert",
      "target": "agentteams.interop_grant_check"
    },
    {
      "source": "agentteams.convert",
      "target": "agentteams.interop_helpers"
    },
    {
      "source": "agentteams.convert",
      "target": "agentteams.interop_write_policy"
    },
    {
      "source": "agentteams.convert",
      "target": "agentteams.wasm_enforcement"
    },
    {
      "source": "agentteams.coord",
      "target": "agentteams._bus_db_transfer"
    },
    {
      "source": "agentteams.coord",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams.coord",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams.coord",
      "target": "agentteams._coord_crypto"
    },
    {
      "source": "agentteams.coord",
      "target": "agentteams._coord_dispatch"
    },
    {
      "source": "agentteams.coord",
      "target": "agentteams._coord_dual"
    },
    {
      "source": "agentteams.coord",
      "target": "agentteams._coord_fleet"
    },
    {
      "source": "agentteams.coord",
      "target": "agentteams._coord_keyring"
    },
    {
      "source": "agentteams.coord",
      "target": "agentteams._coord_lifecycle"
    },
    {
      "source": "agentteams.coord",
      "target": "agentteams._coord_notify"
    },
    {
      "source": "agentteams.coord",
      "target": "agentteams._coord_runtime"
    },
    {
      "source": "agentteams.coord",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams.coord",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.coord",
      "target": "agentteams.coord_agy_hook"
    },
    {
      "source": "agentteams.coord",
      "target": "agentteams.sandbox_handoff"
    },
    {
      "source": "agentteams.coord_agy_hook",
      "target": "agentteams._coord_dispatch"
    },
    {
      "source": "agentteams.coord_agy_hook",
      "target": "agentteams._coord_runtime"
    },
    {
      "source": "agentteams.coord_agy_hook",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams.coord_daemon",
      "target": "agentteams._bus_db_transfer"
    },
    {
      "source": "agentteams.coord_daemon",
      "target": "agentteams._coord_auto_spawn"
    },
    {
      "source": "agentteams.coord_daemon",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams.coord_daemon",
      "target": "agentteams._coord_crypto"
    },
    {
      "source": "agentteams.coord_daemon",
      "target": "agentteams._coord_daemon_receiver"
    },
    {
      "source": "agentteams.coord_daemon",
      "target": "agentteams._coord_dispatch"
    },
    {
      "source": "agentteams.coord_daemon",
      "target": "agentteams._coord_dual"
    },
    {
      "source": "agentteams.coord_daemon",
      "target": "agentteams._coord_fallback_runner"
    },
    {
      "source": "agentteams.coord_daemon",
      "target": "agentteams._coord_launchd"
    },
    {
      "source": "agentteams.coord_daemon",
      "target": "agentteams._coord_lifecycle"
    },
    {
      "source": "agentteams.coord_daemon",
      "target": "agentteams._coord_runtime"
    },
    {
      "source": "agentteams.coord_daemon",
      "target": "agentteams._coord_stale_watchdog"
    },
    {
      "source": "agentteams.coord_daemon",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams.coord_daemon",
      "target": "agentteams._coord_threads"
    },
    {
      "source": "agentteams.coord_dashboard",
      "target": "agentteams._bus_db_ops"
    },
    {
      "source": "agentteams.coord_dashboard",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams.coord_dashboard",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams.coord_dashboard",
      "target": "agentteams._coord_dashboard_ci"
    },
    {
      "source": "agentteams.coord_dashboard",
      "target": "agentteams._coord_dashboard_workflows"
    },
    {
      "source": "agentteams.coord_dashboard",
      "target": "agentteams._coord_stale_digest"
    },
    {
      "source": "agentteams.coord_dashboard",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams.coord_dashboard",
      "target": "agentteams._ide_launcher"
    },
    {
      "source": "agentteams.coord_dashboard",
      "target": "agentteams.coord_daemon"
    },
    {
      "source": "agentteams.copilot_body_limit",
      "target": "agentteams.frameworks.copilot_vscode"
    },
    {
      "source": "agentteams.copilot_body_limit",
      "target": "agentteams.user_regions"
    },
    {
      "source": "agentteams.copilot_body_limit",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams._agent_stub_check"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams._doctor_coord"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams._doctor_sot"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams._doctor_wasm"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.agent_runtime"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.audit"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.audit_agent_contract"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.budget"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.cli.all_surfaces_switch"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.cli.enable_coord"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.control_plane_field"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.copilot_body_limit"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.env_hygiene"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.frameworks._claude_model"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.frameworks._claude_wiring_check"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.frameworks.goose_recipe_merge"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.frameworks.goose_recipe_read"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.frameworks.goose_tool_scoping"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.hygiene_rules"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.memory_index_surfaces"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.orphan_fences"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.prompt_roots"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.rules_projection"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.signing_switch"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.source_provenance"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.surface_matrix"
    },
    {
      "source": "agentteams.doctor",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.drift",
      "target": "agentteams.emit"
    },
    {
      "source": "agentteams.drift",
      "target": "agentteams.frameworks.claude"
    },
    {
      "source": "agentteams.drift",
      "target": "agentteams.frameworks.format_spec"
    },
    {
      "source": "agentteams.drift",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams._emit_build_state"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams._hardening_merge"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams._retrieval_carry"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams.budget"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams.emit_report"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams.fence_baseline"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams.fence_inject"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams.fence_twins"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams.frameworks.codex"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams.frameworks.structural_merge"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams.front_matter_baseline"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams.front_matter_merge"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams.learned_blocks"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams.project_notes"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams.project_text_carry"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams.shrink_allow"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams.stale_surface_paths"
    },
    {
      "source": "agentteams.emit",
      "target": "agentteams.user_regions"
    },
    {
      "source": "agentteams.emit_report",
      "target": "agentteams.agent_runtime"
    },
    {
      "source": "agentteams.emit_report",
      "target": "agentteams.emit"
    },
    {
      "source": "agentteams.emit_report",
      "target": "agentteams.front_matter_merge"
    },
    {
      "source": "agentteams.emit_report",
      "target": "agentteams.placeholder_scan"
    },
    {
      "source": "agentteams.enrich",
      "target": "agentteams.enrich._audit"
    },
    {
      "source": "agentteams.enrich",
      "target": "agentteams.enrich._enrich"
    },
    {
      "source": "agentteams.enrich",
      "target": "agentteams.enrich._models"
    },
    {
      "source": "agentteams.enrich",
      "target": "agentteams.enrich._tools"
    },
    {
      "source": "agentteams.enrich._audit",
      "target": "agentteams.enrich._fills"
    },
    {
      "source": "agentteams.enrich._audit",
      "target": "agentteams.enrich._models"
    },
    {
      "source": "agentteams.enrich._audit",
      "target": "agentteams.enrich._tools"
    },
    {
      "source": "agentteams.enrich._audit",
      "target": "agentteams.placeholder_scan"
    },
    {
      "source": "agentteams.enrich._audit",
      "target": "agentteams.tool_metadata_catalog"
    },
    {
      "source": "agentteams.enrich._enrich",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.enrich._enrich",
      "target": "agentteams.enrich._fills"
    },
    {
      "source": "agentteams.enrich._enrich",
      "target": "agentteams.enrich._models"
    },
    {
      "source": "agentteams.enrich._enrich",
      "target": "agentteams.enrich._notebooks"
    },
    {
      "source": "agentteams.enrich._enrich",
      "target": "agentteams.enrich._tools"
    },
    {
      "source": "agentteams.enrich._fills",
      "target": "agentteams._archetype_placeholders"
    },
    {
      "source": "agentteams.enrich._fills",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.enrich._notebooks",
      "target": "agentteams.enrich._models"
    },
    {
      "source": "agentteams.enrich._notebooks",
      "target": "agentteams.enrich._tools"
    },
    {
      "source": "agentteams.enrich._notebooks",
      "target": "agentteams.tool_metadata_catalog"
    },
    {
      "source": "agentteams.enrich._tools",
      "target": "agentteams.tool_metadata_catalog"
    },
    {
      "source": "agentteams.env_hygiene",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.env_hygiene",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.eval_suite",
      "target": "agentteams.redteam.workflow_spec"
    },
    {
      "source": "agentteams.explorer_sync",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.fence_baseline",
      "target": "agentteams.cli.artifacts"
    },
    {
      "source": "agentteams.fence_baseline",
      "target": "agentteams.drift"
    },
    {
      "source": "agentteams.fence_baseline",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.fence_inject",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.fence_inject",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.fence_inject",
      "target": "agentteams.emit"
    },
    {
      "source": "agentteams.fence_inject",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.fence_inject",
      "target": "agentteams.frameworks.codex"
    },
    {
      "source": "agentteams.fence_twins",
      "target": "agentteams.fence_twin_acks"
    },
    {
      "source": "agentteams.fence_twins",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.fence_twins",
      "target": "agentteams.frameworks.goose_recipe_merge"
    },
    {
      "source": "agentteams.fence_twins",
      "target": "agentteams.unfenced"
    },
    {
      "source": "agentteams.fence_twins",
      "target": "agentteams.user_regions"
    },
    {
      "source": "agentteams.fences",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.fences",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.fences",
      "target": "agentteams.fence_baseline"
    },
    {
      "source": "agentteams.fences",
      "target": "agentteams.fence_twins"
    },
    {
      "source": "agentteams.fences",
      "target": "agentteams.frameworks.goose_recipe_merge"
    },
    {
      "source": "agentteams.fences",
      "target": "agentteams.front_matter_merge"
    },
    {
      "source": "agentteams.fences",
      "target": "agentteams.shrink_allow"
    },
    {
      "source": "agentteams.fences",
      "target": "agentteams.unfenced"
    },
    {
      "source": "agentteams.fences",
      "target": "agentteams.whole_body_migration"
    },
    {
      "source": "agentteams.fleet",
      "target": "agentteams._fleet_bridge"
    },
    {
      "source": "agentteams.fleet",
      "target": "agentteams._fleet_fences"
    },
    {
      "source": "agentteams.fleet",
      "target": "agentteams._fleet_grok"
    },
    {
      "source": "agentteams.fleet",
      "target": "agentteams._fleet_locks"
    },
    {
      "source": "agentteams.fleet",
      "target": "agentteams._fleet_report"
    },
    {
      "source": "agentteams.fleet",
      "target": "agentteams._fleet_shrink_grants"
    },
    {
      "source": "agentteams.fleet",
      "target": "agentteams._fleet_snapshot"
    },
    {
      "source": "agentteams.fleet",
      "target": "agentteams._fleet_twin_acks"
    },
    {
      "source": "agentteams.fleet",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.fleet",
      "target": "agentteams.brief_schema"
    },
    {
      "source": "agentteams.fleet",
      "target": "agentteams.fence_twins"
    },
    {
      "source": "agentteams.fleet",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.fleet",
      "target": "agentteams.front_matter_baseline"
    },
    {
      "source": "agentteams.fleet",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.fleet",
      "target": "agentteams.projection_marker"
    },
    {
      "source": "agentteams.fleet",
      "target": "agentteams.signing_switch"
    },
    {
      "source": "agentteams.fleet",
      "target": "agentteams.vulnscan.project_policy"
    },
    {
      "source": "agentteams.fleet",
      "target": "agentteams.whole_body_migration"
    },
    {
      "source": "agentteams.framework_conformance",
      "target": "agentteams.framework_research"
    },
    {
      "source": "agentteams.framework_freshness",
      "target": "agentteams.drift"
    },
    {
      "source": "agentteams.framework_research",
      "target": "agentteams.frameworks.format_spec"
    },
    {
      "source": "agentteams.frameworks._agents_md_ownership",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.frameworks._agents_md_rules",
      "target": "agentteams.render"
    },
    {
      "source": "agentteams.frameworks._agents_md_slim",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.frameworks._agents_md_slim",
      "target": "agentteams.unfenced"
    },
    {
      "source": "agentteams.frameworks._claude_model",
      "target": "agentteams.agent_runtime"
    },
    {
      "source": "agentteams.frameworks._claude_model",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.frameworks._claude_model",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.frameworks._claude_wiring_check",
      "target": "agentteams.agent_runtime"
    },
    {
      "source": "agentteams.frameworks._claude_wiring_check",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.frameworks._claude_wiring_check",
      "target": "agentteams.cli.signed_authorization"
    },
    {
      "source": "agentteams.frameworks._claude_wiring_check",
      "target": "agentteams.frameworks._claude_egress_check"
    },
    {
      "source": "agentteams.frameworks._claude_wiring_check",
      "target": "agentteams.frameworks._claude_model"
    },
    {
      "source": "agentteams.frameworks._claude_wiring_check",
      "target": "agentteams.frameworks.claude"
    },
    {
      "source": "agentteams.frameworks._codex_role_gate_emit",
      "target": "agentteams.frameworks._codex_sandbox_emit"
    },
    {
      "source": "agentteams.frameworks._codex_role_gate_emit",
      "target": "agentteams.frameworks.goose_docs"
    },
    {
      "source": "agentteams.frameworks._codex_role_gate_emit",
      "target": "agentteams.frameworks.goose_tool_scoping"
    },
    {
      "source": "agentteams.frameworks._codex_role_gate_emit",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.frameworks._codex_sandbox_emit",
      "target": "agentteams.frameworks._codex_role_gate_emit"
    },
    {
      "source": "agentteams.frameworks._codex_sandbox_emit",
      "target": "agentteams.frameworks._codex_wasm_gate"
    },
    {
      "source": "agentteams.frameworks._codex_sandbox_emit",
      "target": "agentteams.frameworks._control_plane_protect"
    },
    {
      "source": "agentteams.frameworks._codex_sandbox_emit",
      "target": "agentteams.frameworks._goose_sandbox_emit"
    },
    {
      "source": "agentteams.frameworks._codex_sandbox_emit",
      "target": "agentteams.frameworks._write_roots"
    },
    {
      "source": "agentteams.frameworks._codex_sandbox_emit",
      "target": "agentteams.frameworks.goose_tool_scoping"
    },
    {
      "source": "agentteams.frameworks._codex_sandbox_emit",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.frameworks._codex_wasm_gate",
      "target": "agentteams.frameworks._codex_role_gate_emit"
    },
    {
      "source": "agentteams.frameworks._codex_wasm_gate",
      "target": "agentteams.frameworks._codex_sandbox_emit"
    },
    {
      "source": "agentteams.frameworks._codex_wasm_gate",
      "target": "agentteams.slugs"
    },
    {
      "source": "agentteams.frameworks._codex_wasm_gate",
      "target": "agentteams.wasm_config"
    },
    {
      "source": "agentteams.frameworks._codex_wasm_gate",
      "target": "agentteams.wasm_enforcement"
    },
    {
      "source": "agentteams.frameworks._codex_wasm_gate",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.frameworks._control_plane_protect",
      "target": "agentteams.cli.sandbox_effects"
    },
    {
      "source": "agentteams.frameworks._control_plane_protect",
      "target": "agentteams.gate_policy"
    },
    {
      "source": "agentteams.frameworks._control_plane_protect",
      "target": "agentteams.wasm_config"
    },
    {
      "source": "agentteams.frameworks._gate_firing_hook_emit",
      "target": "agentteams.frameworks.claude"
    },
    {
      "source": "agentteams.frameworks._goose_sandbox_emit",
      "target": "agentteams.frameworks._control_plane_protect"
    },
    {
      "source": "agentteams.frameworks._goose_sandbox_emit",
      "target": "agentteams.frameworks._goose_egress"
    },
    {
      "source": "agentteams.frameworks._goose_sandbox_emit",
      "target": "agentteams.frameworks._linux_sandbox_emit"
    },
    {
      "source": "agentteams.frameworks._goose_sandbox_emit",
      "target": "agentteams.frameworks._sandbox_drift"
    },
    {
      "source": "agentteams.frameworks._goose_sandbox_emit",
      "target": "agentteams.frameworks._sandbox_emit"
    },
    {
      "source": "agentteams.frameworks._goose_sandbox_emit",
      "target": "agentteams.frameworks._write_roots"
    },
    {
      "source": "agentteams.frameworks._goose_sandbox_emit",
      "target": "agentteams.host_features"
    },
    {
      "source": "agentteams.frameworks._goose_sandbox_emit",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.frameworks._grok_sandbox_emit",
      "target": "agentteams.frameworks._codex_sandbox_emit"
    },
    {
      "source": "agentteams.frameworks._grok_sandbox_emit",
      "target": "agentteams.frameworks._goose_sandbox_emit"
    },
    {
      "source": "agentteams.frameworks._grok_sandbox_emit",
      "target": "agentteams.frameworks._write_roots"
    },
    {
      "source": "agentteams.frameworks._grok_sandbox_emit",
      "target": "agentteams.frameworks.claude"
    },
    {
      "source": "agentteams.frameworks._grok_sandbox_emit",
      "target": "agentteams.grok_config_emit"
    },
    {
      "source": "agentteams.frameworks._grok_sandbox_emit",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.frameworks._knowledge_hook_emit",
      "target": "agentteams.frameworks._coord_hook_emit"
    },
    {
      "source": "agentteams.frameworks._knowledge_hook_emit",
      "target": "agentteams.frameworks._gate_firing_hook_emit"
    },
    {
      "source": "agentteams.frameworks._knowledge_hook_emit",
      "target": "agentteams.frameworks.claude"
    },
    {
      "source": "agentteams.frameworks._linux_sandbox_emit",
      "target": "agentteams.host_features"
    },
    {
      "source": "agentteams.frameworks._linux_sandbox_emit",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.frameworks._sandbox_drift",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.frameworks._sandbox_emit",
      "target": "agentteams.frameworks._control_plane_protect"
    },
    {
      "source": "agentteams.frameworks._sandbox_emit",
      "target": "agentteams.frameworks._prompt_root_protect"
    },
    {
      "source": "agentteams.frameworks._sandbox_emit",
      "target": "agentteams.frameworks._signing_key_paths"
    },
    {
      "source": "agentteams.frameworks._sandbox_emit",
      "target": "agentteams.frameworks._write_roots"
    },
    {
      "source": "agentteams.frameworks._sandbox_emit",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.frameworks._wasm_team_docs",
      "target": "agentteams._sandbox_profiles"
    },
    {
      "source": "agentteams.frameworks._wasm_team_docs",
      "target": "agentteams.frameworks._write_roots"
    },
    {
      "source": "agentteams.frameworks._wasm_team_docs",
      "target": "agentteams.model_providers"
    },
    {
      "source": "agentteams.frameworks._wasm_team_docs",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.frameworks._wasm_team_docs",
      "target": "agentteams.wasm_agent.team"
    },
    {
      "source": "agentteams.frameworks._wasm_wiring",
      "target": "agentteams.codex_mcp_emit"
    },
    {
      "source": "agentteams.frameworks._wasm_wiring",
      "target": "agentteams.frameworks._sandbox_emit"
    },
    {
      "source": "agentteams.frameworks._wasm_wiring",
      "target": "agentteams.frameworks.goose_tool_scoping"
    },
    {
      "source": "agentteams.frameworks._wasm_wiring",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.frameworks._wasm_wiring",
      "target": "agentteams.wasm_config"
    },
    {
      "source": "agentteams.frameworks._wasm_wiring",
      "target": "agentteams.wasm_mcp"
    },
    {
      "source": "agentteams.frameworks._work_summary_hook_emit",
      "target": "agentteams.frameworks.claude"
    },
    {
      "source": "agentteams.frameworks.agents_md",
      "target": "agentteams.frameworks._agents_dir_rewrite"
    },
    {
      "source": "agentteams.frameworks.agents_md",
      "target": "agentteams.frameworks._agents_md_ownership"
    },
    {
      "source": "agentteams.frameworks.agents_md",
      "target": "agentteams.frameworks._agents_md_rules"
    },
    {
      "source": "agentteams.frameworks.agents_md",
      "target": "agentteams.frameworks._agents_md_slim"
    },
    {
      "source": "agentteams.frameworks.agents_md",
      "target": "agentteams.frameworks.base"
    },
    {
      "source": "agentteams.frameworks.agents_md",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.frameworks.antigravity",
      "target": "agentteams.capability_map"
    },
    {
      "source": "agentteams.frameworks.antigravity",
      "target": "agentteams.frameworks._agents_md_ownership"
    },
    {
      "source": "agentteams.frameworks.antigravity",
      "target": "agentteams.frameworks._agents_md_rules"
    },
    {
      "source": "agentteams.frameworks.antigravity",
      "target": "agentteams.frameworks._coord_hook_emit"
    },
    {
      "source": "agentteams.frameworks.antigravity",
      "target": "agentteams.frameworks.agents_md"
    },
    {
      "source": "agentteams.frameworks.antigravity",
      "target": "agentteams.frameworks.base"
    },
    {
      "source": "agentteams.frameworks.antigravity",
      "target": "agentteams.frameworks.claude"
    },
    {
      "source": "agentteams.frameworks.antigravity",
      "target": "agentteams.frameworks.format_spec"
    },
    {
      "source": "agentteams.frameworks.antigravity",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.frameworks.base",
      "target": "agentteams.frameworks._coord_hook_emit"
    },
    {
      "source": "agentteams.frameworks.base",
      "target": "agentteams.frameworks._knowledge_hook_emit"
    },
    {
      "source": "agentteams.frameworks.base",
      "target": "agentteams.frameworks._linux_sandbox_emit"
    },
    {
      "source": "agentteams.frameworks.base",
      "target": "agentteams.frameworks._sandbox_emit"
    },
    {
      "source": "agentteams.frameworks.base",
      "target": "agentteams.frameworks._wasm_wiring"
    },
    {
      "source": "agentteams.frameworks.base",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.frameworks.canonical_paths",
      "target": "agentteams.frameworks.format_spec"
    },
    {
      "source": "agentteams.frameworks.canonical_paths",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.frameworks.claude",
      "target": "agentteams.frameworks._claude_model"
    },
    {
      "source": "agentteams.frameworks.claude",
      "target": "agentteams.frameworks._claude_wiring_check"
    },
    {
      "source": "agentteams.frameworks.claude",
      "target": "agentteams.frameworks._control_plane_protect"
    },
    {
      "source": "agentteams.frameworks.claude",
      "target": "agentteams.frameworks._knowledge_hook_emit"
    },
    {
      "source": "agentteams.frameworks.claude",
      "target": "agentteams.frameworks._prompt_root_protect"
    },
    {
      "source": "agentteams.frameworks.claude",
      "target": "agentteams.frameworks._sandbox_drift"
    },
    {
      "source": "agentteams.frameworks.claude",
      "target": "agentteams.frameworks._sandbox_emit"
    },
    {
      "source": "agentteams.frameworks.claude",
      "target": "agentteams.frameworks._wasm_wiring"
    },
    {
      "source": "agentteams.frameworks.claude",
      "target": "agentteams.frameworks._work_summary_hook_emit"
    },
    {
      "source": "agentteams.frameworks.claude",
      "target": "agentteams.frameworks._write_roots"
    },
    {
      "source": "agentteams.frameworks.claude",
      "target": "agentteams.frameworks.base"
    },
    {
      "source": "agentteams.frameworks.claude",
      "target": "agentteams.gate_policy"
    },
    {
      "source": "agentteams.frameworks.claude",
      "target": "agentteams.runner_mcp"
    },
    {
      "source": "agentteams.frameworks.claude",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.frameworks.claude",
      "target": "agentteams.wasm_enforcement"
    },
    {
      "source": "agentteams.frameworks.claude",
      "target": "agentteams.wasm_mcp"
    },
    {
      "source": "agentteams.frameworks.claude",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.frameworks.claude",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.frameworks.codex",
      "target": "agentteams.agent_runtime"
    },
    {
      "source": "agentteams.frameworks.codex",
      "target": "agentteams.capability_map"
    },
    {
      "source": "agentteams.frameworks.codex",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.frameworks.codex",
      "target": "agentteams.frameworks._agents_dir_rewrite"
    },
    {
      "source": "agentteams.frameworks.codex",
      "target": "agentteams.frameworks._agents_md_ownership"
    },
    {
      "source": "agentteams.frameworks.codex",
      "target": "agentteams.frameworks._agents_md_rules"
    },
    {
      "source": "agentteams.frameworks.codex",
      "target": "agentteams.frameworks._codex_role_gate_emit"
    },
    {
      "source": "agentteams.frameworks.codex",
      "target": "agentteams.frameworks._codex_sandbox_emit"
    },
    {
      "source": "agentteams.frameworks.codex",
      "target": "agentteams.frameworks._linux_sandbox_emit"
    },
    {
      "source": "agentteams.frameworks.codex",
      "target": "agentteams.frameworks.agents_md"
    },
    {
      "source": "agentteams.frameworks.codex",
      "target": "agentteams.frameworks.copilot_vscode"
    },
    {
      "source": "agentteams.frameworks.codex",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.frameworks.copilot_cli",
      "target": "agentteams.frameworks.base"
    },
    {
      "source": "agentteams.frameworks.copilot_cli",
      "target": "agentteams.frameworks.copilot_vscode"
    },
    {
      "source": "agentteams.frameworks.copilot_cli",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.frameworks.copilot_vscode",
      "target": "agentteams.agent_runtime"
    },
    {
      "source": "agentteams.frameworks.copilot_vscode",
      "target": "agentteams.frameworks.base"
    },
    {
      "source": "agentteams.frameworks.copilot_vscode",
      "target": "agentteams.frameworks.format_spec"
    },
    {
      "source": "agentteams.frameworks.copilot_vscode",
      "target": "agentteams.slugs"
    },
    {
      "source": "agentteams.frameworks.copilot_vscode",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.frameworks.goose",
      "target": "agentteams.bridge_subagents_goose"
    },
    {
      "source": "agentteams.frameworks.goose",
      "target": "agentteams.capability_map"
    },
    {
      "source": "agentteams.frameworks.goose",
      "target": "agentteams.frameworks._agents_md_ownership"
    },
    {
      "source": "agentteams.frameworks.goose",
      "target": "agentteams.frameworks._agents_md_rules"
    },
    {
      "source": "agentteams.frameworks.goose",
      "target": "agentteams.frameworks._agents_md_slim"
    },
    {
      "source": "agentteams.frameworks.goose",
      "target": "agentteams.frameworks._goose_sandbox_emit"
    },
    {
      "source": "agentteams.frameworks.goose",
      "target": "agentteams.frameworks.base"
    },
    {
      "source": "agentteams.frameworks.goose",
      "target": "agentteams.frameworks.goose_coordination"
    },
    {
      "source": "agentteams.frameworks.goose",
      "target": "agentteams.frameworks.goose_docs"
    },
    {
      "source": "agentteams.frameworks.goose",
      "target": "agentteams.frameworks.goose_recipe_emit"
    },
    {
      "source": "agentteams.frameworks.goose",
      "target": "agentteams.frameworks.goose_recipe_grants"
    },
    {
      "source": "agentteams.frameworks.goose",
      "target": "agentteams.frameworks.goose_recipe_read"
    },
    {
      "source": "agentteams.frameworks.goose",
      "target": "agentteams.frameworks.goose_recipe_validate"
    },
    {
      "source": "agentteams.frameworks.goose",
      "target": "agentteams.frameworks.goose_tool_scoping"
    },
    {
      "source": "agentteams.frameworks.goose",
      "target": "agentteams.runner_mcp"
    },
    {
      "source": "agentteams.frameworks.goose",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.frameworks.goose_coordination",
      "target": "agentteams.frameworks.goose"
    },
    {
      "source": "agentteams.frameworks.goose_docs",
      "target": "agentteams.capability_hints"
    },
    {
      "source": "agentteams.frameworks.goose_docs",
      "target": "agentteams.frameworks.goose_tool_scoping"
    },
    {
      "source": "agentteams.frameworks.goose_recipe_emit",
      "target": "agentteams.frameworks.base"
    },
    {
      "source": "agentteams.frameworks.goose_recipe_emit",
      "target": "agentteams.frameworks.goose_recipe_merge"
    },
    {
      "source": "agentteams.frameworks.goose_recipe_emit",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.frameworks.goose_recipe_grants",
      "target": "agentteams.frameworks._wasm_wiring"
    },
    {
      "source": "agentteams.frameworks.goose_recipe_grants",
      "target": "agentteams.frameworks.goose_coordination"
    },
    {
      "source": "agentteams.frameworks.goose_recipe_grants",
      "target": "agentteams.frameworks.goose_recipe_emit"
    },
    {
      "source": "agentteams.frameworks.goose_recipe_grants",
      "target": "agentteams.frameworks.goose_tool_scoping"
    },
    {
      "source": "agentteams.frameworks.goose_recipe_grants",
      "target": "agentteams.runner_mcp"
    },
    {
      "source": "agentteams.frameworks.goose_recipe_grants",
      "target": "agentteams.wasm_enforcement"
    },
    {
      "source": "agentteams.frameworks.goose_recipe_grants",
      "target": "agentteams.wasm_mcp"
    },
    {
      "source": "agentteams.frameworks.goose_recipe_grants",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.frameworks.goose_recipe_merge",
      "target": "agentteams.audit_agent_contract"
    },
    {
      "source": "agentteams.frameworks.goose_recipe_merge",
      "target": "agentteams.frameworks.goose_recipe_read"
    },
    {
      "source": "agentteams.frameworks.goose_recipe_merge",
      "target": "agentteams.frameworks.goose_recipe_validate"
    },
    {
      "source": "agentteams.frameworks.goose_recipe_merge",
      "target": "agentteams.frameworks.goose_tool_scoping"
    },
    {
      "source": "agentteams.frameworks.goose_recipe_validate",
      "target": "agentteams.frameworks.goose_recipe_read"
    },
    {
      "source": "agentteams.frameworks.goose_tool_scoping",
      "target": "agentteams.frameworks._write_roots"
    },
    {
      "source": "agentteams.frameworks.goose_tool_scoping",
      "target": "agentteams.frameworks.goose_recipe_emit"
    },
    {
      "source": "agentteams.frameworks.goose_tool_scoping",
      "target": "agentteams.frameworks.goose_recipe_read"
    },
    {
      "source": "agentteams.frameworks.grok",
      "target": "agentteams.capability_map"
    },
    {
      "source": "agentteams.frameworks.grok",
      "target": "agentteams.frameworks._agents_md_ownership"
    },
    {
      "source": "agentteams.frameworks.grok",
      "target": "agentteams.frameworks._agents_md_rules"
    },
    {
      "source": "agentteams.frameworks.grok",
      "target": "agentteams.frameworks._grok_sandbox_emit"
    },
    {
      "source": "agentteams.frameworks.grok",
      "target": "agentteams.frameworks._grok_tool_scoping"
    },
    {
      "source": "agentteams.frameworks.grok",
      "target": "agentteams.frameworks.agents_md"
    },
    {
      "source": "agentteams.frameworks.grok",
      "target": "agentteams.frameworks.base"
    },
    {
      "source": "agentteams.frameworks.grok",
      "target": "agentteams.frameworks.claude"
    },
    {
      "source": "agentteams.frameworks.grok",
      "target": "agentteams.frameworks.format_spec"
    },
    {
      "source": "agentteams.frameworks.grok",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.frameworks.registry",
      "target": "agentteams.frameworks.agents_md"
    },
    {
      "source": "agentteams.frameworks.registry",
      "target": "agentteams.frameworks.antigravity"
    },
    {
      "source": "agentteams.frameworks.registry",
      "target": "agentteams.frameworks.base"
    },
    {
      "source": "agentteams.frameworks.registry",
      "target": "agentteams.frameworks.claude"
    },
    {
      "source": "agentteams.frameworks.registry",
      "target": "agentteams.frameworks.codex"
    },
    {
      "source": "agentteams.frameworks.registry",
      "target": "agentteams.frameworks.copilot_cli"
    },
    {
      "source": "agentteams.frameworks.registry",
      "target": "agentteams.frameworks.copilot_vscode"
    },
    {
      "source": "agentteams.frameworks.registry",
      "target": "agentteams.frameworks.goose"
    },
    {
      "source": "agentteams.frameworks.registry",
      "target": "agentteams.frameworks.grok"
    },
    {
      "source": "agentteams.frameworks.registry",
      "target": "agentteams.frameworks.wasm"
    },
    {
      "source": "agentteams.frameworks.structural_merge",
      "target": "agentteams.agent_runtime"
    },
    {
      "source": "agentteams.frameworks.structural_merge",
      "target": "agentteams.agents_md_order"
    },
    {
      "source": "agentteams.frameworks.structural_merge",
      "target": "agentteams.frameworks._agents_md_rules"
    },
    {
      "source": "agentteams.frameworks.structural_merge",
      "target": "agentteams.frameworks._agents_md_slim"
    },
    {
      "source": "agentteams.frameworks.structural_merge",
      "target": "agentteams.frameworks.goose_recipe_merge"
    },
    {
      "source": "agentteams.frameworks.structural_merge",
      "target": "agentteams.learned_blocks"
    },
    {
      "source": "agentteams.frameworks.structural_merge",
      "target": "agentteams.user_regions"
    },
    {
      "source": "agentteams.frameworks.wasm",
      "target": "agentteams.frameworks._agents_dir_rewrite"
    },
    {
      "source": "agentteams.frameworks.wasm",
      "target": "agentteams.frameworks._agents_md_rules"
    },
    {
      "source": "agentteams.frameworks.wasm",
      "target": "agentteams.frameworks._wasm_team_docs"
    },
    {
      "source": "agentteams.frameworks.wasm",
      "target": "agentteams.frameworks._wasm_tool_scoping"
    },
    {
      "source": "agentteams.frameworks.wasm",
      "target": "agentteams.frameworks.agents_md"
    },
    {
      "source": "agentteams.frameworks.wasm",
      "target": "agentteams.frameworks.base"
    },
    {
      "source": "agentteams.frameworks.wasm",
      "target": "agentteams.model_routing"
    },
    {
      "source": "agentteams.frameworks.wasm",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.frameworks.wasm",
      "target": "agentteams.wasm_agent.team"
    },
    {
      "source": "agentteams.frameworks.wasm",
      "target": "agentteams.wasm_config"
    },
    {
      "source": "agentteams.frameworks.wasm",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.front_matter_baseline",
      "target": "agentteams.drift"
    },
    {
      "source": "agentteams.front_matter_baseline",
      "target": "agentteams.front_matter_merge"
    },
    {
      "source": "agentteams.front_matter_reconcile",
      "target": "agentteams.cli.reconcile_apply_gate"
    },
    {
      "source": "agentteams.front_matter_reconcile",
      "target": "agentteams.front_matter_merge"
    },
    {
      "source": "agentteams.front_matter_reconcile",
      "target": "agentteams.front_matter_widening"
    },
    {
      "source": "agentteams.front_matter_reconcile",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.front_matter_widening",
      "target": "agentteams.front_matter_merge"
    },
    {
      "source": "agentteams.frozen_team_spec",
      "target": "agentteams.analyze"
    },
    {
      "source": "agentteams.frozen_team_spec",
      "target": "agentteams.brief_schema"
    },
    {
      "source": "agentteams.frozen_team_spec",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.gate_catch_ledger",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.gate_catch_ledger",
      "target": "agentteams.liaison_logs"
    },
    {
      "source": "agentteams.gate_catch_ledger",
      "target": "agentteams.plan_paths"
    },
    {
      "source": "agentteams.gate_catch_ledger",
      "target": "agentteams.plan_steps"
    },
    {
      "source": "agentteams.gate_policy",
      "target": "agentteams.frameworks._write_roots"
    },
    {
      "source": "agentteams.git_hooks",
      "target": "agentteams"
    },
    {
      "source": "agentteams.git_hooks",
      "target": "agentteams._hook_python"
    },
    {
      "source": "agentteams.git_hooks",
      "target": "agentteams._local_ci_pre_push"
    },
    {
      "source": "agentteams.git_hooks",
      "target": "agentteams.architecture"
    },
    {
      "source": "agentteams.git_hooks",
      "target": "agentteams.cli.artifacts"
    },
    {
      "source": "agentteams.git_hooks",
      "target": "agentteams.emit"
    },
    {
      "source": "agentteams.git_hooks",
      "target": "agentteams.errors"
    },
    {
      "source": "agentteams.git_hooks",
      "target": "agentteams.graph"
    },
    {
      "source": "agentteams.git_hooks",
      "target": "agentteams.knowledge_hooks"
    },
    {
      "source": "agentteams.git_hooks",
      "target": "agentteams.update_lock"
    },
    {
      "source": "agentteams.gitdirs",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.github_management",
      "target": "agentteams.cli.dev_merge"
    },
    {
      "source": "agentteams.github_management",
      "target": "agentteams.cli.governance_targets"
    },
    {
      "source": "agentteams.github_management",
      "target": "agentteams.integrity"
    },
    {
      "source": "agentteams.github_management",
      "target": "agentteams.mcp_catalog"
    },
    {
      "source": "agentteams.github_management",
      "target": "agentteams.release_required_checks"
    },
    {
      "source": "agentteams.governance_log_repair",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.governance_log_repair",
      "target": "agentteams.cli.decision_log_migrate"
    },
    {
      "source": "agentteams.governance_log_repair",
      "target": "agentteams.governance_logs"
    },
    {
      "source": "agentteams.governance_logs",
      "target": "agentteams.cli.decision_chain"
    },
    {
      "source": "agentteams.governance_logs",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.governance_logs",
      "target": "agentteams.cli.decision_log_migrate"
    },
    {
      "source": "agentteams.governance_logs",
      "target": "agentteams.governance_log_repair"
    },
    {
      "source": "agentteams.graph",
      "target": "agentteams.graph_inputs"
    },
    {
      "source": "agentteams.graph",
      "target": "agentteams.svg_render"
    },
    {
      "source": "agentteams.graph_inputs",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.grok_config_emit",
      "target": "agentteams.codex_mcp_emit"
    },
    {
      "source": "agentteams.grok_config_emit",
      "target": "agentteams.frameworks._agents_md_ownership"
    },
    {
      "source": "agentteams.grok_config_emit",
      "target": "agentteams.frameworks._sandbox_emit"
    },
    {
      "source": "agentteams.grok_config_emit",
      "target": "agentteams.mcp_emit"
    },
    {
      "source": "agentteams.grok_config_emit",
      "target": "agentteams.toml_write"
    },
    {
      "source": "agentteams.grok_config_emit",
      "target": "agentteams.wasm_mcp"
    },
    {
      "source": "agentteams.handoff_sidecar",
      "target": "agentteams.frameworks.base"
    },
    {
      "source": "agentteams.handoff_sidecar",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.handoff_sidecar",
      "target": "agentteams.interop_helpers"
    },
    {
      "source": "agentteams.hooks_emit",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.hooks_emit",
      "target": "agentteams.cli.term_check"
    },
    {
      "source": "agentteams.hygiene",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.hygiene_rules",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.hygiene_rules",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.ide_overlays",
      "target": "agentteams.ide_android_studio"
    },
    {
      "source": "agentteams.ingest",
      "target": "agentteams._ingest_authority"
    },
    {
      "source": "agentteams.ingest",
      "target": "agentteams._text_governance"
    },
    {
      "source": "agentteams.ingest",
      "target": "agentteams._utils"
    },
    {
      "source": "agentteams.ingest",
      "target": "agentteams.agent_runtime"
    },
    {
      "source": "agentteams.ingest",
      "target": "agentteams.analyze_tools"
    },
    {
      "source": "agentteams.ingest",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.ingest",
      "target": "agentteams.brief_schema"
    },
    {
      "source": "agentteams.ingest",
      "target": "agentteams.tool_version_source"
    },
    {
      "source": "agentteams.integrity",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams._interop_grok"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams.canonical"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams.capability_map"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams.frameworks._agents_md_ownership"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams.frameworks._agents_md_slim"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams.frameworks.base"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams.frameworks.grok"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams.handoff_sidecar"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams.interop_grant_check"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams.interop_helpers"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams.interop_write_policy"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams.mcp_emit"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams.projection_marker"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams.wasm_enforcement"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.interop",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.interop_grant_check",
      "target": "agentteams.capability_map"
    },
    {
      "source": "agentteams.interop_grant_check",
      "target": "agentteams.cli.decision_chain"
    },
    {
      "source": "agentteams.interop_grant_check",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.interop_grant_check",
      "target": "agentteams.frameworks._codex_role_gate_emit"
    },
    {
      "source": "agentteams.interop_grant_check",
      "target": "agentteams.frameworks.copilot_vscode"
    },
    {
      "source": "agentteams.interop_grant_check",
      "target": "agentteams.frameworks.goose_recipe_read"
    },
    {
      "source": "agentteams.interop_grant_check",
      "target": "agentteams.frameworks.goose_tool_scoping"
    },
    {
      "source": "agentteams.interop_grant_check",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.interop_grant_check",
      "target": "agentteams.governance_logs"
    },
    {
      "source": "agentteams.interop_grant_check",
      "target": "agentteams.runner_mcp"
    },
    {
      "source": "agentteams.interop_grant_check",
      "target": "agentteams.slugs"
    },
    {
      "source": "agentteams.interop_grant_check",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.interop_grant_check",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.interop_helpers",
      "target": "agentteams.agent_runtime"
    },
    {
      "source": "agentteams.interop_helpers",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.interop_helpers",
      "target": "agentteams.canonical"
    },
    {
      "source": "agentteams.interop_helpers",
      "target": "agentteams.capability_map"
    },
    {
      "source": "agentteams.interop_helpers",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.interop_helpers",
      "target": "agentteams.frameworks._agents_md_ownership"
    },
    {
      "source": "agentteams.interop_helpers",
      "target": "agentteams.frameworks._grok_tool_scoping"
    },
    {
      "source": "agentteams.interop_helpers",
      "target": "agentteams.frameworks.format_spec"
    },
    {
      "source": "agentteams.interop_helpers",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.interop_helpers",
      "target": "agentteams.mcp_emit"
    },
    {
      "source": "agentteams.interop_helpers",
      "target": "agentteams.memory_index_surfaces"
    },
    {
      "source": "agentteams.interop_helpers",
      "target": "agentteams.projection_marker"
    },
    {
      "source": "agentteams.interop_helpers",
      "target": "agentteams.slugs"
    },
    {
      "source": "agentteams.interop_helpers",
      "target": "agentteams.yaml_frontmatter"
    },
    {
      "source": "agentteams.interop_write_policy",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.interop_write_policy",
      "target": "agentteams.audit_agent_contract"
    },
    {
      "source": "agentteams.interop_write_policy",
      "target": "agentteams.frameworks._codex_role_gate_emit"
    },
    {
      "source": "agentteams.interop_write_policy",
      "target": "agentteams.frameworks._codex_sandbox_emit"
    },
    {
      "source": "agentteams.interop_write_policy",
      "target": "agentteams.frameworks.goose_tool_scoping"
    },
    {
      "source": "agentteams.interop_write_policy",
      "target": "agentteams.proposal_policy"
    },
    {
      "source": "agentteams.interop_write_policy",
      "target": "agentteams.runner_mcp"
    },
    {
      "source": "agentteams.interop_write_policy",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.keystore",
      "target": "agentteams.collab_watch.budget"
    },
    {
      "source": "agentteams.keystore",
      "target": "agentteams.collab_watch.pins"
    },
    {
      "source": "agentteams.keystore",
      "target": "agentteams.collab_watch.proc"
    },
    {
      "source": "agentteams.keystore",
      "target": "agentteams.collab_watch.terminal"
    },
    {
      "source": "agentteams.knowledge_hooks",
      "target": "agentteams._hook_python"
    },
    {
      "source": "agentteams.knowledge_hooks",
      "target": "agentteams.git_hooks"
    },
    {
      "source": "agentteams.knowledge_refresh",
      "target": "agentteams._api_impact_range"
    },
    {
      "source": "agentteams.knowledge_refresh",
      "target": "agentteams.agent_doc_sync"
    },
    {
      "source": "agentteams.knowledge_refresh",
      "target": "agentteams.drift"
    },
    {
      "source": "agentteams.knowledge_refresh",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.knowledge_refresh",
      "target": "agentteams.git_hooks"
    },
    {
      "source": "agentteams.knowledge_refresh",
      "target": "agentteams.knowledge_refs"
    },
    {
      "source": "agentteams.knowledge_refresh",
      "target": "agentteams.knowledge_report"
    },
    {
      "source": "agentteams.knowledge_refresh",
      "target": "agentteams.learned_blocks"
    },
    {
      "source": "agentteams.knowledge_refresh",
      "target": "agentteams.living_doc"
    },
    {
      "source": "agentteams.knowledge_refresh",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.knowledge_report",
      "target": "agentteams.knowledge_refresh"
    },
    {
      "source": "agentteams.knowledge_report",
      "target": "agentteams.knowledge_refs"
    },
    {
      "source": "agentteams.knowledge_session",
      "target": "agentteams.knowledge_refresh"
    },
    {
      "source": "agentteams.knowledge_session",
      "target": "agentteams.knowledge_report"
    },
    {
      "source": "agentteams.knowledge_session",
      "target": "agentteams.update_lock"
    },
    {
      "source": "agentteams.launcher_lineage",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.launcher_lineage",
      "target": "agentteams.frameworks._linux_sandbox_emit"
    },
    {
      "source": "agentteams.learned_blocks",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.learned_blocks",
      "target": "agentteams.frameworks.codex"
    },
    {
      "source": "agentteams.learned_blocks",
      "target": "agentteams.frameworks.goose_recipe_validate"
    },
    {
      "source": "agentteams.learned_blocks",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.learned_blocks",
      "target": "agentteams.unfenced"
    },
    {
      "source": "agentteams.liaison_logs",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.liaison_logs",
      "target": "agentteams.mcp_need"
    },
    {
      "source": "agentteams.living_doc",
      "target": "agentteams.knowledge_refs"
    },
    {
      "source": "agentteams.living_doc",
      "target": "agentteams.learned_blocks"
    },
    {
      "source": "agentteams.local_ci",
      "target": "agentteams._local_ci_container"
    },
    {
      "source": "agentteams.local_ci",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.local_ci",
      "target": "agentteams.explorer_sync"
    },
    {
      "source": "agentteams.local_ci",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.manifest_format",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.manifest_format",
      "target": "agentteams.wasm_config"
    },
    {
      "source": "agentteams.mcp_catalog",
      "target": "agentteams.codex_mcp_emit"
    },
    {
      "source": "agentteams.mcp_catalog",
      "target": "agentteams.frameworks.goose"
    },
    {
      "source": "agentteams.mcp_catalog",
      "target": "agentteams.grok_config_emit"
    },
    {
      "source": "agentteams.mcp_catalog",
      "target": "agentteams.mcp_emit"
    },
    {
      "source": "agentteams.mcp_detect",
      "target": "agentteams.mcp_need"
    },
    {
      "source": "agentteams.mcp_detect",
      "target": "agentteams.slugs"
    },
    {
      "source": "agentteams.mcp_detect",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.mcp_direct_grants",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.mcp_direct_grants",
      "target": "agentteams.confinement"
    },
    {
      "source": "agentteams.mcp_direct_grants",
      "target": "agentteams.frameworks._sandbox_emit"
    },
    {
      "source": "agentteams.mcp_direct_grants",
      "target": "agentteams.proposal_policy"
    },
    {
      "source": "agentteams.mcp_direct_grants",
      "target": "agentteams.proposals"
    },
    {
      "source": "agentteams.mcp_direct_grants",
      "target": "agentteams.runner_mcp"
    },
    {
      "source": "agentteams.mcp_direct_grants",
      "target": "agentteams.user_verify_keys"
    },
    {
      "source": "agentteams.mcp_emit",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.mcp_need_report",
      "target": "agentteams.mcp_need"
    },
    {
      "source": "agentteams.mcp_servers",
      "target": "agentteams.mcp_servers._stdio"
    },
    {
      "source": "agentteams.mcp_servers._coord_pointer",
      "target": "agentteams._coord_identity"
    },
    {
      "source": "agentteams.mcp_servers._coord_pointer",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams.mcp_servers._coord_pointer",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.mcp_servers._coord_pointer",
      "target": "agentteams.mcp_servers._stdio"
    },
    {
      "source": "agentteams.mcp_servers._coord_tools",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams.mcp_servers._coord_tools",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams.mcp_servers._coord_tools",
      "target": "agentteams._coord_crypto"
    },
    {
      "source": "agentteams.mcp_servers._coord_tools",
      "target": "agentteams._coord_identity"
    },
    {
      "source": "agentteams.mcp_servers._coord_tools",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams.mcp_servers._coord_tools",
      "target": "agentteams._coord_threads"
    },
    {
      "source": "agentteams.mcp_servers._coord_tools",
      "target": "agentteams.coord"
    },
    {
      "source": "agentteams.mcp_servers._coord_tools",
      "target": "agentteams.mcp_servers._coord_pointer"
    },
    {
      "source": "agentteams.mcp_servers._coord_tools",
      "target": "agentteams.mcp_servers._stdio"
    },
    {
      "source": "agentteams.mcp_servers.coord",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams.mcp_servers.coord",
      "target": "agentteams._coord_bus"
    },
    {
      "source": "agentteams.mcp_servers.coord",
      "target": "agentteams._coord_crypto"
    },
    {
      "source": "agentteams.mcp_servers.coord",
      "target": "agentteams._coord_dispatch"
    },
    {
      "source": "agentteams.mcp_servers.coord",
      "target": "agentteams._coord_identity"
    },
    {
      "source": "agentteams.mcp_servers.coord",
      "target": "agentteams._coord_lifecycle"
    },
    {
      "source": "agentteams.mcp_servers.coord",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams.mcp_servers.coord",
      "target": "agentteams._coord_threads"
    },
    {
      "source": "agentteams.mcp_servers.coord",
      "target": "agentteams.coord"
    },
    {
      "source": "agentteams.mcp_servers.coord",
      "target": "agentteams.mcp_servers._coord_tools"
    },
    {
      "source": "agentteams.mcp_servers.coord",
      "target": "agentteams.mcp_servers._stdio"
    },
    {
      "source": "agentteams.mcp_servers.gitread",
      "target": "agentteams.mcp_servers._stdio"
    },
    {
      "source": "agentteams.mcp_servers.hub",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams.mcp_servers.hub",
      "target": "agentteams.mcp_servers._stdio"
    },
    {
      "source": "agentteams.mcp_servers.hub",
      "target": "agentteams.mcp_servers.coord"
    },
    {
      "source": "agentteams.mcp_servers.hub",
      "target": "agentteams.mcp_servers.recall"
    },
    {
      "source": "agentteams.mcp_servers.knowledge",
      "target": "agentteams.knowledge_refresh"
    },
    {
      "source": "agentteams.mcp_servers.knowledge",
      "target": "agentteams.knowledge_report"
    },
    {
      "source": "agentteams.mcp_servers.knowledge",
      "target": "agentteams.mcp_servers._stdio"
    },
    {
      "source": "agentteams.mcp_servers.recall",
      "target": "agentteams._local_db_index"
    },
    {
      "source": "agentteams.mcp_servers.recall",
      "target": "agentteams.cli.schema_cache"
    },
    {
      "source": "agentteams.mcp_servers.recall",
      "target": "agentteams.code_index"
    },
    {
      "source": "agentteams.mcp_servers.recall",
      "target": "agentteams.errors"
    },
    {
      "source": "agentteams.mcp_servers.recall",
      "target": "agentteams.mcp_servers._stdio"
    },
    {
      "source": "agentteams.mcp_servers.recall",
      "target": "agentteams.memory_index"
    },
    {
      "source": "agentteams.mcp_servers.recall",
      "target": "agentteams.memory_index_store"
    },
    {
      "source": "agentteams.memory_index_incremental",
      "target": "agentteams.memory_index"
    },
    {
      "source": "agentteams.memory_index_query_log",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.memory_index_store",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.memory_index_store",
      "target": "agentteams.errors"
    },
    {
      "source": "agentteams.memory_index_surfaces",
      "target": "agentteams._local_db"
    },
    {
      "source": "agentteams.memory_index_surfaces",
      "target": "agentteams.cli.frozen_surfaces"
    },
    {
      "source": "agentteams.memory_index_surfaces",
      "target": "agentteams.confinement"
    },
    {
      "source": "agentteams.memory_index_surfaces",
      "target": "agentteams.fleet"
    },
    {
      "source": "agentteams.memory_index_surfaces",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.memory_index_surfaces",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.memory_index_surfaces",
      "target": "agentteams.memory_index"
    },
    {
      "source": "agentteams.message_bus",
      "target": "agentteams._coord_backend"
    },
    {
      "source": "agentteams.message_bus",
      "target": "agentteams._coord_crypto"
    },
    {
      "source": "agentteams.message_bus",
      "target": "agentteams._coord_memory"
    },
    {
      "source": "agentteams.message_bus",
      "target": "agentteams.auto_governance"
    },
    {
      "source": "agentteams.message_bus",
      "target": "agentteams.coord"
    },
    {
      "source": "agentteams.model_providers",
      "target": "agentteams.model_providers._anthropic"
    },
    {
      "source": "agentteams.model_providers",
      "target": "agentteams.model_providers._common"
    },
    {
      "source": "agentteams.model_providers",
      "target": "agentteams.model_providers._config"
    },
    {
      "source": "agentteams.model_providers",
      "target": "agentteams.model_providers._gemini"
    },
    {
      "source": "agentteams.model_providers",
      "target": "agentteams.model_providers._openai"
    },
    {
      "source": "agentteams.model_providers",
      "target": "agentteams.model_providers._stub"
    },
    {
      "source": "agentteams.model_providers",
      "target": "agentteams.model_providers._transport"
    },
    {
      "source": "agentteams.model_providers",
      "target": "agentteams.model_providers._validate"
    },
    {
      "source": "agentteams.model_providers._anthropic",
      "target": "agentteams.model_providers._common"
    },
    {
      "source": "agentteams.model_providers._anthropic",
      "target": "agentteams.model_providers._config"
    },
    {
      "source": "agentteams.model_providers._anthropic",
      "target": "agentteams.vulnscan.gateway_dialects"
    },
    {
      "source": "agentteams.model_providers._common",
      "target": "agentteams.vulnscan.gateway_dialects"
    },
    {
      "source": "agentteams.model_providers._config",
      "target": "agentteams.model_providers._common"
    },
    {
      "source": "agentteams.model_providers._config",
      "target": "agentteams.model_providers._stub"
    },
    {
      "source": "agentteams.model_providers._gemini",
      "target": "agentteams.model_providers._common"
    },
    {
      "source": "agentteams.model_providers._gemini",
      "target": "agentteams.model_providers._config"
    },
    {
      "source": "agentteams.model_providers._openai",
      "target": "agentteams.model_providers._common"
    },
    {
      "source": "agentteams.model_providers._openai",
      "target": "agentteams.model_providers._config"
    },
    {
      "source": "agentteams.model_providers._stub",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.model_providers._stub",
      "target": "agentteams.model_providers._common"
    },
    {
      "source": "agentteams.model_providers._transport",
      "target": "agentteams.model_providers._common"
    },
    {
      "source": "agentteams.model_providers._transport",
      "target": "agentteams.model_providers._config"
    },
    {
      "source": "agentteams.model_providers._validate",
      "target": "agentteams.model_providers._anthropic"
    },
    {
      "source": "agentteams.model_providers._validate",
      "target": "agentteams.model_providers._common"
    },
    {
      "source": "agentteams.model_providers._validate",
      "target": "agentteams.model_providers._gemini"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams._agent_stub_check"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.canonical"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.cli.os_sandbox_switch"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.cli.sandbox_relaxation_gate"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.cli.write_root_policy"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.control_plane_field"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.control_plane_io"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.frameworks._control_plane_protect"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.frameworks._goose_egress"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.frameworks._sandbox_emit"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.frameworks._write_roots"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.frameworks.claude"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.handoff_sidecar"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.host_features"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.interop"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.interop_grant_check"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.interop_helpers"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.memory_index_surfaces"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.sandbox_projection"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.sync_baseline"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.sync_classifier"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.sync_hub_refresh"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.sync_pin"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.sync_roster"
    },
    {
      "source": "agentteams.multi_sync",
      "target": "agentteams.wasm_config"
    },
    {
      "source": "agentteams.onboard",
      "target": "agentteams._coord_team_discovery"
    },
    {
      "source": "agentteams.onboard",
      "target": "agentteams.cli.coord_provision"
    },
    {
      "source": "agentteams.onboard",
      "target": "agentteams.cli.enable_coord"
    },
    {
      "source": "agentteams.onboard",
      "target": "agentteams.feature_catalog"
    },
    {
      "source": "agentteams.onboard",
      "target": "agentteams.ingest"
    },
    {
      "source": "agentteams.orphan_advisory",
      "target": "agentteams.bridge_subagents_goose"
    },
    {
      "source": "agentteams.orphan_advisory",
      "target": "agentteams.cli.adopt_merge_gate"
    },
    {
      "source": "agentteams.orphan_fences",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.orphan_fences",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.orphan_fences",
      "target": "agentteams.frameworks._agents_md_ownership"
    },
    {
      "source": "agentteams.orphan_fences",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.orphan_fences",
      "target": "agentteams.multi_sync"
    },
    {
      "source": "agentteams.orphan_fences",
      "target": "agentteams.sync_pin"
    },
    {
      "source": "agentteams.output_plan",
      "target": "agentteams.analyze"
    },
    {
      "source": "agentteams.output_plan",
      "target": "agentteams.frameworks.base"
    },
    {
      "source": "agentteams.output_plan",
      "target": "agentteams.frameworks.format_spec"
    },
    {
      "source": "agentteams.output_plan",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.parallel_plan",
      "target": "agentteams.plan_priority"
    },
    {
      "source": "agentteams.parallel_plan",
      "target": "agentteams.plan_steps"
    },
    {
      "source": "agentteams.placeholder_scan",
      "target": "agentteams.render"
    },
    {
      "source": "agentteams.plan_header",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.plan_header",
      "target": "agentteams.plan_paths"
    },
    {
      "source": "agentteams.plan_header",
      "target": "agentteams.sandbox_handoff"
    },
    {
      "source": "agentteams.plan_priority",
      "target": "agentteams.parallel_plan"
    },
    {
      "source": "agentteams.plan_scan",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.plan_scan",
      "target": "agentteams.plan_paths"
    },
    {
      "source": "agentteams.plan_scan",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.plan_steps_todo",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.plan_steps_todo",
      "target": "agentteams.plan_steps"
    },
    {
      "source": "agentteams.project_notes",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.project_notes",
      "target": "agentteams.user_regions"
    },
    {
      "source": "agentteams.project_text_carry",
      "target": "agentteams.fence_baseline"
    },
    {
      "source": "agentteams.project_text_carry",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.project_text_carry",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.project_text_carry",
      "target": "agentteams.hygiene_rules"
    },
    {
      "source": "agentteams.project_text_carry",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.project_text_carry",
      "target": "agentteams.unfenced"
    },
    {
      "source": "agentteams.projection_marker",
      "target": "agentteams"
    },
    {
      "source": "agentteams.projection_marker",
      "target": "agentteams.control_plane_io"
    },
    {
      "source": "agentteams.projection_marker",
      "target": "agentteams.frameworks._sandbox_emit"
    },
    {
      "source": "agentteams.projection_marker",
      "target": "agentteams.signing_switch"
    },
    {
      "source": "agentteams.prompt_roots",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.proposal_policy",
      "target": "agentteams.confinement"
    },
    {
      "source": "agentteams.proposal_policy",
      "target": "agentteams.frameworks._write_roots"
    },
    {
      "source": "agentteams.proposal_run",
      "target": "agentteams.proposal_policy"
    },
    {
      "source": "agentteams.proposal_run",
      "target": "agentteams.proposals"
    },
    {
      "source": "agentteams.proposal_run",
      "target": "agentteams.runner_wasm"
    },
    {
      "source": "agentteams.proposal_runner",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.proposal_runner",
      "target": "agentteams.confinement"
    },
    {
      "source": "agentteams.proposal_runner",
      "target": "agentteams.frameworks.goose_tool_scoping"
    },
    {
      "source": "agentteams.proposal_runner",
      "target": "agentteams.mcp_direct_grants"
    },
    {
      "source": "agentteams.proposal_runner",
      "target": "agentteams.proposal_staging"
    },
    {
      "source": "agentteams.proposal_runner",
      "target": "agentteams.proposals"
    },
    {
      "source": "agentteams.proposal_runner",
      "target": "agentteams.runner_mcp"
    },
    {
      "source": "agentteams.proposal_runner",
      "target": "agentteams.runner_wasm"
    },
    {
      "source": "agentteams.proposal_runner",
      "target": "agentteams.sealed_result"
    },
    {
      "source": "agentteams.proposal_staging",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.proposal_staging",
      "target": "agentteams.mcp_direct_grants"
    },
    {
      "source": "agentteams.proposal_staging",
      "target": "agentteams.proposal_policy"
    },
    {
      "source": "agentteams.proposal_staging",
      "target": "agentteams.proposals"
    },
    {
      "source": "agentteams.proposals",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.proposals",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.proposals",
      "target": "agentteams.confinement"
    },
    {
      "source": "agentteams.proposals",
      "target": "agentteams.frameworks._write_roots"
    },
    {
      "source": "agentteams.proposals",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.proposals",
      "target": "agentteams.proposal_policy"
    },
    {
      "source": "agentteams.proposals",
      "target": "agentteams.proposal_run"
    },
    {
      "source": "agentteams.proposals",
      "target": "agentteams.proposal_staging"
    },
    {
      "source": "agentteams.rank_conformance",
      "target": "agentteams.analyze"
    },
    {
      "source": "agentteams.rank_conformance",
      "target": "agentteams.audit_types"
    },
    {
      "source": "agentteams.rank_conformance",
      "target": "agentteams.capability_map"
    },
    {
      "source": "agentteams.redteam.checks_report",
      "target": "agentteams.redteam.registry"
    },
    {
      "source": "agentteams.redteam.checks_static",
      "target": "agentteams.integrity"
    },
    {
      "source": "agentteams.redteam.checks_static",
      "target": "agentteams.redteam.registry"
    },
    {
      "source": "agentteams.redteam.conformance_report",
      "target": "agentteams.redteam.workflow_spec"
    },
    {
      "source": "agentteams.redteam.corpus",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.redteam.coverage",
      "target": "agentteams.redteam.registry"
    },
    {
      "source": "agentteams.redteam.cycle",
      "target": "agentteams.redteam.checks_report"
    },
    {
      "source": "agentteams.redteam.cycle",
      "target": "agentteams.redteam.kev_correlation"
    },
    {
      "source": "agentteams.redteam.cycle",
      "target": "agentteams.redteam.realcopy"
    },
    {
      "source": "agentteams.redteam.cycle",
      "target": "agentteams.redteam.registry"
    },
    {
      "source": "agentteams.redteam.cycle",
      "target": "agentteams.redteam.report"
    },
    {
      "source": "agentteams.redteam.cycle",
      "target": "agentteams.redteam.runner"
    },
    {
      "source": "agentteams.redteam.cycle",
      "target": "agentteams.redteam.selfaudit"
    },
    {
      "source": "agentteams.redteam.findings_ledger",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.redteam.freshness",
      "target": "agentteams.research.search"
    },
    {
      "source": "agentteams.redteam.instantiate",
      "target": "agentteams.bridge_sources"
    },
    {
      "source": "agentteams.redteam.instantiate",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.redteam.realcopy",
      "target": "agentteams.fleet"
    },
    {
      "source": "agentteams.redteam.report",
      "target": "agentteams.redteam.registry"
    },
    {
      "source": "agentteams.redteam.report",
      "target": "agentteams.redteam.runner"
    },
    {
      "source": "agentteams.redteam.report",
      "target": "agentteams.redteam.selfaudit"
    },
    {
      "source": "agentteams.redteam.runner",
      "target": "agentteams.integrity"
    },
    {
      "source": "agentteams.redteam.runner",
      "target": "agentteams.redteam.corpus"
    },
    {
      "source": "agentteams.redteam.runner",
      "target": "agentteams.redteam.registry"
    },
    {
      "source": "agentteams.redteam.selfaudit",
      "target": "agentteams.redteam.checks_report"
    },
    {
      "source": "agentteams.redteam.selfaudit",
      "target": "agentteams.redteam.checks_static"
    },
    {
      "source": "agentteams.redteam.selfaudit",
      "target": "agentteams.redteam.registry"
    },
    {
      "source": "agentteams.redteam.stage_markers",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.redteam.sweep",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.redteam.workflow_score",
      "target": "agentteams.redteam.stage_markers"
    },
    {
      "source": "agentteams.redteam.workflow_score",
      "target": "agentteams.redteam.workflow_spec"
    },
    {
      "source": "agentteams.redteam.workflow_score",
      "target": "agentteams.redteam.workflow_trace"
    },
    {
      "source": "agentteams.redteam.workflow_spec",
      "target": "agentteams.unfenced"
    },
    {
      "source": "agentteams.redteam.workflow_trace",
      "target": "agentteams.plan_paths"
    },
    {
      "source": "agentteams.redteam.workflow_trace",
      "target": "agentteams.sandbox_handoff"
    },
    {
      "source": "agentteams.ref_branch",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.release_required_checks",
      "target": "agentteams.branch_model"
    },
    {
      "source": "agentteams.render",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.render",
      "target": "agentteams.manifest_format"
    },
    {
      "source": "agentteams.render",
      "target": "agentteams.plan_paths"
    },
    {
      "source": "agentteams.render",
      "target": "agentteams.tool_version_source"
    },
    {
      "source": "agentteams.research",
      "target": "agentteams.research.backends"
    },
    {
      "source": "agentteams.research",
      "target": "agentteams.research.briefing"
    },
    {
      "source": "agentteams.research",
      "target": "agentteams.research.news"
    },
    {
      "source": "agentteams.research",
      "target": "agentteams.research.reputable"
    },
    {
      "source": "agentteams.research",
      "target": "agentteams.research.scholarly"
    },
    {
      "source": "agentteams.research",
      "target": "agentteams.research.screen"
    },
    {
      "source": "agentteams.research",
      "target": "agentteams.research.search"
    },
    {
      "source": "agentteams.research",
      "target": "agentteams.research.verify"
    },
    {
      "source": "agentteams.research.__main__",
      "target": "agentteams.research.browser"
    },
    {
      "source": "agentteams.research.__main__",
      "target": "agentteams.research.scholarly"
    },
    {
      "source": "agentteams.research.__main__",
      "target": "agentteams.research.search"
    },
    {
      "source": "agentteams.research.briefing",
      "target": "agentteams.memory_index"
    },
    {
      "source": "agentteams.research.briefing",
      "target": "agentteams.research.news"
    },
    {
      "source": "agentteams.research.briefing",
      "target": "agentteams.research.reputable"
    },
    {
      "source": "agentteams.research.briefing",
      "target": "agentteams.research.scholarly"
    },
    {
      "source": "agentteams.research.briefing",
      "target": "agentteams.research.screen"
    },
    {
      "source": "agentteams.research.briefing",
      "target": "agentteams.research.search"
    },
    {
      "source": "agentteams.research.briefing",
      "target": "agentteams.research.verify"
    },
    {
      "source": "agentteams.research.browser",
      "target": "agentteams.research.search"
    },
    {
      "source": "agentteams.research.cache",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.research.news",
      "target": "agentteams.research.reputable"
    },
    {
      "source": "agentteams.research.news",
      "target": "agentteams.research.search"
    },
    {
      "source": "agentteams.research.reputable",
      "target": "agentteams.research.search"
    },
    {
      "source": "agentteams.research.scholarly",
      "target": "agentteams.research.cache"
    },
    {
      "source": "agentteams.research.screen",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.research.search",
      "target": "agentteams.research.backends"
    },
    {
      "source": "agentteams.research.search",
      "target": "agentteams.research.cache"
    },
    {
      "source": "agentteams.research.verify",
      "target": "agentteams.memory_index"
    },
    {
      "source": "agentteams.rules_projection",
      "target": "agentteams._agents_md_reference_projection"
    },
    {
      "source": "agentteams.rules_projection",
      "target": "agentteams.cli.frozen_surfaces"
    },
    {
      "source": "agentteams.rules_projection",
      "target": "agentteams.user_regions"
    },
    {
      "source": "agentteams.runner_mcp",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.runner_wasm",
      "target": "agentteams._sandbox_profiles"
    },
    {
      "source": "agentteams.runner_wasm",
      "target": "agentteams.cli.sandbox_effects"
    },
    {
      "source": "agentteams.runner_wasm",
      "target": "agentteams.cli.sandbox_relaxation_gate"
    },
    {
      "source": "agentteams.runner_wasm",
      "target": "agentteams.confinement"
    },
    {
      "source": "agentteams.runner_wasm",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.runner_wasm",
      "target": "agentteams.proposal_policy"
    },
    {
      "source": "agentteams.runner_wasm",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.runner_wasm",
      "target": "agentteams.wasm_config"
    },
    {
      "source": "agentteams.runner_wasm",
      "target": "agentteams.wasm_exec"
    },
    {
      "source": "agentteams.runner_wasm",
      "target": "agentteams.wasm_guests"
    },
    {
      "source": "agentteams.runner_wasm",
      "target": "agentteams.wasm_runtime"
    },
    {
      "source": "agentteams.sandbox_handoff",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.sandbox_handoff",
      "target": "agentteams.cli.governance_targets"
    },
    {
      "source": "agentteams.sandbox_handoff",
      "target": "agentteams.operator_script_check"
    },
    {
      "source": "agentteams.sandbox_handoff",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.sandbox_handoff",
      "target": "agentteams.slugs"
    },
    {
      "source": "agentteams.sandbox_projection",
      "target": "agentteams"
    },
    {
      "source": "agentteams.sandbox_projection",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.sandbox_projection",
      "target": "agentteams.frameworks._sandbox_emit"
    },
    {
      "source": "agentteams.sandbox_projection",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.sandbox_projection",
      "target": "agentteams.wasm_config"
    },
    {
      "source": "agentteams.sandbox_state",
      "target": "agentteams._sandbox_profiles"
    },
    {
      "source": "agentteams.sandbox_state",
      "target": "agentteams.codex_mcp_emit"
    },
    {
      "source": "agentteams.sandbox_state",
      "target": "agentteams.frameworks._write_roots"
    },
    {
      "source": "agentteams.sandbox_state",
      "target": "agentteams.gate_policy"
    },
    {
      "source": "agentteams.sandbox_state",
      "target": "agentteams.sandbox_tokens"
    },
    {
      "source": "agentteams.sandbox_state",
      "target": "agentteams.signing_switch"
    },
    {
      "source": "agentteams.sandbox_state",
      "target": "agentteams.slugs"
    },
    {
      "source": "agentteams.sandbox_state",
      "target": "agentteams.wasm_config"
    },
    {
      "source": "agentteams.sandbox_state",
      "target": "agentteams.wasm_exec"
    },
    {
      "source": "agentteams.sandbox_tokens",
      "target": "agentteams.slugs"
    },
    {
      "source": "agentteams.scan",
      "target": "agentteams._scan_public_hashes"
    },
    {
      "source": "agentteams.scan",
      "target": "agentteams.scan_operational"
    },
    {
      "source": "agentteams.schedule_emit",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.script_census",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.script_census",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.script_census",
      "target": "agentteams.ingest"
    },
    {
      "source": "agentteams.script_census",
      "target": "agentteams.script_census_check"
    },
    {
      "source": "agentteams.script_census",
      "target": "agentteams.script_census_rules"
    },
    {
      "source": "agentteams.script_census_check",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.script_census_check",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.script_census_check",
      "target": "agentteams.script_census"
    },
    {
      "source": "agentteams.script_census_check",
      "target": "agentteams.script_census_rules"
    },
    {
      "source": "agentteams.script_census_rules",
      "target": "agentteams.api_impact"
    },
    {
      "source": "agentteams.script_census_rules",
      "target": "agentteams.handoff_payloads"
    },
    {
      "source": "agentteams.script_census_rules",
      "target": "agentteams.script_census"
    },
    {
      "source": "agentteams.security_refs",
      "target": "agentteams._ssl_context"
    },
    {
      "source": "agentteams.security_refs",
      "target": "agentteams.cli.schema_cache"
    },
    {
      "source": "agentteams.security_refs",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.security_refs",
      "target": "agentteams.security_feed_render"
    },
    {
      "source": "agentteams.security_refs",
      "target": "agentteams.security_refs_data"
    },
    {
      "source": "agentteams.session_scan",
      "target": "agentteams.plan_paths"
    },
    {
      "source": "agentteams.session_scan",
      "target": "agentteams.plan_steps"
    },
    {
      "source": "agentteams.shrink_allow",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.signing_switch",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.signing_switch",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.signing_switch",
      "target": "agentteams.drift"
    },
    {
      "source": "agentteams.signing_switch",
      "target": "agentteams.frameworks._sandbox_emit"
    },
    {
      "source": "agentteams.signing_switch",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.source_provenance",
      "target": "agentteams"
    },
    {
      "source": "agentteams.source_provenance",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.stale_detector",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.stale_detector",
      "target": "agentteams.bridge"
    },
    {
      "source": "agentteams.stale_detector",
      "target": "agentteams.drift"
    },
    {
      "source": "agentteams.stale_detector",
      "target": "agentteams.fleet"
    },
    {
      "source": "agentteams.stale_detector",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.stale_detector",
      "target": "agentteams.knowledge_refresh"
    },
    {
      "source": "agentteams.stale_detector",
      "target": "agentteams.multi_sync"
    },
    {
      "source": "agentteams.stale_detector",
      "target": "agentteams.sync_pin"
    },
    {
      "source": "agentteams.stale_remediate",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.stale_remediate",
      "target": "agentteams.cli.commands"
    },
    {
      "source": "agentteams.stale_remediate",
      "target": "agentteams.fleet"
    },
    {
      "source": "agentteams.stale_remediate",
      "target": "agentteams.stale_detector"
    },
    {
      "source": "agentteams.stale_surface_paths",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.stale_surface_paths",
      "target": "agentteams.unfenced"
    },
    {
      "source": "agentteams.stale_surface_paths",
      "target": "agentteams.user_regions"
    },
    {
      "source": "agentteams.surface_matrix",
      "target": "agentteams.confinement"
    },
    {
      "source": "agentteams.surface_matrix",
      "target": "agentteams.user_regions"
    },
    {
      "source": "agentteams.sync_baseline",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.sync_classifier",
      "target": "agentteams.front_matter_merge"
    },
    {
      "source": "agentteams.sync_hub_refresh",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.sync_hub_refresh",
      "target": "agentteams.canonical"
    },
    {
      "source": "agentteams.sync_hub_refresh",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.sync_hub_refresh",
      "target": "agentteams.frameworks._agents_md_slim"
    },
    {
      "source": "agentteams.sync_hub_refresh",
      "target": "agentteams.frameworks.registry"
    },
    {
      "source": "agentteams.sync_hub_refresh",
      "target": "agentteams.interop"
    },
    {
      "source": "agentteams.sync_hub_refresh",
      "target": "agentteams.interop_helpers"
    },
    {
      "source": "agentteams.sync_hub_refresh",
      "target": "agentteams.sync_pin"
    },
    {
      "source": "agentteams.sync_pin",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.sync_roster",
      "target": "agentteams.backup"
    },
    {
      "source": "agentteams.sync_roster",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.team_package",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.team_package",
      "target": "agentteams.bridge"
    },
    {
      "source": "agentteams.team_package",
      "target": "agentteams.canonical"
    },
    {
      "source": "agentteams.team_package",
      "target": "agentteams.interop"
    },
    {
      "source": "agentteams.template_pins",
      "target": "agentteams.errors"
    },
    {
      "source": "agentteams.template_pins",
      "target": "agentteams.render"
    },
    {
      "source": "agentteams.term_governance",
      "target": "agentteams._term_text"
    },
    {
      "source": "agentteams.term_governance",
      "target": "agentteams.term_index"
    },
    {
      "source": "agentteams.term_governance",
      "target": "agentteams.unfenced"
    },
    {
      "source": "agentteams.term_index",
      "target": "agentteams._term_text"
    },
    {
      "source": "agentteams.unfenced",
      "target": "agentteams.front_matter_merge"
    },
    {
      "source": "agentteams.update_lock",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.update_lock",
      "target": "agentteams.cli.parser"
    },
    {
      "source": "agentteams.update_lock",
      "target": "agentteams.gitdirs"
    },
    {
      "source": "agentteams.user_regions",
      "target": "agentteams.project_notes"
    },
    {
      "source": "agentteams.user_verify_keys",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.user_verify_keys",
      "target": "agentteams.carveouts"
    },
    {
      "source": "agentteams.user_verify_keys",
      "target": "agentteams.cli.clearance_binding"
    },
    {
      "source": "agentteams.user_verify_keys",
      "target": "agentteams.cli.key_retirement"
    },
    {
      "source": "agentteams.user_verify_keys",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.user_verify_keys",
      "target": "agentteams.mcp_direct_grants"
    },
    {
      "source": "agentteams.vscode_tasks",
      "target": "agentteams._makefile_screen"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.agent_run"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.daily"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.docker_readiness"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.engine"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.executor"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.fix"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.grant"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.handoff"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.host_change"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.infra_retry"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.kev"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.known_cli"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.operator_cli"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.ops"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.project_cli"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.remediation_report"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.review"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.scan_mirror"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.schedule"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.tools_image"
    },
    {
      "source": "agentteams.vulnscan.__main__",
      "target": "agentteams.vulnscan.verify"
    },
    {
      "source": "agentteams.vulnscan._http",
      "target": "agentteams._ssl_context"
    },
    {
      "source": "agentteams.vulnscan.actions",
      "target": "agentteams.vulnscan.manifests"
    },
    {
      "source": "agentteams.vulnscan.actions",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.agent_drivers",
      "target": "agentteams.vulnscan.agent_driver_base"
    },
    {
      "source": "agentteams.vulnscan.agent_drivers",
      "target": "agentteams.vulnscan.agent_drivers_codex"
    },
    {
      "source": "agentteams.vulnscan.agent_drivers",
      "target": "agentteams.vulnscan.agent_drivers_copilot"
    },
    {
      "source": "agentteams.vulnscan.agent_drivers",
      "target": "agentteams.vulnscan.agent_recipe"
    },
    {
      "source": "agentteams.vulnscan.agent_drivers",
      "target": "agentteams.vulnscan.agent_upstreams"
    },
    {
      "source": "agentteams.vulnscan.agent_drivers",
      "target": "agentteams.vulnscan.gateway_dialects"
    },
    {
      "source": "agentteams.vulnscan.agent_drivers",
      "target": "agentteams.vulnscan.selftest_probe"
    },
    {
      "source": "agentteams.vulnscan.agent_drivers_codex",
      "target": "agentteams.vulnscan.agent_driver_base"
    },
    {
      "source": "agentteams.vulnscan.agent_drivers_codex",
      "target": "agentteams.vulnscan.mcp"
    },
    {
      "source": "agentteams.vulnscan.agent_drivers_copilot",
      "target": "agentteams.vulnscan.agent_driver_base"
    },
    {
      "source": "agentteams.vulnscan.agent_drivers_copilot",
      "target": "agentteams.vulnscan.agent_recipe"
    },
    {
      "source": "agentteams.vulnscan.agent_drivers_copilot",
      "target": "agentteams.vulnscan.agent_upstreams"
    },
    {
      "source": "agentteams.vulnscan.agent_drivers_copilot",
      "target": "agentteams.vulnscan.mcp"
    },
    {
      "source": "agentteams.vulnscan.agent_recipe",
      "target": "agentteams.frameworks.goose_recipe_emit"
    },
    {
      "source": "agentteams.vulnscan.agent_recipe",
      "target": "agentteams.vulnscan.agent_driver_base"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.agent_drivers"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.agent_recipe"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.agent_settings"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.agent_upstreams"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.docker_mode"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.docker_readiness"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.executor"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.executor_guard"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.executor_serve"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.gateway_context"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.ledger"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.notes"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.notify"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.npm_ops"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.report_store"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.run_records"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.selftest_probe"
    },
    {
      "source": "agentteams.vulnscan.agent_run",
      "target": "agentteams.vulnscan.team_dir"
    },
    {
      "source": "agentteams.vulnscan.agent_settings",
      "target": "agentteams.vulnscan.agent_drivers"
    },
    {
      "source": "agentteams.vulnscan.agent_settings",
      "target": "agentteams.vulnscan.debrief"
    },
    {
      "source": "agentteams.vulnscan.agent_settings",
      "target": "agentteams.vulnscan.gateway_context"
    },
    {
      "source": "agentteams.vulnscan.agent_upstreams",
      "target": "agentteams.vulnscan.gateway_dialects"
    },
    {
      "source": "agentteams.vulnscan.cargo_fix",
      "target": "agentteams.vulnscan._http"
    },
    {
      "source": "agentteams.vulnscan.cargo_fix",
      "target": "agentteams.vulnscan.executor_env"
    },
    {
      "source": "agentteams.vulnscan.cargo_fix",
      "target": "agentteams.vulnscan.fix"
    },
    {
      "source": "agentteams.vulnscan.cargo_fix",
      "target": "agentteams.vulnscan.manifests"
    },
    {
      "source": "agentteams.vulnscan.cargo_fix",
      "target": "agentteams.vulnscan.npm_ops"
    },
    {
      "source": "agentteams.vulnscan.cargo_fix",
      "target": "agentteams.vulnscan.osv"
    },
    {
      "source": "agentteams.vulnscan.cargo_fix",
      "target": "agentteams.vulnscan.project_policy"
    },
    {
      "source": "agentteams.vulnscan.cargo_fix",
      "target": "agentteams.vulnscan.subproc_confine"
    },
    {
      "source": "agentteams.vulnscan.cargo_fix",
      "target": "agentteams.vulnscan.versions"
    },
    {
      "source": "agentteams.vulnscan.cargo_fix",
      "target": "agentteams.vulnscan.writer_prs"
    },
    {
      "source": "agentteams.vulnscan.checkout_freshness",
      "target": "agentteams.vulnscan.daily"
    },
    {
      "source": "agentteams.vulnscan.checkout_freshness",
      "target": "agentteams.vulnscan.manifests"
    },
    {
      "source": "agentteams.vulnscan.checkout_freshness",
      "target": "agentteams.vulnscan.publish"
    },
    {
      "source": "agentteams.vulnscan.checkout_freshness",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.coverage",
      "target": "agentteams.vulnscan.grant"
    },
    {
      "source": "agentteams.vulnscan.coverage",
      "target": "agentteams.vulnscan.manifests"
    },
    {
      "source": "agentteams.vulnscan.coverage",
      "target": "agentteams.vulnscan.project_policy"
    },
    {
      "source": "agentteams.vulnscan.coverage",
      "target": "agentteams.vulnscan.registry"
    },
    {
      "source": "agentteams.vulnscan.coverage",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.agent_run"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.checkout_freshness"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.coverage"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.docker_readiness"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.effectiveness"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.engine"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.executor"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.fix"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.handoff"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.infra_retry"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.kev"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.known_report"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.manifests"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.merge_digest"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.notify"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.osv"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.publish"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.registry"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.remediation_status"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.repo_alias"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.report_store"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.review"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.scan_mirror"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.server_fixplan"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.subproc_confine"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.subproc_confine_ssh"
    },
    {
      "source": "agentteams.vulnscan.daily",
      "target": "agentteams.vulnscan.worktree_fixes"
    },
    {
      "source": "agentteams.vulnscan.debrief",
      "target": "agentteams.vulnscan.agent_drivers"
    },
    {
      "source": "agentteams.vulnscan.debrief",
      "target": "agentteams.vulnscan.agent_run"
    },
    {
      "source": "agentteams.vulnscan.debrief",
      "target": "agentteams.vulnscan.agent_upstreams"
    },
    {
      "source": "agentteams.vulnscan.debrief",
      "target": "agentteams.vulnscan.docker_mode"
    },
    {
      "source": "agentteams.vulnscan.debrief",
      "target": "agentteams.vulnscan.executor"
    },
    {
      "source": "agentteams.vulnscan.debrief",
      "target": "agentteams.vulnscan.gateway_context"
    },
    {
      "source": "agentteams.vulnscan.debrief",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.distro_verdict",
      "target": "agentteams.vulnscan._http"
    },
    {
      "source": "agentteams.vulnscan.distro_verdict",
      "target": "agentteams.vulnscan.osv"
    },
    {
      "source": "agentteams.vulnscan.distro_verdict",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.distro_verdict",
      "target": "agentteams.vulnscan.versions"
    },
    {
      "source": "agentteams.vulnscan.docker_readiness",
      "target": "agentteams.vulnscan.agent_run"
    },
    {
      "source": "agentteams.vulnscan.docker_readiness",
      "target": "agentteams.vulnscan.daily"
    },
    {
      "source": "agentteams.vulnscan.docker_readiness",
      "target": "agentteams.vulnscan.grant"
    },
    {
      "source": "agentteams.vulnscan.docker_readiness",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.docker_readiness",
      "target": "agentteams.vulnscan.subproc_confine"
    },
    {
      "source": "agentteams.vulnscan.docker_readiness",
      "target": "agentteams.vulnscan.tools_image"
    },
    {
      "source": "agentteams.vulnscan.effectiveness",
      "target": "agentteams.vulnscan.engine"
    },
    {
      "source": "agentteams.vulnscan.effectiveness",
      "target": "agentteams.vulnscan.executor"
    },
    {
      "source": "agentteams.vulnscan.effectiveness",
      "target": "agentteams.vulnscan.ledger"
    },
    {
      "source": "agentteams.vulnscan.effectiveness",
      "target": "agentteams.vulnscan.merge_digest"
    },
    {
      "source": "agentteams.vulnscan.effectiveness",
      "target": "agentteams.vulnscan.notify"
    },
    {
      "source": "agentteams.vulnscan.effectiveness",
      "target": "agentteams.vulnscan.ops"
    },
    {
      "source": "agentteams.vulnscan.effectiveness",
      "target": "agentteams.vulnscan.osv"
    },
    {
      "source": "agentteams.vulnscan.effectiveness",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.effectiveness",
      "target": "agentteams.vulnscan.publish"
    },
    {
      "source": "agentteams.vulnscan.effectiveness",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.effectiveness",
      "target": "agentteams.vulnscan.retry_guard"
    },
    {
      "source": "agentteams.vulnscan.engine",
      "target": "agentteams.vulnscan._http"
    },
    {
      "source": "agentteams.vulnscan.engine",
      "target": "agentteams.vulnscan.actions"
    },
    {
      "source": "agentteams.vulnscan.engine",
      "target": "agentteams.vulnscan.distro_verdict"
    },
    {
      "source": "agentteams.vulnscan.engine",
      "target": "agentteams.vulnscan.images"
    },
    {
      "source": "agentteams.vulnscan.engine",
      "target": "agentteams.vulnscan.manifests"
    },
    {
      "source": "agentteams.vulnscan.engine",
      "target": "agentteams.vulnscan.offnpm_sources"
    },
    {
      "source": "agentteams.vulnscan.engine",
      "target": "agentteams.vulnscan.osv"
    },
    {
      "source": "agentteams.vulnscan.engine",
      "target": "agentteams.vulnscan.private_sources"
    },
    {
      "source": "agentteams.vulnscan.engine",
      "target": "agentteams.vulnscan.project_policy"
    },
    {
      "source": "agentteams.vulnscan.engine",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.engine",
      "target": "agentteams.vulnscan.runtimes"
    },
    {
      "source": "agentteams.vulnscan.engine",
      "target": "agentteams.vulnscan.specifiers"
    },
    {
      "source": "agentteams.vulnscan.engine",
      "target": "agentteams.vulnscan.versions"
    },
    {
      "source": "agentteams.vulnscan.escalations",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.vulnscan.escalations",
      "target": "agentteams.vulnscan.grant"
    },
    {
      "source": "agentteams.vulnscan.escalations",
      "target": "agentteams.vulnscan.ledger"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.cargo_fix"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.engine"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.escalations"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.executor_env"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.executor_guard"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.executor_pr"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.executor_serve"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.executor_supersede"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.fix"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.grant"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.grant_v2"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.handoff"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.handoff_lapse"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.image_fix"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.ledger"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.manifests"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.notify"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.npm_major"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.open_prs"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.ops"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.repo_alias"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.report_store"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.retry_guard"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.runtime_patch"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.server_apply"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.subproc_confine"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.subproc_confine_ssh"
    },
    {
      "source": "agentteams.vulnscan.executor",
      "target": "agentteams.vulnscan.writer_prs"
    },
    {
      "source": "agentteams.vulnscan.executor_env",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.executor_guard",
      "target": "agentteams"
    },
    {
      "source": "agentteams.vulnscan.executor_guard",
      "target": "agentteams.branch_model"
    },
    {
      "source": "agentteams.vulnscan.executor_guard",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.vulnscan.executor_guard",
      "target": "agentteams.vulnscan.executor"
    },
    {
      "source": "agentteams.vulnscan.executor_guard",
      "target": "agentteams.vulnscan.grant"
    },
    {
      "source": "agentteams.vulnscan.executor_guard",
      "target": "agentteams.vulnscan.ledger"
    },
    {
      "source": "agentteams.vulnscan.executor_guard",
      "target": "agentteams.vulnscan.manifests"
    },
    {
      "source": "agentteams.vulnscan.executor_guard",
      "target": "agentteams.vulnscan.mcp"
    },
    {
      "source": "agentteams.vulnscan.executor_guard",
      "target": "agentteams.vulnscan.npm_major"
    },
    {
      "source": "agentteams.vulnscan.executor_guard",
      "target": "agentteams.vulnscan.npm_ops"
    },
    {
      "source": "agentteams.vulnscan.executor_guard",
      "target": "agentteams.vulnscan.ops"
    },
    {
      "source": "agentteams.vulnscan.executor_guard",
      "target": "agentteams.vulnscan.project_policy"
    },
    {
      "source": "agentteams.vulnscan.executor_guard",
      "target": "agentteams.vulnscan.publish"
    },
    {
      "source": "agentteams.vulnscan.executor_guard",
      "target": "agentteams.vulnscan.registry"
    },
    {
      "source": "agentteams.vulnscan.executor_guard",
      "target": "agentteams.vulnscan.repo_alias"
    },
    {
      "source": "agentteams.vulnscan.executor_guard",
      "target": "agentteams.vulnscan.retry_guard"
    },
    {
      "source": "agentteams.vulnscan.executor_pr",
      "target": "agentteams.vulnscan.executor_env"
    },
    {
      "source": "agentteams.vulnscan.executor_pr",
      "target": "agentteams.vulnscan.publish"
    },
    {
      "source": "agentteams.vulnscan.executor_serve",
      "target": "agentteams.vulnscan.docker_readiness"
    },
    {
      "source": "agentteams.vulnscan.executor_serve",
      "target": "agentteams.vulnscan.escalations"
    },
    {
      "source": "agentteams.vulnscan.executor_serve",
      "target": "agentteams.vulnscan.executor"
    },
    {
      "source": "agentteams.vulnscan.executor_serve",
      "target": "agentteams.vulnscan.grant"
    },
    {
      "source": "agentteams.vulnscan.executor_serve",
      "target": "agentteams.vulnscan.grant_v2"
    },
    {
      "source": "agentteams.vulnscan.executor_serve",
      "target": "agentteams.vulnscan.ledger"
    },
    {
      "source": "agentteams.vulnscan.executor_serve",
      "target": "agentteams.vulnscan.notify"
    },
    {
      "source": "agentteams.vulnscan.executor_serve",
      "target": "agentteams.vulnscan.ops"
    },
    {
      "source": "agentteams.vulnscan.executor_serve",
      "target": "agentteams.vulnscan.retry_guard"
    },
    {
      "source": "agentteams.vulnscan.executor_serve",
      "target": "agentteams.vulnscan.subproc_confine"
    },
    {
      "source": "agentteams.vulnscan.executor_supersede",
      "target": "agentteams.vulnscan.executor"
    },
    {
      "source": "agentteams.vulnscan.executor_supersede",
      "target": "agentteams.vulnscan.ledger"
    },
    {
      "source": "agentteams.vulnscan.executor_supersede",
      "target": "agentteams.vulnscan.ops"
    },
    {
      "source": "agentteams.vulnscan.executor_supersede",
      "target": "agentteams.vulnscan.publish"
    },
    {
      "source": "agentteams.vulnscan.fix",
      "target": "agentteams.vulnscan._http"
    },
    {
      "source": "agentteams.vulnscan.fix",
      "target": "agentteams.vulnscan.cargo_fix"
    },
    {
      "source": "agentteams.vulnscan.fix",
      "target": "agentteams.vulnscan.executor"
    },
    {
      "source": "agentteams.vulnscan.fix",
      "target": "agentteams.vulnscan.executor_env"
    },
    {
      "source": "agentteams.vulnscan.fix",
      "target": "agentteams.vulnscan.image_fix"
    },
    {
      "source": "agentteams.vulnscan.fix",
      "target": "agentteams.vulnscan.images"
    },
    {
      "source": "agentteams.vulnscan.fix",
      "target": "agentteams.vulnscan.lockfiles"
    },
    {
      "source": "agentteams.vulnscan.fix",
      "target": "agentteams.vulnscan.manifests"
    },
    {
      "source": "agentteams.vulnscan.fix",
      "target": "agentteams.vulnscan.npm_groups"
    },
    {
      "source": "agentteams.vulnscan.fix",
      "target": "agentteams.vulnscan.npm_kept"
    },
    {
      "source": "agentteams.vulnscan.fix",
      "target": "agentteams.vulnscan.npm_major"
    },
    {
      "source": "agentteams.vulnscan.fix",
      "target": "agentteams.vulnscan.npm_ops"
    },
    {
      "source": "agentteams.vulnscan.fix",
      "target": "agentteams.vulnscan.osv"
    },
    {
      "source": "agentteams.vulnscan.fix",
      "target": "agentteams.vulnscan.private_sources"
    },
    {
      "source": "agentteams.vulnscan.fix",
      "target": "agentteams.vulnscan.project_policy"
    },
    {
      "source": "agentteams.vulnscan.fix",
      "target": "agentteams.vulnscan.subproc_confine"
    },
    {
      "source": "agentteams.vulnscan.fix",
      "target": "agentteams.vulnscan.versions"
    },
    {
      "source": "agentteams.vulnscan.fix",
      "target": "agentteams.vulnscan.writer_prs"
    },
    {
      "source": "agentteams.vulnscan.gateway",
      "target": "agentteams.vulnscan.gateway_dialects"
    },
    {
      "source": "agentteams.vulnscan.gateway",
      "target": "agentteams.vulnscan.gateway_dlp"
    },
    {
      "source": "agentteams.vulnscan.gateway",
      "target": "agentteams.vulnscan.gateway_peer"
    },
    {
      "source": "agentteams.vulnscan.gateway_context",
      "target": "agentteams.vulnscan.agent_upstreams"
    },
    {
      "source": "agentteams.vulnscan.gateway_context",
      "target": "agentteams.vulnscan.gateway_dlp"
    },
    {
      "source": "agentteams.vulnscan.gateway_context",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.gateway_context",
      "target": "agentteams.vulnscan.project_policy"
    },
    {
      "source": "agentteams.vulnscan.gateway_context",
      "target": "agentteams.vulnscan.registry"
    },
    {
      "source": "agentteams.vulnscan.gateway_context",
      "target": "agentteams.vulnscan.subproc_confine"
    },
    {
      "source": "agentteams.vulnscan.gateway_context",
      "target": "agentteams.vulnscan.subproc_confine_ssh"
    },
    {
      "source": "agentteams.vulnscan.gateway_dlp",
      "target": "agentteams.vulnscan.gateway_dialects"
    },
    {
      "source": "agentteams.vulnscan.grant",
      "target": "agentteams.cli.operator_signing"
    },
    {
      "source": "agentteams.vulnscan.grant",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.vulnscan.grant",
      "target": "agentteams.user_verify_keys"
    },
    {
      "source": "agentteams.vulnscan.grant",
      "target": "agentteams.vulnscan.daily"
    },
    {
      "source": "agentteams.vulnscan.grant",
      "target": "agentteams.vulnscan.executor_guard"
    },
    {
      "source": "agentteams.vulnscan.grant",
      "target": "agentteams.vulnscan.grant_v2"
    },
    {
      "source": "agentteams.vulnscan.grant",
      "target": "agentteams.vulnscan.ops"
    },
    {
      "source": "agentteams.vulnscan.grant",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.grant",
      "target": "agentteams.vulnscan.registry"
    },
    {
      "source": "agentteams.vulnscan.grant_v2",
      "target": "agentteams.vulnscan.host_plan"
    },
    {
      "source": "agentteams.vulnscan.handoff",
      "target": "agentteams.cli.management_directives"
    },
    {
      "source": "agentteams.vulnscan.handoff",
      "target": "agentteams.launcher_lineage"
    },
    {
      "source": "agentteams.vulnscan.handoff",
      "target": "agentteams.vulnscan.executor"
    },
    {
      "source": "agentteams.vulnscan.handoff",
      "target": "agentteams.vulnscan.handoff_lapse"
    },
    {
      "source": "agentteams.vulnscan.handoff",
      "target": "agentteams.vulnscan.handoff_stale"
    },
    {
      "source": "agentteams.vulnscan.handoff",
      "target": "agentteams.vulnscan.ledger"
    },
    {
      "source": "agentteams.vulnscan.handoff",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.handoff",
      "target": "agentteams.vulnscan.project_policy"
    },
    {
      "source": "agentteams.vulnscan.handoff_lapse",
      "target": "agentteams.vulnscan.executor"
    },
    {
      "source": "agentteams.vulnscan.handoff_lapse",
      "target": "agentteams.vulnscan.executor_env"
    },
    {
      "source": "agentteams.vulnscan.handoff_lapse",
      "target": "agentteams.vulnscan.handoff"
    },
    {
      "source": "agentteams.vulnscan.handoff_lapse",
      "target": "agentteams.vulnscan.ledger"
    },
    {
      "source": "agentteams.vulnscan.handoff_lapse",
      "target": "agentteams.vulnscan.open_prs"
    },
    {
      "source": "agentteams.vulnscan.handoff_lapse",
      "target": "agentteams.vulnscan.retry_guard"
    },
    {
      "source": "agentteams.vulnscan.handoff_stale",
      "target": "agentteams.vulnscan.handoff"
    },
    {
      "source": "agentteams.vulnscan.handoff_stale",
      "target": "agentteams.vulnscan.ledger"
    },
    {
      "source": "agentteams.vulnscan.host_change",
      "target": "agentteams.vulnscan.executor_env"
    },
    {
      "source": "agentteams.vulnscan.host_change",
      "target": "agentteams.vulnscan.host_plan"
    },
    {
      "source": "agentteams.vulnscan.host_change",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.host_change",
      "target": "agentteams.vulnscan.runtime_patch"
    },
    {
      "source": "agentteams.vulnscan.host_change",
      "target": "agentteams.vulnscan.server_apply"
    },
    {
      "source": "agentteams.vulnscan.host_change",
      "target": "agentteams.vulnscan.subproc_confine"
    },
    {
      "source": "agentteams.vulnscan.image_fix",
      "target": "agentteams.vulnscan.fix"
    },
    {
      "source": "agentteams.vulnscan.image_fix",
      "target": "agentteams.vulnscan.images"
    },
    {
      "source": "agentteams.vulnscan.image_fix",
      "target": "agentteams.vulnscan.manifests"
    },
    {
      "source": "agentteams.vulnscan.image_fix",
      "target": "agentteams.vulnscan.npm_ops"
    },
    {
      "source": "agentteams.vulnscan.image_fix",
      "target": "agentteams.vulnscan.open_prs"
    },
    {
      "source": "agentteams.vulnscan.image_fix",
      "target": "agentteams.vulnscan.project_policy"
    },
    {
      "source": "agentteams.vulnscan.image_fix",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.image_fix",
      "target": "agentteams.vulnscan.retry_guard"
    },
    {
      "source": "agentteams.vulnscan.image_fix",
      "target": "agentteams.vulnscan.runtimes"
    },
    {
      "source": "agentteams.vulnscan.image_fix",
      "target": "agentteams.vulnscan.versions"
    },
    {
      "source": "agentteams.vulnscan.images",
      "target": "agentteams.vulnscan.manifests"
    },
    {
      "source": "agentteams.vulnscan.images",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.images",
      "target": "agentteams.vulnscan.runtimes"
    },
    {
      "source": "agentteams.vulnscan.infra_retry",
      "target": "agentteams.vulnscan.daily"
    },
    {
      "source": "agentteams.vulnscan.infra_retry",
      "target": "agentteams.vulnscan.docker_readiness"
    },
    {
      "source": "agentteams.vulnscan.infra_retry",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.infra_retry",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.infra_retry",
      "target": "agentteams.vulnscan.subproc_confine"
    },
    {
      "source": "agentteams.vulnscan.infra_retry",
      "target": "agentteams.vulnscan.subproc_confine_ssh"
    },
    {
      "source": "agentteams.vulnscan.kev",
      "target": "agentteams.vulnscan._http"
    },
    {
      "source": "agentteams.vulnscan.kev",
      "target": "agentteams.vulnscan.osv"
    },
    {
      "source": "agentteams.vulnscan.kev",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.known",
      "target": "agentteams.cli.effect_classifier"
    },
    {
      "source": "agentteams.vulnscan.known",
      "target": "agentteams.cli.governance_targets"
    },
    {
      "source": "agentteams.vulnscan.known",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.vulnscan.known",
      "target": "agentteams.vulnscan.grant"
    },
    {
      "source": "agentteams.vulnscan.known",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.known",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.known_cli",
      "target": "agentteams.vulnscan.known"
    },
    {
      "source": "agentteams.vulnscan.known_cli",
      "target": "agentteams.vulnscan.known_report"
    },
    {
      "source": "agentteams.vulnscan.known_cli",
      "target": "agentteams.vulnscan.notes"
    },
    {
      "source": "agentteams.vulnscan.known_cli",
      "target": "agentteams.vulnscan.operator_cli"
    },
    {
      "source": "agentteams.vulnscan.known_cli",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.known_cli",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.known_report",
      "target": "agentteams.cli.decision_expiry"
    },
    {
      "source": "agentteams.vulnscan.known_report",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.vulnscan.known_report",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.vulnscan.known_report",
      "target": "agentteams.vulnscan.grant"
    },
    {
      "source": "agentteams.vulnscan.known_report",
      "target": "agentteams.vulnscan.known"
    },
    {
      "source": "agentteams.vulnscan.known_report",
      "target": "agentteams.vulnscan.osv"
    },
    {
      "source": "agentteams.vulnscan.known_report",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.ledger",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.manifests",
      "target": "agentteams.vulnscan.lockfiles"
    },
    {
      "source": "agentteams.vulnscan.manifests",
      "target": "agentteams.vulnscan.npm_major"
    },
    {
      "source": "agentteams.vulnscan.manifests",
      "target": "agentteams.vulnscan.versions"
    },
    {
      "source": "agentteams.vulnscan.mcp",
      "target": "agentteams.vulnscan.ops"
    },
    {
      "source": "agentteams.vulnscan.mcp",
      "target": "agentteams.vulnscan.repo_alias"
    },
    {
      "source": "agentteams.vulnscan.mcp",
      "target": "agentteams.vulnscan.report_store"
    },
    {
      "source": "agentteams.vulnscan.notes",
      "target": "agentteams.vulnscan.executor"
    },
    {
      "source": "agentteams.vulnscan.notes",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.notify",
      "target": "agentteams.vulnscan.escalations"
    },
    {
      "source": "agentteams.vulnscan.npm_groups",
      "target": "agentteams.vulnscan.manifests"
    },
    {
      "source": "agentteams.vulnscan.npm_kept",
      "target": "agentteams.vulnscan.manifests"
    },
    {
      "source": "agentteams.vulnscan.npm_ops",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.vulnscan.npm_ops",
      "target": "agentteams.vulnscan._http"
    },
    {
      "source": "agentteams.vulnscan.npm_ops",
      "target": "agentteams.vulnscan.manifests"
    },
    {
      "source": "agentteams.vulnscan.npm_ops",
      "target": "agentteams.vulnscan.npm_groups"
    },
    {
      "source": "agentteams.vulnscan.npm_ops",
      "target": "agentteams.vulnscan.npm_major"
    },
    {
      "source": "agentteams.vulnscan.npm_ops",
      "target": "agentteams.vulnscan.osv"
    },
    {
      "source": "agentteams.vulnscan.npm_ops",
      "target": "agentteams.vulnscan.project_policy"
    },
    {
      "source": "agentteams.vulnscan.npm_ops",
      "target": "agentteams.vulnscan.subproc_confine"
    },
    {
      "source": "agentteams.vulnscan.offnpm_sources",
      "target": "agentteams.vulnscan.osv"
    },
    {
      "source": "agentteams.vulnscan.offnpm_sources",
      "target": "agentteams.vulnscan.specifiers"
    },
    {
      "source": "agentteams.vulnscan.offnpm_sources",
      "target": "agentteams.vulnscan.versions"
    },
    {
      "source": "agentteams.vulnscan.open_prs",
      "target": "agentteams.vulnscan.executor_env"
    },
    {
      "source": "agentteams.vulnscan.operator_cli",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.vulnscan.operator_cli",
      "target": "agentteams.vulnscan.daily"
    },
    {
      "source": "agentteams.vulnscan.operator_cli",
      "target": "agentteams.vulnscan.debrief"
    },
    {
      "source": "agentteams.vulnscan.operator_cli",
      "target": "agentteams.vulnscan.escalations"
    },
    {
      "source": "agentteams.vulnscan.operator_cli",
      "target": "agentteams.vulnscan.executor"
    },
    {
      "source": "agentteams.vulnscan.operator_cli",
      "target": "agentteams.vulnscan.grant"
    },
    {
      "source": "agentteams.vulnscan.operator_cli",
      "target": "agentteams.vulnscan.notes"
    },
    {
      "source": "agentteams.vulnscan.operator_cli",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.operator_cli",
      "target": "agentteams.vulnscan.publish"
    },
    {
      "source": "agentteams.vulnscan.osv",
      "target": "agentteams.vulnscan._http"
    },
    {
      "source": "agentteams.vulnscan.osv",
      "target": "agentteams.vulnscan.cvss"
    },
    {
      "source": "agentteams.vulnscan.osv",
      "target": "agentteams.vulnscan.specifiers"
    },
    {
      "source": "agentteams.vulnscan.osv",
      "target": "agentteams.vulnscan.versions"
    },
    {
      "source": "agentteams.vulnscan.project_cli",
      "target": "agentteams.launcher_lineage"
    },
    {
      "source": "agentteams.vulnscan.project_cli",
      "target": "agentteams.vulnscan.coverage"
    },
    {
      "source": "agentteams.vulnscan.project_cli",
      "target": "agentteams.vulnscan.daily"
    },
    {
      "source": "agentteams.vulnscan.project_cli",
      "target": "agentteams.vulnscan.grant"
    },
    {
      "source": "agentteams.vulnscan.project_cli",
      "target": "agentteams.vulnscan.ledger"
    },
    {
      "source": "agentteams.vulnscan.project_cli",
      "target": "agentteams.vulnscan.ops"
    },
    {
      "source": "agentteams.vulnscan.project_cli",
      "target": "agentteams.vulnscan.osv"
    },
    {
      "source": "agentteams.vulnscan.project_cli",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.project_cli",
      "target": "agentteams.vulnscan.project_policy"
    },
    {
      "source": "agentteams.vulnscan.project_cli",
      "target": "agentteams.vulnscan.registry"
    },
    {
      "source": "agentteams.vulnscan.project_cli",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.project_policy",
      "target": "agentteams.fleet"
    },
    {
      "source": "agentteams.vulnscan.publish",
      "target": "agentteams.cli.decision_log"
    },
    {
      "source": "agentteams.vulnscan.publish",
      "target": "agentteams.cli.signed_ledger"
    },
    {
      "source": "agentteams.vulnscan.publish",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.vulnscan.publish",
      "target": "agentteams.vulnscan.executor"
    },
    {
      "source": "agentteams.vulnscan.publish",
      "target": "agentteams.vulnscan.grant"
    },
    {
      "source": "agentteams.vulnscan.publish",
      "target": "agentteams.vulnscan.ledger"
    },
    {
      "source": "agentteams.vulnscan.publish",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.registry",
      "target": "agentteams.fleet"
    },
    {
      "source": "agentteams.vulnscan.registry",
      "target": "agentteams.vulnscan.grant"
    },
    {
      "source": "agentteams.vulnscan.registry",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.remediation_status",
      "target": "agentteams.vulnscan.docker_readiness"
    },
    {
      "source": "agentteams.vulnscan.remediation_status",
      "target": "agentteams.vulnscan.escalations"
    },
    {
      "source": "agentteams.vulnscan.remediation_status",
      "target": "agentteams.vulnscan.grant"
    },
    {
      "source": "agentteams.vulnscan.remediation_status",
      "target": "agentteams.vulnscan.notify"
    },
    {
      "source": "agentteams.vulnscan.remediation_status",
      "target": "agentteams.vulnscan.schedule"
    },
    {
      "source": "agentteams.vulnscan.remediation_status",
      "target": "agentteams.vulnscan.subproc_confine"
    },
    {
      "source": "agentteams.vulnscan.report",
      "target": "agentteams.vulnscan"
    },
    {
      "source": "agentteams.vulnscan.report",
      "target": "agentteams.vulnscan.osv"
    },
    {
      "source": "agentteams.vulnscan.report",
      "target": "agentteams.vulnscan.versions"
    },
    {
      "source": "agentteams.vulnscan.report_store",
      "target": "agentteams.vulnscan.agent_run"
    },
    {
      "source": "agentteams.vulnscan.retry_guard",
      "target": "agentteams.vulnscan.daily"
    },
    {
      "source": "agentteams.vulnscan.retry_guard",
      "target": "agentteams.vulnscan.engine"
    },
    {
      "source": "agentteams.vulnscan.retry_guard",
      "target": "agentteams.vulnscan.ops"
    },
    {
      "source": "agentteams.vulnscan.retry_guard",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.review",
      "target": "agentteams.vulnscan.agent_settings"
    },
    {
      "source": "agentteams.vulnscan.review",
      "target": "agentteams.vulnscan.coverage"
    },
    {
      "source": "agentteams.vulnscan.review",
      "target": "agentteams.vulnscan.daily"
    },
    {
      "source": "agentteams.vulnscan.review",
      "target": "agentteams.vulnscan.escalations"
    },
    {
      "source": "agentteams.vulnscan.review",
      "target": "agentteams.vulnscan.gateway_context"
    },
    {
      "source": "agentteams.vulnscan.review",
      "target": "agentteams.vulnscan.grant"
    },
    {
      "source": "agentteams.vulnscan.review",
      "target": "agentteams.vulnscan.ledger"
    },
    {
      "source": "agentteams.vulnscan.review",
      "target": "agentteams.vulnscan.notes"
    },
    {
      "source": "agentteams.vulnscan.review",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.review",
      "target": "agentteams.vulnscan.publish"
    },
    {
      "source": "agentteams.vulnscan.review",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.review",
      "target": "agentteams.vulnscan.report_store"
    },
    {
      "source": "agentteams.vulnscan.review",
      "target": "agentteams.vulnscan.run_records"
    },
    {
      "source": "agentteams.vulnscan.review",
      "target": "agentteams.vulnscan.subproc_confine"
    },
    {
      "source": "agentteams.vulnscan.run_records",
      "target": "agentteams.vulnscan.report_store"
    },
    {
      "source": "agentteams.vulnscan.runtime_patch",
      "target": "agentteams.vulnscan.engine"
    },
    {
      "source": "agentteams.vulnscan.runtime_patch",
      "target": "agentteams.vulnscan.escalations"
    },
    {
      "source": "agentteams.vulnscan.runtime_patch",
      "target": "agentteams.vulnscan.executor"
    },
    {
      "source": "agentteams.vulnscan.runtime_patch",
      "target": "agentteams.vulnscan.executor_env"
    },
    {
      "source": "agentteams.vulnscan.runtime_patch",
      "target": "agentteams.vulnscan.grant"
    },
    {
      "source": "agentteams.vulnscan.runtime_patch",
      "target": "agentteams.vulnscan.grant_v2"
    },
    {
      "source": "agentteams.vulnscan.runtime_patch",
      "target": "agentteams.vulnscan.host_plan"
    },
    {
      "source": "agentteams.vulnscan.runtime_patch",
      "target": "agentteams.vulnscan.ledger"
    },
    {
      "source": "agentteams.vulnscan.runtime_patch",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.runtime_patch",
      "target": "agentteams.vulnscan.runtimes"
    },
    {
      "source": "agentteams.vulnscan.runtimes",
      "target": "agentteams.vulnscan._http"
    },
    {
      "source": "agentteams.vulnscan.runtimes",
      "target": "agentteams.vulnscan.osv"
    },
    {
      "source": "agentteams.vulnscan.runtimes",
      "target": "agentteams.vulnscan.versions"
    },
    {
      "source": "agentteams.vulnscan.scan_mirror",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.vulnscan.scan_mirror",
      "target": "agentteams.gitdirs"
    },
    {
      "source": "agentteams.vulnscan.scan_mirror",
      "target": "agentteams.vulnscan.coverage"
    },
    {
      "source": "agentteams.vulnscan.scan_mirror",
      "target": "agentteams.vulnscan.engine"
    },
    {
      "source": "agentteams.vulnscan.scan_mirror",
      "target": "agentteams.vulnscan.executor"
    },
    {
      "source": "agentteams.vulnscan.scan_mirror",
      "target": "agentteams.vulnscan.fix"
    },
    {
      "source": "agentteams.vulnscan.scan_mirror",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.scan_mirror",
      "target": "agentteams.vulnscan.registry"
    },
    {
      "source": "agentteams.vulnscan.scan_mirror",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.schedule",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.selftest_canary",
      "target": "agentteams.vulnscan.gateway_dialects"
    },
    {
      "source": "agentteams.vulnscan.selftest_canary",
      "target": "agentteams.vulnscan.mcp"
    },
    {
      "source": "agentteams.vulnscan.selftest_cli",
      "target": "agentteams.vulnscan.agent_drivers_codex"
    },
    {
      "source": "agentteams.vulnscan.selftest_cli",
      "target": "agentteams.vulnscan.agent_drivers_copilot"
    },
    {
      "source": "agentteams.vulnscan.selftest_cli",
      "target": "agentteams.vulnscan.agent_recipe"
    },
    {
      "source": "agentteams.vulnscan.selftest_cli",
      "target": "agentteams.vulnscan.selftest_canary"
    },
    {
      "source": "agentteams.vulnscan.server_apply",
      "target": "agentteams.cli.security_gate"
    },
    {
      "source": "agentteams.vulnscan.server_apply",
      "target": "agentteams.vulnscan.engine"
    },
    {
      "source": "agentteams.vulnscan.server_apply",
      "target": "agentteams.vulnscan.escalations"
    },
    {
      "source": "agentteams.vulnscan.server_apply",
      "target": "agentteams.vulnscan.executor"
    },
    {
      "source": "agentteams.vulnscan.server_apply",
      "target": "agentteams.vulnscan.executor_env"
    },
    {
      "source": "agentteams.vulnscan.server_apply",
      "target": "agentteams.vulnscan.grant"
    },
    {
      "source": "agentteams.vulnscan.server_apply",
      "target": "agentteams.vulnscan.grant_v2"
    },
    {
      "source": "agentteams.vulnscan.server_apply",
      "target": "agentteams.vulnscan.host_plan"
    },
    {
      "source": "agentteams.vulnscan.server_apply",
      "target": "agentteams.vulnscan.ledger"
    },
    {
      "source": "agentteams.vulnscan.server_apply",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.server_apply",
      "target": "agentteams.vulnscan.subproc_confine"
    },
    {
      "source": "agentteams.vulnscan.server_apply",
      "target": "agentteams.vulnscan.subproc_confine_ssh"
    },
    {
      "source": "agentteams.vulnscan.server_fixplan",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.specifiers",
      "target": "agentteams.vulnscan.versions"
    },
    {
      "source": "agentteams.vulnscan.subproc_confine",
      "target": "agentteams.vulnscan.docker_readiness"
    },
    {
      "source": "agentteams.vulnscan.subproc_confine",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.subproc_confine_ssh",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.vulnscan.subproc_confine_ssh",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.subproc_confine_ssh",
      "target": "agentteams.vulnscan.subproc_confine"
    },
    {
      "source": "agentteams.vulnscan.team_dir",
      "target": "agentteams.frameworks._write_roots"
    },
    {
      "source": "agentteams.vulnscan.team_dir",
      "target": "agentteams.vulnscan.agent_upstreams"
    },
    {
      "source": "agentteams.vulnscan.team_dir",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.tools_image",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.tools_image",
      "target": "agentteams.vulnscan.subproc_confine"
    },
    {
      "source": "agentteams.vulnscan.verify",
      "target": "agentteams.vulnscan.coverage"
    },
    {
      "source": "agentteams.vulnscan.verify",
      "target": "agentteams.vulnscan.daily"
    },
    {
      "source": "agentteams.vulnscan.verify",
      "target": "agentteams.vulnscan.effectiveness"
    },
    {
      "source": "agentteams.vulnscan.verify",
      "target": "agentteams.vulnscan.ledger"
    },
    {
      "source": "agentteams.vulnscan.verify",
      "target": "agentteams.vulnscan.paths"
    },
    {
      "source": "agentteams.vulnscan.verify",
      "target": "agentteams.vulnscan.registry"
    },
    {
      "source": "agentteams.vulnscan.verify",
      "target": "agentteams.vulnscan.report"
    },
    {
      "source": "agentteams.vulnscan.verify",
      "target": "agentteams.vulnscan.scan_mirror"
    },
    {
      "source": "agentteams.vulnscan.verify",
      "target": "agentteams.vulnscan.subproc_confine"
    },
    {
      "source": "agentteams.vulnscan.worktree_fixes",
      "target": "agentteams.vulnscan.daily"
    },
    {
      "source": "agentteams.vulnscan.worktree_fixes",
      "target": "agentteams.vulnscan.executor"
    },
    {
      "source": "agentteams.vulnscan.worktree_fixes",
      "target": "agentteams.vulnscan.fix"
    },
    {
      "source": "agentteams.vulnscan.worktree_fixes",
      "target": "agentteams.vulnscan.manifests"
    },
    {
      "source": "agentteams.vulnscan.worktree_fixes",
      "target": "agentteams.vulnscan.subproc_confine"
    },
    {
      "source": "agentteams.vulnscan.writer_prs",
      "target": "agentteams.vulnscan._http"
    },
    {
      "source": "agentteams.vulnscan.writer_prs",
      "target": "agentteams.vulnscan.executor_env"
    },
    {
      "source": "agentteams.vulnscan.writer_prs",
      "target": "agentteams.vulnscan.ledger"
    },
    {
      "source": "agentteams.vulnscan.writer_prs",
      "target": "agentteams.vulnscan.manifests"
    },
    {
      "source": "agentteams.vulnscan.writer_prs",
      "target": "agentteams.vulnscan.npm_groups"
    },
    {
      "source": "agentteams.vulnscan.writer_prs",
      "target": "agentteams.vulnscan.open_prs"
    },
    {
      "source": "agentteams.vulnscan.writer_prs",
      "target": "agentteams.vulnscan.osv"
    },
    {
      "source": "agentteams.vulnscan.writer_prs",
      "target": "agentteams.vulnscan.versions"
    },
    {
      "source": "agentteams.wasm_agent",
      "target": "agentteams.wasm_agent.budget"
    },
    {
      "source": "agentteams.wasm_agent",
      "target": "agentteams.wasm_agent.host"
    },
    {
      "source": "agentteams.wasm_agent",
      "target": "agentteams.wasm_agent.launch"
    },
    {
      "source": "agentteams.wasm_agent",
      "target": "agentteams.wasm_agent.protocol"
    },
    {
      "source": "agentteams.wasm_agent",
      "target": "agentteams.wasm_agent.transcript"
    },
    {
      "source": "agentteams.wasm_agent.broker",
      "target": "agentteams.wasm_agent.protocol"
    },
    {
      "source": "agentteams.wasm_agent.broker",
      "target": "agentteams.wasm_agent.tools"
    },
    {
      "source": "agentteams.wasm_agent.child_runs",
      "target": "agentteams.wasm_agent.broker"
    },
    {
      "source": "agentteams.wasm_agent.child_runs",
      "target": "agentteams.wasm_agent.delegation"
    },
    {
      "source": "agentteams.wasm_agent.child_runs",
      "target": "agentteams.wasm_agent.team"
    },
    {
      "source": "agentteams.wasm_agent.child_runs",
      "target": "agentteams.wasm_agent.transcript"
    },
    {
      "source": "agentteams.wasm_agent.child_runs",
      "target": "agentteams.wasm_exec"
    },
    {
      "source": "agentteams.wasm_agent.delegation",
      "target": "agentteams.frameworks._wasm_tool_scoping"
    },
    {
      "source": "agentteams.wasm_agent.delegation",
      "target": "agentteams.wasm_agent.broker"
    },
    {
      "source": "agentteams.wasm_agent.delegation",
      "target": "agentteams.wasm_agent.budget"
    },
    {
      "source": "agentteams.wasm_agent.delegation",
      "target": "agentteams.wasm_agent.host"
    },
    {
      "source": "agentteams.wasm_agent.delegation",
      "target": "agentteams.wasm_agent.protocol"
    },
    {
      "source": "agentteams.wasm_agent.delegation",
      "target": "agentteams.wasm_agent.stage1"
    },
    {
      "source": "agentteams.wasm_agent.delegation",
      "target": "agentteams.wasm_agent.team"
    },
    {
      "source": "agentteams.wasm_agent.delegation",
      "target": "agentteams.wasm_agent.tools"
    },
    {
      "source": "agentteams.wasm_agent.delegation",
      "target": "agentteams.wasm_agent.transcript"
    },
    {
      "source": "agentteams.wasm_agent.delegation",
      "target": "agentteams.wasm_exec"
    },
    {
      "source": "agentteams.wasm_agent.host",
      "target": "agentteams.model_providers"
    },
    {
      "source": "agentteams.wasm_agent.host",
      "target": "agentteams.wasm_agent.broker"
    },
    {
      "source": "agentteams.wasm_agent.host",
      "target": "agentteams.wasm_agent.budget"
    },
    {
      "source": "agentteams.wasm_agent.host",
      "target": "agentteams.wasm_agent.delegation"
    },
    {
      "source": "agentteams.wasm_agent.host",
      "target": "agentteams.wasm_agent.mediation"
    },
    {
      "source": "agentteams.wasm_agent.host",
      "target": "agentteams.wasm_agent.protocol"
    },
    {
      "source": "agentteams.wasm_agent.host",
      "target": "agentteams.wasm_agent.tools"
    },
    {
      "source": "agentteams.wasm_agent.host",
      "target": "agentteams.wasm_agent.transcript"
    },
    {
      "source": "agentteams.wasm_agent.launch",
      "target": "agentteams"
    },
    {
      "source": "agentteams.wasm_agent.launch",
      "target": "agentteams._sandbox_profiles"
    },
    {
      "source": "agentteams.wasm_agent.launch",
      "target": "agentteams.model_providers"
    },
    {
      "source": "agentteams.wasm_agent.launch",
      "target": "agentteams.vulnscan.gateway_dlp"
    },
    {
      "source": "agentteams.wasm_agent.launch",
      "target": "agentteams.wasm_agent.broker"
    },
    {
      "source": "agentteams.wasm_agent.launch",
      "target": "agentteams.wasm_agent.budget"
    },
    {
      "source": "agentteams.wasm_agent.launch",
      "target": "agentteams.wasm_agent.child_runs"
    },
    {
      "source": "agentteams.wasm_agent.launch",
      "target": "agentteams.wasm_agent.delegation"
    },
    {
      "source": "agentteams.wasm_agent.launch",
      "target": "agentteams.wasm_agent.guest_source"
    },
    {
      "source": "agentteams.wasm_agent.launch",
      "target": "agentteams.wasm_agent.host"
    },
    {
      "source": "agentteams.wasm_agent.launch",
      "target": "agentteams.wasm_agent.protocol"
    },
    {
      "source": "agentteams.wasm_agent.launch",
      "target": "agentteams.wasm_agent.transcript"
    },
    {
      "source": "agentteams.wasm_agent.launch",
      "target": "agentteams.wasm_exec"
    },
    {
      "source": "agentteams.wasm_agent.launch",
      "target": "agentteams.wasm_guests"
    },
    {
      "source": "agentteams.wasm_agent.launch",
      "target": "agentteams.wasm_runtime"
    },
    {
      "source": "agentteams.wasm_agent.mediation",
      "target": "agentteams.model_providers"
    },
    {
      "source": "agentteams.wasm_agent.mediation",
      "target": "agentteams.vulnscan.gateway_dialects"
    },
    {
      "source": "agentteams.wasm_agent.mediation",
      "target": "agentteams.vulnscan.gateway_dlp"
    },
    {
      "source": "agentteams.wasm_agent.mediation",
      "target": "agentteams.wasm_agent.budget"
    },
    {
      "source": "agentteams.wasm_agent.mediation",
      "target": "agentteams.wasm_agent.protocol"
    },
    {
      "source": "agentteams.wasm_agent.mediation",
      "target": "agentteams.wasm_agent.transcript"
    },
    {
      "source": "agentteams.wasm_agent.stage1",
      "target": "agentteams.model_providers"
    },
    {
      "source": "agentteams.wasm_agent.stage1",
      "target": "agentteams.wasm_agent.broker"
    },
    {
      "source": "agentteams.wasm_agent.stage1",
      "target": "agentteams.wasm_agent.budget"
    },
    {
      "source": "agentteams.wasm_agent.stage1",
      "target": "agentteams.wasm_agent.delegation"
    },
    {
      "source": "agentteams.wasm_agent.stage1",
      "target": "agentteams.wasm_agent.host"
    },
    {
      "source": "agentteams.wasm_agent.stage1",
      "target": "agentteams.wasm_agent.protocol"
    },
    {
      "source": "agentteams.wasm_agent.stage1",
      "target": "agentteams.wasm_agent.transcript"
    },
    {
      "source": "agentteams.wasm_agent.stage1",
      "target": "agentteams.wasm_exec"
    },
    {
      "source": "agentteams.wasm_agent.team",
      "target": "agentteams._sandbox_profiles"
    },
    {
      "source": "agentteams.wasm_agent.team",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.wasm_agent.team",
      "target": "agentteams.frameworks._wasm_tool_scoping"
    },
    {
      "source": "agentteams.wasm_agent.team",
      "target": "agentteams.model_providers"
    },
    {
      "source": "agentteams.wasm_agent.team",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.wasm_agent.team",
      "target": "agentteams.sandbox_tokens"
    },
    {
      "source": "agentteams.wasm_agent.team",
      "target": "agentteams.slugs"
    },
    {
      "source": "agentteams.wasm_agent.team",
      "target": "agentteams.vulnscan.gateway_dialects"
    },
    {
      "source": "agentteams.wasm_agent.team",
      "target": "agentteams.wasm_agent.budget"
    },
    {
      "source": "agentteams.wasm_agent.team",
      "target": "agentteams.wasm_agent.delegation"
    },
    {
      "source": "agentteams.wasm_agent.team",
      "target": "agentteams.wasm_agent.guest_source"
    },
    {
      "source": "agentteams.wasm_agent.team",
      "target": "agentteams.wasm_agent.host"
    },
    {
      "source": "agentteams.wasm_agent.team",
      "target": "agentteams.wasm_agent.tools"
    },
    {
      "source": "agentteams.wasm_agent.team",
      "target": "agentteams.wasm_agent.transcript"
    },
    {
      "source": "agentteams.wasm_agent.team",
      "target": "agentteams.wasm_exec"
    },
    {
      "source": "agentteams.wasm_agent.tools",
      "target": "agentteams.model_providers"
    },
    {
      "source": "agentteams.wasm_agent.tools",
      "target": "agentteams.wasm_agent.protocol"
    },
    {
      "source": "agentteams.wasm_agent.transcript",
      "target": "agentteams.atomicio"
    },
    {
      "source": "agentteams.wasm_agent.transcript",
      "target": "agentteams.wasm_agent.protocol"
    },
    {
      "source": "agentteams.wasm_config",
      "target": "agentteams._sandbox_profiles"
    },
    {
      "source": "agentteams.wasm_config",
      "target": "agentteams.capability_map"
    },
    {
      "source": "agentteams.wasm_config",
      "target": "agentteams.cli.governance_targets"
    },
    {
      "source": "agentteams.wasm_config",
      "target": "agentteams.cli.sandbox_effects"
    },
    {
      "source": "agentteams.wasm_config",
      "target": "agentteams.frameworks._write_roots"
    },
    {
      "source": "agentteams.wasm_config",
      "target": "agentteams.host_features"
    },
    {
      "source": "agentteams.wasm_config",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.wasm_config",
      "target": "agentteams.slugs"
    },
    {
      "source": "agentteams.wasm_config",
      "target": "agentteams.wasm_exec"
    },
    {
      "source": "agentteams.wasm_config",
      "target": "agentteams.wasm_guests"
    },
    {
      "source": "agentteams.wasm_enforcement",
      "target": "agentteams.cli.render_pipeline"
    },
    {
      "source": "agentteams.wasm_enforcement",
      "target": "agentteams.frameworks._codex_role_gate_emit"
    },
    {
      "source": "agentteams.wasm_enforcement",
      "target": "agentteams.frameworks._codex_sandbox_emit"
    },
    {
      "source": "agentteams.wasm_enforcement",
      "target": "agentteams.frameworks._codex_wasm_gate"
    },
    {
      "source": "agentteams.wasm_enforcement",
      "target": "agentteams.frameworks._control_plane_protect"
    },
    {
      "source": "agentteams.wasm_enforcement",
      "target": "agentteams.frameworks._sandbox_drift"
    },
    {
      "source": "agentteams.wasm_enforcement",
      "target": "agentteams.frameworks._wasm_wiring"
    },
    {
      "source": "agentteams.wasm_enforcement",
      "target": "agentteams.frameworks._write_roots"
    },
    {
      "source": "agentteams.wasm_enforcement",
      "target": "agentteams.frameworks.claude"
    },
    {
      "source": "agentteams.wasm_enforcement",
      "target": "agentteams.frameworks.goose_recipe_read"
    },
    {
      "source": "agentteams.wasm_enforcement",
      "target": "agentteams.frameworks.goose_tool_scoping"
    },
    {
      "source": "agentteams.wasm_enforcement",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.wasm_enforcement",
      "target": "agentteams.wasm_config"
    },
    {
      "source": "agentteams.wasm_enforcement",
      "target": "agentteams.wasm_mcp"
    },
    {
      "source": "agentteams.wasm_enforcement",
      "target": "agentteams.write_policy"
    },
    {
      "source": "agentteams.wasm_mcp",
      "target": "agentteams.frameworks._control_plane_protect"
    },
    {
      "source": "agentteams.wasm_mcp",
      "target": "agentteams.frameworks._sandbox_drift"
    },
    {
      "source": "agentteams.wasm_mcp",
      "target": "agentteams.frameworks._wasm_wiring"
    },
    {
      "source": "agentteams.wasm_mcp",
      "target": "agentteams.runner_mcp"
    },
    {
      "source": "agentteams.wasm_mcp",
      "target": "agentteams.sandbox_state"
    },
    {
      "source": "agentteams.wasm_mcp",
      "target": "agentteams.wasm_config"
    },
    {
      "source": "agentteams.wasm_mcp",
      "target": "agentteams.wasm_exec"
    },
    {
      "source": "agentteams.wasm_mcp",
      "target": "agentteams.wasm_runtime"
    },
    {
      "source": "agentteams.wasm_policy",
      "target": "agentteams.cli.sandbox_effects"
    },
    {
      "source": "agentteams.wasm_policy",
      "target": "agentteams.frameworks._wasm_wiring"
    },
    {
      "source": "agentteams.wasm_policy",
      "target": "agentteams.wasm_config"
    },
    {
      "source": "agentteams.wasm_policy",
      "target": "agentteams.wasm_mcp"
    },
    {
      "source": "agentteams.wasm_runtime",
      "target": "agentteams._wasm_archive"
    },
    {
      "source": "agentteams.wasm_runtime",
      "target": "agentteams._wasm_pin_update"
    },
    {
      "source": "agentteams.wasm_runtime",
      "target": "agentteams.git_exec"
    },
    {
      "source": "agentteams.wasm_runtime",
      "target": "agentteams.wasm_pins"
    },
    {
      "source": "agentteams.wasm_session",
      "target": "agentteams"
    },
    {
      "source": "agentteams.wasm_session",
      "target": "agentteams._sandbox_profiles"
    },
    {
      "source": "agentteams.wasm_session",
      "target": "agentteams._wasm_session_bench"
    },
    {
      "source": "agentteams.wasm_session",
      "target": "agentteams.update_lock"
    },
    {
      "source": "agentteams.wasm_session",
      "target": "agentteams.wasm_exec"
    },
    {
      "source": "agentteams.wasm_session",
      "target": "agentteams.wasm_runtime"
    },
    {
      "source": "agentteams.whole_body_migration",
      "target": "agentteams.fence_twins"
    },
    {
      "source": "agentteams.whole_body_migration",
      "target": "agentteams.fences"
    },
    {
      "source": "agentteams.whole_body_migration",
      "target": "agentteams.scan"
    },
    {
      "source": "agentteams.whole_body_migration",
      "target": "agentteams.unfenced"
    },
    {
      "source": "agentteams.whole_body_migration",
      "target": "agentteams.user_regions"
    }
  ],
  "external_dependencies": [
    "PIL",
    "_term_text",
    "cryptography",
    "cv2",
    "httpx",
    "jsonschema",
    "numpy",
    "playwright",
    "pypdf",
    "pytesseract",
    "referencing",
    "setuptools",
    "yaml"
  ],
  "repo_local_dependencies": [
    "build_team"
  ]
}
```
<!-- AGENTTEAMS:END content -->
