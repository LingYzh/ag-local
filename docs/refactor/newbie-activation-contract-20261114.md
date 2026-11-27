# Legacy 59001 Newbie Activation & Ownership Contract (2026-11-14)

## Scope

- Pure activation helper: `v5_server/business/h09_newbie_lifecycle.py` (`activation_overlay`, `RULES_DOCUMENT`, `RULES_SHA256`)
- Partial-owner preview fix: `v5_server/business/h08_newbie_level_rewards.py` (`Projector.preview`, `RULES_DOCUMENT["ownership_policy"]`, `RULES_SHA256`)
- Upstream contracts:
  - `docs/refactor/newbie-task-catalog-contract-20261114.md`
  - `v5_server/business/h09_newbie_task_data.py` (`DATA_SHA = cf08c468199674802c1b92aaad956d51ebf9166c2e07f961dbe8ffb91645056f`)

## Provenance & Contract Hashes

- `h09_newbie_task_data.DATA_SHA`: `cf08c468199674802c1b92aaad956d51ebf9166c2e07f961dbe8ffb91645056f`
- `h08_newbie_level_reward_rules.SCHEMA_SHA256`: `917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0`
- `h08_newbie_level_reward_rules.RULES_SHA256` (static reward pins, unchanged): `c580f4f833cc98ad790bd6dbe72beb4c5c9b85b385ffea234f4f8dcb2348919d`
- `h09_newbie_sign.RULES_SHA256`: `871e25ef7d8c9052e29995260f34091f02a91a898e216bcaba01661a19291125`
- `h09_newbie_lifecycle.RULES_SHA256`: `d5c5fdcd79cda9662c5d2b8c7ba85cfa6a8c5c3654362f9595a59ec6eb553c4e`
- `h08_newbie_level_rewards.RULES_SHA256`: `81a44743be2672cb0227a82df2f5b478015d1cda542a67625eb815988ee3672e`

## Legacy 59001 v1 Activation Policy (`activation_overlay`)

`activation_overlay(provider, anchor, *, fresh=False) -> dict` is a pure function with zero clock, SQL, or history dependencies:

1. **Input validation**:
   - `provider` must be a `dict` with required `is_completed` as strict `uint32` (`type is int`, `0 <= v <= 0xFFFFFFFF`).
   - `anchor` must be `None` or strict positive `uint32` (`type is int`, `1 <= v <= 0xFFFFFFFF`; `0` and `bool` are rejected).
   - `fresh` must be strict `bool`.
   - When `"trigger_time"` is present in `provider`, its value must be strict `uint32` (negative, `bool`, `None`, non-int, or overflow `> 0xFFFFFFFF` raise `ValueError`).
   - Present nested sibling containers (`newbie_sign`, `newbie_level_reward`, `newbie_recharge_reward` and their sub-records) are validated strictly against the fixed `p59_pb.sc_59001` protobuf schema without synthesizing omitted optional fields.
2. **Activation & recovery rules**:
   - **Non-fresh accounts (`fresh=False`)**: never backfill `trigger_time`; only validate and return a detached deep copy. Old accounts remain un-backfilled.
   - **Fresh accounts with persisted anchor (`fresh=True`, `anchor` is positive `uint32`)**: set `trigger_time = anchor` **only** when `is_completed in {0, 1}` **and** `trigger_time` is absent or strict int `0`. This recovers fresh v1 saves whose initial `59001` omitted `trigger_time` once `TaskProjector.anchor` has been persisted.
   - **Fresh accounts missing anchor (`anchor=None`)**: do not activate and never guess or derive `trigger_time` from server `now` or seed creation time.
   - **Existing positive trigger**: any existing positive `uint32` `trigger_time` is preserved verbatim—even if its 60-day window has already expired. Windows are never reopened.
   - **Completed/closed state (`is_completed >= 2`)**: do not activate; preserve `provider` state verbatim.
   - **Output isolation**: returns a detached `deepcopy` with all sibling fields (`newbie_level_reward`, `newbie_recharge_reward`, `newbie_sign`, extra markers) untouched; input `provider` is never mutated.
3. **Persistence boundary for root integration**:
   - The sole durable persistence field remains `TaskProjector.anchor`; no secondary counter or extra `Projector` instance field is introduced.
   - Intended root wiring applies `activation_overlay` purely for candidate role computation during `actual_login` transactions and read-only derived rendering from persisted `TaskProjector.anchor`.

## Partial-Owner Policy (`h08_newbie_level_rewards.Projector`)

- `h08_newbie_level_rewards.Projector` owns only `59001.newbie_level_reward.received_level_list` (`REPLAY_KEY = "h08_newbie_level_rewards"`), not the entire `59001` message.
- `Projector.preview` previously preferred `self._provider`, masking sibling updates (`trigger_time` overlays, `newbie_sign`, `newbie_recharge_reward`) written by other owners into incoming `values[59001]`.
- Updated `Projector.preview` calls `self._merge(dict(values), detached=True)` first and passes the merged `59001` candidate to `_read_provider`, falling back to `self._provider` only if incoming `59001` is absent:
  - Preserves incoming sibling fields without mutating the caller's `values` dict.
  - Preserves `self._received_levels` once claims are applied, rejecting duplicate claims even if re-invoked with the original seed or an updated incoming `59001` that lacks the claimed levels.
- `Projector` instance fields (as pinned by `h09_state_schema.py`) and static reward pins in `h08_newbie_level_reward_rules.py` remain unchanged.

## Deferred / Out of Scope

- Modern `59011` protocol emission and modern cumulative newbie rewards are not added.
- Task phase / course unlocking remains deferred pending `TaskTools` evidence (`GetNoobPhaseTask`).
- `59002`, `newbie_sign`, phase logic, and 60-day (`5184000` seconds) level-reward qualification semantics remain unchanged.

## Root integration and SQL acceptance

`SQLiteRuntimeState.newbie_activation_anchor` first checks the two persisted task owners for an identical positive anchor. Before the first authenticated login commits, it may instead use the current thread's genuine `actual_login` candidate timestamp. The initialization response and `prepare_login` then use the same timestamp; both task anchors and the derived original `59001` provider commit together. This candidate is neither an inferred earlier login nor an independent clock-based activation. A body, frame or SQL failure publishes neither activation nor a login fact.

The provider overlay runs for initialization bodies and role replay inputs. `59001` is detached before that overlay, preserving the immutable seed. `_apply_newbie_activation` uses only the original complete `59001` provider and its level-reward field owner; it does not render unrelated inventories or scan history. Captured non-policy10 saves are unchanged.

Root independently ran `test_h09_newbie_activation_sql`: two tests passed in 16.655s on disposable policy10 databases. They exercise pristine first `10200`, actual `59002` reward and duplicate, cold reconstruction, a four-day gap without fabricated sign claims, rollback login using the existing read-only projection watermark, and injected first-auth body/frame/SQL failures followed by recovery. A newly acquired hero's existing home-recovery maintenance is allowed to establish its real baseline on normal reconnect before testing the wholly read-only duplicate sign request. No game client, formal save or live service was used.
