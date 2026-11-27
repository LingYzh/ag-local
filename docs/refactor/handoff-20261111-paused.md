# 2026-11-11 暂停交接

用户明确要求“准备收尾，暂停下等下次来做”。已停止扩展，子代理已交回文件；没有启动原生客户端/服务，没有发布新包、切换正式绑定、提交或推送。

## 目标和不能改变的约束

继续现有 Windows PC 单机核心 W01–W11，W12 可选产品线另议。缺乏完整官服证据时可采用明确记录的固定客户端/APC 5.0.3 本地兼容规则。SQLite 当前 DTO、有限流水尾和精确索引是普通路径；不得恢复全史回放、全文件读写或单纯调大常量。所有经济变化先准备必要帧，再一次 CAS；永久领奖防重必须覆盖冷恢复和 confirmed reconstruction。正式档先用副本验收，通过后再切换；切换前重新备份最新实际档，不能用本次 r677 副本覆盖后续进度。

用户补充已落实：自然疲劳恢复上限 120；满 120 可当日进食一次 +20 至 140，已有 140 不截低。首次游戏过场的 QTE 点击画面中央圆圈中心。

## 正式现场保全

暂停时再次核对 SHA256，均与本轮开始相同：

- 正式 catalog `C:\Users\AnnaC\AppData\Roaming\Masurca Regulus\deployment-catalog-v1.json`：`5f0dfc22afb933ab63f1b0c43d51999ca58360ed057e0bfd686aaf7831340081`。
- 当前 profile `D:\AGLocalInstances\CurrentUser\sqlite-refresh-20261110-22052ac5-9a17-464c-b0c0-0c86c3537e97\control\profile.json`：`41c457c959d39ddf3a14614cf1a13529412c4b65924be3d4ed7e9afc4f9cd83b`。
- 独立数据备份 `qa/resume-20261110/formal-copy-test.agbackup`：`59f6b293cd2d6aa3907694967590fced670035a8700b4e4989da1b00bf577fae`，源 r677，194 凭证。

仓库仍是 `D:\ag-local` main，HEAD `340821d`，有大量既有和本轮未提交改动。不要 reset、覆盖整包或修改 `D:\Alpha-Persei-Cluster`。当前启动器仍指向此前已验证 SQLite 包，新的源码业务尚未正式部署。`COMPATIBLE_RULESET_EDGES` 的生产集合尚未冻结；QA 的临时精确 edge 不构成正式激活授权证明。

## 本轮已验证的增量

- 通行证：显式 adopt/rollover 和 v2 周期领奖，周一 UTC+8 05:00；旧档首次保留 XP/claims，有效 paid 按真实旧截止到期，后续周仅免费。旧 kind/receipt 保持原语义。3 项本族 SQL/纯测试覆盖跨周、付费轨补领、截止、时钟回退、proof 篡改、必要 body/frame/SQL 失败和冷态防重。未做原生验收。
- 59002 新手 15 实际登录日、59006 三个有证据的已存在权利分支已接 SQL；不虚构购买/教学/已完成进度。见 `test_h09_newbie_sign.py`。
- 战棋：新增 `h09_warchess_battle.py`，接真实角色 builder、54030/32 和现有 UDP lease/CAS。新档首图合法路径 14 场合成战报/5 箱/100%；必要入场/结算、箱资产/ACK 和 SQL 故障零写；冷重开拒旧 bid，推进后旧回执失效。`tests/network/test_h09_warchess_battle_sql.py` 是可复验入口。
- 正式档副本首图同样通过：`qa/resume-20261110/inventory-copy-0d8fbb9a-059d-4b87-aeb4-8b601dfe3cec/warchess-result.json`，5 个旧箱无新 receipt，钱包、源 archive 不变，冷态和 confirmed 一致。349.8 秒，属于显式管理验收，不是普通请求全史操作。
- 新增 `network.battle_report.ModeReport/parse_mode_report`，仅新战棋 opt-in；field10 HP 映射来自冻结 APC，不声称本轮 native 捕获。网络/session 19 项通过，后续真实 SQL 名单不符拒绝、25% HP 冷态/confirmed 专项通过。
- 旧 normal mythic 未支持难度会阻断无关登录的回归已修复，被动投影保留旧值，实际未知玩法操作继续拒绝；上述正式副本已验证登录兼容。
- 部署闭包独立扩至精确 181 模块/245 命令；保留发布过的 151/161/162 模块和 205 命令别名。75 项绑定/导入/portable 检查通过。源码闭包验证通过不等于新 factory bundle 已生成、部署或 native 验收。

