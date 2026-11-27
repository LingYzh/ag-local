# Skuld Projector Contract (2026-11-14)

- Module: `v5_server/business/h09_skuld_projector.py`
- Pure dependency: `v5_server/business/h09_skuld.py` (`ENGINE_RULES_SHA256 = 34a4722369bd1855a50b9999f3c9fbac3ae66a02d79ff272fb8eb26d340c41e7`)
- Data dependency: `v5_server/business/h09_skuld_data.py` (`DATA_SHA256 = b40b8e9ad94aef9f039db2262c828e223d5703913ee4d3776cfa5361cd7ec785`)
- Item grant rules: `v5_server/business/h08_item_grant_rules.py` (`RULES_SHA256 = 063be37ff9a91371588671f666e2f69423ef3ed67f6f1ec2e764c83ba24acba3`)
- Projector rules hash: `RULES_SHA256 = 36255c81df5d69b877c917db1c1abb3414d2d09d206a41111a01f348bca6348b`

## 1. Protocol Registration & Boundary Metadata

- `PROVIDER_COMMAND = 24051` (`ARCHIVES_PROVIDER_COMMAND = 24043`, `PROFILE_PROVIDER_COMMAND = 32009`, `POINT_PROVIDER_COMMAND = 15009`, `POINT_ITEM_ID = 76`)
- `REPLAY_KEY = (24051, 'skuld-v1')`
- `TRANSACTION_KINDS = frozenset({'skuld_v1'})`
- `RPC_SPECS = {}`
- `NO_TASK_EFFECT = True`
- `RENDER_LAST = True`
- `DEPENDENCY_PROVIDER_COMMANDS = (24043, 32009, 15009, 17009, 17007)`
- `EXTRA_PROVIDER_COMMANDS = (32009,)`
- `ACTIONS = ('begin', 'settle', 'puzzle', 'mark', 'point_claim')`
- `ACTIVITY_ID = 321201`
- `MAX_STATE_BYTES = 64 * 1024`
- `allowed_targets(values=None) -> {'skuld_v1': {321201}}` (unconditional finite mode capability; eligibility and activity windowing belong to the outer root adapter / `h09_skuld_shared_progress`)

Purity invariants:
- No RPC registration, clock/RNG access, filesystem reads (`skuld_contract.json`), `BattleSessions`, `HistoryView`, `60201` mutation, `14501`, or direct SQLite access inside `h09_skuld_projector.py`.
- `preview()` does not mutate the projector or caller `own`, `values`, `balances`, `sources`, `tx`.
- `apply()` mutates only the projector instance plus caller `balances` and `sources` in place (never mutating caller `own`, `values`, or `tx`).

## 2. Persisted Projector Shape & Fresh/Legacy Capture

`Projector(values)` stores exact 7 persisted attributes (`_PROJECTOR_FIELDS`):
- `_provider`: `dict | None` (initial captured `values.get(24051)`, or re-rendered `engine.render(state, point_after)` after `apply`)
- `_archives_provider`: `dict | None` (validated `values.get(24043)` with exact `{'plot_list': list[unique positive int]}`)
- `_fresh`: `bool` (`True` only when `values.get(0) == {'fresh_policy_version': 10}`)
- `_state`: `dict | None` (`None` before first committed `skuld_v1` transaction; validated 11-key `h09_skuld` state dict after `apply`)
- `_provider_updates`: `dict[int, dict]` (`{}` by default, or `{32009: <updated profile dict>}` only during the single transaction in which `h08_item_grants.grant_rewards` produced a real `32009` update)
- `_effects`: `dict` (`{}` before first `apply`, exact 13-key DTO after `apply`)
- `_changed`: `bool` (`bool(effects['changed'])`)

Capture rules in `__init__(values)`:
- If `fresh=True`: `24051` may be absent (`None`) or strictly empty (`activity_id=321201`, `client_opt=[]`, `mission_list=[]`, `reward_list=[]`, `point=0`). Non-empty `24051` under `fresh=True` raises `ValueError`.
- If `fresh=False` and `24051` is `None`: `engine.init(..., fresh=False)` produces `origin='missing_legacy'` (allows `begin`/`settle`/`puzzle`/`mark`, never mints node first-clear rewards, refuses `point_claim`).
- If `fresh=False` and `24051` is present: validated strictly (`origin='captured'`), preserving mission clear counts and marks without resetting or fabricating missing prerequisites; `point` in captured `24051` must satisfy `0 <= point <= INT32_MAX`.
- Strict consistency in `validate_current()`: when `_state is not None`, `_provider` must equal `engine.render(_state, _provider['point'])` and `_effects` must satisfy `_validate_effects(_effects, _state)`. (Outer adapters hydrating an arbitrary `_state` directly without replaying through `apply` would violate `_validate_effects` unless `_state` already came from `apply`.)

