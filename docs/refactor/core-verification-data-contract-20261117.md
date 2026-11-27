# Core Verification 静态数据契约

本契约定义固定客户端 Core Verification 目录，不包含战斗引擎、进度写入、领奖事务或运行时配置读取。h09_core_verification_data.py 将解析后的常量嵌入模块；导入和 getter 不访问 QA 目录、上游目录或客户端安装目录。

## 覆盖范围

| 数据集 | 来源 | 行数 |
| --- | --- | ---: |
| 普通 Info | CoreVerificationInfoCfg.lua.bytes | 256 |
| 普通 Battle | BattleCoreVerificationCfg.lua.bytes | 32 |
| 普通原生奖励 | CoreVerificationRewardCfg.lua.bytes | 288 |
| 挑战模式 1 Battle | BattleCoreVerificationClCfg.lua.bytes | 15 |
| 挑战模式 2 Battle | BattleCoreVerificationCl2Cfg.lua.bytes | 9 |
| 挑战模式 3 Battle | BattleCoreVerificationCl3Cfg.lua.bytes | 8 |
| 挑战模式 4 Battle | BattleCoreVerificationCl4Cfg.lua.bytes | 24 |
| 挑战原生奖励任务 | CoreVerificationClRewardCfg.lua.bytes | 124 |
| 挑战原生徽章 | CoreVerificationClBadgeCfg.lua.bytes | 80 |
| 被挑战配置引用的 ActivityAffixPool | ActivityAffixPoolCfg.lua.bytes | 141 |
| 被普通 Info / 池行引用的 AffixType | AffixTypeCfg.lua.bytes | 153 |

普通 Info 当前引用 25 个不同的 stage_id。32 行 Battle 均保留；其中 7 行没有当前 Info 引用，catalog 为其保存空 info_ids，不补造 Info。这个事实与 32 行原生 Battle 表并不冲突。

## 普通模式身份与奖励

普通任务静态身份使用 type=67。dest 是 CoreVerificationInfoCfg.id；实际战斗关卡来自该 Info 的 stage_id，难度来自 difficult。Alpha 是 boss_type=1，可作为新手条件 c495 的候选；Beta boss_type=2 不计入 Alpha 条件。

普通奖励保留原生 cycle、reward_type、condition 和 reward。reward 中的每个 [item_id, amount] 都保留原始顺序和身份。256 个 Info 与奖励表的匹配已逐行核实：周期相同、reward_type == boss_type，且 Alpha 条件为 113000 + difficult、Beta 条件为 113010 + difficult。每个 Info 恰好匹配一条原生奖励。周期 0 的 32 条奖励无 Info 关联，仍完整保留在独立原生表中。

get_normal_task(info_id) 返回该静态身份、原始奖励行和 Alpha 候选标志；它不代表已产生任务进度或领奖效果。

## 挑战模式与奖励

挑战模式 1–4 与普通 catalog 分开。每条挑战 stage getter 返回四个独立来源视图：native mode 行、native Battle 行、冻结 APC 的 CL 投影、冻结 APC 的普通目录投影。字段不会跨来源合并。

native mode 与对应 Battle 表的 stage ID 集合逐模式完全相同，行数依次为 15、9、8、24。挑战原生奖励任务保留全部 124 行的任务 ID、活动 ID、条件 ID、奖励类型及原始奖励项；挑战原生徽章保留全部 80 行。模式 4 冻结奖励配置单独保留 229/311 两个 profile、共 12 个任务及原始条件参数和奖励输出。它只提供静态配置，不实现资格或领奖行为。

冻结 core_verification_cl_catalog.json 含每模式 2 条占位记录，与 56 条本地 native stage 分开保存。其奖励任务与 native 表 100 个 ID 重合，另有 24 条仅在 native 表、2 条仅在冻结投影；徽章有 60 个重合 ID、20 条仅在 native 表、4 条仅在冻结投影。各来源均按原始行保留，未为凑数而改写。

