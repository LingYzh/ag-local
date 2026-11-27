# Tower original battle bridge contract

The type-7 Tower bridge admits the existing p54 battle request into one
original `BattleSession`, builds the player's real owned-team payload, and
translates the accepted `ModeReport` into the pure Tower Projector intent. The
bridge does not own progression, grants, Task effects, leases, or storage.

## Request and admission

- Mode is `tower`, battle type is `7`, activity ID is `0`, and destination is
  one of the 200 native Tower stage IDs (`4010001` through `4010200`).
- `battle_times=1`, `index=0`, `battle_vs=305`, `is_restarted_battle=0`, and
  `opts=[]` are required. The original BattleSession owns the battle ID, peer,
  report type, owner, and lifetime.
- The selected team has 1–3 distinct base hero IDs. Every row must use
  `hero_type=1` and owner ID `0` or the authenticated player. Trial and NPC
  heroes, locked/unowned heroes, foreign owners, and duplicate base IDs are
  rejected.
- The bridge reads `user_level` from observed provider `12009`. It calls
  `h09_tower.entry_plan(raw_state, stage_id, actual_user_level)` and rejects a
  false plan. It does not accept a caller-selected level.
- Player serialization reuses `h08_battle_player.build_player`, its owned hero,
  equipment, servant, and combo checks, plus the existing `_mimir` validation.
  The outgoing p54 player payload retains the original live training, gear,
  servant, trust, and Mimir-validated team data.

## Begin lease

`enter()` requires a restarted flag of exact integer zero and an available
Tower adapter. It issues one `BattleSession(mode="tower")`, checks the
permanent begin receipt key derived from the observed save ID and internal
battle ID, then previews:

```text
action = "begin"
body = {stage_id, battle_id, hero_ids, user_level}
```

The Projector's actual state is `dto["state"]["_state"]`; the reducer's
pending record is copied into `session.selection_snapshot`. That record binds
save ID, token, battle ID, stage, team, user level, and begin time. Start
responses use the original `54031`, `54003`, and `54007` p54 route and commit
the returned role transaction through the existing batch writer.

## Settlement lease and response

`settle()` verifies the owner connection, player, mode, wire destination,
battle times, save ID, and exact pending record against the current reducer
state. A result must be an exact `ModeReport` matching the session battle and
player IDs. Its outcome, elapsed milliseconds, and dead count map directly to
the Tower reducer body:

```text
{token, outcome, elapsed_ms, dead_count}
```

The `54033` `battle_result` uses the original battle ID, destination,
timestamp, clear/target counts, elapsed seconds, and selected hero IDs. Its
single `all_drop_list` group uses the actual `dto["effects"]["items"]` as
`gain_list`, with an empty `extra_list`; loss carries no rewards. Stars,
random drops, account EXP, and stamina are never fabricated.

After the batch writer commits, the session caches the full response and the
settled raw reducer state. A retry returns only the cached `54033` ACK, and
only while the current mode state exactly matches that cached settled state.
Any stale state or lease mismatch returns the original failure response
without another preview or grant.

The bridge classifies original `BattleSessionError`, `BattlePlayerError`,
Tower-specific `ValueError`, and a declared `TowerError` as valid rejections.
Unexpected exceptions propagate.

## Integration boundary

The root-owned Tower adapter provides `available`, `observe`, and `preview`;
the Tower receipt helper provides `battle_key(save_id, phase, battle_id)`;
runtime registration, Session mode acceptance, dispatcher wiring, Task proof,
schema, and durable first-clear CAS remain owned by the root. This module adds
no SQL or storage path and contains no Tower reducer or reward logic of its
own.