## 3. Server-Only Context (`values[-69]`) & Durable Replay Isolation

- `current(values, balances, sources, now)` and `make_intent(...)` require server-only `values[-69]` with exact keys:
  - `version`: `1`
  - `save_id`: lowercase UUID4 string (must match initialized `_state['save_id']` if `_state is not None`)
  - `receipt_nodes`: strictly ascending unique subset of the 36 known logical node IDs
  - `receipt_points`: strictly ascending unique subset of the 10 known Skuld point reward IDs
- `make_intent(...)` snapshots `values[-69]` into `tx['request']['context']` at intent creation time.
- Wire `body` must never carry `context` (`'context' in body` is rejected).
- `_apply()` evaluates transitions solely against the frozen `tx['request']['context']` (ignoring future receipts in live `values[-69]`), ensuring deterministic cold replay after subsequent clears or point claims. Both `values[-69]['save_id']` and `tx['request']['context']['save_id']` must match the save's `save_id`.

## 4. Intent Envelope & Action Bodies

Transaction envelope (`validate_intent` / `validate_transaction`):
- Exact keys: `{'kind', 'target_id', 'items', 'timestamp', 'request'}`
- `kind == 'skuld_v1'`, `target_id == 321201`, `items == []`, `1 <= timestamp <= UINT32_MAX`
- `request` exact keys: `{'action', 'body', 'context', 'before_sha256', 'after_sha256', 'effect_sha256'}`

Action body shapes:
- `begin`: exact `{'dest', 'activity_id', 'story', 'bid', 'hero_ids'}`
- `settle`: exact `{'identity', 'report'}` (`identity`: `attempt, node_id, real_stage_id, activity_id, story, bid, hero_ids`; `report`: `outcome in (1, 3), elapsed_ms`)
- `puzzle`: exact `{'node_id'}` (known type-2 node ID)
- `mark`: exact `{'key'}` (`int` in `1..10`)
- `point_claim`: exact `{'reward_ids'}` (non-empty unique list of known `32120101..32120110` IDs; request order preserved in `effects['point_receipts']`)

## 5. Wallet, Grants, Profile (`32009`), and Archives (`24043`)

- `_wallet_value(values, balances, sources, ident=76)` validates both `15009` (`currency_list`, limit `INT32_MAX`) and `17009` (`material_list`, limit `UINT32_MAX`), treating absent item `76` as `0`, refusing seed balance reinjection (`num > 0` without `balances[ident]`), refusing booleans, source conflicts across `15009`/`17009`, duplicate rows, non-zero `time_valid`, mismatches, and shared `balances is sources`.
- `rewards` from `engine.settle` (`1/39/76/41701/40104/22003`), `engine.complete_puzzle` (`39/76/41701`), and `engine.claim_points` (`1/22003/91006..91009/2200015/3051..3055/4007`) route exclusively through `h08_item_grants.grant_rewards(own, preview_values_with_balances(values, next_balances, next_sources), rewards, timestamp)`.
- Asserts `result.own == own` (never grants permanent trial heroes) and allows `result.provider_updates` keys only in `{32009}` (type-11 icon `2200015`, type-13 stickers `3051..3055`, type-18 background `4007`).
- Wallet `point` (`item 76`) is never deducted by `point_claim`.
- Single-transaction `_provider_updates`: cleared to `{}` on every transition and populated solely when `grant_rewards` returns `32009` updates. Historical `32009` grants remain owned by `_GrantedProvider(32009, ...)` / `h08_profile.Projector` via `h07_gear_rpc.accept_provider_updates`.
- `render_into(values)` and `replay_into(values)` (`RENDER_LAST = True`) never touch `32009`. They render:
  - `24051`: `engine.render(state, actual76)` when `15009` is present in `values`, or `engine.render(state, cached_provider['point'])` when overlay-only (`15009` absent).
  - `24043`: strip all 9 known Skuld archive IDs (`42010101..42010109`) from incoming/captured `24043.plot_list`, preserve all non-Skuld archive IDs, and union `engine.archive_ids(...)` (empty-node archive `42010101` is always derived).

## 6. Effects DTO Shape

`private_response_dto() -> {'effects': dict, 'changed': bool, 'state': dict | None}` (`<= 65536` JSON bytes), where `effects` has exact 13 keys:
- `action`, `changed`, `before_sha256`, `after_sha256`, `context_sha256`
- `rewards`, `items` (`== rewards`)
- `first_receipts`, `point_receipts`, `new_archives`, `response`, `notifications` (`list[tuple[17023, 'p17_pb.sc_17023', dict]]`), `point_after`