## 词缀与 NPC 边界

普通 Info 的 affix_type 第一项关联 native AffixTypeCfg.id。挑战 mode 中的词缀/增益/减益字段关联 native ActivityAffixPoolCfg.id；池行中的 affix 第一项再关联 AffixTypeCfg.id。数据只包含这些原生字段引用到的池行和词缀行；空字符串、空表及等级参数保持原样。

88 条普通与挑战 Battle 行都有 monster_level，没有直接 NPC ID 字段。npc_reference_audit 明确记录空 NPC ID 集合。catalog 不从怪物等级或地图号推测 NPC。

## native 与冻结兼容来源

普通 native Info 来自 qa/h07/newbie-core-producers-static-20261116/，普通 Battle 与其行为模板也来自该冻结提取目录。追加挑战及奖励资产来自 qa/resume-20261116/core-verification-native-static-20261117/。两份 manifest 的 bundle SHA 均为：

d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019

固定 bundle 为：

D:\ag-local-lab\clients\5.3.1-307-321\AetherGazer_Data\StreamingAssets\Windows\f\9\f9468cd00564c3c98e4f819210760be1.ys

解析只使用 tools/research/current_config_tables.py 的惰性常量表解析器，不执行 Lua，也不启动客户端。动态 template、action、data、view 和 tool 资产仅纳入 manifest/source pin；没有解码其 prototype 映射或从动态行为推导规则。所有参与输入、native asset bytes/traces、两个 manifest、冻结 APC 输入和解析器源码均在模块 get_source_pins() 中按 SHA256 固定，共 67 个文件 pin。

冻结 APC 输入包括 core_verification_catalog.json、core_verification_rewards_complete.json、core_verification_cl_catalog.json、core_verification_affix_custom.json、core_mode4_rewards_cfg.json、weekly_challenge_service.py 和 core_mode4_reward_service.py。这些视图由 get_compatibility_source() 单独读取；运行时不会从这些路径读文件。

已验证的形状差异不做归一化：普通 Info 有 64 行的 native affix_type={} 与 APC affix_type=[]，另有 64 行的 native recommend={} 与 APC recommend=[]。它们在不同来源树中独立保留。

## API 与稳定性

- get_normal_info(info_id)、get_normal_battle_stage(stage_id)、get_normal_battle_info_ids(stage_id)
- get_normal_reward(reward_id)、get_normal_reward_for_info(info_id)、get_normal_rewards_for_cycle(cycle)、get_normal_task(info_id)
- get_challenge_stage(mode, stage_id)、get_challenge_reward(task_id)、get_challenge_badge(badge_id)
- get_activity_affix_pool(pool_id)、get_affix_type(affix_id)、get_activity(activity_id)
- get_mode4_profile(profile_id)、get_mode4_task(profile_id, task_id)
- get_compatibility_info(info_id)、get_compatibility_reward(reward_id)、get_compatibility_source(name)
- get_summary()、get_rules()、get_source_pins()、get_source_inventory()、get_npc_reference_audit()

所有 ID getter 都严格要求 Python int，布尔值、字符串、浮点数和 None 抛出 TypeError；未知整数 ID 返回 None。get_normal_rewards_for_cycle() 对未知整数周期返回 None。getter 返回深拷贝，调用者修改结果不会污染静态常量。

Data SHA256：409f2c13bf87412d153df5a7d3fc1a121eb111ec3c9ecac61424f250b574153e

Rules SHA256：e8156bde7848fb13ce82a355fe6e69f634914b5c4270912b7667bf2de5363bb4

## QA

完整规范化数据快照和 pin/计数审计分别保存在 qa/resume-20261117/core-verification-catalog-20261117.json 与 qa/resume-20261117/core-verification-source-audit-20261117.json。生成脚本为 qa/resume-20261117/core-verification-build.py。

测试命令：

D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8 -m unittest tests.network.test_h09_core_verification_data -v
