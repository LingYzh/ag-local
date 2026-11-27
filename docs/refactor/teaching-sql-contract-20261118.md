# Teaching SQLite integration contract

The automated acceptance run covered all 95 teaching routes on a disposable
SQLite save. The suite passed 29 tests in 282.178 seconds. The run log is
available in [teaching QA](../../qa/resume-20261117/root-teaching-full-20261118.log).

## Fixture and transport boundary

The SQL test borrows the established V12 `core_factory_namespace` and
`_ModernSqlFixture` helpers. It creates a disposable natural V12 `skip`
account whose original Task owner reports level 11, so the native level-five
entry gate is met without synthetic account experience. The test does not
alter SQLite progress directly, start a game service, or call a native client.

Each result uses a synthetic report passed through the real `BattleEndpoint`
application parser. The original 4031170 first clear uses `PrologueReport`.
Its repeat and all other teaching entries use `ModeReport`. Entry and settlement go
through the real account dispatcher, request/response Codec, frame handling,
Role projection/CAS, SQLite writer, and receipt path once central registration
is available. This is SQL/RPC integration evidence, not native gameplay.

## Minimum real battle cases

The initial case enters and wins both:

| Stage | Route | First-clear drops |
| --- | --- | --- |
| `4020007` | Chapter 402 base teaching, type 12 | item 1 × 25, item 2 × 2000 |
| `4031011` | Chapter 403 role teaching, type 13 | item 1 × 30, item 2 × 3000 |

Entry uses pinned NPC references, `hero_type=2`, `owner_id=0`, one battle,
destination equal to the actual stage, no options, and the actual account
level. Entry must not change persistent state. Settlement must report only
the pinned currency drops, advance the corresponding original progress
provider, retain the player's owned-hero object, preserve account level, and
leave stamina unchanged. Each accepted battle has a permanent
`teaching_battle_result` identity receipt and a separate
`teaching_first` receipt with actual awarded items.

## Invariants for the expanded suite

- A single existing `h08_hero_trial.Projector` owns both providers:
  `_provider` remains 47003 and optional `_base_provider` owns 47001. No
  second progress store is introduced.
- Only the 95 native Chapter members enter or earn rewards. The isolated
  6020304 row is never a teaching target or task source.
- Existing unknown inherited progress remains unknown. No default empty
  provider is created to enable a first reward. The bridge for original
  4031170 remains separate; its first reward is never repeated by teaching.
- A first clear awards the pinned guaranteed drops once. A later win advances
  the finite clear count without a first-clear reward. Outcome 3 records no
  clear and writes no state.
- Teaching is free: no account EXP, stamina, NPC ownership, random drops, or
  synthetic progression is created.
- Task facts use the native task owner and current exact 47001/47003 progress.
  Condition 406 counts distinct completed native role tutorials; condition
  405 `[402]` counts accepted base teaching clears. Unknown, claimed, expired,
  or unregistered task rows are not inferred or rewritten.
- Ordinary cold recovery uses bounded tail reads only, performs no writes,
  and does not iterate `HistoryView` or hash a full history prefix. Explicit
  reconstruction/full verification is a separate offline audit.
- Response/body/frame/commit fault tests must preserve Role, wallet, Task,
  and receipt state. A transport-lost battle is retried only on a new cold
  session; a cached response cannot grant twice.

## Acceptance status

The matrix covers 94 first clears on the teaching route, the original 4031170
first clear, and a repeat win for each of the 95 members. The 4031170 fixture
checks the original skill levels and the original permanent receipt, including
its result and input digest. The interleaving test advances both progress
providers around the original first clear.

After the 190 settlements, the suite reopened the same SQLite save and matched
all 95 first-award receipts by key. Cold startup was restricted to at most three
single-row tail reads and zero writes. A separate offline audit reconstructed
the confirmed effects and checked the resulting state. An identical warm retry
returned only the cached settlement. A cold retry with the prior battle identity
was rejected and a new repeat win advanced the count without a first award.

The suite also covered two teaching tasks becoming claimable at their assigned
phase after a cold login, orphan rejection, a loss with zero writes, and rollback
on response body encoding, frame encoding, and receipt insertion inside SQLite.
An eventual retry after those failures used a fresh battle and awarded once.
