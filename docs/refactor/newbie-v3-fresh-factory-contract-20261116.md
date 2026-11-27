# Modern newbie v3 fresh factory contract

## Immutable legacy defaults

Keep `FRESH_PRESET` and `FRESH_POLICY` aliased to preset 8 and policy 10. The existing `build_fresh_save` and `tools.deploy.fresh_save.build` remain on that legacy pair. Their canonical pins remain:

- Preset 8: `525a870ee932684cdb657a29d6bf4c1eb7737e05e56d4446cbef8734e7fad3a9`
- Policy 10: `f0dd1de035c56c41511ebb367a636081de44e6458547c6c5c949fe98b005e18e`

`FRESH_PRESET_V9` derives from preset 8 with `format_version=9`, `newbie_version=3`, and `newbie_provider=59011`.

## Modern policy and seed

`FRESH_POLICY_V11` derives from policy 10 and changes only the format and explicit modern-newbie metadata. It binds version 3, provider 59011, the pinned newbie claims/data/task hashes, local completion policy/deadline, and the offer-completion compatibility policy `retain-activity-until-all15-offers-claimed`. Existing policy 10 source pins, including hero-story rules, remain in the derived policy.

`build_modern_fresh_save(session_sha256, nickname, skip_prologue, schema_raw, *, now=None)` selects preset 9 and policy 11. It reuses policy 10's complete generated baseline, then replaces the `59001` record in place with `p59_pb.sc_59011`. Required schema fields come from `_fresh_minimum`; the modern provider is dormant and unclaimed (`trigger_time=0`, `completed_time=0`, `max_phase=1`, `version_id=3`, empty sign/level/point claims). The optional recharge block is copied only if it exists on the corresponding empty legacy provider. No activation time or paid right is created.

Generated seed validation accepts the exact policy 11 hash only with preset 9 and provider 59011. It substitutes 59011 for 59001 in the required-command set only for that exact policy. Unknown policies do not widen the requirement. `configured_fresh_policy(seed)` returns the exact policy 10 or 11 object when its initialization-policy hash matches one of those two known values, otherwise `None`.

Progression and backhome catalogs retain their actual policy 11 binding. Their existing fresh-policy eligibility checks accept only exact policy 10 or 11 hashes; policy 11 normal-story rows remain checked against the pinned hero-story rules. Generated-baseline equality remains mandatory, so changing a nested backhome policy hash or a normal-story row is rejected.

## Acceptance scope

This factory creates a reviewed dormant modern seed and validates its generated artifacts. It does not activate the activity or implement runtime claims, SQL persistence, grant routing, task projection, or authenticated client acceptance. It does not change the formal-save default.

The targeted check is:

```text
D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.deploy.test_fresh_save tests.deploy.test_fresh_save_modern -v
```