## 尚未启用的检查点

### 真人食堂

先读 `docs/refactor/canteen-human-integration-contract-20261111.md`、`qa/resume-20261110/canteen-human-pause-20261111.md`。skill/staff/tick 纯模块已完成，450 组独立逐 tick oracle 覆盖共享库存、容量及非零相位；高精度量子是固定 92/99 位整数，不随流水数增长。半 tick 按旧费率保值、停产不积欠；满仓时 v2 不保留新溢出银行小数。

business/claim/dorm/role 中已有未启用候选方法和受 `_human_state` 条件保护的支路。新 RPC/kind、schema2 字段、receipt、规则 pin 均未注册，现有工厂不可生成该状态，不能直接对外暴露。暂停前本族 30 项通过。下一步查固定公共大厅容量，然后完成岗位/房间/权威疲劳单一所有者、三种事实、typed 领取凭证、帧/CAS、真实 SQL 冷恢复和 confirmed。type7/10 委托以及 type5/6 恢复技能还须继续，不能只做真人岗位就算 G07 全完。

### 虚构推演

先读 `qa/resume-20261110/rogueteam-pure-progress.md`。仅 3 个未注册模块：`h09_rogueteam.py`、`_rules.py`、`_data.py`。数据 hash `d5f1dffa3391cca653e26b46b135aa45d72c67d610d2b4ea9eb3d58aeacebcc9`；规则 hash `494b3f05b93e6cd85e080ee125c74241dc9866a55f497d08c7755371e6b6d2df`。17 项纯/codec 通过，未完整自然三层通关。还缺 1200004/pool301 55 个正面圣物效果、1200002 全事件、招募、阈值/终局完整链及共享 SQL/receipt/battle/login。不能把合成 Boss/终局片段当自然通关。

### 多维

先读 `docs/refactor/polyhedron-engine-contract-20261111.md`。6 个新纯模块（engine/rules/4 data），规则 hash `3c56ef9c986e0aa9424307a3ba902623171b48e94b836d3249d068a92e5e2024`。6 项纯/codec 覆盖 25 层路线、19 ACK、53 套专用 type2 角色；尚未接共享 SQLite、typed receipt、battle、登录及 native。45/46 影子必须与实际钱包同 CAS 核对；旧未知 state2 保留且拒操作，不能猜旧战斗身份或补发历史奖励。

### 后期章节空队伍研究

静态证据在 `qa/resume-20261110/chapter-team-caller-audit.json/.log`，9 个特殊阶段为 `team_type=[1,-1]`、`need_default_team=0`，无标准角色；1132309 仍未知。`h09_chapter_empty_team.py` 仅候选 helper，未注册；生产 chapter/prologue/story/player 接线已退回本次研究前的受支持集合。未通过的 SQL 实验已移至 `qa/resume-20261110/chapter_empty_team_pending.py`，不能直接发布。该实验的 factory patch 需贯穿 plan 构造/冷重开，否则新档基准验证会拒绝。

## 验证和下次顺序

收尾已确认业务规则可导入，prologue pin `ca5397a42e5ec9e3580b9a987194a5992f3dcfc48f29b09832d7aaab3eb05a4a`、story pin `481ce0a781444a35c47a655dcd5febbbbb7dca3074a1f86ad1dc8d6b3522b8f2` 恢复为此次空队伍研究前值。5 项 HP/网络/闭包窄回归通过；末轮 state codec/parts、bounded maintenance、passport 共 23 项通过（19.289 秒）。没有待运行的收尾测试或由本轮启动的服务。

另有未解决的广回归问题：`test_h08_battle_player.BattlePlayerTests.test_builds_configured_prologue_trial_templates_and_encodes` 把当前所有扩展 STAGES 当作旧序章固定试用角色，并假定没有 equip_list，现出现大量范围/期望不匹配。最近一次 50 项联合运行并未全通过；不要宣称全量绿色，也不要删断言掩盖问题。继续时需分清序章、拥有队伍和后期完整试用模板，再保留相应真实编码/装备验证。更早已知的 mainline stage7 分支基线失败也需单独复核。

先完成并验收 Human SQL，再将 p88/多维纯引擎接唯一 CAS；继续 W09 特殊阶段、其它小游戏及人机决斗王。所有模块稳定后再冻结 schema2/规则精确兼容 edge，补全模块闭包，重建独立 factory 两种新档及旧档 restore，最后做原生温/冷启动与用户实战。正式切换必须使用届时的最新正式档副本与新备份。
