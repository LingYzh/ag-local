# 选中头像与头像框过期处理：静态证据

## 结论

- **头像框：静态代码包含 getter 触发的过期回退。** `PlayerData.GetCurFrame` 读取当前 `icon_frame` 对应行的 `lasted_time`，通过 `manager.time.GetServerTime` 作比较；过期分支调用 `RefreshFrameList`。该函数锁定过期框行，在检测到当前选中框过期的分支中读取 `GameSetting.profile_avatar_frame_default.value[1]`，并调用 `PlayerAction.ChangeFrameIcon`。后者通过 `manager.net.SendWithLoadingNew` 发送命令 `32034`、等待 `32035`；成功回调才把本地 `PlayerData.icon_frame` 更新为请求 ID。
- 这是**getter 被调用时**的处理。`HeadIconChangeView.OnEnter` 会进入刷新流程，`RefreshCurID` 调用 `GetCurFrame`，因此打开/刷新头像选择页可触发检查。检查到点是否由另一个未审阅的计时器/显示路径主动触发，当前证据没有证明；不能据此声称有精确到期定时器。RPC 是否被服务器接受也未由静态字节码证明。
- **头像：审阅路径中没有对应的到期回退或自动选择 RPC。** `PlayerData.GetCurPortrait` 直接返回 `portrait`。`PlayerCardInit` 在 `icon` 非空时直接写入当前头像，只有字段缺失/空值才取默认头像；该函数没有检查头像行的 `lasted_time`。头像选择页的 `PortraitSelectView` 将用户点击的 ID 交给 `ChangePortrait`，后者发送 `32032`/接收 `32033`。这些路径未显示因当前头像到期而主动调用 `32032`。
- **本地服务没有选中头像/头像框的到期维护。** `h08_profile._owned_asset` 会拒绝新选择的过期/未拥有头像或头像框，但那是 `32032`/`32034` 的选择校验，不会清理当前选择。`h09_settings_store` 的请求期维护清理限时皮肤、战斗皮肤和场景选择；没有 `icon`、`icon_frame`、`icon_list` 或 `icon_frame_list` 的到期回退。`h07_initialization` 只从 profile defaults 播种当前值和空列表。

## Native 字节码路径

本次只做 Unity TextAsset 与 LuaJIT 字节码静态提取和查看，没有启动客户端或游戏服务，也没有执行 Lua。源 bundle 为客户端 `5.3.1-307-321` 的
`D:/ag-local-lab/clients/5.3.1-307-321/AetherGazer_Data/StreamingAssets/Windows/f/9/f9468cd00564c3c98e4f819210760be1.ys`，SHA-256：
`d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`。

TSETS 方法名与函数的绑定按父 prototype 中紧邻的前一条 `FNEW`、相同寄存器 `A`，并使用提取器给出的 `child_prototype_index` 确认。下表中的 `pc` 与 `byte_offset` 都是 `.traces.json` 的静态指令位置。

| 资产 / 方法 | 父 prototype 的 FNEW → TSETS 绑定 | 关键子 prototype 指令 |
|---|---|---|
| `PlayerData.GetCurPortrait` | proto 184：FNEW pc 167 / byte 29063，child 54；TSETS pc 168 / byte 29067，A=20 | proto 54：TGETS `portrait` pc 1 / byte 18；RET1 pc 2 / byte 22 |
| `PlayerData.GetCurFrame` | proto 184：FNEW pc 169 / byte 29071，child 56；TSETS pc 170 / byte 29075，A=20 | proto 56：TGETS `lasted_time` pc 6 / byte 9676；`GetServerTime` TGETS/CALL pc 17–18 / bytes 9720–9724；比较 pc 19 / byte 9728；过期分支调用 `RefreshFrameList` pc 22–24 / bytes 9740–9748 |
| `PlayerData.RefreshFrameList` | proto 184：FNEW pc 239 / byte 29351，child 91；TSETS pc 240 / byte 29355，A=23 | proto 91：当前 `icon_frame` pc 2–3 / bytes 17326–17330；服务器时间 pc 4–8 / bytes 17334–17350；过期行时间检查 pc 19–25 / bytes 17394–17418；`LockFrame` pc 27–29 / bytes 17426–17434；当前选中行比较 pc 30 / byte 17438；默认框读取 pc 37–40 / bytes 17466–17478；调用 `ChangeFrameIcon` pc 41–44 / bytes 17482–17494 |
| `PlayerAction.ChangeFrameIcon` | proto 123：FNEW pc 198 / byte 18661，child 44；TSETS pc 199 / byte 18665，A=1 | proto 44：请求字段 `iconframe_id` pc 1 / byte 5321；命令 `32034` pc 6 / byte 5341；响应 `32035` pc 8 / byte 5349；回调名 `OnChangeFrameIcon` pc 10 / byte 5357 |
| `PlayerAction.OnChangeFrameIcon` | proto 123：FNEW pc 200 / byte 18669，child 45；TSETS pc 201 / byte 18673，A=1 | proto 45：成功后调用 `PlayerData.ChangeFrameIcon` pc 5–9 / bytes 5465–5481，传 `iconframe_id`；失败分支仅显示结果提示 |
| `HeadIconChangeView.RefreshCurID` | proto 39：FNEW pc 26 / byte 10942，child 18；TSETS pc 27 / byte 10946，A=1 | proto 18：调用 `GetCurPortrait` pc 1–3 / bytes 5696–5704，调用 `GetCurFrame` pc 6–8 / bytes 5716–5724 |
| `HeadIconChangeView.CheckExpiredList` | proto 39：FNEW pc 20 / byte 10918，child 15；TSETS pc 21 / byte 10922，A=1 | proto 15：读取 `GetOverdueFrameList`、`GetOverduePortraitList` pc 1–8 / bytes 5066–5094，合并过期奖励项并打开 `userExpiredPop` pc 37–51 / bytes 5210–5266；此路径处理过期奖励提示，不是当前头像/框选择回退 |
| `PlayerAction.ChangePortrait` | proto 123：FNEW pc 190 / byte 18629，child 40；TSETS pc 191 / byte 18633，A=1 | proto 40：请求字段 `icon_id` pc 1 / byte 4680；命令 `32032` pc 6 / byte 4700；响应 `32033` pc 8 / byte 4708 |
| `PortraitSelectView` 用户选中项 | proto 22：FNEW pc 19 / byte 3037，child 12；TSETS pc 20 / byte 3041 | proto 12：`clickedId_` 与 `ActionCreators.ChangePortrait` pc 0–8 / bytes 1472–1504；没有当前头像期限检查 |

