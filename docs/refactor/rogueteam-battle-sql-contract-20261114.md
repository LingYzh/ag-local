# RogueTeam battle SQL integration contract

Date: `2026-11-14`

Test: `tests/network/test_h09_rogueteam_battle_sql.py`

## Scope and evidence boundary

The test composes the existing generated policy10 SQLite fixture through
`tests.network.test_h09_rogueteam_run_sql._borrow_policy10_fixture`; it does
not inherit or rerun that fixture's test methods. It uses real authentication,
the production protobuf Codec and outer frames, the `OwnAccountConnection`
preflight, role transaction CAS, and permanent receipt storage. The save is a
disposable generated account.

The test binds real `BattleSessions` to the authenticated owner and invokes
`BattleEndpoint._application` in process. It opens no UDP socket. Its
`ModeReport` packets are synthetic protocol inputs, not native game combat
evidence. No service, game, formal save, GM state, fabricated inventory, or
synthetic mode-success state is used.

## Owned hero growth and cold type78 payload

The flow starts a run with trial `3061049` and a genuinely owned hero, then
selects node `102`. Only after both normal RogueTeam writes does it submit the
existing `14014` hero-exp RPC using the fixture's one real `40102` item. The
test requires a successful response and a changed projected hero value.

During the growth RPC and its immediate provider read, guards reject
`HistoryView` iteration, `ReplayCheckpoint.restore` materialized-prefix
fingerprinting, and any SQL history read other than the final single-row
integrity read. The test then cold-reconstructs the account and checks that the
growth value remains without cold-path writes. Entry `54030` uses type `78`,
destination `102`, activity/index `0`, `battle_vs=305`, one battle, the exact
trial reference, and the authenticated owned-hero reference. The decoded
`sc_54003` player payload must carry the cold-read owned hero's current level
and experience.

The fixture's actual `13009.equip_list` is empty. The resulting protobuf omits
the empty repeated equipment field; the test treats that decoded absence as an
empty list. This verifies the real empty-loadout case and makes no claim about
nonempty equipment.

The trial mapping is read from the production rules and pinned by the test:

| Standard ID | Hero ID |
| ---: | ---: |
| 3061049 | 1049 |
| 3061055 | 1055 |
| 3061138 | 1138 |
| 3061061 | 1061 |

## Report, reward, and receipt

A synthetic, owner/peer/bid-bound UDP opcode `132` report is submitted through
`BattleEndpoint._application`; the actual type78 session is settled through
`54032` and the same SQLite CAS. The winning report clears the persisted
attempt, adds the reported 40 gold to the RogueTeam cumulative facts, and
opens a reward window. Offered but unclaimed candidates do not enter the
collection.

The test cold-reconstructs that pending reward without writes, claims one
candidate through `88200`, verifies the real `88021` acquisition, collection,
stats, and identical role/shared `77` task rows, then settles partial
completion through `88306`. The typed permanent `rogueteam_run` receipt and
report are checked before and after cold reconstruction. A repeated `54032`
returns only the cached `54033` acknowledgement, and duplicate `88306` returns
only the cached `88307` response; neither changes mode, wallet, tasks, stats,
or receipts.

## Attempts, loss, and readonly rejections

An active battle attempt and monotonic next-attempt counter survive cold load,
but cold presentation strips the transient attempt and victory details and
writes no records. A new authenticated entry replaces that orphan attempt
with a new bid. A report carrying the old battle ID is rejected after the new
peer is ready.

The SQL loss path records HP `0`, stat `80=0`, stat `88=8`, and zero tactic
energy. With no real resurrection point (`attr[4] == 0`), a report carrying
field `9` resurrection count `1` is rejected without a write. This naturally
selected SQL trial route has no tactic camp, so it records stat `88=8` but
leaves `single_cast_max` at `0`; this SQL test does not claim a camp-scoped
maximum effect. The separate pure battle-action fixture exercises that
reducer branch and is mock evidence only.

Malformed or mismatched type, destination, trial reference, old presentation
ACK, battle ID, run ID, owner connection, foreign UDP peer, and report identity
are rejected with unchanged SQL candidates. Entry and settlement inject
response-body Codec errors, outer-frame encoding errors, and SQLite commit
faults. Each leaves the SQL candidate snapshot unchanged; depending on the
boundary, the bridge returns protocol `result=2` or raises the existing
initialization/framing exception.

## Verification

Run the focused SQL integration and mode report tests with the repository
interpreter:

```powershell
D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_rogueteam_battle_sql
D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_mode_battle_report
```

Passing evidence covers this disposable SQL/RPC path and synthetic report
transport only. It does not establish native-game combat, a real UDP session,
nonempty fixture equipment, or formal-save acceptance.

At this revision, the SQL module passes all five tests and the mode report
module passes all five tests.
