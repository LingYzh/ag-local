# 2026-11-20 PC 单机业务暂停交接

下次从 `D:\ag-local` 当前工作树继续。分支为 `main`，Git 检查点为 `340821d`，后续的 SQLite 服务端、小游戏实现和本轮改动都在工作树里。隔离实例、候选补丁和验收日志保存在同一台机器的 `qa/resume-20261118`，该目录受 Git 忽略。下次合入从当前文件开始，保留未提交的工作。

## 当前可运行版本

打包版为 SQLite schema 19，359 个认证请求。角色规则指纹为 `ede2e7251b525b01cd1e4a5554dc0fb3eb92e30b97fd97e10eabb11c48110670`。贴纸套装领奖、纯白模式和三个桌面组件的保存都已打包。本轮又接通随机看板的五个写入口。

| 原生请求 | 已验证行为 |
| --- | --- |
| 32122 | 按组更新随机看板，组 1 是角色皮肤，组 2 是大厅场景。只上传一组时，另一组保留。 |
| 32124 | 可独立切换各组的启用状态和随机频率。 |
| 32126、32128 | 保存使用角色专属场景和播放登场动画的选项。 |
| 32130 | 保存有序候选列表。上传空列表只清空指定组。 |

V13 隔离新档从原生请求写入皮肤 1084 和场景 6000、6100，调整两组设置后关库重登，从 32009 读回。重复保存未增加 SQLite 版本，混有未拥有场景的批量更新整体拒绝。[协议与 SQLite 测试](../../tests/network/test_h09_lobby_settings_sql.py) · [打包版运行记录](../../qa/resume-20261118/random-display-staging/packaged.log)

运行和调试沿用 CLI。验证实例路径记在 [r677 冷开记录](../../qa/resume-20261118/random-display-staging/r677-cli.log) 第一行，买入一件刻印后的副本验证见 [r679 冷开记录](../../qa/resume-20261118/random-display-staging/r679-cli.log)。这些是历史正式档的隔离副本。下一次实机或切换前重新从当时的正式档取副本，以保留期间新增的进度。

## 本轮验收和小游戏候选

最终主树冻结回归执行 3449 项次，去重后 3443 项通过、3 项因 Windows 符号链接权限跳过，1169 个源文件前后摘要相同。服务绑定与启停 76 项通过，打包版角色设置及贴纸专项 4 项通过。两份隔离档通过 CLI 分别冷开两次，r677 保持 194 条领奖凭证，r679 保持 197 条、1940 刻印核心和 1149 件装备。[冻结回归](../../qa/resume-20261118/network-random-display-20261120/unique.json) · [绑定和启停](../../qa/resume-20261118/random-display-staging/bind.log)

薇儿常驻的独立候选已验证 17 关、委托、烧烤、拼图和剧情阅读。18 次 Boss 结算让六个装备奖池各发放三次，重复结算不重复发放。主代理已独立复跑三项组合测试。原生 Boss 用时与计分参数的对应关系仍待确认，当前候选沿用满分规则。83126 已验证已读状态持久化，剧情 ID 的有效集合待核对。此候选的验收范围以交接与最新测试为准，较早的 manifest 记录的是补齐奖池前的状态。[薇儿常驻交接](../../qa/resume-20261118/sphero-staging/HANDOFF-20261120.md) · [独立复跑](../../qa/resume-20261118/sphero-staging/root-handoff-check.log)

诡谈夜话的隔离候选已由主代理独立复跑 6 项 SQLite 专项，覆盖 V13 新档、故事与挑战的原生流程、任务与凭证、故障回滚和冷恢复。候选从贴纸版 schema 19 开始，独立使用了 schema 20。刺桐巷候选也使用了 schema 20，两者的投影结构不同；合入第二组时应基于第一组已落地的格式叠加并保留旧读者。[诡谈夜话专项](../../qa/resume-20261118/rogue-card-schema19-candidate/qa/root-pause-sql.log)

诡谈夜话的 19 个业务及网络测试文件已另存为可重放补丁。主代理在空临时目录还原贴纸版基线、应用补丁并逐文件比对，19 项 SHA-256 都与候选文件一致。尚需把六个业务模块列入 CLI 包清单并运行打包版验证。[业务补丁](../../qa/resume-20261118/rogue-card-schema19-candidate/qa/root-gameplay-schema20.patch) · [文件摘要](../../qa/resume-20261118/rogue-card-schema19-candidate/qa/root-gameplay-changes.json) · [模块交接](../../qa/resume-20261118/rogue-card-schema19-candidate/qa/rogue-card-handoff-20261120.md)

刺桐巷当前候选在 `qa/resume-20261118/quanzhou-schema19-integrated`。其 schema 20 指纹为 `1e806c3b23ac22892d05a8db73d7e92db13cca205c11e573f82bfd96694d3668`，固定 PC 数据已改为可随包发布的 Python 模块。主代理最终复跑 7 项 SQLite 专项全过，覆盖新档登录、位置和任务、功能解锁、领奖防重、沙盘试用卡战斗及海战首通、冷恢复与重试。较早两轮发现的投影格式和战斗票据问题已由最终复跑覆盖。下次合入后需从实际部署的 application 验证模块、数据、客户端入口和旧档冷开。[最终复跑](../../qa/resume-20261118/quanzhou-schema19-integrated/qa/root-pause-final.log)

## 下次恢复顺序

刺桐巷候选可对照[基线摘要](../../qa/resume-20261118/quanzhou-schema19-integrated/qa/evidence/quanzhou-schema20-baseline-sha.json)和[变更后摘要](../../qa/resume-20261118/quanzhou-schema19-integrated/qa/evidence/quanzhou-schema20-after-sha.json)逐文件合入。基线之后新增的贴纸领奖、大厅设置和随机展示均应保留在目标包中。跨版本冷开除新档外，也要用已写入这些设置的旧档副本验收。

1. 继续将刺桐巷、诡谈夜话、薇儿常驻合入当前服务端。八组小游戏中已有 VehicleBall、食与异世界、卡达斯、自走棋 PvE、夏日竞技棋盘五组进入打包版。三个候选分别维护自己的 SQLite 与协议测试。涉及同一检查点格式的改动顺序合入，逐次保留已发行格式的冷读支持和已接入的认证请求。
2. 继续补固定 PC 入口。特殊场景视角 32134 单独使用 32011 下发，区别于本轮随机看板的 32009。固定客户端只为 6022、6049、6057 各定义两个视角，其中一个视角有解锁条件。[原生视角配置](../../qa/resume-20261118/random-display-staging/special-views.json) · [六类过期提示和看板协议字段](../../qa/resume-20261118/lobby-settings-staging/pending-profile-native-contract.json)
3. 业务接完后集中审查性能，优先复核黑区切档和刻印商店购买的端到端响应。保持已验证的冷恢复、故障回滚与领奖防重。
4. 开服用 CLI，通关由用户实测。子代理沿用经济型，优先 CCS Luna，后备为默认 Luna。Terra 只做用户授权的实机验证。首次启动动画的 QTE 要点画面中央圆圈的中心。实机通过后才切换正式档。

[历次业务进度与证据](business-progress.md)
