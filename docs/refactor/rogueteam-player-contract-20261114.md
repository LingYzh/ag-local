# RogueTeam player bridge contract — 2026-11-14

`v5_server.business.h09_rogueteam_player.build_player(values, active, common,
player_id, *, channel, server)` builds the `p54_pb.sc_54003` player body for the
current RogueTeam selection and returns `(player, selected_team)`.

## Inputs and admission

- `active` is the admitted current run. The helper calls
  `h09_rogueteam._context(active)` to require a valid current battle node.
  `common.dest` must equal that node's positive `node_id`; the stage parameter
  is never used as the destination. Full active-state admission, attempt and
  bid ownership, frame preflight, and the single commit remain the bridge's
  responsibility.
- `common` must use battle type `78`, `activity_id=0`, `battle_times=1`, and
  `battle_vs=305`. Missing `index` means `0`; any other index is rejected.
  Missing `opts` means `[]`; nonempty options are rejected. `is_restarted` is
  outside this helper.
- The requested `hero_list` is checked against `active.heroes` by
  `h09_rogueteam_heroes.battle_team`. The account ownership set comes only from
  `values[14009].hero_info_list` rows with an exact integer `unlock=1`.
  Normal references must select an owned real hero. Trial references must use
  one of the four exact standard-ID/real-ID pairs. Every selected roster row
  must be living, unique, and selected at most once; request order is kept.
- `cooperate_unique_skill_id`, its level, Mimir, generic chips, and hero chips
  are checked with `h08_battle_player._validate_loadout`. Combo levels are read
  from current `values`; chip/kernel ownership and installed state are also
  read from current `values`.

## Output

`player` contains only `player_info` and `player_battle_info`, with the current
player ID, validated channel/server, current user level, and selected hero
payloads. Owned heroes use H08's current equipment, servant, trust, and hero
serializers. Trial heroes use `h09_rogueteam_trial_rules.trial_hero` and its
fixed payload. Selection order is preserved across normal and trial heroes.

`selected_team` is the exact engine input shape:

```python
[
    {"hero_id": real_hero_id, "temp_id": 0},
    {"hero_id": trial_real_hero_id, "temp_id": trial_standard_id},
]
```

It carries neither HP nor bench rows and can be passed to
`h09_rogueteam.prepare_battle(..., team=selected_team)`.

## Trial loadout view and mutation boundary

H08's formation validator treats every selected ID as permanently owned. For
an already-authorized trial row, the helper therefore builds a detached view
of only the selected one to three IDs, with minimal `unlock` and
`hero_base_info.id` fields. A proven trial gets `unlock=1`; a normal row retains
its actual ownership value. No full permanent-hero provider is copied. This view is passed only to the
existing H08 loadout ownership check. It is not used to construct hero cards,
resolve combo levels, or authorize Mimir/chips. Normal hero payloads are built
from the original values. The helper does not mutate `values`, `active`, or
`common`, and creates no durable player, hero, equipment, or ownership rows.

## Errors and scope

Invalid entry fields raise `RogueTeamPlayerError`, a `ValueError`. Validation
errors from the existing RogueTeam hero rules and H08 battle helpers also
remain `ValueError`s. Empty teams, dead or out-of-roster selections, foreign
owners, bool-as-integer fields, unsupported temporary IDs, invalid node
destinations, and unsupported entry options are rejected.

The helper does not choose a node, call `prepare_battle`, verify the outer
session lease, handle `is_restarted`, mutate battle state, or commit a result.
The native fallback fixes `activity_id` to zero; there is no caller evidence
here for an alternate activity ID.
