# Osiris Projector Contract (2026-11-14)

- Module: `v5_server/business/h09_osiris_projector.py`
- Pure dependency: `v5_server/business/h09_osiris.py` (`ENGINE_RULES_SHA256 = 384cdbe77d44fa1059eb6831eb4aabf1018b76f793c86a7fe401fb259feba429`)
- Data dependency: `v5_server/business/h09_osiris_data.py` (`DATA_SHA256 = 1cbdc435638fd2ce6faa4ab8fb67cae02523675007a4039399a0cdfb795f1030`)
- Item grant rules: `v5_server/business/h08_item_grant_rules.py` (`GRANT_RULES_SHA256 = ff33a8b77fabbe83a175bded6604196b46868322609e9dad8898ff89576e70b4`)
- Seed metadata dependency: `v5_server/business/h09_osiris_seed.py` (`SEED_RULES_SHA256 = 1ce14682fb86951883f91538e3aefb777897d6dffed10c84c91ee6876f08691c`, `SEED_KEY = -71`)
- Projector rules hash: `RULES_SHA256 = 17e3774e347696d35cd6e0ca2791a2a39744dfaf92d1cfc016593b5825c1cb73`

## 1. Protocol Registration & Boundary Metadata

- `PROVIDER_COMMAND = 68171` (`PROFILE_PROVIDER_COMMAND = 32009`)
- `REPLAY_KEY = (68171, 'osiris-v1')`
- `TRANSACTION_KINDS = frozenset({'osiris_v1'})`
- `ACTIVITY_ID = 323801`
- `RPC_SPECS = {}`
- `NO_TASK_EFFECT = True`
- `RENDER_LAST = True`
- `DEPENDENCY_PROVIDER_COMMANDS = (32009, 15009, 17009, 17007)`
- `EXTRA_PROVIDER_COMMANDS = (32009,)` (explicitly excludes generic `60201` to avoid Ash cross-contamination)
- `ACTIONS = ('begin', 'settle', 'point_claim')`
- `MAX_STATE_BYTES = 64 * 1024`
- `allowed_targets(values=None) -> {'osiris_v1': {323801}}`

Purity invariants:
- No clock, RNG, filesystem/QA-path reads, `BattleSessions`, `HistoryView`, direct SQLite access, RPC registration, or reads/writes of generic `values[60201]`.
- `preview()` does not mutate the projector or caller `own`, `values`, `balances`, `sources`, `tx`.
- `apply()` mutates only the projector instance plus caller `balances` and `sources` in place (rejecting `balances is sources`; never mutating caller `own`, `values`, or `tx`).

## 2. Persisted Projector Shape & Seed Isolation (`values[68171]`, `values[-71]`)

`Projector(values)` stores exact 7 persisted attributes (`_PROJECTOR_FIELDS`):
- `_provider`: `dict | None` (validated `values.get(68171)` before first transition, or current `engine.render(_state)` after transitions)
- `_points_provider`: `dict | None` (isolated Osiris `60201` payload read exclusively via `values[-71]` using `h09_osiris_seed.read_metadata(values)` when `-71` is present, or `None` when `-71` is absent; updated to `engine.point_payload(_state)` after transitions)
- `_fresh`: `bool` (`True` only when `values.get(0) == {'fresh_policy_version': 10}`; non-dict `values[0]` raises `ValueError`)
- `_state`: `dict | None` (`None` before first committed `osiris_v1` transaction; validated 11-key `h09_osiris` state dict afterwards)
- `_provider_updates`: `dict[int, dict]` (`{}` by default, or `{32009: <updated profile dict>}` only during a `point_claim` transaction in which `h08_item_grants.grant_rewards` produced a real `32009` update)
- `_effects`: `dict` (`{}` before first transition, exact 11-key wrapper dict after transition)
- `_changed`: `bool` (`bool(effects['changed'])`)

Capture and validation rules (`validate_current` / `_validate_effects`):
- When `_state is None`: `_changed` must be `False`, `_effects == {}`, `_provider_updates == {}`; cold `engine.init(..., 0)` verifies snapshot consistency (internal timestamp `0` remains valid during construction and detached rendering).
- When `_state is not None`:
  - Must have non-empty `_effects` (`bool(_effects)`), `_changed is True`, and `effects['changed'] is True`.
  - `_provider == engine.render(canonical)`, `_points_provider == engine.point_payload(canonical)`, and `effects['after_sha256'] == canonical_sha256(canonical)`.
  - `effects['point_receipts']` must be a subset of `state['claimed_points']`.
  - `effects['mechanic_tasks_added']` must contain strictly known `engine.MECHANIC_TASK_IDS` and be a subset of `state['mechanic_tasks']`.
  - `begin` forbids non-empty `rewards`, `items`, `point_receipts`, `mechanic_tasks_added`, `notifications`, and requires `response is None`.
  - `settle` forbids non-empty `rewards`, `items`, `point_receipts`, requires `response is None`, and forbids `60107`/`17023` grant notifications.
  - `point_claim` forbids non-empty `mechanic_tasks_added`, requires non-empty `point_receipts`, and requires `effects['rewards'] == effects['items'] == response['reward_list']` to equal the exact native `POINT_REWARDS` merge over `effects['point_receipts']` (never recomputed across all `state['claimed_points']`).
  - Non-empty `_provider_updates` is permitted solely on a changed `point_claim` whose `effects['rewards']` contains a profile item (never attached to `begin`/`settle`).
