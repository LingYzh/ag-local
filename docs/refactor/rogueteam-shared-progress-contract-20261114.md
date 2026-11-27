# RogueTeam shared progress contract

Date: 2026-11-14

## Rule fingerprint

`h09_rogueteam_shared_progress.RULES_SHA256` is `cc5ef9f5d0aca54db12bdcf45173f11424e6776cd57f684ef7f1c49e6c7f60f1`.

The fingerprint binds the finite 77-task/23-achievement contract to task catalog SHA-256 `c78ad99c8386202861f5a2bfa728758da3d65abed7c35316727da6916f0b1112` and task-rules SHA-256 `2e9697bf556837eb6ce66981e4a4c6e27511e1a891e527dbfca8382ef631b7ca`. It does not modify or replace the existing task-rules fingerprint.

## Pure projection API

`project_tasks(outside, stats, rows, now, *, fresh=False)` accepts only a list of at most 77 exact rows with fields `id`, `progress`, `complete_flag`, and `expired_timestamp`. IDs must be unique members of the RogueTeam task catalog. `now` must be a positive exact uint32, and `fresh` must be an exact boolean.

The function delegates derivation to `h09_rogueteam_task_rules.evaluate_tasks`. It returns detached rows in ascending ID order. With `fresh=False`, missing rows stay unknown and are omitted. With `fresh=True`, missing catalog rows are created at zero progress with claim flag and expiry set to zero. Existing claimed rows and rows expired before `now` remain unchanged. Other existing rows advance monotonically to `max(old_progress, min(native_need, derived_progress))`. This includes phase-meta derivation from child facts without requiring the child row to be claimed. No completion flag, claim, reward, or asset is changed.

Task derivation retains the task-rules ownership boundary: cumulative type-1006 progress comes from validated lifetime stats, while type-1007 program progress counts unique native program IDs in the outside illustration collection. A dual-camp program contributes once to each configured camp. Tactical progress comes from accepted tactic-camp facts.

`project_achievements(outside, stats, rows, now)` accepts only a list of at most 23 exact rows with fields `id`, `progress`, `complete_flag`, and `achieve_time`. IDs must be unique members of the RogueTeam achievement catalog, and all numeric fields are exact uint32 values.

The function delegates derivation to `evaluate_achievements` and returns detached sorted rows. Only its 17 trusted achievement IDs may advance. Existing nonzero claim flags preserve the entire row. Other existing rows advance monotonically; `achieve_time` is set to `now` only when an actual progress increase first reaches native need and the old time is zero. A missing row is created only when trusted derived progress is positive, with claim flag zero. All six condition-300011 passive tactic-kill achievements remain untouched and are never created because the available mode facts do not prove per-tactic kills.

Both functions reject booleans as integers, unknown IDs, duplicate IDs, extra or missing fields, invalid bounds, and malformed outside/stats inputs. They do not mutate caller inputs.

## Owner integration

The H07 task owner continues to advance its time view and apply its fresh-plot policy, then passes only present RogueTeam IDs to `project_tasks`. It validates any existing mode `task_targets` against `evaluate_tasks` and applies only differing rows to its own task map. Fresh-policy seeding remains the owner’s responsibility.

The H08 achievement owner extracts only the 23 catalog rows, normalizes those inputs to the exact four-field helper shape, and applies only `progress` and `achieve_time` back to its detached provider. It preserves all non-Rogue rows, their order, and unknown fields on existing rows; existing flags are never written.

During strict role-history replay, a RogueTeam transaction requires the typed event proof already recorded by the role coordinator. Replay checks the proof transaction against the history row and consumes that proof’s exact `after_projector`; it does not rerun mode preview or rebuild an active run. After the task observer succeeds, it records `rogueteam_after_published_tasks` in the proof values from exact gets over sorted catalog IDs. That snapshot is the actual task-owner result, not the mode’s planned targets, and gives receipt validation a bounded owner result to compare.

## Focused verification

The helper and owner contracts are covered by `tests/network/test_h09_rogueteam_shared_progress.py`, including claimed/expired/missing rows, fresh zero rows, unclaimed phase-meta derivation, dual-camp programs, tactical facts, passive achievements, preserved flags/timestamps, invalid-input atomicity, both owner integrations, and typed-proof replay.
