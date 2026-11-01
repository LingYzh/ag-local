# 官方原生文件更新与采样基线

2026-10-20。用户发现官方游戏更新，同时把采样命令的用途写成了 `station-business0`。末尾的 `0` 是参数错误，脚本应使用 `station-business`；该次命令在 PowerShell 参数绑定阶段退出，没有启动游戏或创建采样目录。

## 本机只读核对

原目录 `D:\AetherGazerStarter\AetherGazer` 的 AssetHash_Info 仍声明 `v5.3.1 / app307 / buildCode321`，65,494 个索引项。索引 SHA-256 仍为 `35bc1339644d9940d10e22edf24cd6dd0e5208de917162b27e1e3ba0749eddda`，scripts SHA-256 仍为 `d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019`。这是磁盘声明和脚本指纹，不代表已确认运行中的官方版本或业务兼容。

| 文件 | 已验收旧组合 SHA-256 | 更新后原目录 SHA-256 |
| --- | --- | --- |
| GameAssembly.dll | `03000ddd89ead039434ec71058d03434d9b69f79e654f91633ad4eaf7e6446e7` | `e5ddc9c8e7a2de662935ad4f7ed2541edf2bff326b443fd4d99bc4871c3c7fa1` |
| global-metadata.dat | `66167ebe4a1d57df7f4ed1241c51bfe63c128eb8b5bac9a70c6d06c0d92c5c5d` | `55f2c153bdd968d80265b76f6dfc4df55b4602579f0c8862d21545148bb51187` |

EXE 和 UnityPlayer 的内容指纹未变；隔离副本 `D:\ag-local-lab\clients\5.3.1-307-321` 的这两项原生文件及其他已检查关键输入仍是旧组合。没有覆盖副本、更新本地业务准入、重建账号种子或改写存档。不能只凭索引仍是 321 就忽略原生文件差异。

## 官方采样工具的处理

仅对官方采样入口承认两个分别完整匹配的已核对文件组合。更新组合标记为独立的原生更新采样候选，明确 `business_compatibility_admitted=false`；它不取得旧组合的本地 G1 验收。新旧 DLL／metadata 混搭、未知摘要、资源索引或脚本变化都拒绝。

采样结束时再次核对关键文件，并把结果写入 capture.json。若采样期间官方继续热更新，保留原始日志和抓包，标记输入漂移，不能继续按开始时的组合解读。不会自动停止客户端或替换当前本地运行绑定。

启动原官方采样前，正常关闭其他客户端并在管理界面停掉本地服务，按[九步采样说明](station-business-sampling.md)启动 Wireshark，再使用正确命令：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\start-official-sdk-sample.ps1' -Mode Capture -Purpose station-business
```

若仍出现未知输入组合／哈希错误，保留报错，不手动删校验或替换常量。采样完成后会先比对 p67 和实际消息，再决定哪些证据可用于旧脚本组合；不会直接导入新版本数据。

## 本地启动的单独边界

官方采样修复时，本地 Preview 仍依赖原目录旧摘要，即使冻结副本未变也会被原目录更新拦截。后续[观测站兑换批次](h07-station-shop-exchange.md)已修正当前初始化启动器：仅严格验证实际运行的冻结副本，不再要求可变官方目录保持旧文件。副本五项关键文件仍按原摘要验证，原目录未覆盖，运行 native 仍为旧的冻结组合。收据明确使用副本验证字段，历史双目录验证继续保留其原语义。新的实际服务启停与 Preview 已通过，客户端运行待用户试跑。

更新后的官方采样工具在 PS5.1／PS7 各 89 项合成检查通过；本机真实 PS5.1 Preview 通过并识别新候选，未启动客户端或采集。结束输入复核的范围显式记为 `script-return`，不冒充对未退出客户端后续运行时间的持续校验。

指纹、采样工具验证与当前状态见[更新核对记录](validation/h08/official-native-update-01.json)。
