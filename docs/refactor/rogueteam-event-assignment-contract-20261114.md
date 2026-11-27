# H09 RogueTeam Bounded Runtime Choice-Event Assignment Contract (2026-11-14)

- Policy version: `apc503-rogueteam-battle-v1`
- Rules hashes:
  - `h09_rogueteam_preparation.RULES_SHA256 = c330f6fa774e4b6290af687694db1f3b448ca5859193eb06406e190fcabfb4e6`
  - `h09_rogueteam_rules.RULES_SHA256 = 7d7fb935a52068b878346f1b7d22a4a7e6a4d10e1f3d97c429d0028e2016c2d0`
- Authoritative rules entries:
  - `RULES_DOCUMENT['event_assignment']` in [h09_rogueteam_preparation.py](file:///D:/ag-local/v5_server/business/h09_rogueteam_preparation.py#L31)
  - `RULES_DOCUMENT['event_assignment_policy']` in [h09_rogueteam_rules.py](file:///D:/ag-local/v5_server/business/h09_rogueteam_rules.py#L162-L170)
- Synchronized hash pins: [test_h09_rogueteam_deferred_choices.py](file:///D:/ag-local/tests/network/test_h09_rogueteam_deferred_choices.py#L22-L23), [test_h09_rogueteam_event_assignment.py](file:///D:/ag-local/tests/network/test_h09_rogueteam_event_assignment.py)

## 1. Frozen Upstream Rule (`qa/upstream-20261109` `_assign_run_event`)

At map initialization (`floor_intent`), floors keep their initial `FLOOR_ROOMS` choice pools (`7001`: 22 params, `7002`: 33 params, `7003`: 25 params; union equals the 37-root `CHOICE_EVENT_POOL`). When entering or preparing a selectable main-map choice room (`node_type == 7`, `hidden == False`), selection follows frozen APC semantics:

1. **Active pending room (`node['state'] == 1`, `pending['kind'] in ('event', 'battle', 'reward')`, `pending['node_id'] == target`)**:
   - `prepare_choice_event_assignment(state, target, tape)` returns the existing root (from `assigned_nodes[key]`, or `pending['payload']['original_node_param']` for `battle`, or `node['param']`) with **zero `Tape` draws**. (Allows retry flow via `prepare_battle` without re-drawing or re-opening the window.)
   - `assign_choice_event(state, target, event_id)` raises `ValueError('rogue-event-assignment-invalid')` (no re-opening or rebinding during active pending).
2. **Already-bound node (`key in event_runtime['assigned_nodes']`, selectable `state == 0`)**:
   - `prepare_choice_event_assignment` returns `bound` with **zero `Tape` draws**.
   - `assign_choice_event` permits idempotent reuse (`event_id == bound`, returning a detached `deepcopy(state)` with zero mutated facts) and raises `ValueError('rogue-event-assignment-reassigned')` for any `event_id != bound`.
3. **Unbound selectable `node_type == 7` node with initial `cur = node['param']`**:
   - **`cur not in entered_events`**: `cur` is preserved with **zero `Tape` draws**; `assign_choice_event` rejects any `event_id != cur`.
   - **`cur in entered_events` and unseen 37-pool roots remain**: `prepare_choice_event_assignment` calls `tape.choice(unseen)` over `[eid for eid in CHOICE_EVENT_POOL if eid not in entered_events]`; `assign_choice_event` accepts only roots in `unseen`.
   - **All 37 roots in `entered_events` (exhausted)**: `prepare_choice_event_assignment` calls `tape.choice(CHOICE_EVENT_POOL)` over all 37 roots; `assign_choice_event` accepts any root in `CHOICE_EVENT_POOL`.
4. **Excluded nodes & states**:
   - Completed (`state == 3`), skipped (`state == 2`), non-adjacent/unselectable nodes, non-`7` nodes (`1/2/3/4/5/6/8/9`), fixed story rooms (`403 -> 60020`, `603 -> 60010`), relay islands (`hidden == True`), and states with `phase != 'active'`, `map_switch is not None`, `battle_attempt is not None`, or `battle_victory is not None` are all rejected without mutating input `state` or `tape`.

## 2. Bounded Schema (`event_runtime['assigned_nodes']`)

Implemented in [h09_rogueteam_events.py](file:///D:/ag-local/v5_server/business/h09_rogueteam_events.py#L30-L31):

- **Key canonicalization**: `assignment_node_key(floor, hidden, node_id)` / `parse_assignment_node_key(key)` enforce exact canonical `'floor:hidden:node_id'` with strict integer serialization (no leading zeros, whitespace, or bools).
- **Bounded capacity (`event_runtime_valid`)**:
  - `assigned_nodes` is an optional field inside `event_runtime`; when absent, legacy 3-field `event_runtime` validation (`{'chosen_options', 'entered_events', 'relic_deltas'}`) stays compatible; extra fields in `event_runtime` are rejected.
  - When present: must be a `dict` with `len(assigned_nodes) <= MAX_ASSIGNED_NODES` (`42`). Structurally across floors 1..3, `CHOICE_NODE_SLOTS_BY_FLOOR` defines 20 valid choice slots (`{302,304,401,403,405,502,504}` on Floor 1 & 3; `{302,304,401,405,502,504}` on Floor 2).
  - Every key must have `hidden == 0`, `fl in (1, 2, 3)`, `fl <= state['floor']`, and `nid in CHOICE_NODE_SLOTS_BY_FLOOR[fl]`.
  - Every value must satisfy `type(val) is int and val in ed.CHOICE_EVENT_POOL` (37 roots only; bools, strings, sub-events, `60020`, `60030`, `40010`, `50010` are rejected).

## 3. Stable Dispatcher APIs

- **`h09_rogueteam_preparation.prepare_choice_event_assignment(state, target, tape) -> int`** ([h09_rogueteam_preparation.py](file:///D:/ag-local/v5_server/business/h09_rogueteam_preparation.py#L192)):
  - Requires exact `type(tape) is Tape`.
  - Calls `engine._choice_assignment_domain(state, target)`.
  - Zero draws for `'active_pending'`, `'already_bound'`, `'bind_current'`; single `tape.choice(...)` draw for `'bind_unseen'` or `'bind_exhausted'`. Never mutates `state`.
- **`h09_rogueteam.assign_choice_event(state, target, event_id) -> dict`** ([h09_rogueteam.py](file:///D:/ag-local/v5_server/business/h09_rogueteam.py#L4658)):
  - Re-validates full state, `_story_main_map_valid`, domain rules, and candidate `event_id`.
  - For a newly bound node, returns a detached `deepcopy(state)` with `event_runtime['assigned_nodes']['floor:0:target'] = event_id` and `node['param'] = event_id`.
  - Does **not** open `pending` and does **not** append `entered_events`; actual open via `open_choice_event` records `entered_events` once opened.
  - Fails atomically without mutating input `state`.

## 4. Detached Main-Map, Relay, Stage-Override & Floor-3 703 Validation

All main-map checks run with real `state` context and never mutate input `state`:

- `_story_main_map_valid(nodes, *, state=None)` ([h09_rogueteam.py](file:///D:/ag-local/v5_server/business/h09_rogueteam.py#L256)), `_story_maps_valid`, `_map_switch_valid`, `_story_ending_state_valid`, `open_story_event`, and `switch_story_map`:
  - Clone `nodes` into `detached = [dict(node) for node in nodes]`.
  - **Stage overrides & event battles first**: `_validate_and_restore_stage_overrides(state)` validates `1310046` silence / `1310056` piggy / active `pending['kind'] == 'battle'` `original_node_param` before main-map validation. Forged out-of-floor `original_node_param` (such as Floor 2 forged `10010`) remains rejected unless backed by an exact `assigned_nodes['floor:0:node_id']` entry on that exact node.
  - **Exact node-binding normalization**: For each `(k_floor, 0, k_nid): bound_eid` matching current `state['floor']`, verifies that `k_nid` exists on `detached`, has `node_type == 7` and `param == bound_eid`, and replaces `param` on `detached` with `FLOOR_ROOMS[str(7000 + floor)]['params'][0]` before calling `floor_intent(floor, ...)`. Sibling nodes cannot borrow another node's binding or `entered_events` history.
  - **Floor 3 Ending `703` normalization**: When `floor == 3` and `state['ending_id'] is not None`, first requires `boss['param'] == _STORY_ENDING_STAGES[ending_id]` (rejecting wrong/arbitrary boss stages), then temporarily sets `boss['param'] = FLOOR_ROOMS['4003']['params'][0]` (`4103303`) on `detached` before `floor_intent(3, ...)`. When `ending_id is None`, `703` must match `FLOOR_ROOMS['4003']['params'][0]`.
  - **Relay preservation**: Entering relay (`hidden == True`, main map in `other_nodes`) and returning (`hidden == False`) preserves `event_runtime['assigned_nodes']`, and `_story_maps_valid` validates both pre-relay, during relay (`_story_main_map_valid(other, state=state)`), and post-relay (`_story_main_map_valid(restored_nodes, state=state)`).

## 5. Known Scope Differences & Non-Goals

- **Floor 1 unassigned legacy compatibility carve-out**: Because out-of-scope untouched Floor 1 regression tests ([test_h09_rogueteam_events.py](file:///D:/ag-local/tests/network/test_h09_rogueteam_events.py), [test_h09_rogueteam_deferred_choices.py](file:///D:/ag-local/tests/network/test_h09_rogueteam_deferred_choices.py)) mutate Floor 1 `node 302['param']` directly without `'assigned_nodes'`, `_story_maps_valid` invokes `_story_main_map_valid` unconditionally for `floor in (2, 3)`, and on `floor == 1` whenever `'assigned_nodes' in event_runtime` (including `{}`). Meanwhile `prepare_choice_event_assignment`, `assign_choice_event`, and `h09_rogueteam_active.validate_active` (on `floor == 1` with `assigned_nodes` present, or all non-37 params) enforce Floor 1 strictly. Note `h09_rogueteam_active.py` was kept untouched per scope constraint; `_validate_nodes` there checks `kind == 7 -> param in CHOICE_EVENT_POOL` statically without cross-checking `assigned_nodes`, while `act._validate` delegates core enforcement to `engine._basic_state_valid(state)`.
- **Root-level SQLite dispatcher / `run_actions` / WS integration** and direct `open_choice_event` auto-assignment remain out of scope of this core proof; dispatchers call `prepare_choice_event_assignment(state, target, tape)` -> `assign_choice_event(state, target, event_id)` before `open_choice_event`.
