# RogueTeam Presented-Frame Binding Contract

Date: `2026-11-14`  
Module: `v5_server/business/h09_rogueteam_presentation.py`  
Tests: `tests/network/test_h09_rogueteam_presentation.py`

## Purpose and Ownership

The client protocol has no run nonce or pending-generation token. A current
head and request index alone cannot prove which display window produced a late
slot action or empty `88306`. This helper binds a V2 state generation to an
exact server display body and its `server_index`; later mutation admission must
present the same generation and an ACK index at or beyond that frame.

The transport owner must call `record_presented(connection, response)` only
after the real `response_sent` callback confirms that the corresponding
`ServerFrame` drained successfully. The helper cannot prove the network drain
by itself. Direct calls in the unit tests are synthetic reducer/Codec fixtures
and do not claim a frame was sent or acknowledged.

The helper reads only the current bounded state at
`connection._plan._sqlite_runtime.role_state['gear_projectors'][mode.REPLAY_KEY]._state`.
It never walks role history or copies the whole role state. A missing projector,
missing state, V1 state, malformed V2 state, unsupported frame, or codec failure
returns `False` and leaves any prior binding untouched. It performs no SQL,
clock, RNG, grant, or history operation.

Only `88001`, `88003`, `88015`, `88023`, `88027`, `88217`, `88219`, and `88307`
are candidate presentation commands. Unrelated login, initialization, and other
gameplay frames return before current-state validation or rendering.

## Generation Key

`state_key(state)` first calls `run_state.validate_state` and returns an
immutable tuple. For an active run it binds `save_id`, run ID, floor, map ID,
hidden-map bit, node ID, floor state, phase, and pending revision/kind. With no
active run it binds `save_id` and the recent report run ID, or `0` when there is
no report. Battle attempt details, HP, and other reducer-local data do not enter
the key. A pending revision change therefore invalidates a prior slot display
even when a refreshed/restocked body reuses the same command or slot index.

## Accepted Display Frames

For active V2 state, the helper applies `cold_render_metadata`, calls the real
`engine.initialization_notifications`, filters by the current owner's allowed
command, and compares the encoded protobuf bytes exactly:

| Current owner | Display command accepted |
| --- | --- |
| Pending event | `88023` |
| Pending reward, recruit, or mechanism | `88015` or `88001` |
| Pending shop | `88027` or `88001` |
| Pending battle | `88003` or `88001` |
| Ending plot | `88217` |
| Ready to settle | `88217`, or `88219` with exact success body `result=0` |
| Ordinary active scene without pending head | `88003` or `88001` |

For no-active state with a recent report, only `88307` with the exact stored
report binds. For a no-active, no-report V2 state after legacy retirement, only
`88307` with the exact empty report plus current `collection_list` binds.
Standalone `88211`, error ACKs, and stale bodies from a prior window cannot
bind. A strictly later frame with a byte-identical body may prove a different
key; the bound `server_index` can never move backward or stay equal.

## Mutation Admission

`require_presented(connection, frame, state, action)` is a no-op for read-only
`query`, `technology`, `point_claim`, and `last_score`. It also leaves V1 and
`None` under the existing admission flow. V2 run mutations in the exported
`RUN_MUTATION_ACTIONS` set require a binding whose key equals the current
`state_key` and whose index is no greater than the request's `frame.server_index`.
The initial action set includes `start`, `settle`, `retire_legacy`, `node`,
`event`, `claim`, `recruit`, `shop_buy`, `shop_refresh`, `reroll`, `floor`,
`plot`, `battle_enter`, and `battle_result`; the outer adapter may extend it as
new mutations are wired.

Two fixed-protocol exceptions remain. First, `settle` with no active run and a
recent report is a permanent, read-only duplicate report replay, so it does not
need a new report ACK. Second, `start` while no run is active stays with the
existing start admission: cold initialization sends only outside providers,
and the `88030` no-active query sends `88211`, so there is no current mode scene
frame to bind. The protocol has no nonce, so this helper does not claim to
distinguish every same-shaped delayed `start`; active-run mutations, especially
settlement and slot actions, are generation-bound.

## Verification Boundary

The tests use the repository Codec and pure start/zero-score settlement intents
to build bounded mode states and responses. The shop case uses `open_basic_shop`
and `buy_basic_shop_item` reducers over isolated local fixture scaffolding to
exercise a same-slot restock and pending-revision change. These tests establish
the pure helper contract only. They do not test a socket drain, a live
`response_sent` callback, SQL commit, or native client behavior; the production
transport owner is responsible for invoking `record_presented` at that exact
success boundary.

Run the focused tests with the repository interpreter:

```powershell
D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_rogueteam_presentation tests.network.test_h09_rogueteam_run_state tests.network.test_h09_rogueteam_run_actions
```
