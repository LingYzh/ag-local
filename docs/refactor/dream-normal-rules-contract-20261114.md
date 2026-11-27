# Ordinary Dream 3/4 Pure Reducer Contract (`h09_dream_normal_rules`)

- Implementation: [h09_dream_normal_rules.py](file:///D:/ag-local/v5_server/business/h09_dream_normal_rules.py)
- Static catalog (read-only): [h09_dream_normal_data.py](file:///D:/ag-local/v5_server/business/h09_dream_normal_data.py) (`DATA_SHA256 = b68b9125e454425f4731837421177360a6b4b0c1748e8d4563efc5ba684926db`)
- Focused tests: [test_h09_dream_normal_rules.py](file:///D:/ag-local/tests/network/test_h09_dream_normal_rules.py)
- Scope: Pure deterministic reducer only (no RNG, no wall clock, no SQLite writer, no file I/O).

## 1. Pure `_dream_normal_state` Schema (`version == 1`)

All dict keys are strings so the structure remains a clean JSON tree for schema-v4 `WeeklyProjector` persistence (`tree_info` compatible).

```json
{
  "version": 1,
  "period_id": 1794430800,
  "daily_id": 1794430800,
  "area_id": 3,
  "rosters": {
    "3": [5001, 5002],
    "4": [5009, 5010, 5023]
  },
  "groups": {
    "5001": {
      "group_id": 5001,
      "finish_stage": 0,
      "used_heroes": [],
      "last_heroes_cfg": [0, 0, 0],
      "star_info": [],
      "unlock_timestamp": 0
    }
  },
  "claimed": [],
  "use_times": 0,
  "generation": 0
}
```

### Field Invariants

- `version`: exact `int` `1` (`bool` rejected everywhere via `type(x) is int`).
- `period_id`: positive `uint32` canonical Thursday `05:00:00 UTC+8`.
- `daily_id`: positive `uint32` canonical `05:00:00 UTC+8` with `period_id <= daily_id < period_id + 604800`.
- `area_id`: exact `int` `3` or `4`.
- `rosters`: exact keys `{"3", "4"}`.
  - `"3"`: 2 distinct valid Area 3 group IDs (`5001..5006`).
  - `"4"`: 3 distinct valid Area 4 group IDs (`5009, 5010, 5023..5026`).
- `groups`: `dict` with `<= 5` string keys (`str(gid)`), subset of the union of `rosters["3"]` and `rosters["4"]`.
  - Row exact keys: `group_id`, `finish_stage`, `used_heroes`, `last_heroes_cfg`, `star_info`, `unlock_timestamp`.
  - `finish_stage`: `0` or one of that group's 5 catalog stages.
  - `used_heroes`: `<= 1024` unique positive `uint32` hero IDs; pairwise disjoint across groups within the same area (`3` internal disjointness, `4` internal disjointness; sharing across Area 3 and Area 4 is allowed).
  - `last_heroes_cfg`: exact 3 `uint32` slots including `0`, with non-zero slots unique.
  - `star_info`: `<= 5` unique `stage_id` entries belonging to that group; each entry has exact keys `{"stage_id", "star_list"}` where `star_list` has exact 3 bits in `(0, 1)`. Progress dicts (`star_id`/`now_progress`/`need_progress`/`is_achieve`) are strictly rejected.
  - `unlock_timestamp`: `uint32`.
- `claimed`: strictly ascending unique list of valid reward star tiers from the union of Area 3 and Area 4 reward tables (`VALID_REWARD_STARS`), shared across both areas for the period.
- `use_times`: `uint32`, shared across Area 3 and Area 4.
- `generation`: `uint64`.

## 2. Stage Admission, Replay, & Frozen APC Seam Resolution

1. **No Server Prerequisite Unlock Gate**: Per [weekly-gap-inventory.md](file:///D:/ag-local/qa/resume-20261114/weekly-gap-inventory.md) and frozen APC dispatch, `begin` and `complete` validate only that `stage_id` resolves uniquely to a boss group inside the current active `rosters[str(area_id)]` (alongside 1..3 unique positive `hero_ids`, current-area cross-group `used_heroes` locks, matching `period_id`, and matching `generation`). Players may enter any stage in any order (e.g., entering stage 5 first, or replaying stage 1 after clearing stage 5) and may replay already-cleared stages. Client UI prerequisite visibility remains to be verified on live client sessions; the server reducer intentionally enforces no guessed prerequisite chain.
2. **Stage Overwrite Semantics**: On `complete(..., outcome=1)`, `use_times` increments by 1, `finish_stage` is set to the actual `stage_id` just cleared, `used_heroes` is replaced non-cumulatively with the battle's `hero_ids`, and `star_info` overwrites the entry for that `stage_id` with the newly evaluated `[b1, b2, b3]` bits (even if lower than a previous clear), while leaving all other stages' bits untouched. On `complete(..., outcome=3)`, only `generation` increments (`+1`).
3. **Persistent Bits vs Transient `54033` Progress**:
   - Persistent state (`star_info`) stores ONLY `{"stage_id": uint32, "star_list": [b1, b2, b3]}` bit lists and rejects progress dicts.
   - `adopt` preserves valid earned `star_list` bits and NEVER synthesizes `[1, 1, 1]` from `finish_stage > 0` when `star_info` is empty.
   - `evaluate(stage_id, outcome, elapsed_ms, dead_count)` returns `(bits, progress_rows)` where `progress_rows` are 3 `p54_pb.star` dicts for `sc_54033` (`star_id` 1..3, `need_progress = 1`, `now_progress = is_achieve = bit`):
     - `outcome == 1` (win): bit 1 = `1` (clear), bit 2 = `int(dead_count <= 1)`, bit 3 = `int(elapsed_ms <= 180000)`.
     - `outcome == 3` (loss/quit): `bits = [0, 0, 0]` and all 3 `54033` rows have `now_progress = 0, need_progress = 1, is_achieve = 0`.

## 3. Canonical `RULES_DOCUMENT` & `RULES_SHA256`

`RULES_DOCUMENT` is defined directly in-code as a structured `dict` (zero file I/O) binding `DATA_SHA256`, state/provider schemas, strict type/bound rules, calendar advance/rollback semantics, stage identity & no-prerequisite policy, team ownership & cross-group locks, star evaluation & replay overwrite semantics, cross-area shared claims & reset guards, and `generation` rules. `RULES_SHA256` is the SHA-256 hex digest of canonical JSON `json.dumps(RULES_DOCUMENT, ensure_ascii=False, sort_keys=True, separators=(",", ":"))`.

## 4. Public Functions & `generation` Policy

All functions treat all input arguments as immutable, return detached copies, and raise `ValueError("dream-normal-...")` on any schema, type, bound, area, roster, stage, ownership, lock, period, claim, reset, or generation violation.

| Function | Signature | Behavior & `generation` Effect |
| --- | --- | --- |
| `validate` | `validate(state) -> state` | Full structural & semantic check; returns detached copy. |
| `initial` | `initial(period_id, daily_id, area_id, rosters) -> state` | Initializes fresh 5-group state from trusted `rosters`; `generation = 0`. |
| `adopt` | `adopt(provider, period_id, daily_id, rosters) -> state` | Validates `45001`-like provider, keeps visible roster/bits/claims/`use_times`, normalizes empty `[]` `last_heroes_cfg` to `[0, 0, 0]`, fills the other area from `rosters`, rejects invalid or unknown-with-progress providers; `generation = 0`. |
| `provider` | `provider(state) -> dict` | Projects current area's roster rows plus shared `receive_star_list` (`claimed`) and `use_times` to `sc_45001` shape. |
| `select` | `select(state, area_id) -> state` | Switches active area `3 | 4` preserving all progress in both areas; increments `generation + 1` only when `area_id` actually changes. |
| `team` | `team(state, group_id, heroes_cfg, owned) -> state` | Validates current-area `group_id`, exact 3-slot config, `owned` membership for non-zero slots, and current-area cross-group `used_heroes` locks; `generation` unchanged. |
| `begin` | `begin(state, stage_id, hero_ids, period_id, generation) -> state` | Verifies `period_id`, `generation`, unique `stage_id` in current-area roster, 1..3 unique positive `hero_ids`, and cross-group locks (any stage order/replay allowed); increments `generation + 1`. |
| `complete` | `complete(state, stage_id, hero_ids, period_id, generation, outcome, elapsed_ms, dead_count) -> state` | Re-verifies stage identity/lineup/locks/`period_id`/`generation`; always increments `generation + 1`. On `outcome == 3` changes nothing else. On `outcome == 1` increments `use_times`, sets `finish_stage = stage_id`, replaces `used_heroes`, and overwrites `stage_id` `star_list` with actual `bits` without touching other stages. |
| `reset` | `reset(state, group_id) -> state` | Rejects if `claimed` is non-empty (any area). Clears `finish_stage`, `used_heroes`, and `star_info` for `group_id` while preserving `last_heroes_cfg` and `use_times`; increments `generation + 1`. |
| `claim` | `claim(state, star) -> (state, reward_items)` | Requires `star` in current area's reward table, total stars in current area `>= star`, and `star not in claimed`. Appends `star` ascending, increments `generation + 1`, and returns `[{"id": int, "num": int}, ...]`. |
| `evaluate` | `evaluate(stage_id, outcome, elapsed_ms, dead_count) -> (bits, star_rows)` | Pure 3-star evaluation for catalog stages (`p45_pb` bits and `p54_pb.star` rows). |
| `advance` | `advance(state, period_id, daily_id, rosters=None) -> state` | Rollback leaves watermarks and state untouched. Same-period newer day clears `use_times` and preserves `groups`/`claimed`/`generation`. Newer period requires valid `rosters`, resets all `groups`/`claimed`/`use_times`, keeps `area_id`, and increments `generation + 1`. |

## 5. Root Integration Boundary

- Root wires RPC handlers (`45001` / `45004` / `45006` / `45110` / `54030` / `54032` / `54033`), battle `enter`/`settle`, server-side RNG roster selection, hero ownership sets, and `WeeklyProjector._dream_normal_state` + schema v4 SQLite persistence.
- Permanent reward dedup receipts remain owned by root (`["weekly_dream_normal_claim", star, period_id]`).
