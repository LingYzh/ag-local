# 2026-11-17 暂停交接：现代新手、V12 基础档及在途玩法

用户明确要求「先留个 handoff 收尾，暂停等以后来做」。本轮现已停止新增业务工作，三个在途子代理全部停工并保存检查点。本文覆盖此前 `handoff-20261116-resumed.md` 的当前状态；旧文按时间保留历史，不应把其中旧的测试失败、旧哈希或活动代理列表当作最新结果。

暂停时间：2026-11-17 00:19 左右（UTC+8；2026-11-16T16:19Z）。这是工作区检查点，不是发布、全核心完成或实机验收。

## 恢复入口与边界

- 仓库为 `D:\ag-local`；默认终端目录可能仍是上游 `D:\Alpha-Persei-Cluster`，运行命令务必显式指定工作目录。
- Git 仍为 `main` / `340821db31da4763d36e183c486ccf109c737c8e`。已有大量跨轮修改与未跟踪文件；本轮未暂存、提交或推送，禁止清理/覆盖旧成果。
- 暂停前已保存 `qa/resume-20261117/paused-git-status.txt` 与 `paused-checkpoint.json`，后者记录 15 个在途源/测试文件的 SHA 和纯语法解析结果。734 个状态条目是收尾文档写入前的工作区快照，不是本轮改动数。
- 当前已注册候选为 **279 模块 / 286 处理器 / schema8**，schema8 指纹为 `7f845e74a5d297f7b14d123f3281194fc0d5baa8374c20a64848315673769956`。
- 11/14 已验收的历史闭包为 **269/284/schema7**，不覆盖本轮编辑后的候选。Hodur/Tower 新文件均未注册；没有 schema9。生产 `COMPATIBLE_RULESET_EDGES` 仍为空。
- 本轮及收尾没有启动游戏/服务、正式激活或正式档写入；暂停收尾没有重新检查正式档，也没有新跑业务测试。不能把历史正式档记录称为刚刚重新核验。
- 正式档历史只读基线：save UUID `f8b92d94-d246-405b-888e-92f2a8e42eb7`，r677，commit `653f6e21ab55fa117342c97e752fdf89`，194 份凭证。备份：`qa/resume-20261114/formal-latest-20261114T133912303375Z/save.sqlite3`。下次实机前必须重新备份当时最新正式档，不能回退已获得的进度。

## 用户已经确定的约束

- 范围仅现有 Windows PC 单机核心；AI、多端资源、远程管理、Linux 另议。继续采用经济型 Luna 执行，`gpt-6.1-terra` 专做实机，root 负责架构、合并及最终验收。
- 先使用本地可信客户端/官服证据；不足时允许参考固定 APC 5.0.3 实现并逐项记录本地兼容规则。固定上游为 `qa/upstream-20261109/v5_server`，不能用安装目录里可变的上游树替代冻结来源。
- SQLite 是唯一 CAS/当前状态归属；普通请求/冷恢复不得重放全史、全量重写存档。保持旧 schema 精确 reader、旧工厂摘要、永久领奖防重和确认效果重建。
- 公会及联合攻坚继续关闭；`160198,172175,172176,172250,172251,172252` 六项不阻塞单机新手毕业，但保留真实进度/状态，不标完成、不发奖励。
- 不造进度、支付、库存或自然资格。自动化的合成战报要明确标记，不能称为实机胜利。战斗/获胜由用户完成，代理负责准备、非战斗操作、结算观察及冷持久化。
- 客户端首启动画后点击中央圆圈中心通过 QTE；重复出现的本游戏协议界面已有点击授权。按既有生命周期协议退出客户端/服务，不按瞬时 PID 或进程名强杀。
- 体力 140 是满体力仍可进食额外加 20 的结果，保留此行为。

## 已落地、尚待最终冻结与实机的部分

### 现代新手 v3

当前已接入原 Role / 发布 Task 双归属、唯一 SQL 协调器、永久签到/等级/积分领奖键、59011 输出，以及实际认证/1030007 通关激活。旧 claims reducer、旧工厂输出与旧版本入口不自动改写。

