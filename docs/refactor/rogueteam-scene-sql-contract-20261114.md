# RogueTeam Full Scene SQLite Contract

Date: `2026-11-14`

Test: `tests/network/test_h09_rogueteam_scene_sql.py`

## Scope and evidence boundary

The tests compose helper methods from `RogueTeamBattleSqlTests`; they do not
inherit or rerun its existing test methods. The underlying fixture is a
generated, disposable policy10 SQLite account. Each scene request crosses the
authenticated connection, production protobuf Codec, outer frame handling,
role transaction coordinator, SQLite compare-and-swap, and the registered
RogueTeam RPC adapter.

Battle entry uses a real owner-bound `BattleSessions` instance and the
RogueTeam type-78 `54030` path. Synthetic UDP ready/report `AppFrame` messages
are passed to `BattleEndpoint._application` using the same issued battle ID,
authenticated owner, and bound peer. The accepted synthetic opcode-132 report
is then settled by authenticated `54032`. These packets are protocol test
inputs; they are not native-game combat evidence. No UDP socket, local game,
service, formal save, GM state, direct mode-state injection, or fabricated
wallet balance is used.

The deterministic random sources select legal `Tape` outcomes. They do not
write run state or bypass the production reducers, event queue, report binding,
or SQL transaction.

## Covered scenes

### Default ending 1

The route starts through `88100`, follows legal adjacent nodes through all
three floors using `88004`, enters each battle through type 78, submits a
synthetic winning report, claims the current reward head through `88200`,
advances floors with `88008`, confirms the ending with `88218`, and settles via
`88306`. The selected actions match the existing pure run-path policy for the
default ending.

### Floor-two story relay and ending 6

The route takes main-map node `403` on floor two, follows the actual story-map
switch and return actions through `88008`, then completes the third floor with
ending `6`. The test requires the route to have visited node `403`, entered the
hidden relay map, returned to the floor-two main map, and accumulated the
configured `mech_total` threshold. It does not assign relay, ending, or
mechanism fields directly.

### Shop, choice root, and rest/recruit

A read-only `prepare_floor` plus `Tape(Random(seed))` search identified legal
seed `1`; the test pins the generated floor-one path:

| Node | Column | Scene |
| ---: | ---: | --- |
| 102 | 1 | Normal battle |
| 203 | 2 | Elite battle |
| 304 | 3 | Shop |
| 405 | 4 | Choice event |
| 504 | 5 | Shop |
| 603 | 6 | Rest |

The scene verifies shop offer indexes against the current SQL-backed pending
payload and buys only an actually affordable item; otherwise it uses the
native `88222` leave action without adding gold. It selects rest option `500101`
through `88024`, sends the native empty `88102` recruit list, and requires the
queued `50011` event to appear. At the choice node, the assigned root must be a
member of the frozen 37-root pool; the returned `88023.opt_list` must equal the
current pending option IDs, and the following `88024` uses one of those exact
IDs. The route ends with a real partial `88306` settlement after the rest
scene.

## Persistence and cold-read checks

The complete routes cold-reconstruct the pending reward, story-map relay,
`ending_plot`, `ready_settle`, and settled receipt states. Each cold boundary
requires byte-for-byte-equivalent SQL-backed mode/account snapshots, zero
records written, no full `HistoryView` iteration, and no materialized-prefix
fingerprint by `ReplayCheckpoint.restore`. Any committed history reads during
cold reconstruction must be a single last-row read from the existing `login`
or `role` integrity streams.

Final settlement checks the typed permanent `rogueteam_run` receipt and its
mutation provenance, wallet balances `70` and `71` against the receipt's
actual reward rows, real outside clear/ending facts, accumulated run stats,
the validated tactic bag before settlement, and the two independently
projected 77-task owners. The achievement projection is compared across cold
reconstruction. A repeated `88306` must return the cached report and leave the
settled snapshot and receipt unchanged.

## Verification

Run with the repository interpreter:

```powershell
D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_rogueteam_scene_sql
```

The evidence applies to this disposable authenticated SQL/RPC path and its
synthetic battle-report inputs. It does not establish native-game combat,
real UDP socket behavior, or formal-save acceptance.

Result: all three tests passed in `215.958s` with the command above.
