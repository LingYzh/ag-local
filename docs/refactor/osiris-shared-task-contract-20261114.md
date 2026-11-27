# Osiris shared-task projection contract — 2026-11-14

## Scope and pinned inputs

`v5_server.business.h09_osiris_shared_progress` is a pure helper for the 29 current Osiris task rows: 25 limited tasks and four permanent resident tasks (`60505`–`60508`). Its native catalog comes from `h09_osiris_data.TASKS`; task ownership is determined by task ID, including `150395`, `150396`, and `40108001`, whose native activity IDs differ from the four limited activity IDs.

The catalog is bound by `h09_osiris_data.DATA_SHA`. The Osiris state reducer is `h09_osiris`; its current rules digest is embedded as `engine_rules_sha256`. `RULES_DOCUMENT` also lists each task's native activity, condition, need, parameters, and unlock bounds together with this helper's local projection rules. `RULES_SHA256` is the SHA-256 of canonical JSON serialized with sorted keys, compact separators, and `ensure_ascii=True`.

The frozen `qa/upstream-20261109/v5_server/osiris_service.py` is used as historical behavior reference. The helper's task projection is derived from the complete local 29-row AssignmentCfg closure rather than assuming all 25 limited task IDs share one condition.

## Parent activity window

`limited_context(activities, now) -> bool` accepts the activity provider shape `{"activity_list": [...]}` and a strict uint32 timestamp. It scans for the unique parent activity `331001`. A missing parent is false; duplicate parent rows and malformed relevant values are rejected. The window is active only when `state == 1` and `start_time <= now < stop_time`. For unrelated rows, only a strict integer `activity_id` is read; their state and time fields do not affect the result. The helper does not infer child activity state from the parent's child list.

The helper returns only the window decision. Activity initialization, task hiding, and claim rejection remain with their owning router; this module does not expose those actions.

## Task projection API

```python
project_tasks(
    state,
    rows,
    now,
    *,
    fresh=False,
    limited=False,
    limited_stop_time=0,
    user_level=1,
) -> list[dict[str, int]]
```

- `state` is validated and detached with `h09_osiris.validate`. Its exact 11-key schema includes canonical string stage IDs mapped to `{stage_id, pass_time, point}`, and sorted `mechanic_tasks` IDs.
- `rows` contains only the task DTO shape `{id, progress, complete_flag, expired_timestamp}`. Keys must match exactly; IDs must be unique members of the 29-task family; integer fields are strict integers, progress and expiry are uint32, and `complete_flag` is `0` or `1`.
- `fresh` and `limited` are strict booleans. A true fresh marker is accepted only for `state.origin == "fresh"`. `captured` and `missing_legacy` state can update existing task rows but never creates missing rows.
- `user_level` is a strict integer in `[1, 100]`. Fresh rows are created only when the task's native inclusive `unlock_condition` admits that level.
- Limited rows can be created or advanced only when the caller passes `limited=True`, after separately evaluating `limited_context`. In this case `limited_stop_time` must be a strict uint32 greater than `now`; it is assigned only to newly created limited rows. When `limited=False`, existing limited rows are returned unchanged and no limited row is created.
- Resident tasks `60505`–`60508` ignore the parent window. They can be created on a fresh state when their native level condition admits the player; their new rows have expiry `0`. Existing eligible resident rows can advance while limited tasks remain inactive.
- The function returns detached rows sorted by task ID. It does not mutate the input state or rows, read storage, consult a clock, hide tasks, mark claims, replay claims, or grant rewards.

## Native task conditions

All 23 non-meta rows are projected before the six native condition `501` rows:

| Native condition | Projection |
| --- | --- |
| `340001` | `1` when the configured stage ID exists in validated `state.stages`; otherwise `0`. |
| `340002` | `1` when that configured stage's stored best `point` reaches the configured threshold; otherwise `0`. |
| `340004`–`340009` | `1` only when this exact task ID exists in validated `state.mechanic_tasks`; score or current report values are never used to infer the flag. |
| `501` | Count configured base task IDs whose existing or already projected candidate row has `progress >= native need` or `complete_flag == 1`. A missing candidate row does not count. |

The `501` task's own `need` caps its derived count. Its parameters are validated against the native base-task IDs, so the four `40103001`–`40103004` rows and two `150395`/`150396` rows each count their configured subset.

Only rows with `complete_flag == 0` and no expiry or `expired_timestamp > now` are advanced. Progress is computed as `max(old progress, min(native need, derived))`; this caps newly derived progress while preserving a legacy value already above native need. `complete_flag` and expiry are preserved. Completed and expired rows remain unchanged. This projection never treats task claim state as an Osiris stage clear: condition `340001` reads only `state.stages`.

## Verification

The focused suite exercises all condition families, the native meta target sets and ordering, resident level-30 unlocks, cross-activity limited IDs, parent-window boundaries, captured/missing-legacy no-create behavior, flags/expiry preservation, over-need legacy progress, strict types, and detached output.

```powershell
D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_osiris_shared_progress
```
