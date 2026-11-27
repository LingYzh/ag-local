# 2026-11-18 PC 单机核心暂停交接

用户随后已恢复工作。以下保留暂停时的记录。教学关最新验收见
[教学 SQLite 契约](teaching-sql-contract-20261118.md)。

用户已明确要求本轮收尾暂停；下次明确恢复前不继续实现、扩展测试、研究或实机操作。
本文件是新的恢复入口，前一段持续记录仍保留在
[handoff-20261117-resumed.md](handoff-20261117-resumed.md)。

## 范围与调度

- 完成现有 Windows PC 单机核心；AI、多端资源、远程 Web、Linux另议。
- 经济型：执行默认 Luna max；6.1 Terra只做实际客户端验证，root负责设计、整合与最终验收。
- 社交关闭；六项社交任务160198/172175/172176/172250/172251/172252不阻碍单机毕业，保留真实进度和奖励状态。
- 用户完成战斗胜利；代理仅做非战斗操作、准备、结算观察与冷恢复。首次动画QTE点中央圆圈中心。
- 下次实机前备份当时最新正式档，保留用户新增进度。按已验证生命周期关闭客户端/服务。
- 140体力可由满120后进食增加20产生，不能按异常截断。

## 当前源码和正式边界

仓库 `D:\ag-local`，HEAD仍为340821d；工作区包含大量累计未提交改动。
本轮没有stage、commit、push、游戏/服务启动、正式档切换或正式档写入。
暂停时尚未重新读取正式档确认新状态，不把11/14历史探测当作本轮验证。

当前已注册候选302模块、289个CORE_AUTHENTICATION_HANDLERS、schema11：
`54a4573cf268101eb2b8ff9a48156be9e37a8cbbbd65bb7e55d3e342097b8dfa`。
新增教学只扩展原h08_hero_trial.Projector的可选 `_base_provider`，原 `_provider` 仍必需。
schema1–10精确读者保留；schema10指纹为
`f05707bc81b1fa5442af40bcd8bab8c9a454baef5edb2d4087c28259f2bdf571`。
production `COMPATIBLE_RULESET_EDGES` 仍为空，不允许普通打开时猜测规则迁移。

工厂默认仍preset8/policy10；现代新手为独立preset9/policy11，核心补全为独立preset10/policy12。
V12 preset SHA `4be54b04cb98f77460913d0937ab5c148da7ed8c8a4d2a387f38bc845122c8d7`，
policy SHA `ea9f3739a0c9784e0855a1051f17dd6d2933ae631e1d675bb76f5e94e4791cd6`。
不自动把旧存档转换为新手version3，也不更改历史工厂产物。

历史正式副本验收仅覆盖269模块/284处理器/schema7，UUID
`f8b92d94-d246-405b-888e-92f2a8e42eb7`、当时r677/194凭证。
正式源路径：
`D:\AGLocalInstances\CurrentUser\sqlite-20261110-d2ff2082-0ae7-4711-bdb1-3b6dba0267c3\promoted.sqlite3`。
历史备份：`qa/resume-20261114/formal-latest-20261114T133912303375Z/save.sqlite3`。
不能用这个历史副本覆盖用户此后的正式进度。
本次302个注册源的暂停hash清单保存在
`qa/resume-20261117/paused-source-manifest-20261118.json`，标记为paused_not_finally_accepted；
所有注册Python源和12个focused测试文件AST解析通过，相关diff空白检查通过。

## 已确认的自动化检查点

- Hodur：此前root完整SQL2项通过55.152s，含有限尾部冷恢复和独立全量审计；尚无当前最终版本实机验收。
- Tower：root干净合并26项通过478.088s，覆盖全部200关、奖励、等级门槛、1139首获/重复、六种原子故障、永久身份、冷恢复与全量审计。
  当时294源码/schema10的完整源副本和manifest保存在
  `qa/resume-20261117/tower-accepted-20261118/manifest.json`。
  该检查点先于教学接线，不能直接当302源码全量回归。
- 教学：root纯owner/progress/tasks14项通过1.261s；source admission单项通过1.760s。
- 教学transport：root独立review四个接线源diff，并复跑5项通过29.750s，
  `qa/resume-20261117/root-teaching-transport-final.log`。
- 教学codec/stock：root独立review并复跑43项通过3.044s，
  `qa/resume-20261117/root-teaching-codec-stock-final.log`。
  验证精确历史schema、当前可选字段、164条/17类现代stock、未知/orphan/错位owner及迟到资格读取当前owner。
- 教学最小SQL：worker真实V12自然level11副本，两关4020007/4031011的54030→UDP ModeReport→54032验证1项通过8.893s；
  entry零写，首奖分别1×25+2×2000与1×30+2×3000，角色/经验/等级/体力不变，原Role与published Task相等。
  这是合成报告的自动化验证，不是native gameplay；全教学SQL尚未root验收。

## 教学当前实现与待验证

八个h09_teaching模块已在四份source list注册；Role/Task/receipt/runtime、原47003所有者、
Session/UDP/战斗入口/结算及初始化均已接线。95个真实Chapter成员包括11基础、84角色教学；
孤立raw stage6020304不允许进入/奖励。fresh缺态按已证明政策置零，继承档缺provider保持未知。
原4031170首通继续原hero_trial与35技能卡；SQL已首通的重复练习才走teaching ModeReport lease。
新教学首通原币种奖励、重复只加次数、loss3零写；永久result identity和first identity分开。
教学任务只更新现有legacy40102和依法开放的现代160160/160173/160225，不注册四个旧缺失任务。

