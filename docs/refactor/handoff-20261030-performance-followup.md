# 2026-10-30 性能续接交接

实际开发仓库`D:\ag-local`。本轮已完成性能修复、运行绑定更新和6.1 Terra max两轮非战斗原生复验；先读[实现与验收](h08-performance-followup-20261030.md)、[证据77](validation/h08/performance-followup-77.json)。证据SHA`1c9c3fdd140ddf2cfc4b74a9abfda545d0fad20ed5216455735bead8032234f4`，父证据76保持不变。完整离线/原生报告在`qa/h08-performance-followup-20261030`。

## 当前运行与正式存档

入口仍为`D:\ag-local\Start-Masurca-Regulus.bat`。当前135模块、186处理器，196种子记录/158种provider，模板v34、格式7。profile SHA`cf29804aaadc95141f862f2b25c3bf9f3508685433503cfa567c360f45db5a48`，base manifest SHA`b5eee7e91ef2d951ac2f2a6162399e4bc2aff14dffe89b3f11c311e34e2f8309`。开发及现有包外置runtime都已更新，EXE/ASAR未重建。不要恢复父轮15d620fa…或更早绑定。

正式档`D:\ag-local-lab\saves\5.3.1-307-321\h07-settings-v1\settings.json`为**r600/499**，SHA`43225a0b51b7facbbda4d886a12c9b17e11166fa9b843d6276ad6054e6b9edce`。起点r596/495原样备份在本轮before/settings.json，原495条前缀完整。本轮只追加四笔「芭丝特Ⅰ槽装备一级近战→清空」配置保存；首次登录无新写入，无资源/点数消耗，其他持久字段未变。不要回档到r596或r586。

用户已将芭丝特Ⅰ、Ⅱ槽各购买到六点，并在自己的测试结束后清空了两槽。当前两槽都是**已用0/6、没有跃迁技能**，六点仍保留。不能把旧交接的一点/一级近战配置当作当前默认，更不能为还原旧截图改正式档。

最后客户端`4e226a35-06f5-48a6-93d7-fafd48609a1e`及服务`1f11c02b-4b83-4797-bc11-d6f903435458`均已正常退出；operation`0ef3efd7-1e8c-480f-a2d4-98dba9ffb749`，run manifest`1fa405b1e167597c45a8f041347467a4b1940f6d84a0a0dba7b6bfd830305ae3`。client/helper/service exit0、stderr0、监听释放、无强杀。管理器可仍在打开的停止状态。

## 已验收范围与性能

- 用户已确认跃迁插件战斗效果生效；昭阳·金乌教学首胜、黑区和梦境旧验收继续有效。本轮没有新增需用户代打的战斗项。
- 1190项最终回归、Windows PowerShell 5.1/PowerShell 7的四个启动检查通过。相同存档副本与固定时钟下，所有实际Codec响应帧、存档原字节及196/158完整冷投影与优化前相同。
- 两轮原生签到页无重复奖励弹窗。打开「时迹回赠」请求由用户运行中的3482.9 ms降至116.8/128.4 ms。五次跃迁请求含一次无变更，实际四笔写入；耗时138.1–291.2 ms，中位173.2 ms，用户旧运行中位635.7 ms且一次5630.5 ms尖峰。
- 冷启动及最终正式档与冷前原字节相同；六个阶段完整冷投影一致。root独立核对源码、包外runtime、所有回执链及关键截图，详见native-audit.json。
- **自然新领奖未复验**：当天日签/月卡/七日已领，累计仅6/40。正向三项领取用隔离副本下一日资格测试，没有改正式时钟、发资格或重复奖励。

跃迁调整界面里选择/解除插件只是本地预览，**离开调整页时才提交**。原生首轮曾将四次界面变化误判成四次保存，root账本核对实际仅两笔变化加一次无变更，随后补一轮完整返回保存/重入核对，最终四笔。中间快照保留为warm-partial-observation，不改写历史记录。以后CU以实际RPC、账本和冷恢复验证提交，不能只凭预览图标。

## 下一步优先级

1. **继续优化新领奖后的完整冷重算。** 固定副本连续领取中，累计签到约3.46→2.22秒，月卡约3.73→2.31秒；仍有2.2–2.3秒开销，不能宣称等待完全消失。优先细分历史角色/任务重放与复制耗时，保持相同请求回包、完整冷投影及失败原子性。不要简单忽略签到记录、初始钱包或上下文指纹来提高命中率：历史成本/奖励与溢出资格仍必须成立。当前快照复用只借用私有只读/COW状态，金币任务、UID权限、预编码、文件CAS和持久落盘都保留。
2. **业务续接仍以确切合同为界。** 本轮离线复核未找到可直接新增的业务：50006/50016虽有kernel/secondary/oper caller，当前schema缺四条消息定义；16018缺池级动态概率详情；14122只有服务器value的缓存消费点，没有权威值/单位。原始PC、字段及哈希见remaining-recheck/remaining-recheck.md，不从相邻接口或概率文案编回包。
3. 其他缺口沿用[前轮交接](handoff-20261030-contract-exhaustion.md)：后宅完整58003、新英雄扣片/重复/Ω结算、517两盒选择producer、试用皮肤到期、誓约任务/照片/昵称、大月卡日收据、其他活动provider及随机/支付/远端模型。不额外采样；真需推进某项再列最小缺口，不重采已有首胜或已验黑区/梦境。

## 纪律与资料

沿用经济优先。CU固定6.1 Terra，按复杂度xhigh/max；本轮跨域/冷启动用max。稳定步骤批量执行并留异步间隔，列表先拖动。战斗胜利交用户；本轮没有战斗操作。

固定解释器`D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B`，必要时加`-X utf8`。不执行Lua、不装依赖、不改口令、不手改正式档、不造资源、不回档。正常退出后核对重复run/instance/operation/manifest/startedAt/exited/helper链，再按owner协议停服，不凭PID/名称/WMI强杀。

首次全量回归失败来自旧邮件测试绑定r576/481正式档，现用原冻结副本与记录时钟，并继续检查当前正式档字节不变；失败保留在gate-attempt-1。本轮审阅21个源码/测试文件。工作树有大量此前未提交内容，禁止reset/clean；本轮未提交Git。

关键文件：binding.json、tests.json、benchmark-before.json/benchmark-after.json、performance-comparison.json、native-audit.json、native-terra/native-notes.json、root-source-review.md。证据77冻结后不再改这些QA文件；后续工作使用新批次目录。
