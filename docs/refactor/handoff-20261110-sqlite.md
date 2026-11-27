# 2026-11-10 SQLite 与真实累计登录暂停交接

按用户“收完尾就先暂停，下次继续”要求，本轮 SQLite 正式迁移、W02累计登录副本原生暖冷、正式同库升级和入口发布均已完成。客户端、服务、管理器全部正常关闭。不要自动开始下一专题。

## 当前正式状态

- 入口仍为 `D:/ag-local/MasurcaRegulus.exe`，启动器 `--verify` 返回0。
- 当前 r677，commit `653f6e21ab55fa117342c97e752fdf89`；role547，daily/seven/monthly各21，settings1，login1，永久凭证194。
- “每日签到箱 → 时迹回赠”实际显示累计登录7天，版本2，首档40天，未伪造天数或领取未达成奖励。
- 存档ID `f8b92d94-d246-405b-888e-92f2a8e42eb7`；原data/state/registry保持同一身份。
- 数据库 `D:\AGLocalInstances\CurrentUser\sqlite-20261110-d2ff2082-0ae7-4711-bdb1-3b6dba0267c3\promoted.sqlite3`。这是当前权威存档，后续先读最新头并备份，不能用r670旧JSON或r675 QA覆盖它。
- profile `D:\AGLocalInstances\CurrentUser\sqlite-refresh-20261110-22052ac5-9a17-464c-b0c0-0c86c3537e97\control\profile.json`，SHA `41c457c959d39ddf3a14614cf1a13529412c4b65924be3d4ed7e9afc4f9cd83b`。
- runtime `D:\AGLocalInstances\CurrentUser\sqlite-refresh-20261110-22052ac5-9a17-464c-b0c0-0c86c3537e97\control\desktop-runtime.json`，SHA `daabe89db8015394f430c976ae1b494bb51f6f789272897104d1545de5a06533`。
- catalog SHA `5f0dfc22afb933ab63f1b0c43d51999ca58360ed057e0bfd686aaf7831340081`，无残留catalog写锁。
- 默认包 `D:\ag-local\desktop\out\sqlite-verified-9ccd84be-d199-4bbe-9b66-e0a750cc056e\Masurca Regulus-win32-x64`；ASAR `f4070f10014553c782fb7a09dde8472a26261e5e2bb57a04e8d92e28b3fb8c7f`；完整bundle `80eaf18cf66b53b320fb2b2b8076c8c2e46ab527f884c7179b9cae7627fd72f4`。部署副本不可热改。
- 旧JSON r670/role545只读保留，SHA `e91fe63226678ee39be52bec2d65bf82943256c2d1a5d6c4e5d867bdad8f10d0`，原样备份与恢复日志保留。

## 实施边界与证据

SQLite schema1/config8/profile4/162模块。当前领域DTO分片、按键永久索引/凭证与六流头是普通恢复入口；不遍历或哈希终身历史。初始不可变检查点与确认效果支持显式重建，重建不再调用发奖/RNG；历史每块最多64条、保留64热尾，`journal_hot`部分索引避免扫描冷前缀。

真实累计登录只在认证10200的全部必要body/帧编码完成后提交。UTC+8/05:00，缺失历史不按间隔日补算；保留旧基线6天，第一次真实观测到7天。同日重连/冷启不增加，捕获基线当天可记零增量观测。实际日键与业务version分离，receipt还核对mutation来源与login精确序号。管理器、READY、预览不计登录。

113项h09专项通过。最终network1998项：1994通过、3跳过、1项既有主线archives断言失败；已在隔离HEAD340821d复现，本轮不声称全绿。桌面188通过/1跳过；部署26、运行/控制器45定向通过，数量不跨重复运行相加。1千/1万/10万历史的明确合成容量夹具均无普通提交历史读取；不是10万次真实游戏验收。

完整实际客户端SQLite副本及正式基线暖冷通过；W02独立副本再次实际暖冷保持7天、login1、同一凭证/资产。正式W02只启动一次客户端，之后用readonly API备份重开、fullverify和7个confirmed commits重建验证；没有冒称第二次正式原生冷客户端。资产与原领奖史保持，17028产生一条合法非经济role事实。

最终原始证据索引 `D:\ag-local\qa\long-term-save-design-20261109\native-sqlite-acceptance-9a1d8b6a-9285-4979-a8d4-836dcadcd17e\refresh-evidence-index.json`，SHA `ebbebc6fdc520cf9392416d53689159f1bfc7291345442ba58ebcc9a6e84030e`，root再次直接核对了broker/client配对身份、nonce/创建时间/镜像/adapter/manifest、owner/binding及正常退出状态。最终API备份与状态、官服SDK/prefs/hosts/proxy及31条路由守护均在索引内。W02暖轮月卡普通Debug.Log附栈单独标注，不将其误称为LuaException或无traceback。

详见[实施与验收](sqlite-save-implementation-20261109.md)、[机器摘要](validation/sqlite-save-implementation-20261110.json)、[业务接入合同](sqlite-business-integration-contract-20261109.md)、[上游完整差异及顺序](upstream-v503-gap-audit-20261109.md)。账号载荷、DB和截图仍在私有qa中，不纳入可跟踪文档。

## 下次从这里继续

1. 首次新建档工厂仍生成兼容JSON profile3；已验证的生成SQL档是离线迁移副本。先讨论并实施工厂默认SQLite及新档条件状态，不能说这部分已完成。
2. 审计个别玩法自身的累计容量守卫（如seizure结算记录），不要把旧防内存上限继续用作SQLite永久历史上限。
3. 再按现有业务合同处理周期身份/新档任务商店卡池条件，随后抽取、誓约、芯片、限时权益；后者均未在本轮扩展。

恢复工作前先读当前catalog/profile和SQLite最新revision/commit，不恢复本记录的旧快照覆盖玩家后来取得的进度。正常启动不跑全库hash/fullverify/全量备份；显式迁移、升级、备份验收才做全量审计。SQL产生新进度后，不得回退旧JSON或旧控制面。

本轮源码/测试/文档已保存，工作区 `main`、HEAD340821d，尚未Git提交或推送。用户要求提交时沿最近中文动词主题、路径正文与 `Co-Authored-By: Codex/GPT-6` 格式。

首次启动过场最后的QTE需点击画面中央圆圈中心；该规则已在AGENTS.md持久保存。实际GUI继续由Terra按复杂度xhigh/max执行，战斗胜利留用户，退出/停服必须走所有权生命周期，不按PID或进程名强杀。
