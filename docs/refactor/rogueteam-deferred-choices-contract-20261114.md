# H09 RogueTeam Deferred Room-Completion Choices Contract (2026-11-14)

- Preparation rules hash: `h09_rogueteam_preparation.RULES_SHA256=f8d0209c6e322b42102fecbb1698e056813dddca6ed626b605b4403cc981c360`
- Engine rules hash: `h09_rogueteam_rules.RULES_SHA256=2360b630d7c9b3168f6d47024ef417b9d0ae9ebee284c69f07a2fb363d50e2cb`
- Synchronized hash pins:
  - [rogueteam-configured-run-contract-20261114.md](file:///D:/ag-local/docs/refactor/rogueteam-configured-run-contract-20261114.md#L5)
  - [rogueteam-random-preparation-contract-20261114.md](file:///D:/ag-local/docs/refactor/rogueteam-random-preparation-contract-20261114.md#L3)
- Deferred test suite: [test_h09_rogueteam_deferred_choices.py](file:///D:/ag-local/tests/network/test_h09_rogueteam_deferred_choices.py)

## 1. Purpose & Non-Duplication Boundary

The unified run-action dispatcher passes a single deferred random decision source into existing core reducers (`finish_intent`, `mechanism_choices`, and event/event-battle `finish_gain`) so random choices are resolved **lazily at the exact post-mutation state boundary** inside [h09_rogueteam.py](file:///D:/ag-local/v5_server/business/h09_rogueteam.py) rather than duplicating a second state engine or speculatively re-running reducers to guess candidate domains.

## 2. `RunDecisions(tape)` Contract ([h09_rogueteam_preparation.py](file:///D:/ag-local/v5_server/business/h09_rogueteam_preparation.py))

- **Strict adapter typing**: `RunDecisions(tape)` requires `type(tape) is Tape` (`rogue-effect-preparation-invalid` otherwise). Core (`h09_rogueteam._is_run_decisions`) identifies it solely by `type(value) is RunDecisions` — subclasses, arbitrary callables, lambdas, `Tape`, and duck-typed objects are NOT treated as deferred sources and fail closed under existing explicit-argument checks.
- **No persistence / side channels**: Holds only private `_tape` and cached single-action `_step_gain`; accesses zero SQL, clock, history, or outside state; never leaks into returned `candidate`, `effect`, or `frames`.
- **Exactly three capabilities**:
  1. `step_gain() -> int`: Draws `tape.randint(10, 15)` **at most once** per `RunDecisions` instance and reuses that integer on repeated calls within the same action.
  2. `mechanism_choices(state) -> list[int]`: Validates `_check_source(state, tape)`, computes the sorted unowned 4-mechanism domain (`{1200001, 1200002, 1200003, 1200004}`), returns `[]` with **zero draws** when exhausted, and otherwise draws `tape.sample(unowned, min(3, len(unowned)))`.
  3. `finish_intent(state, node_id, node_type, prior_owned, collection) -> dict | None`: Delegates directly to `prepare_finish_intent(state, node_id, node_type, prior_owned, collection, self._tape)`. `prepare_finish_intent` enforces `phase == 'active'`, `pending is None`, `battle_attempt is None`, `battle_victory is None`, `node_id == selected['node_id']`, `selected['state'] == 3`, incremented `room_passed_count >= 1`, and `_basic_state_valid(state, allow_finishing_node=True)` (allowing the finishing room's own `map_switch` node at `state == 3` with `pending is None` only during finish-intent preparation, while preserving strict `state == 1` everywhere else).

## 3. Exact Core Evaluation & Guard Rules ([h09_rogueteam.py](file:///D:/ag-local/v5_server/business/h09_rogueteam.py))

- **Explicit arguments unchanged**: Explicit `int`, `list`, `dict`, or invalid callables keep their original validation and rejection semantics everywhere. Only `type(arg) is RunDecisions` is ignored with **zero draws** on non-finishing branches:
  - Jumping to another event (`_advance_event_option` `jump_id > 0`), opening rest recruit window (`500101`) or event battle window (`EVENT_BATTLE_OPTIONS`), or promoting queued event/deferred-reward heads (`_event_finish_or_promote`, `_finish_or_advance_event_head`, `recruit_rest_heroes`, `claim_configured_reward`, `claim_battle_treasure`, `_bind_configured_primary_or_deferred`).
  - `resolve_configured_event_battle`: On `domain['required']` with `has_trailing_event=True`, `RunDecisions` `finish_gain` resolves to `None` with **zero draws**; with `has_trailing_event=False`, choices and state are validated first before `finish_gain.step_gain()` persists an integer `10..15` into the reward window (and any queued `tech_10399` entry). On `resume_event_id > 0` or `outer_queue`, `RunDecisions` args are ignored with zero draws. Legacy `resolve_event_battle` similarly resolves `finish_gain.step_gain()` only on `reward_mode == 'program'` after validating `choices`, and ignores `RunDecisions` on `resume_event_id`/`outer_queue`.
- **`_finish_or_queue_threshold` lazy sequence**:
  1. Validates `attrs`, `boost`, optional `collection`, and (when `gain` is `RunDecisions`) `state`, selected `state == 1`, `prior_owned`, and structural validity of explicit `mechanism_choices`/`finish_intent` **before** drawing `step_gain()`.
  2. Evaluates `attrs[1] + effective >= attrs[20]`:
     - **Not crossing threshold**: `RunDecisions` `mechanism_choices` is ignored with **zero draws** (explicit `list` still raises); delegates to `_finish_room_basic(..., resolve_threshold=False)`.
     - **Crossing threshold with unowned mechanisms**: `RunDecisions` `finish_intent` is ignored with **zero draws** (explicit `dict`/non-None still raises); validates revision/collection/`2 * attrs[20]`/state before drawing `mechanism_choices.mechanism_choices(state)`; opens `pending['kind'] == 'mechanism'`. The subsequent `claim_threshold_mechanism` action passes a fresh action `RunDecisions` as `finish_intent`.
     - **Crossing threshold with all 4 mechanisms exhausted**: `RunDecisions` `mechanism_choices` returns `[]` with **zero draws**; completes inline via `_finish_room_basic(..., resolve_threshold=True)`.
- **`_finish_room_basic` exact completion boundary**:
  - Marks `selected['state'] = 3`, unlocks outgoing `state=2 -> 0` neighbors, increments `room_passed_count` (and legacy `battle_passed_count`), updates `attrs[1]`, `mech_total`, `13100201`, and calls `_consume_silenced_node_override`.
  - On that exact post-mark, pre-effect snapshot (before `apply_room_finish_effects` fires `11103 -> 1310016 -> 1310022` and before `node_id = 0`), resolves `RunDecisions.finish_intent(candidate, node_id, node_type, resolved_prior, resolved_collection)` so any preceding event or relic acquisition (`100602`, `1310006`, etc.) and fifth-room `11103` promotion are reflected in `1310016`/`1310022` candidate domains.

## 4. Boundaries Kept Untouched

- Other non-event `step_gain` required integer parameters (`open_basic_shop`, `prepare_configured_battle_reward`, `enter_configured_exempt_room`, `open_rest_room`, `settle_disaster_battle`, `finish_surprise_room`, `finish_*_final_boss`, `apply_room_finish`) continue taking integer `step_gain` directly from the caller/facade.
- Zero changes to `intents`, `run_actions`, `projector`, `adapter`, SQL storage, or existing stage-override / mechanism-exhaustion semantics.