- 单机毕业纯层与接线已完成：309 项真实已领奖、原有签到/等级/积分里程碑及全部 15 项真实委托；原 315 项路径保持原规则。最后一次领奖与无奖励毕业写入同一 CAS，ACK 后发送最终 59011；满 128 批量时推迟到认证归并。尚无全 309 自然通关或原生毕业验收。
- 库存事实当前 134 行 / 13 条件，包含真实 49001 宝箱百分比达成的 463；培养、抽卡、实际购买、空间站、资源/装备等已接入原已接受增量。
- 32042 推荐、32044 语音、实际 32016 海报变更、真实新故事完成等各有证据边界；14102 普通文本阅读不冒充剧情完成。
- c473 使用真实普通梦境六星奖励领取的前后状态；仅准备好星数、进阶积分领取不计。该 SQL 案例走 45202，不包含 45110。
- 最新 c405[205] seizure 清除计数仅在真实成功结算且新增 battle 索引时产生；失败/仅分数不计。纯检查已通过，正向自然 SQL 仍缺可用新档 35011 基线。
- 常驻 type211 批领使用已注册的常驻任务集合，补回 Osiris 四项；保留真实 type/activity、等级、过期、领奖与就绪检查。
- 尚缺 Tower 440/442、Core Alpha 495、完整教学 406/402、weekly454/472 的精确 producer，以及普通礼物自然获取和更高阶领奖资格闭环。不要因 UI 名称相近，把 Tower4010 错接到旧 Mythic3026。

### V12 新档基础

新增独立 `build_core_fresh_save` / preset10-policy12，不替换默认 preset8-policy10；旧 `build_modern_fresh_save` 仍精确 V11，历史 1–11 字典/摘要保持。

- 补 25009 空资源状态、67001 空空间站及免费 Mimir10001/技能1、15009 真实零值 53/54/55/56。
- seed10503 是实际创建时间锚点，登录报文仍使用实时 clock；不能把 seed 快照当登录时间。
- 既有 shop99/10/11 仅对配置 cycle2 建立创建时月界线，次数0；不猜 cycle1/未知货物，不放宽原月刷新校验。
- 最终 preset10 SHA：`4be54b04cb98f77460913d0937ab5c148da7ed8c8a4d2a387f38bc845122c8d7`。
- 最终 policy12 SHA：`ea9f3739a0c9784e0855a1051f17dd6d2933ae631e1d675bb76f5e94e4791cd6`。旧 handoff 内 `490303...` 已过时。
- 冻结来源与 SQL 结果见 `fresh-foundation-v12-contract-20261116.md`、`fresh-foundation-v12-sql-contract-20261116.md`、`qa/resume-20261116/fresh-core-sql-qa-20261116.md`。
- Worker 最终 4 项真实认证/SQLite 流程通过 46.039s（合成战报）；空间站双归属、重复、冷恢复、body/frame/commit 故障覆盖。skip 可自然进入资源2010101；non-skip 当前没有合格 type2，不称两者都已打资源。
- root 的 55 项工厂/schema/适配/毕业检查在最后月界线及来源 pin 修订之前；恢复后需独立复核最终版本，不把早期结果覆盖最终源码。

### 独立周边界修复已完成

此前 DreamSQL 的周四回归确实暴露：周状态持久化依赖无关 passport 维护意图。当前已改为有界 `weekly_period_due`，在原响应编码预检后由原唯一 CAS 持久化真实 period fact/永久键；不造空 settings_update。回退时钟只读。

同时修复 weekly `_provider_updates` 的浅复制边界，防止预览在失败前污染只读 memo。账户 commit gate 识别 due-only，prefix 推送 gate 仍只依赖真实角色意图。

root 后续 11 项 period/Dream/newbie-progress SQL 通过 156.381s；新增 body 与 SQLite commit 故障检查通过 7.459s（1 项含两个故障场景）。Worker 另有周/Mythic/设置/登录等回归，详见 `weekly-period-maintenance-qa-20261116.md`。这替代旧持续 handoff 中「周边界仍修复中」的状态。

## 在途代码：必须按下面状态恢复

### Hodur / 谧光叙录：纯层完成，桥接只起稿

存在五个新业务模块：`h09_hodur_data.py`、`h09_hodur.py`、`h09_hodur_projector.py`、`h09_hodur_tasks.py`、`h09_hodur_adapter.py`。**全部未注册**，没有 Battle/receipts 模块，没有运行时/codec/schema/处理器接线。

