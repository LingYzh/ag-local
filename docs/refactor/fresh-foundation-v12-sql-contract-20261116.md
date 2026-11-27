# Fresh foundation V12 SQL contract

Status: disposable natural-SQL candidate validation. This is not formal or
native-client acceptance.

## Factory identity

The fixture calls only `build_core_fresh_save` with the exact configured pair:

| Artifact | SHA-256 |
| --- | --- |
| `FRESH_PRESET_V10` | `4be54b04cb98f77460913d0937ab5c148da7ed8c8a4d2a387f38bc845122c8d7` |
| `FRESH_POLICY_V12` | `ea9f3739a0c9784e0855a1051f17dd6d2933ae631e1d675bb76f5e94e4791cd6` |

The APC evidence is pinned to the frozen repository copies, never the mutable
installed server tree:

| Source | SHA-256 |
| --- | --- |
| `qa/upstream-20261109/v5_server/admin_cat_explore_service.py` | `d58bd00ab81b91598ca68ac9a339a2213250a10a5a4fd818a978886a2f069ee2` |
| `qa/upstream-20261109/v5_server/stage_service.py` | `9c680dba9a03cefe55a3b4fc01f9e725601775436ca28d37bcfa558787a2c9c0` |
| `v5_server/business/h07_station_shop.py` `RULES_SHA256` | `3c1ffc92a22e0e331d65903a56ca9c854ed03b4b1a54f8ffd7d622008a97fa93` |

The fixture reuses `_ModernSqlFixture` and its established offline SQL account
builder, with a separate V12 helper selecting `build_core_fresh_save`, preset
10, and policy 12. Factory generation and account authentication consume the
untouched generated provider/plan/seed artifacts. Temporary SQLite files live
only below `qa/resume-20261116` and are cleaned up by the test.

V12 initializes a local monthly-shop clock baseline for the existing supported
shops 99, 10, and 11: only goods whose pinned shop rule has `refresh_cycle == 2`
receive `_next_monthly_boundary(creation_timestamp)`. `buy_times` stays zero;
cycle-1, unsupported shop, and unknown goods rows are not inferred. The
original `ShopProjector` is exercised at creation and at the actual later month
boundary. This V12 seed construction preserves strict runtime validation for
older saves.

## Expected natural flows

Authentication covers both skip and non-skip V12 output. It asserts exact V12
policy provenance, modern provider delivery, the live `10503` login response,
and unchanged seed records. The seed still has empty `25009` progress and the
V12 station baseline with only configured free Mimir 10001.

The station request is the original `67004` with area 10001, Mimir 10001, and
one hour. On accepted dispatch, the original station transaction is persisted,
the original queue starts at the positive fixture clock, and modern task 160145
(condition c9) advances once in both `role_state.task_projector` and
`task_state.projector`. Repeating dispatch into the occupied area must not add
a second event or ledger row. Cold authentication must rebuild the same task
state and queue.

For the resource flow, the test audits actual V12 eligibility before sending a
request. On the V12 skip fixture, stage 2010101 is the first eligible type-2
resource stage: it has a level-10 gate and no prerequisite. The non-skip fresh
fixture has no eligible type-2 stage at its natural level, so the check uses
the skip fixture without adding progress. The request selects a hero from the projected owned roster, enters through
54030, and uses the original 54003/54007 battle-start response. A report is
synthetic, but accepted through `BattleEndpoint` opcodes 130 and 132, including
the real session identity and report parser. The original 54032 settlement
must create exactly one resource transaction, spend its configured fatigue
cost, and apply any fatigue refund from account-level experience using the
existing rule. The wallet assertion checks the balance against both values.
Settlement writes the first real 25009 clear row and advances each active c405
task once, with role and published task owners still equal. Duplicate
settlement is idempotent and cold restoration keeps progress, wallet, and task
state.

No provider rows, chapter progress, rewards, battle facts, or balances are
seeded by the fixture. The test does not bypass stage, team, player, report,
wallet, or reward validation. Gear acquisition and level-gated equipment
operations are outside this bounded flow.

## Failure atomicity

The station mutation path receives separate response-body, response-frame, and
SQLite-commit faults. Each case requires an unchanged SQL summary/settings and
an empty projected exploration queue. No service, game process, formal
database, or native-client interaction is used.

## Acceptance boundary

An initial pre-fix run stopped during V12 fixture construction: the positive
creation-time 10503 seed clock exposed a zero monthly boundary in cycle-2 shop
rows. The factory now supplies the bounded V12-only baseline described above;
the SQL run below records the result against the existing strict projector.
