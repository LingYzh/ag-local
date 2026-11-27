# Modern Newbie Version-3 Data Contract

This document defines the isolated static data catalog implemented in [`v5_server/business/h09_newbie_v3_data.py`](file:///D:/ag-local/v5_server/business/h09_newbie_v3_data.py) and verified in [`tests/network/test_h09_newbie_v3_data.py`](file:///D:/ag-local/tests/network/test_h09_newbie_v3_data.py).

## 1. Boundary & Runtime Isolation

- Runtime code imports only Python standard library modules (`copy`, `hashlib`, `json`, `types`, `typing`) plus existing static business catalogs [`h09_newbie_task_data`](file:///D:/ag-local/v5_server/business/h09_newbie_task_data.py) and [`h08_newbie_level_reward_rules`](file:///D:/ag-local/v5_server/business/h08_newbie_level_reward_rules.py).
- Runtime code performs zero QA file I/O, zero Lua execution, zero SQL queries, zero clock reads, and zero registry or 269-module side effects.
- Module-level mappings, including `DATA_DOCUMENT`, are recursively frozen with `MappingProxyType`, tuples, and frozensets. `DATA_DOCUMENT` is the canonical `DATA_SHA256` payload; `get_catalog_contract` returns a detached JSON-compatible copy. Helpers that accept numeric selectors (`get_sign_slot`, `get_sign_reward`, `get_level_reward`, `get_progress_tier`, `get_progress_reward`) validate strict Python `int` arguments (`bool` rejected) and return detached copies; `get_version_3` and `get_source_pins` also return detached copies.

## 2. Digest & Source Pins

- `DATA_SHA256`: `ef96576d47e35202f78a3269ce813270893d4f81f90f8927aaa90c4416690140`
- `SOURCE_BUNDLE_SHA256`: `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`
- `UPSTREAM_TASK_DATA_SHA256`: `cf08c468199674802c1b92aaad956d51ebf9166c2e07f961dbe8ffb91645056f`
- `UPSTREAM_LEVEL_RULES_SHA256`: `c580f4f833cc98ad790bd6dbe72beb4c5c9b85b385ffea234f4f8dcb2348919d`
- `SCHEMA_SHA256`: `917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0`

All ten `SOURCE_PINS` records pin `manifest_lua_executed=False`, `manifest_client_started=False`, and `manifest_source_sha256 == SOURCE_BUNDLE_SHA256`:

- Eight upstream task/noob assets inherited from `h09_newbie_task_data.SOURCE_PINS` (`AssignmentCfg.lua`, `AssignmentCfg2.lua`, `NoobVersionCfg.lua`, `ActivityNewbieTools.lua`, `ActivityNewbieData.lua`, `ActivityNewbieAction.lua`, `ActivityNoobData.lua`, `ActivityNoobAction.lua`).
- `SignCfg.lua` (`qa/h07/current-daily-sign-20261018-root/SignCfg.lua.bytes`, raw `1e4ad411d26298dc3fc7820093caae7634e42a2eecfa552df47d93cc11140225`, trace `3422b8fc16606074f426e2a9806fee0842ce924d8c6e22cbbaaee7117ebacf2a`, manifest `5255953dace6f6a02245fe9ce56ab670fa6b96291b57a5401ec76676032a56d3`).
- `GameSetting.lua` (`qa/h07/osiris-catalog-static-20261114/GameSetting.lua.bytes`, raw `42cad091ec23059971a2450fd9cac870c83ba4bbc6bc9fac65c087d91ec3ed81`, trace `146677d9dfe3d4e5f1ad0b36bd864d32bea41971fe5b7d4bae4af27603dfef15`, manifest `65557c9a4fd00480b28bf2962f335d23ae1d8122586824f3ae4a232bf8452410`).

Frozen Alpha-Persei-Cluster references pinned in `FROZEN_APC_PINS`:

- `qa/upstream-20261109/v5_server/save_generator.py`: `525dfe7481a64b43b9d923f6c493a29bc1f440b8ac49476bfba1366e69c58343`
- `qa/upstream-20261109/v5_server/new_player_service.py`: `4401efc50deb38b91efa6a2013756b8c02682a6762840520b8b2bb043347264c`
- `qa/upstream-20261109/v5_server/new_player_cfg.json`: `5eebb334fc938ade43eec5a7615525c8538a44fc12585543a1ebc92b01849e6c`
- `qa/upstream-20261109/v5_server/newbie_sign_reward_service.py`: `691df35f58a39514c6bbaa40b62622e09ecbdee71a5576ba4f5fa8efdf862a51`
- `qa/upstream-20261109/v5_server/newbie_level_reward_service.py`: `33c23edafc06bb16055d7d7d5805c297355a5e0d577e73cb11be728b62bf3ff5`
- `qa/upstream-20261109/v5_server/newbie_progress_reward_service.py`: `2c4f87d99f5eb1bda88eb9f2eaa770e2cb8b655341ddda5f69c6c552fd4400d0`

## 3. Catalog Contents & Native Preservations

- **Version & Lifecycle Policy**:
  - `NEWBIE_VERSION = 3` (`NoobVersionCfg[3]`).
  - `UNLOCK_STAGE_ID = 1030007` (`GameSetting.newbie_unlock_level_id.value == [1030007]`).
  - `NATIVE_WINDOW_DAYS = 60` (`GameSetting.newbie_time_limit.value == [60]`, `NATIVE_WINDOW_SECONDS = 5184000`).
  - `LOCAL_COMPLETION_POLICY = "frozen_apc_noob_end_ts_v1"` with `NOOB_END_TS = 2461420799` (from `save_generator.py`, replacing an unverified official server deadline while retaining the native 60-day constant as documented evidence).
  - Daily reset boundary: `(ts + 10800) // 86400` (UTC+8 05:00).

- **14 Selected Sign Slots (`SIGN_SLOTS`, `SIGN_COUNT = 14`)**:
  - Ordered by `NoobVersionCfg[3].noob_sign`: `[2001..2013, 2015]`. Row `2014` (`day=14`, `[1038, 1]`) is excluded natively.
  - Native row `id` and `day` are preserved unrenumbered: slots `1..13` correspond to `id=2001..2013` (`day=1..13`), and slot `14` corresponds to `id=2015` (`day=15`, reward `[19, 10]`).
  - Slots `1, 5, 8, 10, 12` carry raw hero item IDs `(1037, 1011, 1019, 1027, 1080)`. No duplicate-to-18-fragment conversion occurs inside the catalog or pure reducer.

- **5 Level Milestone Rows (`LEVEL_TIERS = (20, 30, 40, 50, 60)`)**:
  - Preserved verbatim from `h08_newbie_level_reward_rules.REWARD_ROWS` / `GameSetting.levelup_reward`:
    `20 -> (11084, 12)`, `30 -> (11084, 18)`, `40 -> (11084, 30)`, `50 -> (11084, 90)`, `60 -> (2540999, 1)`.
  - Level `60` retains raw servant item ID `2540999`; servant UID reservation remains in the outer grant layer.

- **7 Progress Reward Tiers (`PROGRESS_TIERS`, 1-based `tier_id` `1..7`)**:
  - Indexed `1..7` per `NoobVersionCfg[3].noob_task_progress_reward` and frozen `new_player_service.py` (`59014`):
    `1: (10, [11039, 18])`, `2: (20, [11039, 20])`, `3: (30, [11039, 20])`, `4: (45, [11039, 30])`, `5: (60, [11039, 50])`, `6: (75, [11039, 80])`, `7: (90, [11039, 100])`.

- **Task ID Sets**:
  - `MAIN_TASK_IDS`: `91` IDs (type `603`).
  - `ADVANCED_TASK_IDS`: `224` IDs (types `604/605/606` = `67 + 76 + 81`).
  - `CURRICULUM_TASK_IDS`: `315` sorted disjoint union of `MAIN_TASK_IDS` and `ADVANCED_TASK_IDS`.
  - `OFFER_TASK_IDS`: `15` IDs (`110001..110015`, type `10`), tracked separately and excluded from curriculum graduation.

## 4. Verification Summary

- Command run from `D:\ag-local`:
  `D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_newbie_v3_data -v` (together with `tests.network.test_h09_newbie_v3`: 14 tests total, 6 in `test_h09_newbie_v3_data`, all passing).
