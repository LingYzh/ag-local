# Osiris pure current-state core contract — 2026-11-14

## Scope & Boundaries

The module `v5_server/business/h09_osiris.py` implements the pure synchronous current-state reducer for Osiris Tactical Study (`activity_id = 323801`, `parent_activity = 331001`), backed statically by `v5_server/business/h09_osiris_data.py`.

- **Purity**: No wall clock (`time`, `datetime`), RNG (`random`, `secrets`), file/network/DB I/O (`os`, `pathlib`, `io`, `sqlite3`, `socket`, `subprocess`), SQL, inventory grants, or task mutations. All inputs remain unmodified (`copy.deepcopy` / canonical reconstruction on outputs).
- **Adapter / Battle-Type Boundary**: Upstream Osiris battles use `stage_type == 86` (`qa/upstream-20261109/v5_server/middleware.py`); `type == 603` belongs to Pinball. Battle-type dispatch lives exclusively in the external adapter layer — the pure reducer carries no `stage_type` / `type` field in `request`, `identity`, or `state`.
- **Activity & Scoring Provenance**:
  - `activity_id` is strictly enforced as `323801` (activity `0` and all non-`323801` values are rejected).
  - Sandbox time-bonus scoring uses local rule `private_time_bonus_v1` (`base_point = 800000`, `base_time = 120000`, `base_factor = 5`): not live-server evidence; inherited historical sandbox `stages[...].point` values in captured `sc_68171` snapshots are retained verbatim without local recomputation.
