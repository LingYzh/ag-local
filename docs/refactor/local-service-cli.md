# 本地服务命令行调试

CLI 使用当前实例的 `desktop-runtime.json` 和 profile 绑定。以下命令使用该实例钉住的 Python 和服务入口，适用于包含 CLI 的当前用户 profile 3 或 SQLite profile 4。

```powershell
$runtimePath = (Resolve-Path -LiteralPath '.\desktop-runtime.json').Path
$runtime = Get-Content -LiteralPath $runtimePath -Raw -Encoding UTF8 | ConvertFrom-Json
$profile = Get-Content -LiteralPath $runtime.profilePath -Raw -Encoding UTF8 | ConvertFrom-Json
$servicePython = $profile.python.path
$serviceArgs = @('-B', '-I', '-X', 'utf8', $runtime.entryPoint, '--profile', $runtime.profilePath)

& $servicePython @serviceArgs check
& $servicePython @serviceArgs start
```

`check` 校验配置、存档绑定和端口。`start` 执行完整启动校验，依次输出准备、启动、绑定与 `ready` 事件。收到 `ready` 后，在开服终端输入下面的命令。

| 命令 | 结果 |
| --- | --- |
| `status` | 经私有服务通道和本机健康检查确认状态，返回当前存档 revision 和监听信息 |
| `diagnostics` | 输出本次运行目录和各启动阶段的耗时 |
| `stop` | 取得客户端租约后正常停服，等待已绑定服务进程退出并确认端口释放 |

Ctrl+C 也请求正常停服。收到 `stop-blocked` 后可正常退出客户端，再在开服终端输入 `stop`。自动化可直接持有开服进程的标准输入，按行写入这些 ASCII 命令并读取每行一个 JSON 事件。`stopped` 和退出码 `0` 表示正常停服完成。

在另一个终端使用同样的 `$servicePython` 和 `$serviceArgs`，可以查询绑定状态或查看最近一次启动记录。

```powershell
& $servicePython @serviceArgs status
& $servicePython @serviceArgs diagnostics
```

跨终端的 `status` 对运行记录检查 profile、manifest 和本机健康响应。`diagnostics` 展示启动阶段、结构化的底层拒绝码和退出信息。`unobserved` 表示该实例还没有可用的运行记录。参数错误返回 `2`，控制失败返回 `1`，诊断成功返回 `0`，具体启动失败仍由诊断记录中的 `state` 和错误码表示。

实体副本验证覆盖前置检查、SQLite 开服、两种状态查询、持有客户端租约时拒绝停服、释放租约后正常停服，以及停服后的端口检查。测试全程使用终端，未启动游戏。副本 revision 保持 r4。证据在 `qa/resume-20261118/service-cli-908e608a-77aa-4f3c-bd34-4d518407b1fe/cli-syntax-acceptance.json`。

### 本地离线购买

在已经输出 `ready` 的开服终端输入 `orders` 查看当前存档的商品目录和标价。输入 `buy 4171001` 会立即发放一枚普通誓约之戒。折扣商品 `buy 4171002` 消耗一张有效折扣券。标价以人民币分展示，实际扣款为零，充值累计值保持原值。

`order-submitted` 会先给出本地订单号，`order-receipt` 表示 SQLite 已提交。如因断线未收到回执，用 `buy 商品编号 原订单号` 重试即可。省略订单号表示另买一份。
