# Core Verification ConditionCfg 静态引用契约（2026-11-18）

## 范围

`h09_core_verification_conditions.py` 是纯静态 ConditionCfg 子目录：只把现有 Core Verification 原生奖励和徽章引用到的条件定义、参数结构、引用方，以及可审查的 stage/affix 身份链接嵌入内存。模块不读 QA/客户端/上游文件，不执行 Lua，不计算完成态、不判断胜利、不处理领奖或发放奖励。

### 输入与哈希

| 来源 | SHA256 / 身份 |
| --- | --- |
| 固定客户端 bundle | `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019` |
| `ConditionCfg.lua.bytes` | `22ab87299cd856bfc7a0fb8e2b447883668ca51a25ba1815f72deb8f103ed580` |
| 提取 manifest | `69fd1d45cda6492396ace61b9156fa953378befa3b003310cd1a4ebc26ae7ea4` |
| literal parser `current_config_tables.py` | `d1bf24a02a714c84337c5b43d05cae107ae65a0e440ea80f6f3f871bafa56320` |
| parser dependency `current_client_static.py` | `0cbbd9ccef44ff645658df751223e81d31e50e283f08aca934045580e400f4f1` |
| parser dependency `static_vm.py` | `19739c0af44bc5469931e34165e348a4d5789270a4819522d39a0bf653b082da` |
| Core catalog DATA SHA | `409f2c13bf87412d153df5a7d3fc1a121eb111ec3c9ecac61424f250b574153e` |
| this module DATA / RULES | `dae2f802ed3d4d14cdc30acc24554c5d1138ff4e52a32364bf8e3bb943cb269c` / `9dbb57349a109c1e144a6c15b0aa8b43f6e5faa01756f66a93ba5e14296459ee` |

The native asset was parsed with `tools/research/current_config_tables.py::read_constant_return` and `plain`. The complete literal snapshot was byte-for-byte JSON-equivalent to the root static literal artifact. The 104 embedded rows are an exact subset of the 1,378 dictionary rows in the 1,379-key literal return table; its other business rows are not copied into this Core-specific module.

## Reference closure

Existing Core catalog sources are `get_challenge_reward()` (124 native task rows, field `condition`) and `get_challenge_badge()` (80 native badge rows, field `unlock_condition`). Across 204 references there are 105 unique IDs including `0`; 104 nonzero IDs resolve to exact ConditionCfg rows. Counts among those Core-referenced definitions are:

| Condition type | Rows | Raw parameter shape |
| ---: | ---: | --- |
| 11304 | 56 | `[stage_id]` |
| 11305 | 16 | `[stage_id, score_threshold]` |
| 11306 | 16 | `[[activity_affix_pool_id, ...], stage_id]` |
| 11307 | 16 | `[stage_id, aggregate_score_threshold]` |

`desc`, `params`, `progress_show`, and every other source field remain raw. Examples include 1440304 (`11304`, `[3092001]`, `通关%s`), 1440308 (`11305`, `[3093001,12000]`), 1440310 (`11306`, `[[721510,721520,723020],3093001]`), and 1440705 (`11307`, `[3093041,12000]`). These examples describe config fields; they do not establish predicate evaluation or grant eligibility.

### Undefined condition 0

ConditionCfg has no row with ID 0. It is referenced by 36 rewards and no badges. The exact reward IDs are:

`40309, 40310, 40311, 40406, 40407, 40408, 40506, 40507, 40508, 40606, 40607, 40608, 40707, 40708, 40709, 40806, 40807, 40808, 40906, 40907, 40908, 41006, 41007, 41008, 50107, 50108, 50109, 50116, 50117, 50118, 50206, 50207, 50208, 50215, 50216, 50217`.

`get_condition(0)` therefore returns `None`; `get_condition_references(0)` and `get_condition_closure(0)` retain the exact owner list with `definition: None`. No rank predicate, default predicate, auto-completion, or reward policy is assigned here.

## Secondary identity closure

All 56 distinct stage parameter IDs resolve to native challenge rows, with mode, activity ID, native mode `stage_type`, and Battle `type` retained in each closure entry. The per-mode native stage counts remain 15/9/8/24. This joins identities only; it does not decide when those stages count as cleared.

For type 11306, all 43 distinct referenced IDs resolve to native `ActivityAffixPoolCfg.id`; each pool row's `affix[0]` resolves to one of 43 native `AffixTypeCfg.id` rows. Each occurrence remains ordered in `affix_pool_references`. This identifies configured affix rows without deciding what “selected” or “used to clear” means.

## API

- `get_condition(condition_id)` returns the raw ConditionCfg row or `None` for zero/unreferenced IDs.
- `get_condition_references(condition_id)` returns exact reward/badge owner IDs, including ID 0.
- `get_condition_closure(condition_id)` returns `{definition, references, stage_references, affix_pool_references}`; zero keeps references but has no definition or secondary links.
- `get_conditions_by_type(type_id)` / `get_condition_ids_by_type(type_id)` return the sorted referenced subset for a known type or `None` for an unknown type.
- `get_summary()`, `get_rules()`, `get_source_pins()`, and `get_source_inventory()` return detached copies.

All integer getters reject `bool`, strings, floats, and `None` with `TypeError`; unknown integer IDs return `None`. Returned rows, nested parameter arrays, links, summaries, rules, and source pins are deep copies. Import/getters have no QA or asset-file reads.

## QA

- `qa/resume-20261117/core-condition-catalog-20261118.json` is the embedded data snapshot.
- `qa/resume-20261117/core-condition-source-pins-20261118.json` pins the fixed bundle, ConditionCfg bytes/trace/manifest, parser dependencies, Core catalog DATA hash, and literal evidence inputs.
- `qa/resume-20261117/core-condition-reference-audit-20261118.json` records all 204 references, zero owners, counts, and closure status.
- Test command: `D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_core_verification_conditions -v`.

The tests verify every reward/badge reference, all 104 definitions and type counts, raw text/parameter examples, all stage/activity links, all affix-pool/type links, source hashes, detached getters, strict integer input, and unknown-ID behavior. Passing them confirms the static catalog closure only.

## 接入中的活动与通关资格

`h09_core_challenge_scope.py` 复用这份目录，提供 56 个关卡的精确出战类型、子活动和父活动。`active_window()` 对 `sc_11001` 的父子记录取有效区间交集，起点含、终点不含，`stop_time=0` 表示无截止时间。出战使用子活动 ID。模式 4 的领奖可以明确传 `for_reward=True`，把对应父 ID 规范化为子 ID。

`clear_claim()` 要求调用方传入同一活动窗口下已确认的清关事实，返回原配置奖励及由存档、模式、子活动、窗口绝对起点和任务 ID 组成的收据键。已闭合的 56 项 `11304` 均发放现有货币 ID 1。清关事实和领奖仍需要由 SQLite 结算所有者提供并原子写入；模式 4 的多队关卡要求全队达成。分数、词缀、队伍总分和徽章资格继续保留为未接线。

只读复核 r682 验证副本实际投影时，未发现已开放的 Core 挑战。覆盖当前日期的 `4443301/4443501` 两行均为关闭状态，另一对 `state=1` 的行已过期。证据在 `qa/resume-20261118/root-core-challenge-activity-snapshot.log`，定向测试在 `qa/resume-20261118/root-core-challenge-scope-contracts.log`。
