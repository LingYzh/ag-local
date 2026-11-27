# Hodur Codec/SQLite integration contract (2026-11-17)

This contract covers the first runtime integration for Hodur's bounded engine,
projector, activity overlay, permanent battle receipts, and original Task owner.
The runtime uses the ordinary save's Role transaction stream and SQLite CAS;
Hodur has no independent store, inventory grant path, or battle history table.

## Scope and sources

- Target mode is battle type `92`, resident activity `3941101`, provider `89421`.
- The normal route has eight stages in three chapters. Each ordinary battle uses
  battle-only standard `236`; selecting a trial reference never adds its base
  hero to permanent ownership.
- The chapter-four challenge has four configured bosses and opens only when all
  eight historical normal-stage keys exist. Each of the seven configured
  events must be selected through RPC `89426` with a native option before its
  locked normal stage can begin.
- RPC `89422` resets one normal chapter and RPC `89424` settles an active
  challenge. A reset clears current options/results while retaining historical
  stage keys as result `0` and the events-ever set.
- Battle entry/settlement use the existing `BattleSessions` owner/bid/peer lease
  and the existing UDP `BattleEndpoint` ModeReport parser. Challenge reports
  require a complete HP row set matching the selected team's recognized hero
  aliases. Signed HP and overkill normalization follow the shared ModeReport
  contract. Unknown hit count remains unknown and earns no hit-count bonus.
- Durable `hodur_battle_begin` and `hodur_battle_result` receipts are permanent
  identity receipts with `items: []`; they prevent a battle ID from being reused
  after cold reconstruction and never represent rewards. The four resident
  tasks `60529..60532` remain owned and awarded by the original Task system.
  The absent limited task rows are never synthesized.

The engine, projector, catalog, battle adapter, and task rules are specified by
the adjacent `hodur-*-20261114/16` contracts and the source decisions in
`handoff-20261117-paused.md`. The battle score is the documented
`private_reward_calibrated_v1` local compatibility formula, not an official
score claim. No NPC boss is treated as a permanent playable hero.

## Evidence and labels

`tests/network/test_h09_hodur_sql.py` runs against a freshly generated,
disposable policy10 account from the existing factory fixture. It uses the
real protobuf `Codec`, request dispatcher, Role transaction projector, SQLite
CAS, checkpoint replay, and receipt writer. Test code does not directly create
database rows or fabricate progress, wallet balances, or ownership in the
natural scenario; persisted Hodur progress comes from the normal business
request path. The fixture's actual user level controls task creation; a level
below 30 remains below 30 throughout and its natural path does not claim a
task reward. A separate test explicitly labeled synthetic builds captured-style
Task owner rows in memory and verifies that the original `28014` claim RPC
writes the native rewards and permanent receipts to SQLite, then that cold
replay dedupes the original `28010` claim. This synthetic branch is not evidence
of natural task eligibility.

The battle UDP frames are deliberately synthetic inputs sent to the actual
`BattleEndpoint` parser. They exercise the real entry and settlement request
paths but are not native gameplay, a captured client report, or a native
victory. No game client/service is started and no formal save is read or
written. These limits apply to all results recorded in
[`qa/resume-20261117/hodur-sql-run.json`](../../qa/resume-20261117/hodur-sql-run.json).

The focused SQL scenario covers:

- Initial read-only `89421` rendering and wrong type/activity/stage/team/owner,
  unknown event option, duplicate event selection, and challenge-before-history
  rejection without SQLite or projector mutation.
- All eight normal stage entries/results in configured order, the seven real
  option IDs through `89426`, task lower bounds, and reset history semantics.
- Entry Codec-body/frame failures and SQLite-commit failure with atomic
  rollback; cold replay of accepted pending begins; and refusal to reuse their
  permanent battle IDs. Settlement body/frame faults are injected only for the
  success response (the `battle_result` payload), so the fallback rejection
  body can still be encoded. Each leaves SQLite, projectors, owners, receipts,
  report and lease fields unchanged. The failed transport closes that
  connection, so recovery is verified after cold reconstruction with a new
  battle ID; the test does not claim a same-connection retry. The SQL commit
  failure is recovered after reconnect with a new entry.
- Challenge missing-HP and alias-mismatch rejection, alias-matched signed HP,
  unknown versus known zero hit count, locked affixes, prior HP on retry, loss,
  all four bosses, early settlement, and cold reconstruction of the final
  state.
- Exact begin/result receipt families and empty receipt items, unchanged trial
  ownership, and equality of the Role and published Task owners. The test checks
  all four native tasks only when the factory user is naturally in level
  `30..100`; below level 30 it verifies that they remain absent.
- The ordinary final cold replay guards `HistoryView.__iter__`,
  `ReplayCheckpoint._fingerprint`, and SQL `read_history`: it permits only
  single-row tail reads, checks the read bound, and confirms zero writes. A
  separate offline audit calls
  `h09_confirmed_effects.verify_reconstruction(backend)` and
  `backend.full_verify()`; that full history scan is deliberately outside the
  startup/cold-replay path.

## Verification

Use the fixed repository interpreter from `D:\ag-local`:

```powershell
& 'qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest tests.network.test_h09_hodur_sql -v
```

The companion QA JSON records the outcome, source hashes, and this evidence
boundary. This integration test does not replace native-client acceptance or
the user's control of combat victories.
