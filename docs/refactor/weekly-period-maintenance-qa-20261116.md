# Independent weekly-period maintenance QA

The SQLite request coordinator now records a bounded `weekly_period_due` flag
from an existing weekly projector's finite `_period_state` (`dream` and
`mythic`) and `period_bounds`. A clock rollback keeps the request read-only.
After normal response-body and frame preflight, a due-only request can enter
the existing single CAS without inventing a role transaction. The detached
Role reducer uses `_apply_weekly_periods`; its actual period fact and permanent
receipt share that CAS. When that fact is the only event, no empty
`settings_update` row is appended. Existing mutations still apply a due period
through their normal prepared candidate.

Weekly rollover now shallow-copies its transient `_provider_updates` mapping
before replacing provider entries. This keeps the large provider values shared
while preventing a read-only preflight candidate from mutating the persisted
projector's map.

## Verification

Root follow-up: the combined period/Dream/newbie-progress SQL run passed
11 tests in156.381s after the fix. An additional root test covers both
response-body and SQLite-commit failures and passed in7.459s; together with
the two worker cases the dedicated maintenance module now contains3 tests.
These overlapping stage results are not a new final frozen-suite run.

All checks used the disposable generated policy10 SQLite fixture. No formal
save, running service, or native game client was used.

| Check | Result |
| --- | ---: |
| New independent period maintenance SQL tests | 2 passed |
| Unchanged Dream stale-report rollover and rollback test | 1 passed |
| Full Dream normal SQL module | 3 passed |
| Dream 101 SQL module | 2 passed |
| Mythic normal SQL module | 2 passed |
| Weekly period unit/receipt module | 10 passed |
| Bounded maintenance query module | 1 passed |
| Settings store module | 40 passed, 2 skipped (symlink support unavailable) |
| Actual-login integration module | 8 passed |
| Runtime receipt module | 2 passed |

The focused SQL regressions cover a due boundary with no pending role intent,
period facts without an empty settings update, unchanged balances/task state,
duplicate and cold runtime reconstruction with no further writes, rollback
read-only behavior, and response-frame preflight failure preserving the
projector, state parts, receipts, and stream heads.

All checks used the controlled Python environment. The run commands were:

```powershell
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s tests/network -p test_h09_weekly_period_maintenance_sql.py -v
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s tests/network -p test_h09_dream_normal_sql.py -k daily_weekly_rollover_stale_report_and_clock_rollback -v
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s tests/network -p test_h09_dream_normal_sql.py -v
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s tests/network -p test_h09_dream_101_sql.py -v
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s tests/network -p test_h09_mythic_normal_sql.py -v
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s tests/network -p test_h09_weekly_periods.py -v
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s tests/network -p test_h09_maintenance_bounded.py -v
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s tests/network -p test_h07_settings_store.py -v
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s tests/network -p test_h09_actual_login_integration.py -v
& 'D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B -X utf8 -m unittest discover -s tests/network -p test_h09_runtime_receipts.py -v
```
