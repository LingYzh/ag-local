# Independent due-weekly maintenance

Root finding: the existing Dream SQL rollover test now fails reproducibly on
the stale-settle step. It expected the due Dream period to persist. The old
request-maintenance coordinator commits only when another maintenance role
intent exists. Thursday Dream rollover happened to piggyback a Monday passport
rollover in older fixtures. A current Monday-start fixture has no due passport
intent on Thursday, so the rejected stale battle leaves the old Dream state.
Do not weaken the test or synthesize a victory/claim/role transaction to fix it.

Use the existing request mutex, preflight, sole backend CAS, original finite
weekly reducers, period settings facts and permanent weekly_period receipts.
Add a bounded request-token boolean for independently due weekly materialized
period state. Determine it from the existing weekly projector's finite
`_period_state` (dream/mythic) and original period_bounds only. Rollback stays
read-only. Do not instantiate missing gameplay or infer historical rewards.

The flag allows commit_request_maintenance/_commit to prepare a CAS even with
no pending role intents. In the private prepared Role state, apply the original
`_apply_weekly_periods`, using the existing per-request roster caches, and
reencode only changed state parts via `_reencode_roots`. Preserve the Task
state, wallet and rewards. `attach_period_facts` then writes only the actual
period transition and its existing receipt/effect in that same CAS. Avoid an
empty fake settings_update row when the actual period fact is the only event.

No ordinary all-history reads, full-save rewrites, extra writers, clocks or
arbitrary source compatibility edges. No schema field additions. Response
body/frame failure must leave all state and indices untouched. A repeat within
the same period and cold recovery must not write. Existing mutations may still
carry due period updates atomically with their original business intent.

Acceptance: unchanged Dream SQL rollover test passes independently of passport
period, plus a focused no-role-intent period rollover/duplicate/cold/rollback
and response-preflight failure regression using disposable original fixtures.
Other current Dream/101/Mythic/request ownership tests remain valid. Never
touch formal save/service/client or weaken earned-progress/reward protections.
