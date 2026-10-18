# H07 大厅可见后的剩余请求核对

## 最新原生复核：观察11

[观察11](validation/h07/native-observation-11.json)的服务重启快照恢复通过，但角色信息14042被拒绝；随后网关10038重试成功、新游戏10042带旧ack204被拒绝。已增加14042/14043拥有角色查询响应，本地测试通过，待原生复核。12处统计HTTP400、一个网关read I/O error保留；404、Lua/空引用异常为0。新增[必要设置持久化](h07-settings-persistence.md)，替代下文历史记录中的连接内状态；原生写入与重登恢复尚待验收。

## 最新原生复核：观察10

`d79b5420-4850-475c-b30b-c879bba9fdcf`与`69aca3fb-8689-4b62-a159-a6554281624d`均绑定live-l。[观察10](validation/h07/native-observation-10.json)记录两轮认证/初始化、4次32054及4次32055、32次游戏心跳；游戏业务拒绝和读写超时均0，两次Player.log均无404或Lua/空引用异常。用户报告完成点击角色、三分钟待机唤醒和关闭重开测试。触摸断线在这两轮未复现，关闭客户端后重登协议链通过；没有诱发断线，所以同socket10038重试仍只有合成证据，不把它混入本次原生通过项。

两轮仍各有11处HTTP400标记；两个网关均留下tcp-io-error/read事件，现有journal无精确OS错误及时间，无法证明与正常关闭的因果关系，继续保留，不改称超时或吞掉。live-l已核对UUID/manifest后受控关闭，exit0、stderr0、三监听释放通过；服务重启后原生重登待下一实例验证。

H07剩余持久化：现有14034只保存连接内皮肤、32108仅确认背景、12026只保存连接内BGM；32132为通知，不能未经调用语义核实就当成设置写入。导入快照及LoginPlan是不可变来源，不能直接改写。后续应将必要可变设置置于独立版本化存档，绑定本地身份和来源哈希，保证单写者与原子提交，并将其与启动时固定哈希制品区分；测试写入后重新登录及重启恢复。BGM恢复的当前初始化字段/读取路径尚未核实，不能只存一个值就宣称恢复成功。此项未实现，完整H07仍未通过。

## 最新原生复核：观察09

两次运行 `7e0b9e30-f002-48e4-b5ba-2f8d8d6aad82`、`695a7927-0aee-4224-b3b0-b911fdc174dd` 均绑定 live-j，helper退出0。[观察09](validation/h07/native-observation-09.json)保存来源哈希和完整生命周期关联；live-j已核对UUID及manifest后受控关闭，退出0、stderr0、三个监听独占bind验证通过，旧启动绑定不得重跑。

两次Player.log均为0个404、0个Lua/空引用异常，各11个400标记；SDK公告、配置、协议更新、年龄提示和Mix公告均200。剩余400来自尚未接入的统计上报，不能宣称所有拒绝消失。两条游戏连接均在`32054`处被明确拒绝，读写超时均0；第一条网关在同连接再次发送`10038`时也被拒绝。第二次用户查看了所有角色模型并确认可见，但待机唤醒后报错，因此重登与完整H07仍未通过。

当前321 `PlayerAction.TouchPosterGirl`调用`SendWithLoadingNew(32054, {}, 32055, callback)`；`cs_32054`为空，`sc_32055`仅必需uint32 result。原生两次均marker8/index1/空正文，ack分别208、231。源项目`peripheral_service.py`提供此响应，并另写触摸统计及广播任务事件。本轮本地触摸响应限定连接内记录，不实现累计/每日统计持久化或任务奖励；这些差异必须继续保留。重复网关10038原生header为marker8/index0/ack17，不能重置为首次认证的全零流序号；新响应的持续序号仍需原生复核。

第三批本地验收见[准备12](validation/h07/preparation-12.json)：Python447项中446通过/1权限跳过，双PowerShell各385项，实际selftest-l验证32055及后续心跳，20项bootstrap负例全部在监听前拒绝。启动契约明确增加32054为第12项authentication handler；未知命令仍拒绝。网关同连接重登上限64次、保留原票据的有效期及单次消费语义；此前尚未消费的票据不会因新签发而自动撤销。新的live-k/r11实例用于触摸、待机唤醒和退出重登原生复核，不代表这些验收已经通过。

## 最新原生复核：观察08