`tests/network/test_h09_teaching_sql.py` 在暂停时已经扩至最小两关、orphan/loss、全95首胜/重复三个测试。
95关运行在暂停指令前已开始；其最终结果和暂停状态须以本文件后续收口记录为准。
待补/待确认：旧1170首通后与新教学交错、自然迟到资格任务、同battle重试/陈旧lease、
编码/帧/commit故障回滚、cold状态/凭证一致及有界尾部、独立完整重建审计。
不要把“已有测试代码”当作“已运行通过”。

暂停收口结果：worker最小两关加orphan/loss共2项通过14.090s。
95首胜/重复长测在 `stage_id=4031170, attempt=first` 首次报告FAIL后已Ctrl+C停止，
没有完整traceback/最终汇总，不能计为通过。静态检查可见该枚举统一断言mode=teaching，
而4031170原首通刻意走hero_trial；这首先是待修正的测试路由范围，不能据此直接认定运行时缺陷。
恢复时将94个新首通路由与4031170旧首通/新重复/交错分别覆盖，所有95个有效成员仍须最终验收。
中断副本 `qa/resume-20261117/teaching-sql-minimal-f_u8xrrs/` 保留、未检查或删除。
实际命令与结果见 `qa/resume-20261117/teaching-sql-status.md`。

## 核心验证与限时装饰

静态目录和条件目录已齐，普通256Info/288奖励、CL四组56关/124奖励/80徽章，
104个CL非零条件与48个普通条件均闭合。root已直接阅读关键源与字节码证据。
所有普通Info `stage_type=0` 且自选affix_pool为空，包括难度8；不能加入未触发的极限前置或任意自选词缀。

普通运行规则已决定在[core-normal-runtime-design-20261118.md](core-normal-runtime-design-20261118.md)：
周四05UTC8绝对周期，16周期配置号与领奖身份分离；owned-only且对侧英雄锁；reset保留claims；
严格native奖励、永久防重、有限pending/last_resolution。`now`必须确保周期end不超过uint32，不截断/回绕。
普通纯engine因这个边界核对后就收到暂停指令，**尚未创建** `h09_core_normal.py`、对应test或engine contract。

Core timed grant bridge `h09_core_verification_grants.py` 纯层已验9项，12种头像/框保留28/56天时限，
不把限时权益变永久；POLICY SHA
`833b1baf548dba28515bdc85aa898a8f8cf419a2cc212ef8cab5cbe1c25c70b5`。
`h09_profile_expiry.py` 纯层root19项通过0.006s，只重置可证明到期的当前选择、保留ownership rows，
fallback只选实际永久ownership；RULES SHA
`118bdda132edf60e7af865d4a69fe5ce460363c4c014cfa4ac6ad4716caec19d`。
以上两个helper均**未注册/未接线**。profile expiry后续需原h08_profile委派、due-only维护、-78存档context、
32009通知及无奖励事务分类；不能另外建profile所有者或改写所有旧grant语义。

CL原生计分/selected buff/多队index、同attempt总分与reset细节的补充静态审计已收到暂停，
按其部分QA/说明继续。frozen最高13000分公式不能直接覆盖native18000阈值；
11307不能拼历史最高分，condition0排行榜奖励不能默认可领。实际完成程度见后续收口记录。

CL部分审计已保存[说明](core-cl-score-team-evidence-20261118.md)及
`qa/resume-20261117/core-cl-score-team-handoff-20261118.json`。
新目录 `qa/h07/core-cl-score-team-static-20261118/` 含26资产bytes/traces和manifest；
请求的CoreVerificationChallengeMode4Cfg.lua未命中，既有目录中的精确名为CoreVerificationClMode4Cfg.lua。
目前仅可靠绑定ChallengeTools parent49的child15/19/48入口，未读闭包业务逻辑；
score、team index/reset、资格和owned/trial均未核实，不能把提取完成当作规则审计完成。

所有子代理均已收尾，无代理继续实现或运行测试；本轮测试进程已经结束/中断。

## 恢复顺序与其余任务

1. 先读本交接、AGENTS.md、台账，再查看教学SQL最终运行记录，完成尚缺场景并root独立验收。
2. 接好profile到期维护，落实普通Core纯engine/原writer桥，再按原生证据实现四组CL状态机、资格与奖励。
3. 继续现代新手剩余事实：周常454/472、正向Seizure35011、好感物品取得、高阶领奖及自然毕业链路。
4. 补战棋21动作与全局5/6/7/9、secondary/ship/cannon/multiteam/stone；W09主线1132309自然空队入口；宿舍type6持有者生产路径。
5. 其余8组：VehicleBall4243101、RogueCard4142701、AutoChessPVE3740601、SummerPub3539101、
   Quanzhou323641、SummerBoard283011、Sphero242841/851/861/871、Kadas4343601。
6. 所有可从现有样本实施的路径收齐后，冻结来源、工厂/data-only检查、最新正式档副本迁移/冷恢复/防重、
   集中实际客户端验证，最后按既定流程切换正式档。当前远未到仅剩实机或只剩测试。

测试固定解释器：`qa/python-environment/h02-clean-20261011-c/venv/Scripts/python.exe -B -X utf8 -m unittest`。
QA受`.gitignore:74`忽略，保留证据文件但不要强制加入Git。不要清理累计未提交文件。
