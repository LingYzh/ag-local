# Modern newbie v3 runtime integration

This is the root integration design, not an acceptance record. Existing PC core
scope and `newbie-v3-claims-design-20261114.md` still apply.

## Immutable generated baselines

Retain preset8/policy10 and every older policy verbatim. Add independently pinned
preset9/policy11 for modern version3. Initially expose a separate
`build_modern_fresh_save` factory; switch the production default only after the
whole runtime path passes authenticated SQL checks. A new modern seed replaces
59001 with 59011 in the same initialization position and contains dormant,
phase1, unclaimed sign/level/point fields. No creation timestamp activates it.
Preserve all other policy10 initial providers, balances, prologue choices and
source bindings. The v11 policy binds the actual modern catalog/claims hashes.
Baseline validation admits exactly the policy's own preset and wire provider.
No old artifact is rewritten or silently reclassified.

The existing internal `{fresh_policy_version:10}` capability marker describes
the inherited configured base engine. Both exact policy10 and exact policy11
may receive it; it does not select the newbie wire version. A distinct trusted
modern metadata projection selects policy11 and version3. Every consumer which
tests the old policy digest needs explicit review: inherited base capabilities
may include v11, while legacy59001 activation remains policy10 only.

## Claims and shared asset ownership

One finite claims Projector owns only the fields of 59011 described in the pure
contract. It merges separately owned recharge fields without awarding payments.
Its state retains no task copy, wallet, hero roster or history. Original item
grants own profile/material/fragment/servant updates. The sign grant bridge uses
original first-hero acquisition and the existing duplicate-to18-fragments rule;
the response records actual granted results. Servant UIDs are allocated before
preview by the existing ordered allocator, then committed with the claim.

The intent freezes canonical save UUID, fourteen/five/seven finite receipt
lookups, the actual task owner's claimed IDs and actual account level. Neither
cold replay nor claim validation consults future receipts or whole history.
Permanent receipt keys include save UUID, claim family and configured ordinal.
The original role/published task owners must agree before receipt extraction.
Ordinary repeat/expired/rollback claims fail without a success callback that
would increment the client locally. Live ACK/full59011 order awaits the raw
callback evidence; warm/cold initialization always renders current state.

## Task ownership and observations

`TaskProjector.tasks` remains the task store. The 315 current curriculum rows and
15 offers use their exact current AssignmentCfg IDs/rewards/need/phase/pre_id.
No second cumulative ledger, full-history scan or artificial completed row is
allowed. Current ownership/levels and accepted events are different facts:
wallet balances do not establish lifetime spending, owning a sigil does not
establish obtaining it through a sweep, and reading a query does not establish
playing a voice. Conditions without a producer remain unknown until an actual
producer is implemented from native or explicitly documented frozen rules.

Main day phases use the activity's actual activation time. Advanced604/605/606
use configured levels41/60/80 and preceding-type completion. Type10 follows the
frozen ascending permanent chain, without daily reset. Claimed rows stay claimed.
Claims enforce unlock and predecessor gates even when a client sends an ID
directly. Completion and graduate use actual complete_flag claims, not readiness.
The original plot/legacy shared phase fields must not be overwritten merely to
display the modern course.

Accepted original growth previews now feed actual hero/weapon breakthrough
deltas and their gross currency costs. The general gear preview supplies the
same gross cost facts, including successful resource/equipment battle stamina
costs: a separate account-level reward/refund cannot erase consumption. No
balance difference is used to estimate spending.

Equipment task observations use these explicit rules:

| Condition | Accepted source | Counting rule |
| --- | --- | --- |
| 201 | Original `equip_break` / `equip_one_key` preview | **Local compatibility supplement**: actual target `now_break_level` increase; a one-key preview counts the actual number of breakthrough steps. No complete APC503 task trigger was found, so this is not presented as an official or upstream rule. |
| 204 | Original `equip_enchant_roll` / `equip_directional` preview | APC503 `achievement_service` `EQUIP_REFORGE oper=enchant`: one successful generation. Confirm/discard does not count. |
| 205 | Original `race_roll` preview | APC503 `EQUIP_REFORGE oper=race_refresh`: one successful refresh. Confirm does not count. Other race operations require separate evidence. |
| 209 | Original servant refine preview | One accepted target stage increment; consuming an already-refined donor does not add its stage count. |
| 500 `[6,0]` | Original successful type6 daily-task claim | One real claimed task. Passport tasks, activity boxes, readiness, duplicate claims and queries do not count. |

