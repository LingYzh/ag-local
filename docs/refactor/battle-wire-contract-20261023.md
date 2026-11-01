# 战斗 UDP 线协议契约（21 会话离线观察）

后续状态：专项采样又补充4场介质攫取，现已恢复packed统计编号42及计分，并将有界可靠传输接入该单人业务。以下“尚未监听”的表述是首轮取证时的历史边界；当前实现、限制及待原生客户端验收项见[介质攫取接入记录](h08-seizure-battle-integration.md)与[验证36](validation/h08/seizure-battle-36.json)。可靠通道实现有序接收、确认和有界超时重传，不宣称完整KCP拥塞控制或多人战斗支持。

日期：2026-10-23

## 范围与状态

本文整合 2026-10-22 捕获的 UDP 解析研究与 21 会话不变量核验。数据离线读取；未启动服务、未执行上游代码，也未输出账号标识、地址或原始报文。它记录的是这批会话中可重复验证的线格式，不等同于完整协议规范。

本批观察已支持外层握手、KCP 数据报、应用帧、PING/PONG、ready、启动通知及结果 RPC 的格式。先前将 48,248 条数据报拒绝解释为额外前缀或硬缺口的结论已撤回：旧解析器漏掉了串接 KCP 段各自携带的 `conv`。21/21 个结果 RPC 后均观察到空 body 的 opcode 134 响应；这支持当前响应契约，不再作为阻塞。

普通战斗 UDP 仍未开放生产监听，当前功能不可玩。官方算分方向已经选定，但 opcode 132 嵌套积分字段的语义和官方算分公式仍未恢复；TCP 35013/54033 有样本，但尚不能据此把 132 嵌套字段映射成可实施的官方算分规则。不要以推测字段参与奖励计算。

## 捕获范围与解析修正

捕获含 133,391 个 pcapng 记录、3 种链路类型；UDP reader 无解码错误。与战斗端点关联的 UDP 观察为 128,196 条（包含跨接口镜像），归并成 21 个会话。外层观察计数：type 1 为 42、type 2 为 42、type 3 为 84、type 4 为 128,028。输入文件：

| 文件 | 字节数 | SHA-256 |
|---|---:|---|
| `all-udp.pcapng` | 16,778,712 | `adab4fa55f8983864e6fc370a93a581f8d5dcc746243e0b43110a0b17b83f426` |
| `decoded.json` | 2,185,505 | `c7e1e8fe9813efa152696d013c36abcb22e47d44c5d36f3a7fc04816871d5557` |

type 4 从 payload offset 5 开始解析。每个串接 KCP 段都含 24 字节头（含 4 字节 `conv` 和 20 字节控制头）；每段的 `conv` 必须与首段相同，长度不得越界，且数据报必须被完整消费。首段 `conv` 与外层字段共用相同字节，所以单段看起来像 20 字节头；后续段仍各有完整的 24 字节头。

修正后，128,028/128,028 个 type 4 数据报通过严格解析，共 195,776 个 KCP 段；段间 `conv` 不一致、解析拒绝、语义拒绝和尾部字节均为 0。旧 20 字节步进解析器拒绝的 48,248 个数据报（115,996 段）全部由重复 `conv` 解析恢复；仅旧解析器通过的报文数为 0。这不是额外前缀变体。

KCP 命令 81（PUSH）观察到 98,046 段，命令 82（ACK）观察到 97,730 段；按会话和序列号去重后分别为 45,360 个 PUSH 与 48,865 个 ACK 事件。重组出 45,317 个完整应用帧，无未完成分片或 PUSH 序列冲突。全部 21 条 opcode 132 请求对应的客户端 KCP PUSH 均在 5 秒内观察到 SN 和 TS 同时匹配的 ACK。

## 观察到的传输与应用帧

外层握手报文长度均为 9 字节，字段布局为 `type:u8, conn:u32le, conv:u32le`。21/21 个会话中，客户端 type 1 的 `conn` 等于服务端 type 2 的 `conv`，客户端 SYN 的 `conv=0`。客户端到服务端首个 PUSH 的 `conn` 等于 SYN `conn`，`conv` 等于 ACK `conn`；服务端首个 PUSH 的 `conn/conv` 分别等于 ACK 的 `conn/conv`。

type 4 内的应用帧布局为 `[flag:u8][opcode:u16le][flag 为 1 或 2 时的 rpc:u32le][body...]`。以下方向和数量按完整、去重后的帧统计：

