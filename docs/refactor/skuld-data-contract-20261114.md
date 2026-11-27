# Skuld 静态目录合同（2026-11-14）

本轮只新增静态数据目录、聚焦单测和本文档；未实现 Skuld RPC、战斗结算、任务/点数状态、持久化或客户端协议处理。

## 冻结合同与当前原生资源

冻结合同来自 [`skuld_contract.json`](../../qa/upstream-20261109/v5_server/skuld_contract.json)，文件 SHA256 为 `4f79cd55940f58e14ec128d1eef3c02133644e059aebb74b9e1266e406319ddd`。模块保留完整 `CONTRACT`，包括 `nodes`、`battles`、`archives`、`marks`、activity IDs 和原始 `sources`。历史 `decompiled_v2/...` 与 `v5_server/data/activity_content_cfg.json` 来源路径在本轮工作区不可用；合同里的对应 SHA 只保留为 historical pins，不能据此宣称那批旧源文件与当前客户端是同一快照。

当前客户端 bundle 是 `D:/ag-local-lab/clients/5.3.1-307-321/AetherGazer_Data/StreamingAssets/Windows/f/9/f9468cd00564c3c98e4f819210760be1.ys`，SHA256 为 `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`。本地静态提取清单分别保存在 [`skuld-catalog-static-20261114`](../../qa/h07/skuld-catalog-static-20261114/manifest.json)、[`skuld-puzzle-catalog-static-20261114`](../../qa/h07/skuld-puzzle-catalog-static-20261114/manifest.json) 和 [`skuld-catalog-trial-static-20261114`](../../qa/h07/skuld-catalog-trial-static-20261114/manifest.json)。三份 manifest 都绑定该 bundle，并记录没有执行 Lua、没有启动客户端。原始字节、manifest、静态解析器、导出工具和固定 bundle 路径摘要均由模块 `SOURCE_PINS` 与 `BUNDLE_EVIDENCE` 绑定。

冻结的 36 个逻辑 node 按 contract 的原始 `type` 分为 17 个 `type=1` battle node 和 19 个 `type=2` puzzle node。当前 `SkuldPuzzleStageCfg` 有 19 个 native row，19 个 puzzle param 全部唯一且被 node 引用。当前 `BattleSkuldStageCfg` 有完整 30 行，contract `battles` 与这 30 个 native row 一一对应；node 直接引用其中 17 行，其余 13 行仍完整保留在 `NATIVE_BATTLES`/`BATTLE_ROWS`，没有因为未被 node 直接引用而裁掉。

13 个未被这 36 个 node 直接引用的 battle IDs 为 `5240103, 5240107, 5240109, 5240110, 5240112, 5240113, 5240115, 5240116, 5240118, 5240120, 5240122, 5240124, 5240127`。它们在当前表中全是 `type=602`、`tag=2`、`map=5220101`，`hero_list` 与 `can_switch_restrict_hero_list` 是空字符串。当前证据没有把这 13 行映射到 Skuld side-event 的其他机制；本合同不为它们添加语义猜测。

当前 30 行的 native 事实：`type=602` 共 30 行；`tag=2` 共 27 行，`tag=0` 是 `5240102` 与 `5240126`，`tag=1` 是 `5240106`。全部 `team_type=[1,-1]`。`hero_list` 只在三行是列表：`5240102` 与 `5240106` 都是 `[[1085,220],[0,1],[0,1]]`，`5240126` 是 `[[1085,108501],[1156,218],[0,1]]`；前两行的 `can_switch_restrict_hero_list=[1,0,0]`，其他行（包括 `5240126`）该字段为空字符串。30 行都没有 `story` 或 `reserve` 字段。模块逐行保存原生完整 row，不从 `tag` 推断胜负或故事含义。

身份约束留给后续实现遵守：普通 `54030` 的 `dest` 是逻辑 node，battle 类型是 `602`；story `54034` 的 `stage_id` 是 native resource ID。它们不能互换。当前数据模块不构造这些请求。

## 任务、活动、档案与点数

`TASKS` 是从当前 bundle 的完整 `AssignmentCfg` row 中按冻结合同 25 个 limited IDs 精确选出的 `int -> native row`。其中 21 行 `condition=329001`，4 行 `condition=501` 汇总任务；没有玩家进度或领奖字段。`40005003` 的 `activity_id=320048`，但原生 `source=[16101,321001,321201]` 且合同明确列入 Skuld 的 25 个 limited IDs，因此保留。当前 AssignmentCfg 没有 Skuld 专属 `condition=300` 常驻任务，`RESIDENT_TASK_IDS` 为空；其他 family 的常驻条件不会混入目录。