- Generic `values[60201]` is never consulted as a fallback when `values[-71]` is absent; non-fresh saves missing either `68171` or `-71` initialize as `origin = 'missing_legacy'`.
- Wrong-activity payloads in `-71` or corrupted `68171`/`-71` fail strictly at construction.

## 3. Server-Only Context (`values[-70]`) & Historical Replay

- `current(values, balances, sources, now)`, `make_intent(...)`, and `_run_transaction(...)` require server-only `values[-70]` with exact 4 keys:
  - `version`: `1`
  - `save_id`: lowercase canonical UUID4 string (must match initialized `_state['save_id']` if `_state is not None`)
  - `receipt_points`: strictly ascending unique list of known Osiris point tier IDs (`32380101..32380118`)
  - `limited_active`: strict `bool`
- `make_intent(...)` snapshots `values[-70]` into `tx['request']['context']` at intent creation time.
- Wire `body` must never smuggle `context` (`validate_intent` enforces exact key sets per action).
- Replay (`preview` / `apply`) verifies both live `values[-70]['save_id']` and frozen `tx['request']['context']['save_id']` match the save's `save_id`, and evaluates `settle` (`limited_active`) and `point_claim` (`receipt_points`) strictly from the frozen `tx['request']['context']` rather than live `values[-70]`.

## 4. Intent Envelope, Hero Extraction, and Action Bodies

Transaction envelope (`validate_intent` / `validate_transaction`, `make_intent`, `current`):
- Exact keys: `{'kind', 'target_id', 'items', 'timestamp', 'request'}`
- `kind == 'osiris_v1'`, `target_id == 323801`, `1 <= timestamp <= UINT32_MAX` (role protocol `current`, `make_intent`, and `validate_intent` strictly require positive u32 timestamps)
- `items`: `[]` for `begin`/`settle`; non-empty unique `{'id', 'num'}` items matching `effects['items']` for `point_claim`
- `request` exact keys: `{'action', 'body', 'context', 'before_sha256', 'after_sha256', 'effect_sha256'}`

Action bodies and `own` handling:
- `begin`: exact `{'real_stage_id', 'activity_id', 'bid', 'hero_refs'}`. Extracts unlocked permanent base heroes solely from `own['hero_info_list']` where `unlock` is strict int `1`; missing `'hero_info_list'` (e.g. `own == {}`) yields `owned_heroes = ()`, permitting pure `hero_type=2` trials while rejecting `hero_type=1`; malformed/duplicate rows or non-int/non-(0,1) `unlock` values fail strictly. Trial heroes never mutate `own`.
- `settle`: exact `{'identity', 'report'}` (`identity` exact 5 keys `attempt, real_stage_id, activity_id, bid, hero_refs`; `report` exact 4 keys `outcome in (1, 3), elapsed_ms, stat_ids, stat_values`). Mints zero stage/cash rewards.
- `point_claim`: exact `{'ids'}` (non-empty unique list of known `32380101..32380118` IDs).

## 5. Wallet Limits, Grants (`32009`), and Render Isolation

- Points equal unique cleared normal stages (`0..18`), derived solely from `stages` state — never read from wallet items or generic `values[60201]`.
- `point_claim` rewards (`1`, `2` -> `15009`; `40103` -> `17009`; tier-18 `7020` type `22` -> `32009.tag_info_list`) execute exclusively through `h08_item_grants.grant_rewards` on `h07_gear_rpc.preview_values_with_balances(values, balances, sources)`.
- Wallet enforcement:
  - Missing initial balances default to `0` (`sources` populated by `grant_rewards` result).
  - Pre-existing balance items in `balances` require matching `sources` (`15009` or `17009`).
  - `15009` currencies enforce `INT32_MAX` cap; `17009` materials enforce `UINT32_MAX` cap.
  - Asserts `result.own == own` and `set(result.provider_updates) <= {32009}`.
- `render_into(values)` and `replay_into(values)` (`RENDER_LAST = True`) only update `values[68171]` with canonical `engine.render(...)`, never touching `32009` or `60201`.

## 6. Effects DTO and Notifications Schema

`private_response_dto() -> {'effects': dict, 'changed': bool, 'state': dict | None}` (`<= 65536` UTF-8 JSON bytes), where `effects` has exact 11 keys:
- `action`, `changed`, `before_sha256`, `after_sha256`, `context_sha256`
- `rewards`, `items` (`== rewards`)
- `point_receipts`, `mechanic_tasks_added`, `response` (`None` on `begin`/`settle`; `{'result': 0, 'reward_list': ...}` on `point_claim`)
- `notifications`: preserved 3-tuples strictly within `{17023: 'p17_pb.sc_17023', 68173: 'p68_pb.sc_68173', 68175: 'p68_pb.sc_68175', 68177: 'p68_pb.sc_68177', 60105: 'p60_pb.sc_60105', 60107: 'p60_pb.sc_60107', 60201: 'p60_pb.sc_60201'}` (`60201` restricted to `activity_id == 323801`; tier-18 `17023` profile notification appended after engine `60107`; never emits `68171` or wallet `17023`).
