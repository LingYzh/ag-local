# Modern Newbie Version-3 Core Reducer Contract

This document defines the isolated pure finite claims reducer implemented in [`v5_server/business/h09_newbie_v3.py`](file:///D:/ag-local/v5_server/business/h09_newbie_v3.py) and tested in [`tests/network/test_h09_newbie_v3.py`](file:///D:/ag-local/tests/network/test_h09_newbie_v3.py).

## 1. Scope & Non-Goals

- Imports only Python standard library modules (`copy`, `hashlib`, `json`, `re`, `typing`, `uuid`) and [`v5_server/business/h09_newbie_v3_data`](file:///D:/ag-local/v5_server/business/h09_newbie_v3_data.py). No QA file reads, Lua execution, SQL, RNG, clocks, wallet mutations, or existing module edits.
- `RULES_SHA256`: `72a43fe4d983ec665b42784db8a90655a98fba48f52d54a98f379249db6dcc8f` (binds `DATA_SHA256`: `ef96576d47e35202f78a3269ce813270893d4f81f90f8927aaa90c4416690140`).
- Explicitly outside this pure layer: hero ownership/duplicate-to-18-fragment conversion (`1037/1011/1019/1027/1080`), level-60 servant UID allocation (`2540999`), paid `newbie_recharge_reward` ownership, SQL CAS persistence, type-10 offer UI/completion gates, and native live notification/ACK ordering for `59011`.

## 2. State & Effect Schemas

- **`STATE_KEYS` (exact 13 keys, finite acyclic JSON tree <= `65536` bytes)**:
  - `version`: strict `int == 1`
  - `save_id`: canonical lowercase RFC-4122 UUID4 string
  - `revision`: strict `int`, `0..2^64-1`
  - `last_time`: strict `int`, `0..2^32-1`
  - `newbie_version`: strict `int == 3`
  - `trigger_time`: strict `int`, `0..2^32-1`
  - `completed_time`: strict `int`, `0..2^32-1`
  - `phase_floor`: strict `int`, `1..7`
  - `sign_times`: `None | int (0..14)`
  - `last_sign_time`: `None | int (0..2^32-1)`
  - `claimed_levels`: `None | strictly ascending unique list[int] subset of {20, 30, 40, 50, 60}`
  - `claimed_points`: `None | strictly ascending unique list[int] subset of {1..7}`
  - `origin`: `"fresh" | "captured" | "missing_legacy"`

- **`EFFECT_KEYS` (exact 7 keys, finite acyclic JSON tree <= `65536` bytes)**:
  - `action`: `"activate" | "claim_sign" | "claim_level" | "claim_progress" | "graduate"`
  - `changed`: strict `bool`
  - `rewards`: `list[{"id": pos_int, "num": pos_int}]` (`[]` for `activate`/`graduate`; raw configured items for claims)
  - `sign_receipts`: `list[int]` (`[slot]` on `claim_sign`, else `[]`)
  - `level_receipts`: `list[int]` (`[level]` on `claim_level`, else `[]`)
  - `point_receipts`: `list[int]` (`[tier_id]` on `claim_progress`, else `[]`)
  - `response`: `None` for `activate`/`graduate`; `{"result": 0, "reward_list": ...}` for `claim_sign`/`claim_level`/`claim_progress` (matching `p59_pb.sc_59013`, `sc_59005`, `sc_59015`)

## 3. Pure APIs & Policies

- **`init(save_id, now, *, provider=None, fresh=False) -> state`**:
  - Construction allows `now == 0` (`0 <= now <= UINT32_MAX`).
  - Accepts only the **owned-field projection** of `sc_59011`: required `{completed_time, max_phase, version_id==3}`, optional `{trigger_time, newbie_sign, newbie_level_reward, got_pt_id_list}`. Rejects unknown keys including `newbie_recharge_reward`, explicit `None` block values, duplicate IDs, booleans, and non-version-3 records.
  - `fresh=True`: accepts `None` or dormant phase-1 unclaimed provider (all blocks present except protobuf-omissible `trigger_time` / `got_pt_id_list`, and present `newbie_level_reward={}` allowed as `[]`). `max_phase=0` is rejected on `fresh=True`.
  - `fresh=False, provider=None`: constructs `origin="missing_legacy"` with `sign_times=last_sign_time=claimed_levels=claimed_points=None`, `trigger_time=completed_time=0`, `phase_floor=1`.
  - `fresh=False, provider={...}`: constructs `origin="captured"`. Normalizes `max_phase=0 -> phase_floor=1`; preserves `completed_time`, claims, and `phase_floor` verbatim. Omitted `newbie_sign` leaves `sign_times=last_sign_time=None`; omitted `newbie_level_reward` leaves `claimed_levels=None`; present `newbie_level_reward={}` maps to `[]`; omitted top-level `got_pt_id_list` maps to `[]`. Positive `last_sign_timestamp` lifts `init` `last_time` watermark. Nonzero `now_sign_times` with `last_sign_timestamp=0` is preserved and only denies `claim_sign`.

- **`validate(state) -> state`**: enforces exact keys, strict types/bounds, cycle/depth/64KiB limits, and origin-specific invariants; returns a deep-detached copy.

- **`render(state, now) -> dict | None`**: requires `now` uint32 `>= state["last_time"]` (allowing `0` when `last_time == 0`). Returns `None` for `missing_legacy`; otherwise returns owned `59011` fields with `max_phase = phase_floor if trigger == 0 or now < trigger else max(phase_floor, min(7, max(1, day(now) - day(trigger) + 1)))`, omitting unknown `newbie_sign` / `newbie_level_reward` blocks and never emitting `newbie_recharge_reward`.

- **`activate(state, stage_id, now) -> (new_state, effect)`**: server-only accepted-fact API. Requires `origin == "fresh"`, `stage_id == 1030007`, positive monotonic `now` (`now >= last_time`) strictly below `2461420799`. First activation sets `trigger_time=now`, `completed_time=2461420799`, `last_time=now`, `revision += 1`. Any already positive `trigger_time` (including post-graduation) is an exact no-op (`changed=False`, timestamps and `revision` unchanged).

- **`claim_sign(state, now, *, receipt_signs=()) -> (new_state, effect)`**: requires active state (`trigger_time > 0` and `trigger_time <= now < completed_time`), positive monotonic `now`, known sign state, `last_sign_time > 0` whenever `sign_times > 0`, next slot `sign_times + 1` in `1..14`, `day(last_sign_time) < day(now)` at UTC+8 05:00 (`(ts + 10800) // 86400`), and next slot absent from strictly ascending `receipt_signs`. No missed-day backfill.

- **`claim_level(state, level, user_level, now, *, receipt_levels=()) -> (new_state, effect)`**: requires active state under modern `completed_time` window (NOT legacy 60-day check), positive monotonic `now`, known `claimed_levels`, configured `level in {20, 30, 40, 50, 60}`, `user_level >= level`, and `level` absent from both `claimed_levels` and strictly ascending `receipt_levels`.

- **`claim_progress(state, tier_id, main_claimed_ids, now, *, receipt_points=()) -> (new_state, effect)`**: requires active state, positive monotonic `now`, `tier_id in 1..7`, `main_claimed_ids` strictly ascending unique subset of `91` type-603 IDs with `len >= threshold`, and `tier_id` absent from `claimed_points` and strictly ascending `receipt_points`.

- **`graduate(state, completed_task_ids, now) -> (new_state, effect)`**: strictly validates `completed_task_ids` (ascending unique subset of `315` curriculum IDs; rejects type-10/bool/unsorted/duplicates) and positive monotonic `now` even on no-op. Returns exact no-op (`changed=False`) when `missing_legacy`, inactive, or missing any of the `315` curriculum IDs, `14` sign slots, `5` level claims, or `7` progress claims. When all prerequisites are satisfied on an active state, requires `now > trigger_time`, sets `completed_time = now - 1`, `last_time = now`, `revision += 1`, and preserves all claim sets untouched.

- All changing transitions reject `revision == UINT64_MAX` overflow and all duplicate/invalid calls raise `ValueError` without mutating caller inputs.

## 4. Verification & Discrepancy Notes

- Verified via `D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_newbie_v3_data tests.network.test_h09_newbie_v3 -v` in `D:\ag-local` (14 tests, 14 passed).
- Remaining outer integration risks: live `59011` callback order / ACK behavior, duplicate-hero fragment conversion, servant UID reservation, paid `newbie_recharge_reward` merging, SQL CAS commit, and whether official type-10 offer UI gates graduation later.
