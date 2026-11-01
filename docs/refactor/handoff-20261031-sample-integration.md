# 本轮采样接入交接（2026-10-31）

先读[实现与验收](h08-sample-integration-20261031.md)与[证据79](validation/h08/sample-integration-79.json)。后宅、六池详情、103/2双队保存已完成，房间58054只读统计补齐；gpt-6.1-terra/max完成修复后warm/cold实际客户端验证。当前137模块/190处理器，r613/509，SHA `b5d0b6608088a53605507204af430122e9065d7feb83649ec6a235ddefc79dc2`；游戏/服务正常退出，profile `0be5000bea0f8e45de640fc78dea28cd8ce0176c1a4e6ae9c0f94a6e998ab660`。

标准池免费选择1015保留；原双队已恢复，原506条事务前缀及Bastet1017两槽各6点空跃迁配置保留。自然登录奖励已保留，未手工改档或回滚。

下一步先等用户完成“黑区净化Ω怨念30两队通关及结算”验收。其它边界及最小采集需求见实现文末；本轮无需新增官服采样。

后续开始新一轮必须从当前正式档和最新profile建立新备份，不以r607/506旧基线回档；本轮及旧性能QA全部冻结，不重跑其中writer。继续使用实际D:/ag-local仓库、经济调度；CUA用6.1Terra并按复杂度xhigh/max，战斗通关交给用户。启动沿用Start-Masurca-Regulus.bat；Codex终端如继承异常PSModulePath，可参考本轮start_manager.ps1的进程内环境修复，不改用户全局环境。
