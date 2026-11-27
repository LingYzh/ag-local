# 谧光叙录 3941101 静态数据契约（2026-11-14）

## 来源与边界

[v5_server/business/h09_hodur_data.py](../../v5_server/business/h09_hodur_data.py) 将冻结契约及当前客户端表作为内存常量封装。模块导入时只验证内嵌数据摘要，不读取 QA/JSON 文件、路径、时钟、数据库或服务状态。

冻结文件 [hodur_contract.json](../../qa/upstream-20261109/v5_server/hodur_contract.json) 以原始 UTF-8 字节内嵌，SHA-256 为 **ca0d17560348dfec472864c002f12e4d4bcda2ff21b6344e6a82e7918db80dd0**。它保留了历史 sources 哈希。列出的 8 个历史原路径当前均不存在，因此 HISTORICAL_SOURCE_STATUS 将它们标为未重新验证；当前 bundle 的核验不冒充对旧反编译文件的复核。

当前 native 数据取自固定 bundle D:/ag-local-lab/clients/5.3.1-307-321/AetherGazer_Data/StreamingAssets/Windows/f/9/f9468cd00564c3c98e4f819210760be1.ys，SHA-256 为 **d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019**。本次只用静态提取器提取 7 个 Hodur Lua 资产，manifest 记录 lua_executed=false、client_started=false。AssignmentCfg、ActivityCfg、ActivityPointRewardCfg、trial 表和 ItemCfg 复用已存在的同 bundle 静态捕获。完整输入 SHA 集合在模块的 SOURCE_PINS 中，数据摘要为 **69065c9d40dc7fbac03029ab04c93967301e488f7cfff1a7cad380c7b4972583**。

## 当前 Hodur 原始行与冻结投影

模块包含 ActivityHodurChapterCfg 4 行、ActivityHodurCfg 12 行、ActivityHodurEventCfg 7 行、ActivityHodurEventOptionCfg 14 行和 BattleHodurStageCfg 12 行。NATIVE_PROJECTIONS 按冻结 contract 的字段形状投影这些行；章节、关卡链、事件选项、buff、战斗类型和挑战词缀积分均与冻结 contract 相符，字段差异为 0。

PublicBuffCfg 保存与这些关卡有关的 23 行：14 个事件选项 buff 和 9 个章节 4 挑战词缀。ActivityAffixPoolCfg 同样保存 23 行；表行通过 affix[0] 引用 ID 与 option buff/挑战词缀关联，原始 id 字段保持不变。NATIVE_PROJECTIONS["affixes"] 只比较章节 4 使用的 9 个 challenge affix，其余 14 行用于保留事件 buff 的原始关系。

## 任务、活动和奖励

当前 AssignmentCfg 中，冻结服务查询的 condition 400001..400005 范围内只有 4 个 Hodur 常驻任务：60529、60530、60531、60532，四行 condition 都是 400004，分别指向普通关卡 5310219、5310211、5310201、5310221。TASKS 和 RESIDENT_TASK_IDS 只包含这四条当前原始行，当前 LIMITED_TASK_IDS 为空。

冻结 contract 的 22 个限时任务 ID 仍完整保留在 CONTRACT 和 FROZEN_LIMITED_TASK_IDS。它们在当前同 bundle AssignmentCfg 中都没有原始行，所以全部列入 MISSING_NATIVE_TASK_IDS，不写成虚构任务、不查询或推测其奖励，也不标记完成。缺失 ID 为：

150476、150477、150478、40700001–40700018、40707002。

ActivityCfg 收录当前存在的 7 行：共享 parent 3910001、resident 3941101、排行榜子活动 3941201、限时 parent 3900401 和子活动 3900402–3900404。3910001.sub_activity_list 按原始 16 个共享子活动完整保留，未因本 family 过滤掉兄弟活动。冻结要求的 parent、resident 和 4 个限时 ActivityCfg 行均存在，MISSING_NATIVE_ACTIVITY_IDS 为空。

ActivityPointRewardCfg 对 resident、排行榜及限时 family 活动 ID 没有当前奖励行，POINT_REWARDS 为空。没有从共享 parent 的其他子活动复制点数奖励。

四个当前常驻任务奖励的 ItemCfg 结果如下。判断仅检查现有 SUPPORTED_TYPES grant 类型目录，不改 grant 规则：

| AssignmentCfg | ItemCfg ID | type/sub_type | ItemCfg 存在 | type 受支持 |
| --- | ---: | --- | --- | --- |
| 60529 | 41302 | 6/613 | 是 | 是 |
| 60530 | 40603 | 6/606 | 是 | 是 |
| 60531 | 40104 | 6/601 | 是 | 是 |
| 60532 | 1 | 1/0 | 是 | 是 |

限时任务的原始行缺失，其奖励 item ID 因而未知；ItemCfg 检查不覆盖这些缺失任务。

## Trial 与挑战语义

当前 BattleHodurStageCfg 的 8 个普通章节关卡在 hero_list 中引用 hero_id=1137、standard_id=236。模块因此收录一个 battle-only trial standard（236）、对应 HeroCfg（1137）、等级/经验行（80、60）、6 个装备行、9 个装备池及 9 个效果行，同时保留装备池、套装和经验表闭包。当前 native HeroStandardSystemCfg 行是主数据；冻结 trial_system_data.json 的 standard 236 核对了同一组使用字段，其空数组字段采用规范化的 []，native 原行中对应空值保持原样。

章节 4 的四个 BattleHodurStageCfg hero_list 都为空；对应 ActivityHodurCfg 行提供 boss_id 4010、4043、4032、4046。这些是挑战关卡的 boss/NPC 配置字段，没有章节 4 玩家 trial standard 引用。目录不会把 boss ID 填成玩家试用英雄，也不永久授予英雄。

## 评分与运行时 API

CONTRACT["scoring"] 保留历史 private_reward_calibrated_v1：奖励阈值 100000/300000/800000，clear floor 800000，4 个评分维度，time bonus 上限 300000 ms，hit bonus 上限 20，combo 和 mechanism 维度未解析。冻结 challenge 源码把该算法标为本地私有兼容规则；它不是官服评分公式证据。任何阈值均不表示已经达成，也不会因此生成奖励或进度。

模块提供 strict integer ID getters，并对返回嵌套数据做深拷贝；例如 get_stage_row、get_trial_standard、get_task、get_activity_row、get_item_reward_check。bool、字符串和浮点 ID 会抛出 TypeError，未知整数 ID 返回 None。当前限时缺失、历史评分和 item 类型均是目录事实，不会通过 getter 修改游戏状态。

## 验证

使用固定 Python 运行：

~~~powershell
& 'qa/python-environment/h02-clean-20261011-c/venv/Scripts/python.exe' -B -X utf8 'ignoredqa/resume-20261114/hodur-catalog.generate.py'
& 'qa/python-environment/h02-clean-20261011-c/venv/Scripts/python.exe' -B -X utf8 'tests/network/test_h09_hodur_data.py'
~~~

生成器核对 bundle、manifest、raw row、投影和来源 pin；单元测试比较当前原始行与内嵌目录、检查 contract 原始字节 SHA、任务/活动差集、trial 闭包、ItemCfg grant type、strict detached getters，并用固定 Codec 构造/编码临时 battle trial。结果：投影差异 0，测试 8 项全部通过。
