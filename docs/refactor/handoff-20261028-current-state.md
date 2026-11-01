# Masurca Regulus 本轮收尾交接

2026-10-28 续接完成：同调升级／材料回销及钥从唤名／分解已接，修复神格等级条件和跨日商店缓存；973项回归通过，6.1 Terra完成非战斗原生及冷重启验证。当前104模块／157处理器／196provider／v34，正式档r568／473，游戏与服务正常关闭。下一轮读[最新交接](handoff-20261028-contract-completion.md)、[完成说明](h08-contract-completion-20261028.md)及[证据74](validation/h08/contract-completion-74.json)。唤名成功受正式账号材料限制，仅自动化验证；下方旧条目保留历史。

交接日期：2026-10-28，UTC+8。用户本轮最后要求收尾、留下 handoff，下一轮再继续；本页不代表启动下一批开发。实际仓库是 **`D:\ag-local`**，`D:\Alpha-Persei-Cluster` 仅是旧参考 checkout。

## 下一轮先读

1. 本页及[本轮完成说明](h08-evidence-completion-20261027.md)。目录日期20261027是批次名，最终收尾在28日。
2. [最终证据73](validation/h08/evidence-completion-73.json)、[root原生审计](../../qa/h08-evidence-implementation-20261027/native-audit.json)、[Terra操作记录](../../qa/h08-evidence-implementation-20261027/native-terra/native-notes.json)。
3. [养成剩余证据](../../qa/h08-evidence-implementation-20261027/progression-remaining/progression-findings.md)、[经济剩余证据](../../qa/h08-evidence-implementation-20261027/economy/economy-findings.md)、[战斗模式剩余证据](../../qa/h08-evidence-implementation-20261027/hero-trial/mode-findings.md)。
4. 根目录[AGENTS.md](../../AGENTS.md)。经济优先编排继续沿用；普通执行优先Luna，关键路径按难度选择Terra。**Computer Use仍指定gpt-6.1-terra；今后完成战斗和取胜交给用户，代理负责非战斗UI、准备、进出、结算观察及冷重登。**

## 当前可恢复事实

| 项目 | 收尾状态 |
| --- | --- |
| 正式存档 | `D:\ag-local-lab\saves\5.3.1-307-321\h07-settings-v1\settings.json`，format7，**r561／469条角色事务** |
| 存档SHA256 | `1f73f96eaf421978dd24b4f8f02cdf3ac8e9944a3293adec107db8dec6b14bab` |
| 账本 | 本轮起点r553／461条，原461条前缀完整保留；新增8条正常UI事务；重启前、cold-login和最终存档逐字节相同 |
| 运行绑定 | **102模块／153认证后处理器／196种子provider／客户端模板v34** |
| profile | `D:\ag-local\qa\h05\local-token-login-20261014-a\manual-service-profile-v1.json` |
| profile SHA256 | `31db33d64b6998b5d241578e3b174eed84153996ed01ca45061548cd3e1fcd1c` |
| base manifest SHA256 | `78a558b68539f6647386dbf2b38fad4c182e5bb08b6dc4c9b5892f8b16e6faaa`；实际文件路径读取profile，实例动态manifest摘要可不同 |
| role rules SHA256 | `92b4ed5ac4da9dc71031dbf116555cb4635f432269a53eafdfef66d1f1cb5f9a` |
| master config SHA256 | `8fcf12e736a37a9b54ffc7d3a4752a87f8b10790eef845da5cacd6847d0bbbc8` |
| 入口 | `D:\ag-local\Start-Masurca-Regulus.bat`，通过管理器启动服务和隔离客户端 |
| 当前包 | 以`desktop/out/latest-package.json`为准；本轮目录为`desktop/out/portable-baXYPm/Masurca Regulus-win32-x64` |
| 打包状态 | EXE／ASAR未重建；桌面及包内外置runtime、latest-package metadata已更新绑定 |
| ASAR SHA256 | `6b11449dafb4ba1aad0cfde96e8e9ece95043d1ce459de450e430d0f368cfba9` |
| EXE SHA256 | `064ea8347cb040822fb938b995309b386851ac1405956449705e6747f266fd01` |
| 外置runtime SHA256 | `0be928b4df1bcbb29ab22131d07643039be1f632f2adcf52cc0b3fc221ff39be` |
| 最后服务 | `ce5d703a-4185-4439-8f7b-fbd17294f747`，**stopped／passed=true** |
| 最后客户端 | `53f7f96e-7f8b-4029-8492-dc4d149a4f5f`，正常退出；client/helper exit0 |
| 生命周期 | 两次成功启动均正常退出并按owner协议停服；服务exit0、stderr0、监听释放；没有按PID/进程名强杀 |
| 凭据 | 保留AGLocalLab隔离账户，Windows凭据管理器免输入；不要移除口令或把凭据写进项目 |
| Python | 只用`D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B`；本轮未安装依赖、未执行Lua |

