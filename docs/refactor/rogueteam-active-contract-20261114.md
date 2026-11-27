# RogueTeam Configured Active Admission and Cold Rendering

Date: `2026-11-14`  
Module: `v5_server/business/h09_rogueteam_active.py`  
Tests: `tests/network/test_h09_rogueteam_active.py`

## Scope

`validate_active(state)` is a read-only admission check for one current configured run. It accepts the closed configured snapshot produced by the existing Rogue reducers and rejects unknown top-level fields, malformed scalars, invalid catalog members, mismatched map structure, stale battle leases, and invalid pending generations. It does not prove that an outer battle session owns a current bid and does not write a save.

The snapshot requires the exact base field set declared by `BASE_FIELDS`, plus `run_config`. The only optional fields are `run_config`'s documented runtime companions: `exempted_nodes`, `effect_runtime`, and `event_runtime`. Configuration, native floor topology, node types/stages, tactic bag, mechanisms, ending facts, and pending payloads are checked against the existing finite catalogs and engine validators. Integer fields use exact Python `int` checks, so `bool` is not accepted as an integer; the serialized snapshot is also bounded to 1 MiB with NaN disallowed.

Battle evidence is bound to the current `save_id`, `run_id`, floor, hidden-map bit, `map_id`, node, stage, tactic camp, pending revision, and latest `next_attempt - 1`. A supplied team is checked against the current roster and exact trial identity. The active regression contract requires configured attempts to retain the explicit selected team; the generic legacy battle helper may still have callers that use its older team-less API.

`cold_render_metadata(metadata)` returns a deep-copied rendering view. For an active snapshot it first validates the complete state, rejects any accepted but not yet published `battle_victory`, and clears only `battle_attempt` in the returned copy. It preserves attempt and pending counters, HP, pending payloads, pending revision, run progress, and the caller's source object. It never clears evidence in the stored input.

## Verification Boundary

The tests construct an actual configured run through `start_configured_run` and exercise `validate_active` and `cold_render_metadata` directly. The pending battle case uses the reducer-generated `30070 -> 300701` event branch, then the real `prepare_battle` lease helper with an explicit trial team. Its earlier route flags are isolated fixture scaffolding; they are not claimed as native gameplay evidence.

These are pure snapshot tests. They do not register or call a p88 RPC, access SQLite, validate an outer live-session bid, or claim native client verification. The stage value `4101101` in the event-battle case is the effective stage while the pending payload retains original event stage `30070`; tests keep both identities intact.

Run the focused suite with the repository interpreter:

```powershell
D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_rogueteam_active
```
