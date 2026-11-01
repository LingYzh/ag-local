# 2026-10-31 整体性能续接交接

实际仓库 `D:\ag-local`。先读[本轮说明](h08-overall-performance-20261031.md)、[证据78](validation/h08/overall-performance-78.json)与[采集计划](h08-capture-plan-20261030.md)。证据SHA `16a2c441e313d6973e73132b6c8632ad3bf651e094f3e1e216cbe8e86141270c`，父证据77和76保持冻结。QA为 `qa/h08-overall-performance-20261030`，以后使用新批次目录，不覆盖本批报告。

## 当前状态

正式档 `D:\ag-local-lab\saves\5.3.1-307-321\h07-settings-v1\settings.json` 为r607/506，SHA `855617fe5aed6349c53950e8024cd2a51ed453096eb30531bc3b7193a7e3e9b3`。起点r600/499保存在before，修订前r604/503保存在amendment/before；它们仅是备份/测试输入，不能回档。新增六笔transition_skill_save和一笔正常hall_interaction，无资源消费，原499前缀保留。芭丝特1017的I、II槽各六点、技能列表均空，不要恢复更早的一点或一级近战默认。

135模块/186处理器，196种子记录/158provider，v34/格式7；关闭mode4活动仅在发送时跳过89801，实际初始化198帧，不能错误要求全部196 seed直接照发。最终profile SHA `78e9e4b7ed92f3dd4ed9a774a2fb8ecf9dea08aba0cdf292e3608762bdf72b2d`；base manifest SHA `c59caa795dbe008d5c6f35c2770221a65356596563d98b36c50982457405ebf9`。以binding-amendment.json/amendment/binding.json为准，禁止恢复初版21609481…或父轮cf29804a…绑定。现有EXE/ASAR未重建，包外runtime已同步。入口 `D:\ag-local\Start-Masurca-Regulus.bat`。

最后服务 `ff0dabcc-1ee2-41ca-9239-fe2a7ba0430c`，客户端 `6e2685f4-8a23-4447-9ba0-96aa4fafa234`，均正常关闭，回执链、退出0、stderr0和监听释放已独立核验。三次免输入使用现有Windows凭据管理器，未改账户/口令。

## 已完成与限制

1215项最终回归及双PowerShell四检查通过。原始r600固定副本对照中，七日领取2403→1740ms，普通月卡2567→1780ms；自然原生资格不足，不能冒称当天正向领奖已测。历史benchmark标签cumulative实际指11010七日签到，时迹回赠仅测打开页。

冷重启存档原字节及全196投影相同；原生邮件无过期循环，商店列表、日周任务及跃迁已检查。最终绑定两笔14114为165.9/268.4ms，初版另有四笔实际保存。完整196快照约0.6秒、新领奖冷重放仍约1.7–1.8秒，启动载入仅有小幅收益，勿夸大为全部性能问题解决。

黑区Ω怨念30按钮会先发未接入63000并收到63001/result2，未发54030、未进入战斗。协议静态和63005队伍容器足以列1条受限离线候选；本次双队类型/索引及完整状态迁移仍待补证。先读formation63000-research/finding.md与evidence.json，继续查ReserveParams/客户端mutator，不能把26个seizure stages的11/0/0映射硬套过来。原18类宽缺口与这1条候选是不同口径。先离线耗尽，真有剩余缺口再按采集计划条件补一次非胜利流程。

## 下一轮纪律

经济优先，明确规格交Luna；关键短循环用Terra。CU固定6.1 Terra，按复杂度xhigh/max，已知步骤批量点击留间隔，列表先拖动。未出现目标RPC时先看所有近期前置请求/拒绝，别先猜坐标或反复点击。跃迁调整页图标只是预览，每次离开调整页BACK才提交。

战斗胜利由用户完成，既往跃迁效果/试炼1170/黑区梦境验收继续有效；本轮仅新增编队保存的非战斗入口待接，不重复要求旧胜利验收。固定解释器 `D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B -X utf8`。不执行Lua、不装依赖、不改凭据、不手改正式档、不造资源、不回档。退出后核对重复run/instance/operation/manifest/startedAt/exited/helper链，才按owner协议正常停服，不按PID/名称/WMI强杀。

后续性能优先定位完整角色历史预演/复制，不能为命中率从角色context删钱包或签到记录、跳过历史钱包/溢出/CAS校验。任务观察缓存只复用完全匹配的seed+typed完整账本+规则，借用的是已有真正冻结根；不共享可变输出。关键QA为amendment/tests.json、benchmark-after-final.json、gate-attempt-2/startup-repeat-*.json、native-audit.json及native-terra/native-notes.json。
