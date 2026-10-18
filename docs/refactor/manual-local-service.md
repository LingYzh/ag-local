# 手动启动与停止本地服务

2026-10-18更新：已增加[Masurca Regulus桌面入口](h08-desktop-operation.md)，由界面管理同一套已批准Python服务。本文CLI继续可用；两个入口共用独占锁，不能互相接管。优先使用桌面时先在原CLI窗口正常stop，再打开`Start-Masurca-Regulus.bat`。下文“桌面按钮仍待接入”为历史描述；H08／G1原生复核仍待完成。

服务现在可以由用户自行启动。启动入口在 `D:\ag-local\Start-Local-Service.bat`，游戏入口仍使用原来的 `InitializationLogin` 命令。服务终端负责当前实例的生命周期，账号缓存与已有游戏进度继续使用。

## 日常操作

1. 在平常的AnnaC账户下双击 `D:\ag-local\Start-Local-Service.bat`，无需管理员权限。也可以在PowerShell中运行：

   ```powershell
   & 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\start-local-service.ps1'
   ```

2. 等终端显示 **Service ready**，保持该窗口打开。检查启动包、构造实例和启动服务时会分段显示进度。

3. 另开一个PowerShell窗口，按原来的方式启动游戏：

   ```powershell
   & 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\start-client-initialization-login.ps1' -Mode InitializationLogin
   ```

   需要输入密码时，仍只输入隔离Windows账户AGLocalLab的密码。

4. 游戏正常关闭后，在**服务窗口**输入 `stop` 并回车，等出现 **Service stopped normally**。输入 `status` 可以核对实例和HTTP健康；Ctrl+C也进入同一受控停服流程。

每次服务最长运行1小时，终端显示本次到期时间。到期后受控停服；需要继续时重新开服并启动客户端。已保存进度保留。出现问题后把游戏的Run directory和服务终端打印的Run directory一起提供给root；测试完成可以正常关闭客户端，无需保持启动。

只读检查可以运行：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\start-local-service.ps1' -Mode Check
```

Check核对已批准启动文件、存档绑定与端口是否空闲，不启动游戏或服务、不写入存档。完整运行时文件清单与内容校验在实际启动时执行。

## 每次启动会完成的工作

启动包是私有JSON数据文件 `P/manual-service-profile-v1.json`；P为 `D:/ag-local/qa/h05/local-token-login-20261014-a`。文件只引用已验收的运行时、32个业务模块、22种制品和工具源码摘要，不执行QA脚本。代码或制品摘要变化时，启动会拒绝旧启动包；root完成该批验收后更新启动包，用户继续使用同一个批处理入口。

前台监督器复用现有controller的制品准备与隔离bootstrap。新实例在开放监听前核对入口、所有模块、运行时文件集合及内容、制品和环境；与已批准清单相比，仅允许本次输出目录、TEMP/TMP、运行时锁文件位置和SDK探针配置位置变化，摘要与业务契约仍须一致。

READY、主动status和HTTP健康都核实新UUID及manifest之后，才更新客户端DATA。38字段计划只更新实例、manifest和设置配置摘要三项动态字段；同一设置配置下实际只有前两项变化。安装先备份四份旧DATA文件及实际存档，在逐文件CAS后原子替换，计划最后安装。SDK身份与六项固定guard保持；存档仅备份、校验，不重置revision或修改游戏进度。失败回滚只恢复仍等于本次写入摘要的文件，外部更新不会被覆盖。

当前服务拥有固定私有stdin控制通道。停服前再次核实status身份，再请求shutdown，确认stopped、exit0、空stderr和三个端口释放。重复启动由独占锁与端口检查拒绝；不会从PID、程序名或WMI结果猜测进程归属后强杀。停止或异常的元数据位于本次服务目录，最新位置另记于 `P/manual-service-current.json`。

## 本轮游戏结果与剩余接口

[原生观察20](validation/h07/native-observation-20.json)确认普通赠礼9次、信赖赠礼2次、信赖升级1次、普通周常领奖1次成功。原有18条角色交易完整保留，当前存档revision92、35条交易。普通剧情和档案各有4次成功。

报错后的游戏连接使用server_ack259认证，10043回显259，10200沿用259，完成新的196帧初始化，末帧序号455。之后全新连接从0认证、末帧196也通过；本轮没有 `unsupported-initialization-prefix` 拒绝。用户确认游戏内直接重新登录成功。

新首拒绝是12002的 `progression-story-not-supported`。Player.log的相邻时序提示可能对应StoryCfg `710490103`，但没有逐条请求payload映射，仍不能据此确定具体关系节点或直接扩大到全部StoryCfg。本轮没有73016请求；后续应恢复关系网剧情的归属、解锁条件和结算，再并入同一个启动包。该缺口已保留，手动开服工具不改变业务许可或伪造剧情成功。

本轮手动入口的单元边界、双PowerShell检查和连续实际启停证据见[手动服务验证](validation/h07/manual-service-01.json)。桌面按钮仍待真实业务接入；H07/H08/G1不据CLI可启动提前关闭。