| 帧 | 方向 / flag | 观察数量 | 可支持的契约 |
|---|---|---:|---|
| type 1 / type 2 | 客户端→服务端 / 服务端→客户端 | 各 42 条观察、各 21 个去重签名 | 9 字节握手；本捕获中的 conn/conv 方向关系见上文。 |
| type 3 | 未定 | 84 条观察、42 个去重签名 | 生命周期语义未恢复。 |
| type 4 | 双向 | 128,028 个数据报 | 每个段重复含 `conv` 的严格 KCP 格式。 |
| opcode 100 / 101 | 客户端→服务端 / 服务端→客户端；flag 1 / 2 | 1,389 / 1,388 | 100 body 为 8 字节、101 body 为 16 字节。按小端 u64 解读时，1,388 组首个 PONG u64 完全回显 PING u64；布局支持 `PING:u64(client_time_ms)`、`PONG:(client_time_ms, server_time_ms)`。毫秒尺度与捕获时间相符。服务端时钟在样本中领先捕获时钟约 11.283–11.451 秒；不要把该偏差固化为协议常量。 |
| opcode 123 | 客户端→服务端；flag 0 | 42,435 | 字段语义未确认。 |
| opcode 130 | 客户端→服务端；flag 1 | 21 | ready 请求 body 长 532–1,672 字节；protobuf 外层字段 1/2/4 为 varint，字段 3 为 bytes。21/21 条中 field 1 与 TCP 54003 player_id 相符、field 2 与 TCP 54007 battle_id 相符。 |
| opcode 125 | 服务端→客户端；flag 0 | 21 | 空 body；每会话唯一，并在 21/21 个会话中跟随 opcode 130。在本捕获的服务端 opcode 100–131 中，它是唯一非 PONG 帧。 |
| opcode 132 | 客户端→服务端；flag 1 | 21 | 结果 RPC body 顶层 field 1/2/3 为 varint、field 4 为 length-delimited，四字段均见于全部样本；field 3 值为 1（18 条）或 3（3 条）。 |
| opcode 134 | 服务端→客户端；flag 2 | 21 | 21/21 均为空 body，RPC 与 opcode 132 逐条匹配。该实采结果支持空响应契约。 |
| opcode 135 | 服务端→客户端；flag 0 | 21 | 2 字节 body，含 field 1 varint；其值与对应样本中 opcode 132 field 3 一致。 |

身份关联在这 21 个会话中一致：opcode 130 field 1 = TCP 54003 player_id；opcode 130 field 2 = TCP 54007 battle_id；opcode 132 顶层 field 1 = battle_id，field 2 = player_id。因此，若将 issuedticket 与捕获到的身份关联，样本链为 `132.field2 → 130.field1 → TCP 54003.player_id`。这是单一本地身份上的字段相关性，不是独立证明字段语义或跨身份行为。

opcode 131 未出现在全部完整重组帧中；本捕获没有不完整分片或帧头拒绝，因此可确定它在这 21 个会话中未出现，不能外推为协议从不使用。

## 结果与实现边界

132 的顶层 protobuf wire shape 已复现，但 field 4 的嵌套积分字段语义和官方计算公式仍未确定。TCP 35013/54033 样本存在；本研究没有验证它们与 132 嵌套字段之间可用于官方算分的确定映射。下一步需补齐这一具体规则后，才能形成可信的官方结算实现。134 的 21/21 空 body 已足以支持当前响应契约，不属于该缺口。

捕获之外的重传、乱序、丢包恢复、重连、多人及服务端接纳行为不在本次观察范围。当前只可将上述内容作为线格式与会话关联证据；普通战斗 UDP 尚未生产监听，功能仍未开放、不可玩。

组合验证数据位于 [battle-wire-research-33.json](validation/h08/battle-wire-research-33.json)，其中保留两份脱敏 JSON 原始统计及两个研究脚本的 SHA-256。输入研究说明见 [loadout-battle-capture-20261022.md](loadout-battle-capture-20261022.md)。

独立编解码实现位于 `v5_server/network/battle_wire.py`，包括有界分片重组、乱序、重复及序号回绕处理；不含监听器。10 项合成测试通过，实际捕获中的 128,028 个数据报和 168 个控制包均通过解码后逐字节编码往返；见 [编解码验收34](validation/h08/battle-wire-codec-34.json)。

## 离线复现

在 `D:\ag-local` 使用固定 Python 环境；将捕获目录作为本机私有路径输入，命令不会把路径写入研究结果：

```powershell
Set-Location D:\ag-local
$captureDir = Read-Host '输入本机私有捕获目录（含 all-udp.pcapng 和 decoded.json）'
& '.\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B `
  '.\qa\h08-battle-next-20261022\udp-research\verify_concatenated_conv.py' `
  --capture (Join-Path $captureDir 'all-udp.pcapng') `
  --decoded (Join-Path $captureDir 'decoded.json') `
  --output-dir '.\qa\h08-battle-next-20261022\udp-research'

& '.\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe' -B `
  '.\qa\h08-battle-next-20261022\udp-research\inspect_battle_session_invariants.py' `
  --capture (Join-Path $captureDir 'all-udp.pcapng') `
  --decoded (Join-Path $captureDir 'decoded.json') `
  --output-dir '.\qa\h08-battle-next-20261022\udp-research'
```