第二批修复本地验收已完成：[准备11](validation/h07/preparation-11.json)、[预检11](validation/h07/preflight-11.json)。Python441项中440通过、1权限跳过；双PowerShell各383项；7项公开HTTP正例、3项负例及38016后心跳通过；19项实际bootstrap负例均在监听前拒绝。旧live-i已受控关闭，新live-j及启动绑定已就绪，原生结果仍待验证。下一轮安排同一实例两次正常登录，收集首次和重登两个run；此操作不验证修改写回或服务重启后重登。

`initialization-login-39380b48-eaf1-4164-b220-0338ca5c6d70` 已正常关闭。用户确认大厅、角色列表及查看过的多个模型正常；不推广为全部模型验证。[观察08](validation/h07/native-observation-08.json)绑定实际live-i源码及journal：0个Lua/空引用异常，404标记由4处降为1处，400标记仍有13处。年龄提示与Mix公告均200，SDK公告及游戏配置仍400。另有11次TLS拒绝属于activation-log(1)、client-log(7)、game-data-upload(3)；6次早期无role空连接拒绝与探活吻合。剩余404与`agreementupdate/getLatest`日志对应。

本次读/写超时均为0；网关出现一次`tcp-io-error/read`，不能仅凭客户端已关闭推定正常退出，也不能称为超时。游戏连接新增38016未支持拒绝：原生帧marker7、index0、server_index206、body22字节，处于初始化完成后。当前321定义`p38_pb.cs_38016.log_list`，元素为`id:string`和`time:uint32`；结合已验证的index0 Push规则，采用明确本地策略：只在初始化完成后校验有界记录并丢弃，不生成回复，不保存或上传。该策略不声称复现官方统计效果。

本轮修复增加公开协议更新响应，其内容来自同一f258正常样本Player.log第946行，后续第955行为AgreementUpdateCallback成功回调；公开响应SHA-256为`370e3c2e5086f42da70d22b75e8c9f337854349a7e6682a0050a759a589e6ec0`。两项SDK公开查询增加GET/POST的有界正文兼容，作为显式本地公开信息契约，不声称已经从加密抓包恢复实际HTTP方法：仅JSON对象或表单，16KiB、最多32项、键64字节/标量值2048字节，拒绝重复字段、嵌套及非法编码；记录方法/格式/长度/数量，不记录字段名或值。Mix公告保持GET。三项未知上报仍不扩大为默认成功。

## 源项目参考边界

已核对安装源项目`E:\Program Files\AetherGazer_Server\v5_server`：

- `server_net.py:630` catch-all接受GET/POST等方法；1411附近gamecfg、1427附近agreement、1453附近notice只按路径匹配，没有对应方法限制。故此前仅GET兼容不能假设覆盖SDK的实际请求。1639附近所有未知路由统一成功；新服务不搬用这个全局兜底，也不复制其请求正文打印。
- `skeleton.json:3503` 将38016列为无回复DROP；当前处理还结合321 schema与本次原生index0证据，不单凭旧版本说明放行。
- 自定义GM邮件确有实现：`gm_api.py:902`校验与审计、`account_db.py:3384`委派、`mail_service.py:408`持久化并尝试在线推送。角色聊天/MomoTalk是另一条业务：`operations.py:4603`及`account_db.py:3228`保存会话进度；角色生日信件又是独立存储。
- 这些业务不能直接证明新环境可复现：源项目缺少其优先引用的`db_schema.sql`，回退mail表只有uid/mail_id/detail，而MailService使用更多列。迁移前应明确当前321字段、独立建表及事务契约，不复用原作者数据库，也不把GM邮件和角色消息加入本轮大厅收尾范围。

2026-10-17，针对原生运行 `initialization-login-be098279-3afc-4e5a-922d-f660c5faab7c`。本轮目标是按已有证据批量补齐公开查询，并让剩余错误可准确归类。大厅及角色可见已由用户确认；这不代表全部角色模型、后续功能和重登持久化均通过。

## 已有抓包能提供什么

已用本机 `E:\Program Files\Wireshark\tshark.exe` 扫描 `official-startup-01.pcapng`、`password-login.pcapng`、`own-account-hall.pcapng`。过滤器为 `tls.handshake.extensions_server_name || http.request || http.response`，读取 SNI、HTTP 方法、URI、状态码；仅导出固定目标路径计数，查询值不导出。三个文件均能看到 `open.ys4fun.com` TLS 握手，均未发现本页七个 SDK 目标路径的明文 HTTP 请求。其他明文流量中的 200/204 不作为 SDK 成功证据。[抓包扫描记录](validation/h07/existing-capture-http-audit-01.json)。

