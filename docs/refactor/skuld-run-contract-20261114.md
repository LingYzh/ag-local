# Skuld Current-State Run Contract (`321201`)

- Date: `2026-11-14`
- Reducer module: `v5_server/business/h09_skuld.py`
- Static data module: `v5_server/business/h09_skuld_data.py` (`DATA_SHA256` = `DATA_SHA` = `b40b8e9ad94aef9f039db2262c828e223d5703913ee4d3776cfa5361cd7ec785`)
- Activity ID: `321201` (valid entry activity filter: `0 | 321201`; point reward `need_item_id = 76`, `10..100` thresholds matching total `100` first-clear item `76` across the 36 nodes)
- Rule binding: `h09_skuld.RULES_DOCUMENT` embeds `DATA_SHA` and catalog pins and computes canonical `h09_skuld.RULES_SHA256`.

## 1. Purity & Root Ownership Boundaries

`h09_skuld.py` is a pure synchronous current-state reducer:
- **No** file I/O, wall clock (`time`), RNG (`random`), SQL/SQLite access, network push, or mutation of caller inputs.
- **No** storage of wallet `point` (item `76` balance), `owned` heroes, full battle `history`, or permanent receipt tables (`first_receipts` / `point_receipts` are emitted in `effects`, never persisted by the reducer).
- **Root wrapper responsibilities**:
  - Single SQLite writer serialization and read-only idempotent replay cache for duplicate RPCs (including duplicate `settle` after `pending` has been cleared).
  - Activity window / schedule gating.
  - Permanent receipt ledger writes and finite point-in-time `receipt_nodes` / `receipt_ids` snapshot injection at replay/callback time (never reading future receipts).
  - Outer `54034 -> 54032` local story-battle callback supplying locally authorized `outcome = 1` without UDP, and outer `54033` response assembly from `settle` effects.
  - Emitting `sc_60107` with only `effects["point_receipts"]` (newly claimed IDs) and merging account-level `archives` outside this state.
  - Never pushing a full `sc_24051` after `24052`/`24054`/story settle callbacks because the client updates local `keyList_` / `LevelClearInfoList_` from `24053`/`24055`/local settlement.

## 2. Closed State & Sub-Object Schemas

### 2.1 State (`STATE_KEYS`, exact 11 keys)
Note: Wallet `point`, `owned`, `history`, and derived `archives` are strictly omitted from reducer state per contract.
1. `version`: `1` (strict `int`)
2. `save_id`: canonical lowercase RFC-4122 UUID4 `str`
3. `revision`: `uint64` (`0 .. 2^64 - 1`)
4. `last_time`: monotonic `uint32` (`0 .. 2^32 - 1`)
5. `next_attempt`: positive `uint64` (`1 .. 2^64 - 1`)
6. `pending`: `None` or exact 7-key `identity` dict
7. `missions`: `dict[str, int]` mapping canonical logical node string key (among the 36 known nodes) to positive `uint32` `times` (`1 .. 2^32 - 1`)
8. `marks`: sorted unique `list[int]` of known marks (`1 .. 10`)
9. `claimed_points`: sorted unique `list[int]` of known Skuld point reward IDs (`32120101 .. 32120110`; always `[]` when `origin == "missing_legacy"`)
10. `origin`: `"fresh" | "captured" | "missing_legacy"`
11. `recent_report`: `None` or bounded last-battle report dict (single slot, non-growing)

### 2.2 Battle `identity` (`IDENTITY_KEYS`, exact 7 keys)
- `attempt`: positive `uint64` (`< state["next_attempt"]`)
- `node_id`: logical `type == 1` battle node ID (one of the 17 direct battle nodes)
- `real_stage_id`: `CONTRACT["nodes"][str(node_id)]["param"]`
- `activity_id`: `0 | 321201`
- `story`: `bool`, matching `BattleSkuldStageCfg.tag == 2`
- `bid`: strict `int`, `1 <= bid < 2^52`
- `hero_ids`: `list[int]`; `[]` for `story=True`, exact non-zero pair second standard IDs in config order for `story=False` (`[220]` for `1002`/`1006`, `[108501, 218]` for `1026`)

### 2.3 Bounded `recent_report` (`RECENT_REPORT_KEYS`, exact 5 keys)
- `identity`: validated 7-key battle identity (`identity["attempt"] < next_attempt`; if `pending` is active, `identity["attempt"] < pending["attempt"]` and `identity["bid"] != pending["bid"]`)
- `outcome`: `1` (win) or `3` (loss/quit)
- `elapsed_ms`: `uint32`
- `first_reward_status`: `"none" | "granted" | "indexed" | "inherited" | "unknown"`
- `items`: `[{"id": pos_uint32, "num": pos_uint32}, ...]` matching granted node first-clear rewards when `first_reward_status == "granted"`, otherwise `[]`

