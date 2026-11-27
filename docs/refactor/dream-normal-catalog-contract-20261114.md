# 普通 Dream 3/4 固定数据目录合同

日期：2026-11-14  
范围：普通 Dream 区域 3、4 的静态客户端/APC 数据快照。此目录不实现 Projector、RPC、经济、战斗结算或周期规则。

## 数据与来源固定值

运行时目录位于 `v5_server/business/h09_dream_normal_data.py`。模块内嵌数据，不加载 QA 文件、网络资源或第三方包。来源文件及原始字节 SHA-256 如下：

| 内容 | 精确来源路径 | SHA-256 |
| --- | --- | --- |
| 普通 Dream 区域、奖励、阶段组 | `qa/upstream-20261109/v5_server/boss_challenge_data_complete.json` | `046a0e1de628c2f09dcf8658b2ad19512f543a763ccbd4296422b26f32fd33ec` |
| 阶段三星条件 | `qa/upstream-20261109/v5_server/trial_system_data.json` 的 `stage_three_stars` | `28f72cbf97196bc9300addcc0943472dba4421dca5ef5dba1bb0749d35a7535e` |

`SOURCE_PINS` 保存这两条精确路径及字节哈希。`DATA_SHA256` 覆盖完整的 `AREAS`、`GROUPS`、`STARS` 三个字典，先按 `json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True)` 规范化，再对 ASCII 字节计算 SHA-256。冻结值为 `b68b9125e454425f4731837421177360a6b4b0c1748e8d4563efc5ba684926db`。

## 目录形状

- `AREA_IDS == (3, 4)`。`AREAS` 的整型键为 `3`、`4`，每行保留 `range_id`、`name`、`level_amount`、`boss_nums`、`level_range`、`boss_groups`、`rewards`、`monster_value` 的来源原值。
- 区域 3（迷失层）等级范围为 `[70, 79]`，`level_amount=5`、`boss_nums=2`，候选组为 `5001–5006`；区域 4（异相层）等级范围为 `[80, 100]`，`level_amount=5`、`boss_nums=3`，候选组为 `5009`、`5010`、`5023–5026`。
- 两区各保留来源中的 12 条 `rewards`，不按档位或区域合并。每条 `drops` 的所有元素（包括第三列）保持原样；目录不对第三列的含义或领取转换方式作解释。
- `GROUPS` 以整型 group id 为键，仅保留来源原字段 `group_id`、`boss_id`、`boss_name`、`stages`。12 个组各列出 5 个阶段；所有 60 个 `stage_id` 唯一。
- `STARS` 以整型 `stage_id` 为键，保留 `trial_system_data.json['stage_three_stars']` 的原始数组。全部 60 个普通 Dream 阶段逐项配置为 `[[8], [1, 1], [4, 180]]`。本目录不把这些数组转换为奖励位、进度对象或判定规则。
- `STAGE_IDS` 是 `STARS` 全部 60 个键的 `frozenset`。

`get_area`、`get_group`、`get_stars` 对正整型 ID 返回深拷贝；非正整数、布尔值、其他类型及未知 ID 都以 `ValueError` 拒绝。直接导出的目录常量遵循现有数据模块的字典/list 形状；调用方若需局部修改，应使用 getter 返回值。

## 可追溯客户端静态资源核对

本地只读检查了 `qa/h08-business-expansion-20261025/modes/challenge-stage-assets/BossChallengeCfg.lua.bytes` 及 `BattleBossChallengeNormalData.lua.bytes` 的冻结资源和对应 trace。两份字节文件 SHA-256 分别为 `a7da80d02a618e00061d7eeeb743d1f24618ae512ce507b333b7097ed7016962`、`b06dfc13a8fbb25c95cb3933f78fa7b78b66d48b9a7bc72a8f2e8f09f5985519`；资源清单标记 `lua_executed=false`、`client_started=false`。现有 trace 可核对字段形状（如 `reward`、`boss_list`、`monster_value` 及 provider 的 `area_id`、`boss_challenge_list`、`star_info`），但没有可读出的区域数字常量表，因此它不能独立验证 3/4 的具体掉落、组号或三星条件。本目录的数值固定依据仍是上述冻结 APC JSON 与三星数据文件；未把不可读的客户端常量推断进目录。

## 已记录的数据冲突与边界

忽略盘点 `qa/resume-20261114/weekly-gap-inventory.md/json` 记录了一处冻结 APC 内部证据冲突：普通 Dream 的 `middleware.evaluate_three_star` 同时生成达成位和 progress 字典；成功结算把 progress 字典传入普通记录，provider 再返回保存的 `star_info`，而领奖计数按 `bit == 1` 读取 `star_list`。冻结的 reward-guard 测试手工种入数字数组，没有覆盖真实胜利写入后的领奖数据路径。此目录只收录 60 个阶段的静态条件，不替 root 选择转换策略，也不声称已证实该领奖闭环可达。

该静态目录为后续 W04 普通 Dream 3/4 实施提供固定输入；挑战抽取、流程顺序、次数、换期、奖励入账及星级映射均留给后续架构和原生证据决定。
