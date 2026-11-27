# H09 RogueTeam Temporary Stage Overrides Contract (2026-11-14)

- Policy version: `apc503-rogueteam-battle-v1`
- Rules hash: `RULES_SHA256=22d2a4e35147918b5b35059927a7d1a065fe31ba2f034516cf35107a08c29428`
- Authoritative rules document: `RULES_DOCUMENT['stage_overrides_policy']` in [h09_rogueteam_rules.py](file:///D:/ag-local/v5_server/business/h09_rogueteam_rules.py#L142-L151)
- Synchronized hash pin: [rogueteam-configured-run-contract-20261114.md](file:///D:/ag-local/docs/refactor/rogueteam-configured-run-contract-20261114.md#L5)

## 1. Scope & Storage Boundary

This contract defines the bounded temporary battle stage override mechanism in [h09_rogueteam.py](file:///D:/ag-local/v5_server/business/h09_rogueteam.py) and [h09_rogueteam_pool301.py](file:///D:/ag-local/v5_server/business/h09_rogueteam_pool301.py):

- **In-place bounded metadata**: Reuses existing `effect_runtime.silenced_nodes` as the current-map override ledger without adding new DB columns, top-level state keys, or history scans.
- **Cardinality & shape (`runtime_valid`)**:
  - `len(silenced_nodes) <= 1`.
  - Key must be a canonical positive decimal string in `1..MAX_UINT32`.
  - Entry dict must have exact keys `{'original_node_type', 'original_stage', 'effective_stage'}` with strict `_is_int` values in `1..MAX_UINT32` (booleans rejected).
  - Only two `(effective_stage, original_node_type)` pairs are valid:
    - Silence (`1310046`): `effective_stage == 4101101` with `original_node_type in (1, 2, 3)`.
    - Piggy (`1310056`): `effective_stage == 4105101` with `original_node_type == 1` only.

## 2. Live Proof & Anti-Tampering Invariants

`effect_runtime.silenced_nodes` cannot act as an arbitrary stage pass:

- **`_battle_room_original_stage_valid(floor, node_type, stage)`**: Requires `floor in (1, 2, 3)`, `node_type in (1, 2, 3)`, `(node_type, stage) in BATTLE_STAGE_TYPES`, and `stage in FLOOR_ROOMS[str(node_type * 1000 + floor)]['params']`.
- **`_silenced_override_node_valid(state, node, nid, rec)`** (and `_context` validation):
  - Requires `phase == 'active'`, `hidden is False`, `floor in (1, 2, 3)`, `pending is None`, `nid == state['node_id'] > 0`, and `not _node_is_exempted_on_current_map(...)`.
  - Requires `node['state'] == 0`, `node['node_type'] == rec['original_node_type']`, and `node['param'] == rec['effective_stage']`.
  - Rejects non-empty `silenced_nodes` when `pending['kind'] == 'battle'`.
  - **Lease/relic proof**:
    - For `effective_stage == 4101101` (silence): requires active relic `1310046` with `silence_remaining in (1, 2)`.
    - For `effective_stage == 4105101` (piggy): requires spent lease proof — `1310056` in `expired_items`, `counters['13100561'] == {'moment_time': 1, 'calc_value': 1}`, and `attrs.get(32, 0) == 0`.

## 3. Lifecycle: Selection, Retry/Loss, and Victory Consumption

1. **Selection (`select_battle_node`)**:
   - When silence (`1310046`, `node_type in (1, 2, 3)`) or piggy (`1310056`, `node_type == 1` and `piggy_trigger`) activates, `original_node_type`, `original_stage`, and `effective_stage` are stored in `effect_runtime['silenced_nodes'][str(target)]`, while private `node['param']` becomes `4101101` or `4105101`.
2. **Active Battle / Loss / Retry**:
   - Private `node['param']` remains at `effective_stage` until the battle is won and consumed; `silenced_nodes` retains the override record across losses and retries.
   - Charges are not re-consumed on retry: `1310046` `silence_remaining` decrements only via `apply_battle_victory_effects` on real victory consumption; `1310056` expires once on `select_battle_node`.
   - `configured_primary_drop_domain` and `prepare_configured_battle_reward` keep using original `node['node_type']` and require `identity['stage'] == node['param']`.
3. **Victory Consumption (`_consume_silenced_node_override`)**:
   - Invoked across `_finish_room_basic`, `prepare_battle_treasure_reward`, `_apply_configured_victory_passives`, and `resolve_event_battle`.
   - Restores `node['param'] = rec['original_stage']` **before** popping `silenced_nodes[str(node_id)]`, so post-victory state and cold validation observe the original topological stage.

## 4. Detached Story Map Validation (`_story_maps_valid`)

`_validate_and_restore_stage_overrides(state)` validates active overrides without mutating input `state` and returns a detached `nodes` copy for `_story_main_map_valid`:

- **Silenced / piggied battle node**: Restores `original_stage` on the detached `nodes` copy so `_story_main_map_valid` validates floor generation against the original room param rather than regenerating `floorIntent` with `4101101` / `4105101`.
- **Event battle (`pending['kind'] == 'battle'`)**: Validates `node['state'] == 1`, `node['node_type'] in (6, 7, 8, 9)`, `node['param'] == payload['stage'] == ev.DEFAULT_EVENT_BATTLE_STAGE`, and `_event_battle_payload_valid`, then restores `payload['original_node_param']` onto the detached `nodes` copy before `_story_main_map_valid` runs.

## 5. Explicit Boundaries & Non-Goals

- **`_finish_final_boss` (`node_type == 4`) unchanged**: Final boss rooms remain unoverridable (`silence` applies only to `node_type in (1, 2, 3)`, `piggy` applies only to `node_type == 1`).
- **Per-floor initial `FLOOR_ROOMS` bounds preserved**: Future 37-pool runtime event generation is out of scope for this fix; existing Floor 1 `other == []` event-battle tree tests remain intact, while forged out-of-floor event params on Floor 2 post-relay nodes are rejected by `_story_main_map_valid` on the detached restored map.