### 2.4 Unified Effect Shape (`EFFECT_KEYS`, exact 7 keys)
Returned as `(next_state, effects)` by `settle`, `complete_puzzle`, `set_mark`, and `claim_points`:
- `action`: `"settle" | "complete_puzzle" | "set_mark" | "claim_points"`
- `changed`: strict `bool` (`False` only on duplicate `set_mark` no-op)
- `rewards`: `list[{"id": pos_uint32, "num": pos_uint32}]`
- `first_receipts`: `list[int]` (only newly minted node IDs)
- `point_receipts`: `list[int]` (newly claimed point reward IDs in request order)
- `new_archives`: `sorted(set(archive_ids(after)) - set(archive_ids(before)))`
- `response`:
  - `settle`: `{}` (outer `54033` built by root)
  - `complete_puzzle`: `{"result": 0, "reward_list": rewards}` (`24055`)
  - `set_mark`: `{"result": 0}` (`24053`)
  - `claim_points`: `{"result": 0, "reward_list": rewards}` (`60055`)

## 3. API & Local Policy Rules

- **`init(save_id, now, *, provider=None, fresh=False) -> state`**:
  - `fresh=True`: accepts only `None`, `{}`, or an empty zero-point `24051` dict (`origin="fresh"`).
  - `fresh=False` with `provider`: requires known `sc_24051` keys (`activity_id` required `== 321201`, `client_opt`, `mission_list`, `reward_list`, `point`), rejects unknown keys, duplicates, `bool` as `int`, out-of-range values, and preserves captured `times` verbatim without resetting or synthesizing missing prerequisites (`origin="captured"`).
  - `fresh=False, provider=None`: `origin="missing_legacy"` (allows clearing nodes and setting marks without granting node first-clear rewards or permitting `claim_points`).
- **`validate(state) -> state`**: validates all field types, bounds, sort invariants, UUID4 formatting, cross-field pending/recent_report/origin invariants, and returns a deep-detached copy.
- **`render(state, point) -> dict`**: validates `state` and `point` (`0 <= point <= INT32_MAX`), returning exact `sc_24051` `{activity_id, client_opt, mission_list, reward_list, point}`.
- **`archive_ids(state) -> list[int]`**: derives sorted unlocked archive IDs from the 9 archives in `CONTRACT["archives"]`.
- **`entry(state, dest, activity, *, story=False) -> int`**:
  - Rejects `activity not in (0, 321201)` and non-strict types.
  - `story=True`: `dest` is battle resource ID (`param`) referenced directly by a `type=1` node with `tag == 2` (14 nodes); unreferenced `BattleSkuldStageCfg` rows (`13` rows) and non-story battles are rejected.
  - `story=False`: `dest` is logical `type=1` node ID whose battle has `tag != 2` (`1002`, `1006`, `1026`).
  - Requires every `pre_id` of the resolved node to be present in `state["missions"]` (logical AND).
- **`begin(state, request, now) -> state`**:
  - Validates exact 5-key `request` `{dest, activity_id, story, bid, hero_ids}` and `entry(...)`.
  - Requires `bid` in `1 .. 2^52 - 1` and distinct from both active `pending["bid"]` and `recent_report["identity"]["bid"]`.
  - Requires `hero_ids == []` for `story=True` and exact non-zero pair second standard IDs (`[220]` / `[108501, 218]`) for `story=False`; never grants permanent hero ownership.
  - Explicitly replaces any existing cold orphan `pending` slot and advances `revision`, `next_attempt`, and `last_time`.
- **`settle(state, identity, report, now, *, receipt_nodes=()) -> (state, effects)`**:
  - Requires active `pending`, exact `identity == pending`, `report` `{outcome, elapsed_ms}` with `outcome in (1, 3)`, monotonic `now`, and finite sorted-unique `receipt_nodes`.
  - Outcome `1`: increments `missions[str(node_id)]` saturating at `UINT32_MAX`; mints first-clear rewards (`CONTRACT.nodes[str(node)].rewards -> [{id, num}]`) once only when not already in `missions`, not in `receipt_nodes`, and `origin != "missing_legacy"`.
  - Outcome `3`: does not clear or increment node.
  - Both clear `pending` and update `recent_report`. Duplicate `settle` with `pending=None` raises `ValueError`.
- **`complete_puzzle(state, node, now, *, receipt_nodes=()) -> (state, effects)`**:
  - Accepts only the 19 `type == 2` logical nodes with all `pre_id` in `missions`.
  - Every valid call increments `missions[str(node)]` saturating at `UINT32_MAX` (no permanent body-level dedup blocking repeat play); first-clear reward dedups only via `missions`, finite `receipt_nodes`, and `origin != "missing_legacy"`.
- **`set_mark(state, key, now) -> (state, effects)`**:
  - Accepts known marks `1 .. 10` with monotonic `now` and no prerequisite fabrication; duplicate mark returns unchanged `revision` and `last_time` with `changed=False`.
- **`claim_points(state, reward_ids, now, point, *, receipt_ids=()) -> (state, effects)`**:
  - Rejects `origin == "missing_legacy"`.
  - Validates non-empty unique Skuld point reward IDs (`32120101 .. 32120110`), all with `activity_id == 321201` and `need_item_id == 76`, `0 <= point <= INT32_MAX`, `point >= need` for every item without deducting `point`, and whole-batch atomicity against `claimed_points` and finite sorted-unique `receipt_ids`.
  - Aggregates `reward_item_list` canonically sorted ascending by `item_id` with `uint32` sum overflow guard, appends confirmed IDs canonically into sorted `claimed_points`, and outputs `point_receipts` for outer `60107` push.