These helpers produce finite deltas only; the original TaskProjector applies
them to pre-existing assigned rows once in the same accepted transition. Modern
tasks have no independent event store or asset writer. The producer audit lists
remaining conditions; catalog admission does not imply every condition has a
working producer.

### Explicit recommendation and voice actions

Fixed-client static callsites now establish that32042 is emitted on entering
the equipment recommendation tab (`CultureGravureView` prototype16), and32044
is emitted by the voice click callback (`HeroFileVoicePage` prototypes22/20).
`PlayerAction` prototypes94/96 construct those exact messages with `role_id`.
These are explicit actions; a generic query or login does not prove them. A
voice callback can play or stop the selected voice, so the local rule records
the native view/check operation, never full audio completion. Native sources
are under `qa/h07/newbie-{recommend,player-action,user-actions}-static-20261116`.

For modern active accounts only, an accepted owned-hero action may append a
reward-free `newbie_task_observation` intent with target3 and request exactly
`{command:32042|32044,hero_id}`. No client-supplied task IDs, amounts, progress,
wallet changes or hero unlocks are admitted. The original Role and published
Task owners independently apply the mapped114/115 delta once to existing rows,
and the sole SQLite CAS persists both. An already-ready/claimed/missing task
does not create another intent. Legacy accounts retain their read-only ACK.
The response preflights body/frame encoding before any write; ordinary cold
restore reads current task state without replaying the historical actions.

This is an explicitly documented native-action compatibility rule. It is not a
claim that the private official condition implementation was recovered. Heart
text14102 and actual story14104/super-heart actions remain separate evidence;
neither is mapped to116 merely because its method name contains "heart".

Condition118 follows a different existing boundary: native32016 updates the
closed `settings.poster` field. Only an actual change from the effective old
poster to another owned hero advances its existing row. An explicit selection
of the same current hero, an unchanged setting, or an inactive modern activity
proves no switch. Runtime checks this field delta in both scalar and pending
maintenance CAS preparation, updates the original Role and published Task
owners together, and emits28007 before the owned selection ACK. No separate
role intent, reward receipt, business clock advancement or user-action ledger
is created for that already-persisted setting. Cold restore uses the existing
task part; confirmed reconstruction retains the same committed field/task pair.

Condition109 is the shared archive favor stock threshold from frozen APC503
`achievement_service.py`970–997 and current `MINIMUM_EXP`:0/100/300/600/1000 map
to levels1..5. Owning multiple forms of one archive does not multiply it.
`hero.trust.level` belongs to another system and cannot satisfy this task.

For116, use an explicit local compatibility mapping to **newly accepted archive
story completions**: the existing progression catalog must bind the completed
story ID to a real archive, and the account must own one of that archive's
configured forms. Native14104 `video_list` and12002 actual plot completion feed
the existing `story_completions` setting. Its accepted delta can advance the
one current116 row in the same original settings CAS and emit28007 through the
existing story-notification preflight. Generic non-archive cutscenes, preloaded
old IDs and14102 ordinary heart texts do not count. This mapping follows the
actual story-read path; it is not a recovered official private condition rule.

The native parent menu checks whether the selected newbie activity is finished.
To preserve access to unfinished permanent offers, the runtime must also require
all fifteen offers to be actually claimed before invoking the pure315-course
graduate API. This is an explicit local completion supplement to frozen APC,
bound in policy11 as
`newbie_offer_completion_policy=retain-activity-until-all15-offers-claimed`.
It does not create offer progress, rewards or paid entitlements. The pure
claims reducer and its existing hash remain unchanged.

Activation follows actual accepted1030007 clear. A verified skip-prologue seed
can activate only at authenticated adoption; an ordinary query cannot activate
it. Activation and any resulting task rows share the original SQLite CAS and
failure rollback. Captured deadlines/unknown optional blocks remain preserved.

## Acceptance boundary

Required checks include old immutable preset/policy hashes and byte-identical
old artifacts, modern initialization encoding, actual authenticated non-skip and
skip activation, all claim families including first/duplicate hero and servant,
task stock versus events, phase/advanced/offer gates, rollback and permanent
dedupe, body/frame/SQL fault atomicity, cold state/response consistency and
bounded read/write metrics. Final bundle/data-only restore and native acceptance
remain separate. Do not switch the formal save while this integration is open.
