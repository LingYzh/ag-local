# Windows 凭据管理器免输入启动

2026-10-25：用户选择保留 `AGLocalLab` 隔离账户，改为通过 Windows 凭据管理器启动免输入。此选择替代此前“清空账户口令”的尝试；同用户 profile 隔离仍是独立后续项目。

桌面启动器先完成原有服务与绑定检查，再读取当前 Windows 调用用户的本机通用凭据。固定目标为 `MasurcaRegulus/LocalClient/v1/<本机名>/AGLocalLab`，类型为 Generic，本机持久化，不漫游。仅在记录不存在时显示原生凭据窗口；首次输入必须通过 Windows 账户验证后才能保存。后续从凭据管理器读取，仍以真实 `AGLocalLab` 身份加载用户配置并启动原有受监控 helper，不改变官服用户的 SDK、HKCU 或 LocalLow 隔离。

口令不进入 Electron renderer、命令参数、环境变量、项目配置、运行回执或业务日志。读取的原生缓冲逐字符转为 `SecureString`；释放前清零，写入与账户验证临时缓冲也清零释放。只有本应用的固定目标可被读取、替换或删除。

若缓存口令在创建 helper 前被 Windows 以 1326 拒绝，启动器删除本应用的失效缓存，返回 `CLIENT_CREDENTIALS_INVALID`，下一次点击启动时重新验证，不自动反复尝试。其他读取、记录格式、写入或认证错误返回安全错误，不以空口令或当前用户启动。已经开始的 helper 继续遵守原有句柄与回执生命周期判定；凭据路径不能解锁未知运行状态。旧命令行非 Desktop 分支保留 `Get-Credential`。

需要手动移除缓存时，可在 Windows 凭据管理器的通用凭据中删除上述固定目标；下次启动会重新验证。项目迁移到另一 Windows 用户或机器时也需重新配置。

实现参考：[CredReadW](https://learn.microsoft.com/en-us/windows/win32/api/wincred/nf-wincred-credreadw)、[CredWriteW](https://learn.microsoft.com/en-us/windows/win32/api/wincred/nf-wincred-credwritew)、[CREDENTIALW](https://learn.microsoft.com/en-us/windows/win32/api/wincred/ns-wincred-credentialw)。凭据属于调用令牌的登录会话；`CRED_PERSIST_LOCAL_MACHINE` 表示当前用户在本机的持久化，不代表向本机所有用户开放。

验证与实际启动结果见本轮 `qa/h08-credentialless-modes-20261025/` 和 [最终证据64](validation/h08/credentialless-modes-64.json)。