- **Independent Seed & Future Context Alignment**:
  - Osiris reads its own isolated `sc_60201` (`activity_id = 323801`) seed (aligned with `h09_osiris_seed.py` metadata key `-71`, keeping Ash's `sc_60201` isolated).
  - Future context `-70` (`version`, `save_id`, `receipt_points`) integrates cleanly through `claim_points(..., receipt_points=...)`.
  - No server registration, SQL tables, inventory grant engine, or task engine is modified or implemented by this layer.

## Pinned Hashes

| Constant | SHA-256 |
| --- | --- |
| `FIXED_CLIENT_BUNDLE_SHA256` | `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019` |
| `CONTRACT_SHA256` | `ce04d68818921e56a5fd32b06c5eacbbcc232c994e48c23ad6a12aff1f85209d` |
| `NATIVE_STAGES_SHA256` | `5b352ce2d22774464f5164675795c2ecf69387817f6ffa3d62fc403e30c446f8` |
| `NATIVE_CHAPTERS_SHA256` | `77ddf3326d3371836fa91be21a2f52fd23a3951f2818a5d52865edc2a1e30cdd` |
| `NATIVE_HEROES_SHA256` | `8c6006efb9c723d27dcd5b13d6e310e9c58ea93de87c93dd7b20602f73a707a1` |
| `TASKS_SHA256` | `2985670248739adf3b70f8f580b9d56c69da840513c26e2059975c5b420e20b3` |
| `ACTIVITY_ROWS_SHA256` | `d72b6d6a09880986672f8a4fcd486269b4ccf1a5116ad9ae6b067098cbcebfee` |
| `POINT_REWARDS_SHA256` | `100fd242d28ad27a4ff6afd9df99326b3a3ca9e6032690992a0f11394deb1456` |
| `TRIAL_DATA_SHA256` | `67b64bfac8dd9f438476c441a4e648132e5d0b15008001d1256ffe44fd20523d` |
| `SOURCE_PINS_SHA256` | `a7ce3f72621d197b6acfb600082eca99467cf01632da0b833361f93b45f558d4` |
| `DATA_SHA256` (`DATA_SHA`) | `1cbdc435638fd2ce6faa4ab8fb67cae02523675007a4039399a0cdfb795f1030` |
| `RULES_SHA256` | `384cdbe77d44fa1059eb6831eb4aabf1018b76f793c86a7fe401fb259feba429` |

`RULES_CANONICAL_JSON` serializes `RULES_DOCUMENT` with `json.dumps(..., sort_keys=True, separators=(",", ":"), ensure_ascii=True)` and hashes its ASCII bytes to `RULES_SHA256`.

## Exact Schemas

### `state` (`STATE_KEYS`, 11 keys)

| Key | Type & Domain | Notes |
| --- | --- | --- |
| `version` | strict `int == 1` | Schema version |
| `save_id` | lowercase canonical UUID4 `str` | Validated via `UUID(value).version == 4` and exact string equality |
| `revision` | strict `uint64` (`0..UINT64_MAX`) | Increments `+1` on `begin`, `settle`, `claim_points` |
| `last_time` | strict `uint32` (`0..UINT32_MAX`) | Monotonic `now >= last_time` across state transitions |
| `next_attempt` | positive `uint64` (`1..UINT64_MAX`) | Monotonically consumed by `begin` |
| `pending` | `None` or 5-key `identity` | Single open attempt slot (`attempt < next_attempt`) |
| `stages` | `dict[str, stage_record]` | Canonical decimal stage IDs sorted ascending; normal stage `point == 0`; sandbox `point` `uint32` |
| `claimed_points` | `list[int]` | Sorted ascending unique IDs in `32380101..32380118` |
| `mechanic_tasks` | `list[int]` | Sorted ascending unique IDs in `{40103017..40103022}` (conditions `340004..340009`) |
| `origin` | `"fresh"` \| `"captured"` \| `"missing_legacy"` | Set at `init`, immutable thereafter |
| `recent_report` | `None` or 8-key `recent_report` | Bounded single-slot last settled summary; never stores full battle history |

No derived caches or full catalogs (chapters, hero rosters, tasks, point reward tables, or `pass_chapters`) are duplicated inside `state`.

### `stage_record` (`STAGE_RECORD_KEYS`, 3 keys)

Exact keys: `{"stage_id", "pass_time", "point"}`, each strict `uint32`. Normal stages (`rank_activity == 0`) enforce `point == 0`; sandbox stages (`rank_activity == 1`) accept any `uint32`.

### `hero_ref` (`HERO_REF_KEYS`, 2 keys)

Exact keys: `{"hero_id", "hero_type"}` (`hero_type in {1, 2}`):

- `hero_type == 1`: permanent base `hero_id` (validated against `CONTRACT["heroes"]`, stage unlock rules, and explicit `owned_heroes` on `entry`/`begin`).
- `hero_type == 2`: battle-only trial `charactor_id` mapped via `NATIVE_HEROES[hero_id]["hero_id"]` (validated against `NATIVE_HEROES` / `TRIAL_DATA["standard"]` and stage unlock rules; no permanent ownership grant).

### `identity` (`IDENTITY_KEYS`, 5 keys) & `request` (`REQUEST_KEYS`, 4 keys)

- `request`: `{"real_stage_id", "activity_id", "bid", "hero_refs"}`
- `identity`: `{"attempt", "real_stage_id", "activity_id", "bid", "hero_refs"}`

`bid` is a strict `int` in `1 .. (2**52 - 1)` (`MAX_BID = (1 << 52) - 1`).

### `report` (`REPORT_KEYS`, 4 keys)

Exact keys: `{"outcome", "elapsed_ms", "stat_ids", "stat_values"}`:

- `outcome`: strict `int` in `{1, 3}` (`1 = win`, `3 = loss/quit`).
- `elapsed_ms`: strict `uint32`.
- `stat_ids` / `stat_values`: equal-length `list[int]` of length `<= 8`; `stat_ids` unique strict ints in `93..100`; `stat_values` strict non-negative int32 (`0..0x7FFFFFFF`).

### `recent_report` (`RECENT_REPORT_KEYS`, 8 keys)

Exact keys when non-`None`:
`{"identity", "outcome", "elapsed_ms", "stat_ids", "stat_values", "score", "best_score", "mechanic_tasks_added"}`.

- If `pending` exists, `recent_report["identity"]["attempt"] < pending["attempt"]` and `recent_report["identity"]["bid"] != pending["bid"]`.
- Loss (`outcome == 3`) enforces `score == 0`, `best_score == 0`, `mechanic_tasks_added == []`.
- Win (`outcome == 1`) checks `score == _compute_score(stage_id, elapsed_ms)` and, for sandbox stages, checks `best_score == stages[str(stage_id)]["point"] >= score` and `set(mechanic_tasks_added) <= set(state["mechanic_tasks"])`.

### `effect` (`EFFECT_KEYS`, 7 keys)

Unified across `settle` and `claim_points`:

| Key | Type | Value on `settle` | Value on `claim_points` |
| --- | --- | --- | --- |
| `action` | `str` | `"settle"` | `"claim_points"` |
| `changed` | `bool` | `True` | `True` |
| `notifications` | `list[tuple[int, str, dict]]` | See below (`[]` on loss/quit) | `[(60107, "p60_pb.sc_60107", {"reward_info_list": point_receipts})]` |
| `rewards` | `list[{"id": int, "num": int}]` | `[]` | Merged native `reward_item_list` entries sorted ascending by `id`, verified `<= UINT32_MAX` |
| `point_receipts` | `list[int]` | `[]` | Sorted ascending newly claimed reward IDs |
| `mechanic_tasks_added` | `list[int]` | Sorted ascending newly unlocked mechanic task IDs | `[]` |
| `response` | `dict \| None` | `None` | `{"result": 0, "reward_list": rewards}` |

No absolute wallet or inventory-asset frames (`15009`, `17009`, `17023`) are ever emitted.

### Providers (`PROVIDER_68171_KEYS`, `POINT_PROVIDER_60201_KEYS`)

- `provider` (`sc_68171`): `None` or exact 2-key dict `{"pass_stages": list[stage_record], "pass_chapters": list[int]}`.
  - `pass_stages`: unique known stage IDs with exact 3-key `stage_record` rows (`point == 0` for normal stages).
  - `pass_chapters`: unique known **lesson** chapter IDs (`{1..6}` only; chapter `7` rejected), required to be a subset of complete lesson chapters derived from `pass_stages` (`set(pass_chapters) <= derived_chapters`). Missing earlier chapters in legacy snapshots are tolerated, and `render()` always derives full complete lesson chapters; missing stages are never fabricated.
- `point_provider` (`sc_60201`): `None` or exact 3-key dict `{"activity_id", "point", "reward_list"}`.
  - `activity_id` must be strict `323801`; any other activity ID (including `0`) raises `ValueError` so another activity's `sc_60201` is never mistaken for Osiris.
  - `point` is strict `int` in `0..18`, and must equal the unique cleared normal stage count whenever `provider` is present.
  - `reward_list` contains unique known tier IDs in `32380101..32380118` (returned sorted ascending in `state["claimed_points"]`).

## Public APIs & Transition Rules

1. `init(save_id, now, *, provider=None, point_provider=None, fresh=False) -> dict`
   - `fresh=True`: accepts `None` or empty zeroed providers (`pass_stages=[]`, `pass_chapters=[]`, `point=0`, `reward_list=[]`); rejects any inherited stages, chapters, non-zero points, or claimed rewards; sets `origin = "fresh"`.
   - `fresh=False` with both valid `provider` and valid `323801` `point_provider` (matching normal clear count): sets `origin = "captured"`.
   - `fresh=False` missing either `provider` or `point_provider`: sets `origin = "missing_legacy"` while preserving whichever trusted stages or claimed IDs were provided.
2. `validate(state) -> dict`
   - Strictly validates every field, type (`bool` rejected wherever `int` is expected), key canonicalization, origin invariant (`fresh` at `revision == 0` must be empty), `pending`, and `recent_report`; returns a deep-detached canonical copy.
3. `render(state) -> dict`
   - Returns `sc_68171` `{"pass_stages": [...], "pass_chapters": [...]}` derived deterministically from `state["stages"]`.
4. `point_payload(state) -> dict`
   - Returns `sc_60201` `{"activity_id": 323801, "point": derived_normal_clear_count, "reward_list": list(claimed_points)}`. Point count equals unique cleared stages among the 18 normal stages (`0..18`) and is never deducted.
5. `entry(state, stage, activity, hero_refs, *, owned_heroes=()) -> int`
   - Verifies known stage, strict `activity == 323801`, `pre_stage`, all 18 normal stages for any sandbox stage (`5260114..5260164`), and lineup (`1..3` members, slot 0 `charactor_type == 1`, slots 1..2 `charactor_type == 2`, unlocked via `initial_unlock == 1` or cleared stage `unlock_charactor`, explicit `owned_heroes` for `hero_type == 1`, catalog mapping for `hero_type == 2`, unique resolved baseHero IDs). Returns normalized `int` `real_stage_id`.
6. `begin(state, request, now, *, owned_heroes=()) -> dict`
   - Checks monotonic `uint32` `now`, `uint64` overflow (`revision < UINT64_MAX`, `next_attempt < UINT64_MAX`), non-reuse of `bid` against both `pending` and `recent_report`, and full `entry` rules; opens or replaces the cold orphan `pending` slot and returns `new_state`.
7. `settle(state, identity, report, now, *, limited_active=False) -> tuple[dict, dict]`
   - Requires `identity` to match active `pending`, validates monotonic `now`, `uint64` `revision < UINT64_MAX`, and strict `report` shape.
   - `outcome == 3` (loss/quit): clears `pending`, updates `recent_report` / `revision` / `last_time`, leaves stages/points/tasks untouched, emits `[]` notifications.
   - `outcome == 1` (win):
     - Normal repeat clear updates `pass_time` with `point = 0`.
     - Sandbox score = `800000 + max(120000 - elapsed_ms, 0) * 5` if `elapsed_ms > 0` else `800000` (capped at `UINT32_MAX`); updates `stages[str(stage_id)]` iff first clear or `current_score >= prev_point` (`>=` updates `pass_time` too); lower scores preserve historical best in `stages` while `sc_68177` always emits the current run result.
     - Mechanic flags (`340004..340009` -> task IDs `40103017..40103022`) are evaluated solely on `outcome == 1` + sandbox stage + `limited_active is True` against counter records `93..98`.
     - Notifications push order on win: optional `sc_68173` (first stage clear only) -> optional `sc_68175` (newly completed lesson chapter(s)) -> always `sc_68177` (`pass_stage: current`) -> `sc_60105` + `sc_60201` (only when unique normal clear count increased).
8. `claim_points(state, ids, now, *, receipt_points=()) -> tuple[dict, dict]`
   - Refuses `origin == "missing_legacy"`, monotonic rollback, `revision >= UINT64_MAX`, non-list/tuple/empty/duplicate/unknown/bool `ids`, insufficient derived clear count, or unsorted/duplicate `receipt_points`.
   - Atomic batch: rejects the entire call with zero partial state update if any requested ID already appears in `state["claimed_points"]` (no inherited backfill) or in `receipt_points`.
   - Never deducts derived clear count; merges `reward_item_list` quantities by ascending item ID with `UINT32_MAX` sum check; records sorted ascending `point_receipts` and emits `(60107, "p60_pb.sc_60107", {"reward_info_list": point_receipts})`.

## Verification

Command executed from `D:\ag-local`:

```powershell
D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_osiris tests.network.test_h09_osiris_data -v
```

Result: `Ran 19 tests ... OK` (9 reducer tests in `tests.network.test_h09_osiris` + 10 catalog tests in `tests.network.test_h09_osiris_data`, 0 skipped, 0 failures).