`ACTIVITY_ROWS` / `ACTIVITIES` 保留当前 `ActivityCfg` 中的完整原生行：root `321001`、永久子活动 `321201`，以及其原生引用的限时子树 `320041–320045`，共 7 行。`321001.sub_activity_list` 引用 `321201`，`321201.sub_activity_list=[320041]`；`320041.sub_activity_list=[320042,320043,320044,320045]`，后四条子行均为 `activity_template=4`、`activity_theme=32` 且原生 `sub_activity_list={}`。`320041` 名称为“诗蔻蒂限时任务”，320042–320045 依次为“诗蔻蒂-剧情关卡任务”“诗蔻蒂-挑战关卡任务”“诗蔻蒂-照片收集任务”“诗蔻蒂-当前进度任务”。

收录这些 row 只闭合目录引用，不会将历史限时活动设为 active，也不改变运行时活动窗口判断；常驻 `321201` 可独立开放，历史子树是否可用仍由后续运行时依据真实父窗口决定。本轮不开放历史限时子树，也不扩展到其他活动 family。

`POINT_REWARDS` 含 `activity_id=321201` 的 10 行完整 `ActivityPointRewardCfg`，ID 为 `32120101–32120110`，`need_item_id=76`。row 按原生字段保留 `need`、`need_item_id`、`reward_item_list`；没有增加派生的 `rewards` 字段。合同服务历史显示点数来自实际 item 76 余额，这里只冻结目录数据，没有建立点数镜像。

`CONTRACT.archives` 保留 9 条 archive 记录及各自 node 条件。原服务要求该 node 的全部前驱先完成；首次完成时发一次配置奖励，重复完成只递增 `times` 并饱和到 uint32；archive 由实际 node 条件推进且保留其他 archive。拼图 `24054` 的 ID 是逻辑 node，mark `24052` 幂等。以上是源服务合同事实，本文和模块均未实现这些流程。

## Battle-only trial 数据闭包

`TRIAL_DATA` 依照 Ash 静态目录形状，完整收集标准 `220`、`108501`、`218`，Hero `1085`、`1156` 的 `avoid`/`skills`，以及 `GameLevelSetting` 的累计经验值。标准 `108501` 的空 Lua table 在静态解析后仍是 `{}`；标准 `220`、`218` 带 6 件装备，因此闭包也包含实际装备星级、60 级装备经验行和标准 row 引用的 9 个装备技能池。12 个装备 prefab 均为 5 星。

`GameLevelSetting` 的累计经验字段为：level 60 是 `hero_lv_exp_sum=206610`、`weapon_lv_exp_sum=99800`；level 80 是 `hero_lv_exp_sum=752610`、`weapon_lv_exp_sum=199800`。标准行使用英雄等级 80、武器等级 60。装备池数据来自 `EquipSkillPoolCfg.skill_id`，装备星级来自当前 `EquipCfg`/`EquipCfg2`，装备经验来自 `EquipExpCfg`。

`EquipCfg.lua` 超过默认静态解析器每资产表项上限。提取仍使用同一 bundle 和常量表 VM，仅将该 QA 解析的表项预算设为 1,000,000；不执行 Lua、不容忍超限截断。扩展预算下成功解析完整 3,752 个 native row，再只选标准实际引用的 prefab；生成脚本和该预算记录在 `qa/resume-20261114/skuld-catalog.extract.py`、`qa/resume-20261114/skuld-catalog.generate.py` 与 `skuld-catalog.evidence.json`。

Focused test 对 `h08_chapter19_map.trial_hero` 的三个标准各生成一次临时 hero，并用固定 `p54_pb.sc_54003` schema 编码。该测试只验证静态 builder 输出形状，不读取账号、DB 或永久角色资产，也不代表原生客户端战斗验证。

## 模块接口与哈希

[`h09_skuld_data.py`](../../v5_server/business/h09_skuld_data.py) 导出完整 `CONTRACT`、`TASKS`、`LIMITED_TASK_IDS`、空 `RESIDENT_TASK_IDS`、完整 30 行 `NATIVE_BATTLES`（并以 `BATTLE_ROWS` 提供同对象别名）、7 行完整 `ACTIVITY_ROWS`（并以 `ACTIVITIES` 提供别名）、`POINT_REWARDS`、`TRIAL_DATA`、`SOURCE_PINS` 与 `BUNDLE_EVIDENCE`。映射 key 为严格 `int`；getter 拒绝 `bool`、字符串和浮点数，并返回深拷贝。模块只导入 `copy`、`hashlib`、`json`，不会在导入时读取 QA、文件、DB、时钟或随机源。

完整数据闭包 canonical SHA256 为 `b40b8e9ad94aef9f039db2262c828e223d5703913ee4d3776cfa5361cd7ec785`；包含仓库内逐文件 pin 与 bundle 证据的 `SOURCE_PINS_SHA256` 为 `e8f57e542676a7db8c35be5665e383ea356de10e262ce9bb18446f045bffc176`，均由 focused test 复核。

聚焦验证命令：

```powershell
& 'qa/python-environment/h02-clean-20261011-c/venv/Scripts/python.exe' -B -X utf8 -m unittest tests.network.test_h09_skuld_data
```