- data 覆盖 3 个普通章节 / 8 关、7 事件 / 14 选项、4 个 type92 挑战；22 个已删除限时任务不能重新创造。四个真实常驻60529..32由原 Task 发奖。
- 纯引擎包含普通路线、事件、reset 保留历史通关、挑战 HP/重试/affix 锁/提前结算/最佳分；保存当前 pending 和有限 last-resolution，不建全史日志。
- 挑战计分采用有来源记录的 APC 本地兼容规则，不称官服确认；未知受击次数不加受击奖励。
- Projector 采用五字段闭合状态，可信 -75 上下文，严格 intent/proof/effect，经济零变更、原位渲染。Worker 引擎+Projector 19 项通过；root 尚未独立复跑最新 Projector 组合。
- root tasks 纯层通过，按真实历史关卡键推导进度；继承档不捏造缺失任务/已领奖。fresh 的新常驻行需要真实等级30–100。
- adapter 只是 root 起稿，**无行为测试、未接线**。含 -75 context、常驻3941101活动 overlay、preview 与89422/89424/89426入口。初始化给缺失旧态输出空的新当前运行视图，不推导历史/任务/发奖；这项 UI 边界仍需 root 审核设计一致性。
- 下一步：先独立 review/测试纯层及 adapter，再实现真实 Session/ModeReport/player bridge 和永久 battle-begin/result receipts；统一原 Role/Task、runtime proof、schema9 与四套源码清单。最后完整自然 SQL、重复/冷/确认恢复/编码与提交故障，之后才计接入。
- 队伍只能使用真实 owned 或允许的 battle-only trial236，不授予挑战 NPC。挑战 HP 必须对应准确参战队伍；ModeReport 对负过杀 HP 的当前严格校验与冻结上游宽容规则有差异，尚未解决/确认，不得编造 HP 或受击次数。

### Tower：数据完成，接口重构停在半途

`h09_tower_data.py` 与其 3 项检查通过；20 区 / 200 关全部从 native `ChapterCfg.section_id_list` 验证，不再沿用早期「没有区域成员字段」的错误结论。所有 25 对现代442参数有对应目录。

`h09_tower.py` 和 `test_h09_tower.py` 处于**部分 API 迁移**，不可称当前测试通过：

- 已落盘 `save_id`、字符串 area-key 的 frontier dict、完整 `{info_list:[...]}` provider、`apply(state, action, body, now)`、正 uint32 单调时间、token begin-time、last-resolution settled_time。
- 测试仍残留旧 list provider/frontier 与旧两参数调用；契约还是改版前形状；`__all__` 仍引用已移除 `ACTION_KEYS`。尚无新 Tower QA 记录。
- Worker 最后一次 16 项通过发生于本次 API 修订前，**对当前部分改版已经失效**；收尾未重跑，预计需先修接口/测试一致性。
- 恢复先完成此局部改版、时钟/哈希/frontier invariant 与文档，再跑 Tower 两模块测试。fresh frontier `{}`；missing legacy `None` 阻断首次奖励；捕获 stage0 保持原样。不能将缺失旧态当新档。
- 尚无 Projector/运行接线/真实奖励事务。200 关掉落皆确定性100%，原发奖引擎需补 native 已知装备510005/520005/530005的有限映射；不可把装备当货币或丢弃。完成关不允许重复首通。

### 教学：只有静态证据，未创建数据模块

保存于 `qa/resume-20261116/newbie-mode-teaching-static-20261116/`：`extract_static.py`、`decode_catalog.py`、`teaching-catalog-evidence.json` 及四次 capture。

`capture-4/manifest.json` 为37/37资产完整抽取；初始 `capture/` 是解析预算中断的部分输出。静态证据包括84英雄教学、12基础阶段、103有效 hero_list 引用、84 HeroStandard NPC、84 HeroCfg、504主动技能行、DropCfg250001/250002、Chapter402/403、ChapterClient402及 XP/装备闭合。

**没有** `h09_teaching_data.py`、对应测试或 contract，也没有运行 unittest。下一步生成有限 catalog/getter、来源 pin、纯检查和契约，再设计完整12/13战斗 producer。

必须保留两个差异：native117001.skill_lv=25，既有 h08 捕获路由实际逐技能 `[35,35,35,35,35,1]`，不可静默改写；6020304虽在type12阶段表，但不属 ChapterCfg402 section，不能自动计 c405[402]。ChapterClient402 UI解锁5与Chapter402/403本身level1需分别保存。

### Core Verification：只有固定资产抽取，未创建数据模块