启动通常直接运行现有bat。Codex工具进程本轮曾继承错误的`COMPUTERNAME`及PS7的`PSModulePath`：先导致PS5.1找不到Get-FileHash，又使证书工具拒绝错误环境前缀。最终只在启动管理器的子进程环境中恢复标准Windows PowerShell模块路径、用`[Environment]::MachineName`设置COMPUTERNAME，并恢复父进程环境；未修改全局环境、源码或安全校验。具体失败回执和诊断见[native-startup-diagnostic.json](../../qa/h08-evidence-implementation-20261027/native-startup-diagnostic.json)。不要把这种失败当成需要重新输入或删除账户口令。

## 本轮完成与验收边界

原定四项全部实现：14012神识超越、17018补全56条配置兑换及20006无返还清理、30006限定单封邮件删除、4031170角色教学首胜。离线补证还闭合并实现50014管理喵方案应用、13018刻印全部卸下、14032多余碎片置换、73010信赖礼物置换；修复了旧1030007首通应得的1039×18片、1148×12片在重放中遗漏的问题。完整规则和通知约束见完成说明。

- **925项回归通过**；双PowerShell主机四组启动校验通过。精确正式档副本的真实codec/RPC、官方UDP战报解析和冷重放集成通过。离线摘要核验25份manifest／312项资产记录，全冻结包10,267个TextAsset扫描结果已保留。
- 原生实测：阿波罗1059从402→403，22→12片、扣400金币；追炎1148全部卸装后恢复原六件实例208/199/479/195/210/150，临时方案5已删除；金乌1170首胜30移转之辉＋3000金币，重复进出不再发奖。
- 金乌首胜是**用户和Terra混合操作**。用户完成主要战斗；交回控制后Terra尝试移动进圈时出现一次误攻击，随后观察到外部输入及结算，进圈归属不能确定。不能写成代理独立通关；后续战斗完成由用户负责。
- 余片1039×18、1148×12、1084×12合计42片→中级情报徽章40901×210；徽章1026→1236，高级40902仍451，阿波罗的12片保留。信赖礼物50052椰香咖喱×4（10→6）→30012普通的礼物×1（258→259），配额0→1/30。
- 上述升阶、装备、首通标记、片数、徽章、礼物和配额均已实际冷重登复核；序章片数未再次回填。
- **正向仅自动化验证**：17007自然失效队列为空；没有满足30006限制的空附件普通邮件；50014当前UI未找到自然触发入口，实机请求数0。现有SchemeItem/BattleChipSchemeItem走本地dataTemplate／sectionProxy路径，不能用UI本地应用冒充50014实测。
- 两轮原生均无游戏业务非零响应；各有17次非游戏HTTP400拒绝，单独留在原生审计中，未混算为游戏失败，也未宣称全部修复。

14032和73010属于冻结客户端确定规则支持的**有界本地兼容**，不是已有官服成功采样。特别注意原始GC常量池需要按字节码索引反向解析：fragment_break_num实际为`[[40901,5],[40901,5],[40902,5]]`，rare3/4→40901、rare5→40902；礼物输入需type10且**sub_type==1**，30012–30015输出产品不能回收为输入。历史中间稿的反序表、sub_type非nil推断、HeroCfg.unlock解释均已纠正，不能再用作实现依据。