`PlayerData.PlayerCardInit` 同样以父 proto 184 中 pc 92 / byte 28763 的 FNEW（child 16）绑定至 pc 93 / byte 28767 的 TSETS。子 proto 16 将非空 `icon` 写入 `portrait`（pc 131–142，bytes 2567–2607），否则才读取 `profile_avatar_default`（pc 145–149，bytes 2623–2639）；对 `icon_frame` 是对应的 pc 150–168 / bytes 2643–2715 路径。函数之后调用 `InitPortraitList` 和 `InitFrameList`（pc 185–190 / bytes 2783–2803）。这两个列表初始化函数会复制各行的 `lasted_time`，但未发现它们对当前选择执行到期比较。这里说明的是 `PlayerCardInit` 的 profile 数据映射；本静态摘录不单独证明网络 dispatcher 将它绑定到具体命令号。

默认身份来自已固定 bundle 的 `GameSetting.lua` 静态 literal 表：`profile_avatar_default.value[1] = 2110841`，`profile_avatar_frame_default.value[1] = 2001`。本次看到的框回退明确读取后者。头像默认只在 `PlayerCardInit` 没有非空 `icon` 时采用。

## 本地服务核对

- [`h08_profile.py`](../../v5_server/business/h08_profile.py) 将 `profile_icon` 路由到 `icon_list` / `icon`、`profile_frame` 路由到 `icon_frame_list` / `icon_frame`（39–49 行）；RPC 32032/32034 与请求/响应 schema 在 61–80 行。`_owned_asset` 只接受永久项或 `lasted_time > timestamp` 的项（354–360 行）。`Projector.preview` 只在选择请求时做此校验，并在 497–525 行更新请求目标字段。这里没有维护当前选择过期状态的入口。
- [`h09_settings_store.py`](../../v5_server/business/h09_settings_store.py) 的 `_maintenance_candidate` 在 90–129 行运行限时 gear overlay 维护，并将临时 `skins`、`battle_skins`、`scene` 选择重置；永久/可用场景筛选只读取 `poster_background_list`（588–648 行）。这些路径不读头像或头像框字段。
- [`h07_initialization.py`](../../v5_server/business/h07_initialization.py) 的 profile defaults 是头像 `2110841`、框 `2001`（101–113 行），并把 `icon_list` / `icon_frame_list` 初始化为空列表（114–132 行）。seed profile 写入 `icon` / `icon_frame` 和列表字段（253–267 行）；该初始化代码没有到期清理。

因此，不能把 `h08_profile` 拒绝新选择已过期资产说成服务端会清掉当前选中值。当前本地服务未见定时或请求期头像/框选择回退。

## 提取物与哈希记录

机器可读的完整 bundle、asset、trace 与本地源文件 pin 见 [`profile-expiry-native-evidence-20261118.json`](../../qa/resume-20261117/profile-expiry-native-evidence-20261118.json)。本次 UI 静态提取目录为 `qa/h07/profile-expiry-native-20261118/`；清单 SHA-256 为 `0367f51c1dc4289492b962754e2c13acb418986eedbd3a8a2b138f8fb819287e`，清单记录 `lua_executed=false`、`client_started=false`。既有 `PlayerData.lua` / `PlayerAction.lua` 提取来自相同 bundle SHA。

## 上一轮 `POLICY_SHA` 变化

上一轮 SHA `e87fd6d4cc87ce3190a5f419301626a4f7aba1d20d3af7f7999e25d1e57d22ae` 对应的 canonical descriptor 已独立重建并复得同一 SHA。当前 `h09_core_verification_grants.py` 的 SHA 为 `833b1baf548dba28515bdc85aa898a8f8cf419a2cc212ef8cab5cbe1c25c70b5`。变化来自 descriptor 新增三项：`notification`（17023 / `p17_pb.sc_17023` / `time_valid=absolute_deadline`）、`obtain_time_on_renewal=now`、以及 12 个限时物品 ID 到 `icon_list` / `icon_frame_list` 的 `profile_item_routes`。之前 descriptor 中的期限天数、`max(now,active_old_expiry)` 续期基准、绝对 `uint32` 截止时间、永久项静默幂等及其余键值未变。这是本地策略描述新增字段导致的 hash 变化，不是 native 服务端实测结论。

## 未证明事项

- 没有运行客户端或服务端，也没有对到期边界进行在线观察。静态字节码只证明上述代码路径存在，不证明 RPC 的服务端接受结果。
- 未证明所有客户端场景都会调用 `GetCurFrame`，也未证明另有计时器不存在；因此结论限定为审阅到的调用路径。
- 头像没有观察到当前选中值的到期回退路径，但这不排除 bundle 中未审阅的其他代码路径。
- 本地 H08 选择校验要求被选 ID 在 profile owner 列表中有效；本报告不设计或接线任何回退策略。
