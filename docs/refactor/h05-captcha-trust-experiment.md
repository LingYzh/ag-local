# webstatic 本地验证码实验信任方案

本方案仅供下一次隔离客户端验证码桥接试跑，执行计划 §9 要求确认此前未授权的系统信任修改。base/open 的既有批准不覆盖 webstatic；本方案写入和证书生成不表示批准导入。

## 具体对象

| 项目 | 固定值 |
| --- | --- |
| 测试用户 | AGLocalLab，脚本验证实际 SID、已加载用户 hive 与 profile |
| 信任存储 | 仅该测试用户 CurrentUser\\Root |
| SAN | 仅 DNS:webstatic.ys4fun.com，无通配符、第二名称或 IP |
| Subject / Issuer | CN=AGLocalLab captcha bridge 20261014-a |
| 证书指纹 | CC0E6B763480A74BC79F3D416EDA361E267BC1F3 |
| DER SHA-256 | 77f2254742c4be082dcb74c8498b83eb06b832131a2a7e423160284cadf12c29 |
| 有效期（UTC） | 2026-10-14 11:50:40 至 2026-11-13 11:50:40（30 天） |
| 约束 | RSA 3072，critical CA:false，serverAuth EKU，公钥证书不带私钥 |
| 公共证书文件 | D:\ag-local-lab\data\5.3.1-307-321\tls-captcha-20261014-a\server-cert.cer |

私钥保存在仓库忽略的受限 QA 目录中，只供本地服务 TLS 使用，不导入客户端。该信任会让测试用户的应用接受这张单域名自签名叶证书；影响范围包括该用户的其他应用。AnnaC 和 LocalMachine 不导入，hosts、代理默认配置、防火墙规则不因本信任脚本改变。

## 执行与撤销

工具为 `D:\ag-local\tools\lab\client-captcha-certificate-trust.ps1`，默认 Preview。Apply/Verify/Remove 在父控制台询问测试账户密码，然后以实际 AGLocalLab 身份进入用户 profile；不是在管理员的 CurrentUser 存储中执行导入。无须再次提供游戏账号或实名数据。

批准且准备验证通过后，在本机 PowerShell 控制台执行：

```powershell
& 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -NoProfile -EP Bypass -File 'D:\ag-local\tools\lab\client-captcha-certificate-trust.ps1' -Mode Apply
```

精确核验：同一命令改为 `-Mode Verify`。精确撤销：同一命令改为 `-Mode Remove`。Remove 仅处理归属文件绑定、指纹及 DER 内容一致的这一张证书，不批量删除其他证书；撤销后重新 Verify 应显示它不再处于目标存储。不得删除归属记录后尝试全局清理。

Apply 不启动游戏。本地试跑将另给新 CaptchaObserve 命令；旧 ResourcesObserve 服务已经停止，不可直接重复。试跑只用本地实验手机号格式输入和合成回调，停在密码 API 观察，不返回身份或网关成功。

## 验证状态

已生成证书并把公钥 DER 放入已有实验 data 目录，私有目录采用之前审阅的受限 ACL。2026-10-14 用户已明确批准仅向 AGLocalLab 导入本方案指纹的证书并要求提供本机执行步骤；**批准已取得，Apply 尚待用户执行，不再次询问相同范围许可**。root 已实际核验 PowerShell 5.1/7 的 Preview 均返回 applied=false，且每种版本的 31 项证书身份、单域名 SAN、叶约束、EKU、归属及错误存储测试通过，[机器可读记录](validation/h04-h06/captcha-trust-preparation-01.json)。检查脚本通过 AST 核对真实 X509Store 构造参数为 Root/CurrentUser，测试不打开证书存储、不询问密码、不启动客户端。

使用新证书的 [三域名实际制品自测](validation/h04-h06/captcha-bridge-selftest-01.json) 与 [六项篡改阻断](validation/h04-h06/captcha-bridge-admission-negative-01.json) 已通过；该服务已确认正常退出、端口释放，未使用 Windows 用户信任存储完成自测。下一步在本机控制台输入实验账户密码执行上述 Apply，返回 Run directory；读取实际导入结果后，再准备新的客户端服务计划和试跑命令。

2026-10-14 用户已执行 Apply，运行 `cert-5a5fcd39-29f6-4258-904d-e763bfb85c38`。root 核验 helper exit 0、无 failure、实际 SID 与测试用户归属一致、CurrentUser/Root 及固定指纹/DER 相符、applied=true、未导入私钥；AnnaC CurrentUser Root 和 LocalMachine Root 中该指纹数量均为 0。[脱敏导入记录](validation/h04-h06/captcha-trust-applied-01.json)。不再要求重复 Apply；下一轮启动脚本在实际测试用户下再次只读 Verify 三张证书。
