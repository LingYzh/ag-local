# 下一批接口：上游参考、协议清单与采样边界

日期：2026-10-22。固定上游 main 为 [`8caf1863cd66ad45697aa7bdb00d69414d101e66`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/commit/8caf1863cd66ad45697aa7bdb00d69414d101e66)，本地当前运行契约为 50 模块／83 个认证处理器。本轮只完成验收登记、只读研究和采样工具准备，没有新增游戏处理器、改写存档、启动客户端或导入上游代码。

## 上游更新了什么

与上次固定的 `b5cdab1477dca8731ef09864f3f22dd9349fa82e` 相比，[两个新提交](https://github.com/Mint-ARK/Alpha-Persei-Cluster/compare/b5cdab1477dca8731ef09864f3f22dd9349fa82e...8caf1863cd66ad45697aa7bdb00d69414d101e66)仅修改 `README.md`／`README_EN.md` 的使用说明，未增加业务实现或 schema。上游已有的业务范围仍比本地广，适合用于查找协议入口、数据字段和状态变化，不能据此判断当前客户端已验证可用。

[Issue #8](https://github.com/Mint-ARK/Alpha-Persei-Cluster/issues/8) 中虚构推演补丁是尚未合并的提案，不在上述固定 commit 内；其局内 HP、圣物效果、部分结局验证仍有边界。[Issue #7](https://github.com/Mint-ARK/Alpha-Persei-Cluster/issues/7) 涉及角色战斗字段完整性。当前源码对部分角色使用共用映射，未知配置仍有最小战斗字段回退，因此不能只因账号大厅中角色正常就推定其战斗属性完整。

## `lua_proto_messages.json` 的实际价值

文件位于 [`v5_server/lua_proto_messages.json`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/lua_proto_messages.json)，首次加入于 v5.0.1 提交 `041738120e53eed7228c7500e6be4c94060e8325`，不是最近两次 README 提交新增。固定版本大小 1,026,672 字节，SHA-256：

`20df3b6ca2563c95fce554f72feb3d6914c21549157e4f63d92a2a4438022c5b`

它列出 92 个 Lua 模块的计数和 3,061 条消息，可查询消息名、字段编号、类型、required/optional/repeated、子消息引用。JSON 本身没有绑定 app/resource 版本、资源包哈希、生成器或字节位置。

Root 使用只读脚本与本地 `app307-resource321-static/schema.json` 对比：

- 两者均为 3,061 条消息；按短名比较，没有上游独有或本地独有的名字。
- 2,937 个唯一短名的字段编号、字段名、类型、重复性及**短名化引用**全部一致，未发现这一层的结构差异。
- 另有 53 组重名，涉及 124 条消息。例如 `assignment_info` 分属 `p14_pb` 和 `p28_pb`，`chess_map_net_rec` 分属 `p49_pb`、`p80_pb`、`p85_pb`。不能合并为一种消息。
- 此比较没有证明完整引用图、默认值、来源版本完全一致。我们继续使用本地有命名空间、来源 bundle/hash、描述符位置证据的 schema，不替换为短名表。

上游 [`decode_schema.py`](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/decode_schema.py#L76) 的加载逻辑遇到重名会保留字段更多的一份，或合并没有出现过的字段号。这对探索时猜测字段有帮助，但会混淆不同消息，不能直接用于本地正式编解码。

该 JSON 也不定义 UDP 战斗操作码 132／134／135 的完整传输协议，更不包含奖励公式、资格判定、原子提交、响应顺序或局内状态机。因此我们将其用于**离线交叉索引**；它本轮没有补出本地缺失的新 TCP 消息，也不能省去战斗成功链采样。

还有一个具体缺口：两份 schema 均没有 `cs_50006`／`cs_50016`，但当前 `ChipAction.lua` 的 prototype 9／15 仍引用这两个编号。上游虽实现对应 handler，当前 UI 是否仍走这些旧分支必须由实采确认。不能仅凭动作代码或上游手写 handler 就宣布当前 schema 支持。

## 可优先参考的接口

| 业务 | 入口与上游实现 | 本地采用时必须补齐什么 |
| --- | --- | --- |
| 已解锁神格切换 | `14028 → 14029`；[operations.py](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/operations.py#L3120)、`HeroService` 写入使用中节点 | 拥有角色、节点归属/解锁、槽位和流派约束。上游单节点缺解锁校验，快捷套装会把节点加入解锁列表；不能直接照搬。 |
| 管理喵芯片方案 | `50008/50010/50012/50014` 保存、删除、改名、应用；[ChipService](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/chip_service.py#L223) | 方案 ID、容量、唯一性、芯片解锁、核心归属及不存在方案错误。不能使用上游“缺方案当空数组”的行为。 |
| 管理喵芯片装卸 | 上游 `50006/50016` 有实际业务路径 | 当前 schema 缺口独立保留；看当前界面到底发哪些消息，再恢复合同。已实现的角色 `50018` 不是同一功能。 |
| 编队和自定义方案 | `63000/63006/63010`；[middleware.py](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/middleware.py#L2407)，`formation_codec.py`／`reserve_codec.py` | `63010` 已有提交后成功逻辑；`63000` 仍可能捕获写库错误后返回成功。需区分单向同步、默认队伍、保存方案以及 `63005` 内的方案状态。 |
| 刻印批量装备/方案 | `13026` 实际是快速穿戴；[operations.py](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/operations.py#L3926) | 不将快速穿戴当方案持久化。另一个 `43004` 是全账号 battle_equip 的 suit 写入，也不能冒认单角色刻印方案。采样后按真实 UI 路径归类。 |
| 普通战斗 | `54030 → 54031/54003/54007`，战斗 UDP，`54032 → 54033`；[middleware.py](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/8caf1863cd66ad45697aa7bdb00d69414d101e66/v5_server/middleware.py#L2172) | 角色真实战斗属性、票据/会话、战报、扣体力时机、奖励、防重复结算、任务进度与重开。采集完整 TCP+UDP，不能仅收最终成功码。 |

上游普通结算在缺少 UDP 结果时按退出处理；剧情 `54034` 和扫荡 `54038` 是不同分支，不能当成普通战斗成功样本。正式协议细节仍以实际采样为准，不把上游的 UDP 解释预先视为官方链路已经验证。

## 各模式分别恢复

梦境（10/100）、黑区（11/35）、介质攫取（53）、迭代校验（67 和挑战变体）、失序深阱、历战轮回各自有模式状态和奖励。多维变量（52）、因果观测及独立棋盘玩法（15／59）、虚构推演（78）还含独立探索会话：

- 多维有 `18010/18014/18012/18018` 等开局、选门、选择和收尾流程，结算会推进局内状态。
- 因果有 `49002/49004/49006/49008` 等地图进入、移动、交互和离开，战后另有三选一。
- 虚构推演有 `88100` 开局、`88004/88008` 节点/楼层及其他 `88xxx` 流程；地图节点 ID 和真实战斗关卡不是同一概念。

当前 `ChapterClientCfg.lua` 已确认实际菜单名：305「迭代校验」、306「虚构推演」、205「介质攫取」、203「联合特勤」、204「神域解析」。采样文档采用玩家可见名称，避免把代码中的 Core Verification、Equip Seizure 直接翻译成另一个玩法。

用户允许广泛战斗采集，本轮据此准备三组共 40 段的可跳过流程：[完整操作步骤](battle-matrix-sampling.md)。下一轮实作先闭合确定性的战前设置和普通战斗，再按样本拆周期挑战、探索玩法。历史活动、不同难度、失利/复活/扫荡和多人协作不能据一次代表样本宣称全覆盖。

## 证据与验收

- 上游固定源码、compare、issue 快照：`qa/upstream-next-20261022/manifest.json`；没有运行下载代码。
- Root 比较脚本/结果：`qa/upstream-next-20261022/compare_schema.py`、`schema-comparison.json`；本地 schema SHA-256 `917010c2bc0cf4e4bfb21dfdf66c77128cff61d9a47c848a30f0a1c1d4a842b0`。
- 当前客户端静态证据：`qa/h07/next-battle-contract-20261022/manifest.json`，bundle SHA-256 `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`；仅作为数据解析，未执行 Lua。
- 前批用户原生确认与目标实例机器证据分开记录：[native-fixes-acceptance-27.json](validation/h08/native-fixes-acceptance-27.json)。所提供实例能确认邮件领取处理；其日志没有覆盖其余两项操作，不虚构返还数量或芯片状态差量。
- 采样工具源码、双 PowerShell 纯检查和 Preview 记录见 [battle-sampling-preparation-28.json](validation/h08/battle-sampling-preparation-28.json)。本次未启动服务/客户端，未发起实际抓包。
