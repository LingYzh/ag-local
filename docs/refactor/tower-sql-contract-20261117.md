# Tower SQLite integration contract

This contract describes the actual Tower path covered by
`tests/network/test_h09_tower_sql.py`. The test creates disposable SQLite
accounts through the existing migration/authentication fixture; it does not
start the game service or touch a formal save.

## What the integration test exercises

- A natural policy-10 account at its actual level 11 is denied entry to
  stage 4010001. The response is the normal p54 rejection, and the complete
  account, role/task owners, receipts, wallet, Tower state, and instance
  high-water snapshot stay unchanged.
- Separate synthetic captured snapshots set `23009.total_exp` and
  `12009.user_level` to a matching qualification level. They are explicitly
  synthetic fixtures, not natural level progression or captured player saves.
  The native area gates 20, 30, 45, 60, 65, 70, 75, and 80 are exercised at
  their exact level; each next higher gate is rejected without a write.
- At synthetic level 20, actual type-7 entry, ModeReport, and settle requests
  clear the first 20 native stages. The test checks configured stage drops,
  independent area frontiers, duplicate-clear rejection, a loss with no
  frontier advance, a fresh retry, Task prefix lower bounds, and equality of
  the Role and published Task owners.
- Stage 4010060 is denied below level 30. At level 30, one fixture receives
  the first 1139 hero acquisition; another starts with that hero already
  owned and receives the native duplicate conversion of 11139 × 30 fragments.
- A synthetic level-100 fixture clears all 200 native stages through the
  actual SQLite-backed p54 entry/settle route. Every response is checked
  against the native stage reward rows and every area frontier is checked
  after each settlement. Equipment and servant instances use the durable
  allocator; the test checks the added instance IDs and subsequent
  high-water allocation. It also checks Task prefix facts and both Task
  owners after every clear.
- Entry and settlement Codec-body, outer-frame, and SQLite commit failures
  leave the durable snapshot unchanged. Cold reconstruction follows those
  failures; transport failure coverage does not claim an in-connection retry.
- A successful settlement retry returns the cached ACK without another
  grant. The 200-stage run records one each of `tower_battle_begin`,
  `tower_battle_result`, and `tower_first` for every stage.

## Reports and rewards

The bridge consumes a synthetic, schema-valid `ModeReport`; it does not run a
native battle client or infer a win from the entry request. The tests encode
and decode the real p54 Codec messages and outer frames, then use the real
dispatcher, `BattleSession`, SQLite role transaction CAS, receipt extraction,
Tower Projector, original grant bridge, Task owner publication, and cold
reconstruction.

Only configured Tower rewards are asserted. The test checks that stage reward
rows are unchanged, that stage 60 uses the first-hero or duplicate-fragment
path based on actual ownership, and that no EXP or stamina reward is added.
The pure Tower reducer does not grant items; rewards are applied through the
existing grant bridge and durable Role transaction path.

## Cold replay boundary

Ordinary Tower cold replay is guarded against `HistoryView` iteration and
prefix fingerprinting. It may read only the bounded login/role tail rows,
and must write zero records. The independent offline reconstruction and full
SQLite verification are then allowed to scan the complete journal.

The full-run cold evidence, including the 20 warm/cold frontiers, actual
`equipment` and `servant` high-water values, task-owner hashes, receipt count,
tail reads, and offline audit result, is recorded in
`qa/resume-20261117/tower-sql-cold-evidence-20261118.json`.

## Limits

All battle reports are synthetic. This validates server-side routing,
serialization, transaction atomicity, persistence, and reconstruction; it
does not establish native client gameplay, combat simulation, random drop
behavior, or formal-save acceptance. The synthetic level-100 qualification
fixture is used only to traverse all native stage and reward rows in a bounded
SQL integration test.