保存于 `qa/resume-20261116/core-verification-native-static-20261117/`：20个 `.lua.bytes`、traces、manifest。确认256条 Info、32个普通战斗阶段、288条 native 奖励；挑战mode1–4阶段数量15/9/8/24。**没有** h09模块、测试、contract，也没运行测试。

下一步先做完整静态 catalog：normal/challenge 各自关联、奖励/affix/来源；不猜 NPC，当前普通和挑战战斗表只有 monster_level，没有直接 NPC ID。普通 type67 的 dest 是 Info ID，实际 stage 取 Info.stage_id；boss_type1才是新手 c495 Alpha，不能把 Beta计入。

### 静态来源共同 pin

以上原生资产均惰性抽取、不执行 Lua、不启动客户端。固定 bundle：

`D:\ag-local-lab\clients\5.3.1-307-321\AetherGazer_Data\StreamingAssets\Windows\f\9\f9468cd00564c3c98e4f819210760be1.ys`

SHA256 `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`。运行时不得读取 QA 目录或临时提取文件。

## 验证证据如何使用

以下为本轮阶段结果，存在交叉，**不能求和成总测试数，也不是最终冻结源码全绿**：

| 范围 | 实际结果与限制 |
| --- | --- |
| root 新手基础/进度自然 Codec/SQL | 14项，259.974s；在后续周边界/毕业/部分 producer 改动前 |
| worker 新手业务 SQL | 5项，49.800s；真实签到票→抽卡、实际购买、冷恢复等 |
| root c473 真六星领奖 SQL | 1项，10.806s；合成战报，不是原生胜利 |
| root task/event/receipt/RPC | 94项，5.340s；后续 seizure 前 |
| root seizure/event/task | 71项，2.368s；无 seizure 正向自然 SQL |
| root 毕业/事件/task 子集 | 58项，1.674s；无完整自然309毕业 |
| root 周边界/Dream/新手进度 SQL | 11项，156.381s；修复后通过 |
| root 周边界 body/commit 故障 | 1项，7.459s；两个故障路径 |
| worker V12 最终自然 SQL | 4项，46.039s；root需独立复核最后修订 |
| root Hodur data/engine/tasks | 23项，5.793s；后续tasks小修另3项通过 |
| worker Hodur engine/projector | 19项通过；未注册，root待独立验收 |
| root Tower data | 3项，0.130s；不覆盖半途改版 engine |

收尾只做15个在途文件的 `ast.parse` 语法检查及交接文件检查，没有运行新业务测试。语法通过不代表接口、导入、逻辑或运行接线通过。

## 下次实施顺序

1. 先读本文、任务台账及 11/14 已验收边界；保留所有旧修改。清理 Tower 半途接口迁移到可测检查点，独立复核最终 V12、周边界与 Hodur Projector，再推进 Hodur 整组事务闭环。
2. 继续新手真实 producer：Tower200、教学全目录与真实12/13战斗、Core Alpha/挑战，及 seizure/weekly 精确绑定。明确老档缺态/新档基线，不借初始化补造历史。
3. 排查真实礼物获取：64种subtype1礼物未找到普通商店/签到/通行证/掉落来源；30112..14为测试包，不能拿来发放。Skuld自然任务产出30015是subtype2信赖礼物，可能支持109/116，但不能假称112礼物列表。更高任务/委托领奖通过自然路径证明。
4. 完成剩余9组小游戏：Hodur3941101、VehicleBall4243101、RogueCard4142701、AutoChessPVE3740601、SummerPub3539101、Quanzhou323641、SummerBoard283011、Sphero242841/851/861/871、Kadas4343601。Hodur纯层不减少已接入缺口数。
5. WarChess剩余21动作及global5/6/7/9、secondary/ship/cannon/multiteam/stone，W09主线1132309自然空队伍证据，宿舍type6 holder producer及其余单机细节。
6. 最后统一精确源码冻结、旧schema/工厂/data-only恢复、最新正式副本兼容/冷恢复/永久领奖防重；再集中由6.1terra做非战斗实机准备/暖冷观察，用户完成胜利。全部通过后才切换正式档，生产规则edge必须有定向证据。

固定测试解释器：`D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe`，在 `D:\ag-local` 下使用 `-B -X utf8 -m unittest ...`。普通系统Python可能解析到别处的 tests 包。不要重跑已执行的一次性 `qa/resume-20261116/register_newbie_sources.py`，也不要无审核重跑拒绝覆盖现有文件的 Tower catalog生成器。

恢复后按此继续；在用户再次要求前保持暂停。