未提供 TLS keylog；本轮没有解密 SDK 应用数据。因此 HTTP 响应契约取自配套正常登录的 Player.log，而游戏 TCP 的协议与账号快照仍取自已解码抓包。不能把游戏连接的约十秒心跳间隔当成官方网关超时策略的证据。

## 可确认的四个公开查询

来源为目标账号正常进入大厅的采样 `f258619e-b9ea-4e55-932a-3961f2353028`，Player.log SHA-256 `6ed37684441ce2441c381ecbe1a40ba86d8146dd6a87e68d0020dfe43b877f60`。下面行号按原始 UTF-8 文件逐行计数。日志证明应用响应；没有据此声称捕获到了 HTTP 200 状态行。

| 路径 | 官方响应位置 | 本地响应契约 |
| --- | --- | --- |
| `/sdk-api/pass/gamecfg/getInfo` | 923，同条日志带 URL | `errorCode="0"`，data 含六项公开 URL 和 `regist.pc=false` |
| `/sdk-api/pass/game/notice/getCurrent` | 959，同条日志带 URL | 仅 `errorCode="0"`，不添加 data |
| `/mix-sdk-api/pass/game/channelext/getAgeTip` | 请求 URL 3630/3667，响应 3678 | `errorCode="0", data=""`，空字符串 |
| `/mix-sdk-api/pass/game/notice/getCurrent` | 请求 URL 3731/3768，响应 3778 | 仅 `errorCode="0"`，不添加 data |

这些固定公开响应加入 H07 的 GET 处理器声明，绑定在服务模块源码中。未复制正式账号身份、token 或签名。公开链接保留样本内容，不意味着本地服务会代理这些链接或开放外网访问。请求只能来自既有 open TLS 角色；查询字段、重复字段、编码、长度和正文均有校验。GET 接口不代表新的身份验证能力，也不对传入签名作认证成功声明。SDK 配置接受无查询或完整 sysNum/deployId 两字段；Mix 查询按样本字段集合校验。后续若实际客户端发来其他方法或正文，必须重新核实，不能靠放宽所有入口解决。

## 尚不能直接补成功响应的三项

`/mix-sdk-api/pass/game/activate/log/add`、`/mix-sdk-api/pass/game/client/log/add`、`/mix-sdk-api/auth/game/data/upload` 在日志中可见，但现有证据不足以把各成功响应唯一归属到对应请求。尤其 1940–2020 行有多次 SubmitEvent、另一条 URL 和三个无请求标识的 errorCode 响应，不能仅按接近的位置认定对应关系。这三项保持原有拒绝行为，新增固定路径分类；不打印正文、查询或身份值。

## 旧错误统计的修正口径

[观察07](validation/h07/native-observation-07.json) 的 23 次 HTTP 拒绝是服务 journal 总数。其中 7 次没有 TLS role/reason，连接 ID 为 2、4、6、8、10、12、15，发生在首个 SDK 请求之前，与启动器 TCP 空连接探活吻合；旧日志缺少调用方标识，不能逐条宣称已证明来源。余下为 13 次 `header-content-length` 400、3 次 `tls-route` 404。Player.log 的 4 处 404 文本不能与三次服务拒绝一对一计数。

该观察报告的 `gateway_timeout_count=1` 命名过强：旧事件实际是 `tcp-input-invalid-or-timeout`，合并了超时、I/O 和分帧错误。应解读为一次网关传输失败，具体原因未定。已补读超时、写等待超时、分帧错误、EOF 半帧和 I/O 错误分类；正常 EOF 不报错。读 30 秒、写等待 5 秒的限额不因猜测而调整。

原生业务链已成功初始化；本轮补丁仍需要新的本地组合验收与一次原生观察，才能判断哪些剩余请求实际消失。历史运行报告及哈希保留，本页作为解释修正，不回写旧证据。H07 的必要持久化以及后续退出重登、服务重启后重登仍需独立验收。

## 本地验收结果

[最终验收及修正记录](validation/h07/residual-request-audit-01.json)：Python433项中432通过、1项符号链接权限跳过；PowerShell5.1/7各381项通过。实际受控进程通过四项公开查询TLS正例、三项请求负例，完整196条初始化、783条任务记录以及已有资源、认证、RPC、心跳和正常关闭。18项实际启动负例覆盖源码/制品/环境篡改及缺失或额外SDK处理器，均在监听开放前拒绝。启动绑定更新为19模块、19制品角色、18个SDK处理器。原生复核仍待用户运行，不把这些结果计为客户端无404或完整H07通过。