## 下一轮优先级

本轮复查后，**没有留下已确认资料充分、仅待编码的业务清单**。下一轮先从现有离线材料闭合最短确定性分支，再决定实现；不要仅凭按钮、result-only响应或配置表存在就判定全合同充分。

| 顺序 | 候选与已有材料 | 开始实现前仍需闭合 |
| --- | --- | --- |
| 1 | 14016角色解锁：稀有度门槛20/30/50、请求与客户端unlock=1回调已恢复 | 实际扣片、余片保留/清零、权威片数通知及失败幂等；优先再查已有raw/trace和捕获，不先要求用户重采 |
| 2 | 14116/14118模块升级/分解：54行WeaponModuleCfg、成本字段、返还配置及UI已提取 | 当前等级到费用行的绑定、资格和上限、provider初始化、可分解输入/锁定装备限制及库存通知 |
| 3 | 46030/46032钥从合成/分解：请求、UI、稀有度返还表已有 | 输入资格与保底材料条件、锁定/装备过滤、UID分配和结果回传一致性 |
| 4 | 其他教学及战斗模式 | 4031053已有退出样本和NPC卡，缺胜利奖励/进度；44026缺重置持久语义；其余模式逐个闭合输入、战报、产出和周期状态。完成战斗的实测交给用户 |
| 5 | 条件商店与自动过期 | available_limit有1854条非空规则但全包只找到配置字面引用，仍缺资格消费者/玩家状态；314条time配置不足以定义队列生成、入队/删除和跨期语义 |

随机抽卡/保底/概率、30条RMB商品、42条周期礼包、3条福袋、特殊自选包、誓约/后宅/未映射成就事件等继续保留具体缺口。不要猜概率、支付成功、跨周期奖励或通用ACK。完整缺口与实际读取资产在上面的三份剩余证据报告；[审计72](business-gap-audit-20261027.md)是本轮开发前快照，其“4项资料充分”已经在本轮消费，不能当成新的待做清单。

## 接手时的保护与工作方法

- 下一轮从**r561／469**重新备份和建QA目录，先核对正式档、profile和包metadata；之后若用户又正常推进，必须采用更新后的合法进度，不回滚到本页快照。
- `qa/h08-evidence-implementation-20261027/before/`是r553历史证据，**不是恢复源**。prepare.py、sync-fragment-evidence.py、rebind.py、各native-status阶段输出为一次性记录，不能重跑覆盖。gate-before-fragment/、gate-before-prologue-fix/为中间历史结果，最终以tests.json及证据73为准。
- 旧证据70/71/72保留原样，不能拿冻结旧绑定的QA直接对新源码重跑。新增业务时在新批次更新模块/处理器准入、规则aggregate、运行绑定和对应验证，保留当前153处理器前缀。
- 仓库有大量前轮累计未提交改动，本轮也**没有提交**。不要reset/clean或用宽泛diff回退它们。本轮26个源码/启动文件的精确基线差异在[reviewed-source.diff](../../qa/h08-evidence-implementation-20261027/reviewed-source.diff)及[摘要](../../qa/h08-evidence-implementation-20261027/reviewed-source.json)。
- 下一批仍先完整消费可用资料、运行相应自动化、更新绑定，再用Terra集中验证。保持unsupported普通业务简单报错及连接存活；禁止补造奖励、GM夹具填正式档、手动改档或回退实测收益。
- 原生UI操作按Computer Use技能使用受支持的`@oai/sky` API及`mcp__node_repl`。本会话`mcp__cua_repl`的native接口禁用，但这不代表没有Windows操作工具；不要自建输入驱动或绕过UI测试。
- 关闭客户端后以匹配的started/exited/operation/manifest回执确认生命周期，再通过管理器owner协议停服；不根据PID、进程名或WMI查询单独终止服务。删除脚本须先验证绝对路径、范围、清单和摘要。

本轮无需继续启动游戏或服务。下一轮接到继续指令后，再按上述顺序推进。
