# Passport contract: successful sample and current client

This note is limited to current-client static configuration and the successful capture. The bundle was parsed as inert LuaJIT bytecode; Lua was not executed and the game was not started.

## Implementable facts

- The active list is `20033`, configured as battlepass type `33`, activity `4410001`. The client contains exactly 70 entries (`33001` through `33070`) for this type.
- Item `14` is the passport XP balance. Current `GameLevelSetting` assigns 1,000 XP to each level and cumulative thresholds `level * 1,000`; reward progress caps at level 70 / 70,000 XP.
- `cs_34036 {num}` buys levels. In the successful sample, `num=1` changed ID 1 from 1,980 to 1,830 and ID 14 from 200 to 1,200, then returned `sc_34037 result=0`. This matches 150 ID 1 spent and 1,000 ID 14 granted. Fixed upstream rejects `num <= 0`, derives level by `floor(ID14 / 1000)`, caps at 70, and clamps an overlarge request to the remaining levels.
- Initial sample `sc_15009` and `sc_17009` contained no ID 14, so the effective initial XP balance was zero. The task 71001 claim first granted 200 ID 14; the buy then raised that to 1,200. `sc_17023` reports absolute balances for the relevant items.
- `battlepass_exp_limit_weekly=[15000]`. In fixed upstream `InventoryService`, the `weekly_gain_exp` tracker saturates at 15,000 while the normal item grant still receives the full ID 14 count. Treating 15,000 as a hard XP wallet cap is not supported by this evidence.

## Claim mode and entitlement

The captured `cs_34032 {id:33001,is_pay:1}` succeeded while the pre-action `sc_34031.pay_level` was 201. The level-33001 client config is free `20003 x2` and paid `1 x1000`; the response returned both receive rows (`is_pay=0` and `is_pay=1`) and both rewards. Therefore this successful sample is dual-track behavior for an account that already has paid entitlement. It does not establish `is_pay=0` semantics or any default entitlement. The bound local seed also has `pay_level=201`; keep that existing entitlement and do not infer a new default from this sample.

The fixed upstream `PassportClaimBonusOp` selects one track based on `is_pay` and appends one receive row. That differs from this successful 321 capture and must not override the captured behavior without a new design decision.

## Task and reset evidence

The initial `sc_28001` reported 71001 progress 1/flag 0, 71002 progress 20/flag 0, and 71003 progress 0/flag 0. Client `AssignmentCfg` defines:

| Task | Condition | Need / parameter | Reward | Interpretation evidence |
|---|---:|---|---|---|
| 71001 | 1 | 1 | ID 14 x200 | Successful `cs_28010 {id:71001}` returned ID 14 x200. |
| 71002 | 300 | 100 / parameter 22 | ID 14 x500 | ID 22 is daily activity rating. A later task 6005 claim granted ID 22 x10; before its ACK, `sc_28007` moved 71002 from 20 to 30. Then `sc_17023` showed ID 22 balance 30 and `sc_28011` returned ID 22 x10. |
| 71003 | 350 | 100 / parameter 4 | ID 14 x300 | Fixed upstream maps condition 350, parameter 4 to stamina-cost events; no 71003 update was observed in this capture. |

`GameSetting.refresh_time1=[[5,0,0]]` confirms the daily 05:00 reset time (HKT under the project timezone contract). The fixed upstream initializes `next_refresh_timestamp` as `get_weekly_mon_5am_ts(now)+7 days`, pointing to a Monday 05:00 weekly boundary. The helper implementation and a weekly rollover were not present in this read-only evidence, so the exact weekly reset effects remain unverified.

## Reward inventory classification

All 140 free/paid reward cells across the 70 entries resolve in `ItemCfg.lua`; none resolve through `ItemCfg2.lua`, and none are missing. Occurrence counts by ItemCfg type are type 1 currency: 8, type 4 material: 6, type 5 material: 9, type 6 material: 117. The unique IDs are `1, 38, 20003, 53014, 53193, 53015, 40604, 41201, 30070, 40415, 30091`. These all route through ordinary currency/material inventory; no special namespace reward is pending.

The per-level free/paid IDs, counts, ItemCfg types, and normalized inventory namespaces are in [rules.json](../../qa/h07/current-passport-contract-20261021-a/rules.json).

## Evidence and limits

Capture pcap SHA-256: `06fbb4e39f04bdb50b2b8c665e64737e3868d153d5f456de7c982e4af4c32229`; schema SHA-256: `917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0`. The decoded sample passed and completed analysis with 336 business frames and 153 skipped protected frames. Initial `sc_34031.receive_info` was absent, not an explicit empty list. The capture contains no post-claim full task snapshot for 71001 and no 71003 progress change.

The inert extraction inventory and client payload hashes are recorded in `qa/h07/current-passport-contract-20261021-a/manifest.json` and `rules.json`. Fixed upstream b5cd hashes for `operations.py`, `inventory_service.py`, `task_listener.py`, and `account_db.py` are recorded in `rules.json`; those files were inspected only, never executed. No credentials or full decoded payloads are included in either artifact.
