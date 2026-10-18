# H07 自有账号快照交接

## 当前交接29：组件库迁移完成，用户自行开服

2026-10-19：当前桌面使用 `@lingyzh/ui@0.6.4`；左侧为 `UList` / `UListItem`，导航与右侧内容分别滚动，法式浅深主题和实心按钮白字保持。内置组件参考直接复用库文档与 demo，旧 Vuetify 组件依赖／插件／重复文档已移除。[换库记录](h08-lingyzh-ui-migration.md)包含局部 UList 类型适配及最终验收边界。

最终包 ASAR `3439924b116c5a80fed13847f4b0e218ea4252d41afa6316f37992cb274ea971`；168 个 dist 文件与包内一致，24 个编译来源与源码一致。19 项基础、27 项实际服务控制、23 项服务台和 9 项库文档检查通过，85 个 TS 用例通过、1 项符号链接权限跳过。服务运行时打开文档再返回，仍控制相同实例。实际存档为 v7 / revision 104、39 条角色交易，本轮字节保持；新实例已全部正常关闭，没有启动原生客户端。[当前证据](validation/h08/lingyzh-migration-01.json)。

启动仍用 `D:\ag-local\Start-Masurca-Regulus.bat`，不自动开服，用户自行操作。私有 handoff 已先备份再更新到新包、当前存档摘要与停止实例；profile 及 Python 运行源码不变，不要重置账号或复用旧 PTY。用户两轮原生试跑正常，报告证明新实例重启和正常停服；具体设置值与奖励防重仍保留证据边界。登录界面偶发 404 仅有 privacy 链接候选归因，未确认实际请求／状态；关系网剧情 12002 仍是后续业务缺口。以下交接28及更早均为历史状态。

## 当前交接28：H08桌面接入与法国风格

最终Windows包已完成22项真实业务控制检查及19项基础检查；运行中退出应用会正常关闭服务，存档字节保持。21项组件检查、85项TS／44项Python通过，1项权限跳过。包、源码、运行manifest及存档摘要在[本地验收](h08-local-validation.md)绑定；私有`manual-service-handoff-v1.json`已保全旧版后更新至当前profile／包，最新两个实例均已停止。接手时不要重启历史PTY或重置账号，按[桌面两轮操作](h08-desktop-operation.md)等待原生结果。

产品改名Masurca Regulus，Vuetify降为控件规范；[设计规格](h08-desktop-design.md)和[先行视觉验收](h08-ui-acceptance.md)已落地。默认页面管理真实隔离Python服务，新增窄IPC和严格有界机器控制协议；原材料诊断保留。已通过真实机器控制及开发态Electron两次按钮启停，未启动原生客户端，存档v7/revision92、35条交易和业务32模块保持。

用户可通过`D:\ag-local\Start-Masurca-Regulus.bat`打开最新包，自行在界面开停服务；实际用户步骤及最后两轮原生检查见[H08操作说明](h08-desktop-operation.md)。服务不自动开服；旧CLI共用独占锁。本轮待取得新桌面下原生完整重启／设置恢复证据后，才能关闭H08／G1。私有启动包已绑定机器控制与非交互子进程stdin修复，不复用旧源码摘要。以下交接27及更早内容保持历史含义。

## 当前交接27：用户手动开服，集中试跑已核实

[原生观察20](validation/h07/native-observation-20.json)已核实本次两份客户端日志。普通赠礼9次、信赖赠礼2次、升级1次、普通周常领奖1次通过；报错后同客户端10042／10043／10200游标259一致，新初始化末帧455；随后全新连接从0认证、末帧196。用户确认游戏内重新登录成功，没有再次发生旧的首次前缀拒绝。实际v7存档revision92、35条交易，SHA256 `0304f114eb7d560469fe38140aac21c1b87b957c12f0c983f3a529847360d1fd`，旧18条完整保留。

关系网剧情仍有12002的 `progression-story-not-supported`。相邻Player.log提示StoryCfg710490103，但没有逐条payload映射，不能当作确定归属；本次没有73016。下一业务批次恢复关系节点、剧情归属、解锁和结算，不允许全StoryCfg空成功。原始账号快照、SDK身份与真实profile未变。

按用户要求交付[手动开服说明](manual-local-service.md)及 `D:\ag-local\Start-Local-Service.bat`。用户自行启动终端，等待Service ready后执行原客户端命令；终端status、stop及Ctrl+C可用，默认1小时。每次重建并校验manifest、安装DATA实例绑定、实际客户端Preview；存档只备份及校验。验收见[手动入口01](validation/h07/manual-service-01.json)。收尾服务已关闭，没有启动客户端。私有 `P/manual-service-handoff-v1.json` 是当前交接，`P/manual-service-current.json` 记录最新一次实例状态；P仍为 `D:/ag-local/qa/h05/local-token-login-20261014-a`。

后续业务修改先完成适用回归，再更新 `P/manual-service-profile-v1.json` 的受控源码／制品绑定，用户继续使用相同入口。不要执行固定旧revision的激活脚本，不要重置revision92或奖励账本，也不要复用已结束的56328及历史PTY。手动CLI解决用户开服控制，桌面真实业务按钮仍待H08接入；H07/H08/G1保持未关闭。

## 历史实例26：已集中试跑并受控关闭

用户回来并明确要求开服务后，已核对准备26的完整源码摘要、实际v7/revision67／18条交易、SDK归属及旧实例关闭记录，三个端口独占绑定通过。没有重跑未变化的368项回归。新版canonical config已保全旧文件后切换至已验收r26候选；实际存档字节保持。新CAS激活工具以revision67及旧r25绑定为前置，保全5份旧制品／存档，安装32模块／39认证处理器的新绑定，不套用旧revision46工具。

实例 `26671af9-0cf3-4003-9038-06b4942e8555`，manifest `4c6b0dc5d2b72d25eb805c0f870d945a16e1d2bb7d8d8cea05e764792123cdc9`，输出 `P/initialization-login-live-20261018-j`，控制PTY session56328。`P/initialization_runner_r16.py` 用于本次live；`P/activate_role_batch_r26.py` 仅适用于本次激活前状态，不可重复套用。新私有交接仍为 `P/initialization-live-handoff-r26.json`，之前离线交接另存 `-r26-offline.json`。

[实际启动26](validation/h07/live-preparation-26.json)与[预检26](validation/h07/preflight-26.json)确认READY→主动status的身份一致、实际HTTP健康、双PowerShell真实Preview、三条既有防火墙规则及空stderr；没有启动客户端。保守试跑窗口截至 **2026-10-18 21:19（UTC+8）**。过期须重新核验，不沿用历史在线结论。

用户继续使用原 `start-client-initialization-login.ps1 -Mode InitializationLogin`。先跨两三位已拥有角色进行普通赠礼（包括此前失败角色），再按自然条件测试信赖赠礼／升级、已解锁文本／剧情／CG／轶事；周常只领取列表内已完成的单项任务奖励，不领取累计进度宝箱。正常退出后同命令重开核对已保存进度。若自然发生网络错误退回标题，先只点一次游戏内登录并等待，记录是否恢复，不要立即重跑启动命令遮蔽恢复链。无需保持客户端运行；完成后正常关闭并返回两次Run directory。H07/H08/G1仍未关闭。下文“服务关闭”是本批离线准备阶段的历史状态。

## 当前批次26：本地验收完成，按用户要求保持服务关闭

用户两次试跑的进度已保全至v7/revision67、18条交易，SHA256 `88b67db8dda7815669e66da2ebb47df6f512dc612fdb0ab5185648942c3a420f`。[观察19](validation/h07/native-observation-19.json)确认14100在交易提交前因缺省档案归属被拒绝，随后同网关重登10038成功、10042携带旧ack266被首次前缀守卫拒绝；重新执行命令从0登录成功。旧实例25已按身份status、受控shutdown、stopped、exit0、空stderr、三端口独占释放核验关闭。session47521已结束，不能复用。

[批次26说明](h07-role-generalization-and-relogin.md)记录通用零好感档案、跨角色赠礼／文本／剧情、27角色信赖奖励库存归属、直接重登游标与新票据代次，以及14种普通周常领奖的明确边界。当前账号54个已拥有形态映射44档案，原seed漏掉的9个仅在私有投影补默认值。原18条交易全部保留；副本9次赠礼和一次周常领奖后重开一致。关联回归368项无失败／2跳过；控制器新事件断言补齐后定向13项通过，双PS各544项，受控自检196帧／783任务、exit0／空stderr／bind3通过。首次自检断言失败保留。

**不要启动live或客户端，等用户回来再说。** 私有 `P/initialization-live-handoff-r26.json` 的instance、control_session及exec_session_id均为null。`P/h07-settings-store-config-v7-r26.json` 是新版规则候选；canonical v7和DATA原文件未替换。`P/initialization_runner_r26_offline.py` 明确禁止live参数，仅供临时自检。[准备26](validation/h07/preparation-26.json)绑定最终源码及离线证据；本轮没有新live预检或激活报告。P仍指 `D:/ag-local/qa/h05/local-token-login-20261014-a`。

回来后：核对源码摘要、actual revision/hash、SDK归属、客户端关闭及端口释放；使用新候选构造全新限时UUID，核验READY→status；据新manifest重新制作/审核CAS激活工具并安装32模块／39认证处理器绑定，最后实际双PS Preview通过再交给用户命令。r25工具有revision46前置，不能套用或重置现有进度。旧DATA在已关闭实例上且摘要过时，当前启动器拒绝它是正确行为。若已跨出seed的周窗口，不能通过改时间戳伪造任务领奖资格。

集中试跑无需再抓包：跨角色普通／信赖赠礼、自然达标升级、文本／剧情／CG／轶事、当期已达标普通周常、关闭重开及同客户端断线恢复。14122／73010、壁纸type2／3和type11／公会道具领奖继续保留缺口；覆盖请求类型不等于覆盖所有参数。H07/H08/G1仍未关闭。正式账号、SDK身份、原始快照、实际存档与DATA本轮均未覆盖；未提交推送。下文全部实例为历史记录。

## 历史批次25：角色详情批量接入已本地验收

2026-10-18角色详情官方采样已恢复，按真实请求分类，不将用户不确定的“心率／超心链”步骤名当作证据。445业务帧、32组成功配对；首轮发现本机合成自检连接混入，保留失败后按确切地址、时间、实例及日志依据排除，再选择等价官方流。原始约4.56GB抓包和业务正文仅保留本机。当前321 `HeroAnedoteCfg.lua`（注意拼写）恢复27角色精确奖励；type1019经Root直接指令复核确定为 `ArchiveData.GetTrustLevel`，不是角色等级。初步错误已纠正并增加高角色等级／低信赖的拒绝测试。

批量接入范围、限制和集中试跑顺序见[角色详情批次25](h07-role-detail-completion.md)。Python最终回归314项无失败／2权限跳过，双PS各539项；[隔离迁移04](validation/h07/role-batch-isolated-migration-04.json)保持实际revision46的全部旧字段，并在副本验证礼物扣减、三张CG一次提交及重开投影。31模块／38认证处理器自检完成196初始化帧／783任务、exit0/stderr0/bind3；新RPC仍由独立测试覆盖，原生验收未通过。

实际实验存档已由新服务按既有Store契约迁为v7/revision46、空交易记录，不导入本次官方操作后的进度；旧v6原件保存在私有r23-native-save-backup。首次live-h因非交互stdin结束而受控停止，status/UUID/manifest、stopped、exit0、stderr0及bind3已核验，无DATA激活，不得复用。SDK缓存、正式用户与客户端资源不变。

**当前实例25已启动并完成DATA绑定。** UUID `2f1bc66a-66b9-463d-aad6-78e069e4c8fa`，manifest `fb343c15a071f15dc85631a1cf95e09182ce87f6b59d8ac3e15954434ff25281`，输出 `P/initialization-login-live-20261018-i`，控制PTY session47521。私有交接为 `P/initialization-live-handoff-r25.json`；[准备25](validation/h07/preparation-25.json)、[预检25](validation/h07/preflight-25.json)记录31模块／38认证处理器／22制品角色、双PowerShell实际Preview、健康身份与三条网络规则Verify。保守有效期至 **2026-10-18 15:14（UTC+8）**，过期须重新检查实例，不沿用历史在线结论。

用户使用同一 `start-client-initialization-login.ps1 -Mode InitializationLogin`，按[批次25步骤](h07-role-detail-completion.md)集中检查赠礼、普通剧情与CG领奖、满足条件的后续剧情／轶事及壁纸；正常关闭后重开核对恢复，返回两次Run directory。无需保持客户端运行。特殊升级奖励仅确认950037与普通货币，73010和14122仍未接入；不将未测内容写为通过。准备24及下文所有旧实例均保持历史含义。本轮没有提交推送。

## 当前准备24：角色赠礼候选已本地验收，等待一次官方补采

用户确认普通心链可读；[观察18](validation/h07/native-observation-18.json)核对八次14102成功、两次73020成功，首拒绝为信赖赠礼73012。实际存档v6/revision46、摘要`18f26526e14556823eb8537602f031293d27fe3472f105dc7b69a1f061a97e76`，旧实例23已核实身份后受控关闭。**当前没有运行中的实验服务，不要沿用实例23或下文的旧有效期。**

本批已实现73012/73013信赖赠礼、73014/73015信赖升级及v7交易记录投影。规则覆盖当前27名角色、68种礼物，教学／熟练度／宿舍门槛来自当前静态资料；普通货币奖励支持，950xxx专用奖励归属未恢复的4→5级保持拒绝。[规则、范围与验收](h07-role-detail-gifts.md)。普通好感纯规则63档案／64礼物已恢复，但14100尚未接RPC；心率、超心链、故事奖励和兑换也不能标为完成。

[准备24](validation/h07/preparation-24.json)记录290项Python无失败／2权限跳过、双PS最终各515项、真实存档副本迁移／赠礼／重开恢复、27模块／32认证处理器的受控自检。自检196帧／783任务和既有RPC通过，exit0/stderr0/bind3；新赠礼／升级的wire顺序和原子写盘由独立测试验证，不冒充此次进程自检或原生客户端覆盖。全部实际存档字节、旧DATA绑定、SDK身份不变；没有启用新live。

用户已同意[九步补采](role-detail-completion-sampling.md)，下一步等待新的Run directory和`role-detail-completion.pcapng`。未解锁项目可跳过；赠礼自愿各一件已有物品，不购买。正常关闭官方客户端，不需保持启动。新采样不得覆盖现有本地快照／存档；新增官方进度仅用作契约证据，导入另行评估。

后续root注意：

- 当前私有交接`P/initialization-live-handoff-r24.json`的control_session为null、native_trial_ready为false。候选`P/h07-settings-store-config-v7.json`和runner_r15仅供准备；DATA尚无v7副本。PS真实入口已要求v7文件及27模块／32处理器，当前旧DATA不能启动客户端。补齐本批后建立全新实例与激活工具，再明确提供试跑命令；不得套用固定旧摘要的r23激活工具。
- 14100若接入，必须动态重算普通文本许可、剧情／首次信赖的好感门槛，并区分存档可保存的潜在文本集合与当前可读集合；不能继续仅用种子时的`_allowed_archive_texts`或catalog中的旧EXP。库存与好感变化纳入同一原子交易，不重复重放已领取奖励。
- 信赖升级已经通过47003教学记录及58001本体档案映射的total_feed_times求值。950xxx尚无正确库存投影，不能放入17009普通material；73010兑换须另接交易形状和每日产出计数，不能混成73012赠礼上限。
- 子代理曾误建旧项目中的两份源码副本。root已按已验证摘要使用精确文件补丁清除，原项目`git status --short`为空；目标文件均在D:\ag-local。相关旧目录批量删除命令曾被工具策略拒绝，没有强制绕过或递归删除。

H07/H08/G1仍未关闭，本轮没有提交推送。下文均为历史实例记录。

## 最新实例23：通用普通心链文本，等待多角色阅读及重登

实例22试跑的新角色未读文本被14102阶段白名单拒绝，原存档v6/revision36未变；首拒绝及后续旧ack认证失败见[观察17](validation/h07/native-observation-17.json)。实例22已通过身份status、受控shutdown、stopped/exit0/stderr0/三端口独占释放核验关闭，旧13:08窗口不再有效。

已按当前321完整函数恢复统一好感门槛，63档案／315普通文本槽按已拥有形态与档案经验派生可读项，旧已读和官方成功项保留，不发奖励、不改好感。[规则与范围](h07-archive-text-rules.md)。关联Python回归236项无失败／2权限跳过，双PS合成各502项，受控自检196帧／783任务及既有RPC正常退出。新启动绑定25模块、22角色、30认证处理器、38字段，配置／存档仍v6。

新实例23 `d2744a30-1ec3-497a-8cf8-2db7b72616bb`，manifest `1de8245e299db5a77eefa2686a047738d57719277eb16036bd251adbe5af674d`，私有控制session44522，输出`P/initialization-login-live-20261018-g`。交接`P/initialization-live-handoff-r23.json`；[预检23](validation/h07/preflight-23.json)已完成实际PowerShell5.1 Preview、健康和三条网络规则Verify，存档字节及SDK归属保持。保守试跑窗口至2026-10-18 **13:32（UTC+8）**，过期须重新确认实例。

用户可运行同一InitializationLogin命令，选两三位已拥有角色，阅读已解锁且未读的普通心链文本，切换角色后确认不掉线；正常关闭后重开，核对这些项不再有红点。无需保持客户端运行。不要用锁定文本、超心链、剧情结算、赠礼或领奖代替本轮普通文本验收。返回两次Run directory及现象；H07/H08/G1仍待原生结果，不由合成通过提前关闭。下文均为历史实例。

## 最新实例22：H08相同版本完整服务重启，等待原生复核

2026-10-18用户报告实例21两次正常；root已核对[观察16](validation/h07/native-observation-16.json)：首轮月卡与七日奖励落盘、次轮未重复领取，存档v6/revision36。旧实例21已核实status身份后受控关闭，stopped/exit0/stderr0/三端口释放通过。账号快照、SDK本地身份、客户端资源均保持。

新实例22使用相同runner_r14、24模块、22制品角色、30个认证处理器；新UUID `07504f96-e33a-41f2-89e0-0c42e7f982cb`，manifest `b0864a6664fce53917779dfd208feb97c606ad7b1a4dd7777d394569ee73340f`，私有控制session7909。新目录`P/initialization-login-live-20261018-f`，交接`P/initialization-live-handoff-r22.json`。保守试跑窗口至2026-10-18 **13:08（UTC+8）**，过期后须重新确认，不能沿用绑定宣称在线。

旧三份DATA绑定已归档，刷新仅修改计划的实例／manifest和manifest副本；配置、业务源、运行时及存档字节不变。PowerShell5.1实际Preview、健康及三条网络规则通过，见[预检22](validation/h07/preflight-22.json)。脚本未变，无须重跑双PS合成及全量Python。新加的空版本数据回归11项通过，单独记录。

用户运行同一`start-client-initialization-login.ps1 -Mode InitializationLogin`即可，一轮检查重启后等级／角色／外观、已领签到不重复、已读心链状态，查看角色列表或档案并待机至少60秒后正常关闭，返回Run directory及现象。无需保持客户端启动。之后核对存档未因纯读取而增加revision，再完成H08证据与必要桌面接入；当前不提前关闭G1。商店百宝箱后置，当前未购买凭证。下文所有旧实例号／有效期均为历史。

## 最新实例19：已启动并绑定第三批进度接口，等待客户端集中试跑

用户已授权本次及后续按需启动服务。当前实例为`initialization-login-live-20261018-c`，控制会话`67473`，UUID `ba47f96d-0695-400a-8989-e802f6e56cb9`，manifest `2113cc57c2243369a8f64ec46dbba8e8afd84cf6107da28331f06c4d1711eb0e`。保守到期时间为 **2026-10-18 11:04:44 UTC+8**，过期必须重新建实例及绑定，不能复用本次计划。先前`live-20261018-b`在stdin关闭时按控制协议正常停止，未安装DATA绑定、未启动客户端；不能用它的UUID或目录试跑。

[启动绑定19](validation/h07/live-preparation-19.json)完成旧3份DATA绑定的哈希对照及归档，安装38字段新计划；模块与制品角色各22、认证处理器28、SDK路由21。当前存档v4/revision33/摘要`a45dbae1a344af8f41d4f374c72bff4555c20ef598514ab9c6a926e9a3f4a858`在原生试跑前未变。[实际预检19](validation/h07/preflight-19.json)复核READY与后续status的UUID/manifest，双PowerShell真实Preview、HTTP健康、三条既有防火墙规则及空stderr。没有启动客户端，也没有宣称H07完成。私有控制信息位于`P/initialization-live-handoff-r19.json`。

用户现在可运行`tools/lab/start-client-initialization-login.ps1 -Mode InitializationLogin`：第一轮集中检查托特「约会还是取材？」结算/档案已读、首次信赖及满足条件的第一层关系组，再检查邮件收藏/取消、角色关注/取消、展示与战斗皮肤、看板/场景/BGM、待机3分钟唤醒。不要赠礼、升级信赖、领取任务或图鉴奖励。正常关闭客户端后再次运行同一命令核验设置与进度；两个Run directory及现象返回root。无需保持客户端运行。随后核对原生日志/存档，再status身份核对、受控关闭、重建完整服务实例并做重启后恢复试跑。首次激活工具r19固定迁移前revision33前置，已有原生进度后不能再次直接套用。

## 实例启动前的准备19：第三批4个进度请求已接入

以下“未启动”“旧DATA”与启动步骤均为实例19启用前的记录，当前状态以上方“最新实例19”为准。

用户已确认托特的「约会还是取材？」。新增12002→12003完成该段普通剧情、14104→14105同段档案阅读、73020→73021首次信赖与持久化合法心情、73016→73017关系网条件组。实际绑定清单为一个剧情、22个有当前配置的已拥有信赖角色、65节点/132条件组；当前快照中的门槛已核验，运行时仍检查归属及信赖层级。武器门槛按当前WeaponTools/DefalutHeroDataTemplate换算且cap60，不能用表中80行猜上限。赠礼、信赖升级、任务/图鉴领奖、未许可剧情仍拒绝；14122应归类心率查询，尚缺权威值来源。[第三批说明及集中试跑](h07-progression-extension-batch.md)。

最终本地验收材料以[准备19](validation/h07/preparation-19.json)统一绑定：回归22为527项、524通过/3权限跳过，源码未变；PS5/7各483项；`P/initialization-login-selftest-20261018-a`通过196初始化/783任务、四新请求7次调用及幂等、实际一次52027和三次必要写盘，exit0/stderr0/bind3。指定剧情关联新插画0项；52011行为由合成测试覆盖。[恢复02](validation/h07/progression-store-restart-02.json)为两次独立进程恢复合成v4，不等于原生完整服务重启。

恢复验证首次误用P的实际存档配置，在构造时提前迁移了实际文件。失败01及另一次失败断言均保留，最终使用恢复02；root独立对照`P/settings-pre-progression-v4.json`确认实际v4/revision33与备份加三空新字段完全一致，全部旧值保持，没有额外进度/奖励/SDK变更。[事件记录](validation/h07/progression-store-restart-incident-01.json)。实际新hash为`a45dbae1a344af8f41d4f374c72bff4555c20ef598514ab9c6a926e9a3f4a858`。新文件继承受保护私有父目录，仅AnnaC/System/Admin可访问，不能写成文件ACL继承标志完全未变；[权限核验](validation/h07/progression-store-acl-01.json)。

新制品在P与DATA：`h07-progression-catalog-v1.json`、`h07-settings-store-config-v4.json`，原v5 seed/content/LoginPlan、SDK缓存与归属不变。新模块/制品角色各22，auth28、SDK21，plan38字段、health22。新清单/配置沿用只读DATA权限；私有存档不交给AGLocalLab读取。

当前没有等待试跑的实例；旧live-20261018-a已经关闭，session61466不可继续使用。**不要直接启动客户端**：旧DATA仍是37字段/21角色/24auth的已关闭r18绑定，当前启动器会拒绝。用户准备好后才执行：

1. 对照准备19核对当前source hashes、actualstore、SDK归属、客户端关闭及三个端口可独占bind。
2. root用`P/initialization_runner_r12.py live-<全新后缀>`建立限时实例；从READY到主动status核对UUID/manifest，再检查实际HTTP health22。
3. 使用准备但未实际激活过的`P/activate_initialization_r19.py --live-dir <新目录>`；它核验来源/迁移/实际制品和健康，归档旧3文件并CAS安装38字段绑定。必须在实际执行成功与双PS Preview通过后交给用户，不能将其合成测试当作已激活。
4. 集中测试托特该段剧情/档案/首次信赖/可满足第一层关系组，以及邮件收藏、角色关注、外观/背景/BGM、待机唤醒与关闭重开。用户默认正常关闭；若需要保持客户端运行须事先说明。
5. 核对原生请求/回复与真实存档后，再status核验并受控shutdown，确认stopped/exit0/stderr0/bind3。保全修改后的新revision/hash，另建后续准备和启动绑定，再验证完整服务重启恢复；r19激活工具固定首次v4/revision33前置，不能在已有新进度后硬套或清空它们。

H07/G0/G1仍未关闭。本轮未提交推送。以下观察14及实例18保留历史含义。

## 最新观察14：第二批页面与重登成功，服务已受控关闭

用户完成`e371df2b-8116-4179-9163-d9af57f51e57`与`b356462e-d79c-468d-9b7e-351268c6336a`两次试跑，明确确认本次各项跑通、重新启动游戏后设置保留。[观察14](validation/h07/native-observation-14.json)核对两次helper exit0、同一实例/manifest、关键输入与网络规则；两份Player.log均无HTTP404、Lua异常、空引用或超时标记，已知统计上报400各11处仍保留。

五个普通邮件RPC请求/回复完整，30002/30008/30014/30020/30022分别3/6/7/3/3次；语音32044三次、展示14034两次、独立战斗14046五次、看板32016一次。无应用契约拒绝，有两条tcp-io-error运输层记录；无时间戳journal不能证明其准确时刻，不据用户正常试跑将其归零。用户整体确认与具体命令覆盖分开：14106/14108、BGM12026及新的14102本轮没有请求，不能标记这些RPC已获本轮原生覆盖。helper中的业务能力false为阶段声明，不用其否定独立的原生观察。

真实存档v3/revision33，邮件收藏/取消覆盖2项；展示3、战斗4、心链1，关注和BGM覆盖仍为空。服务关闭后另一个离线Python进程重新构造当前账号计划，恢复全部已存设置和邮件汇总，hash保持；私有备份`P/settings-after-native14.json`。完整服务重启后的画面恢复仍待下一轮，不将离线重开当成全部H07验收。

root已对session61466发status，核对UUID/manifest后shutdown：exit0/stderr0、stopped及三个端口释放均通过。`P/initialization-live-handoff-r18.json`更新为关闭并清空session；旧04:01:54到期与实例18不再有效。用户随后明确托特篇章为「约会还是取材？」并继续接入本批，见顶部准备19。

以下实例18和先前材料均是历史记录。

## 当前实例18：2026-10-18用户已准备好，服务与新绑定启用

用户确认好感剧情角色仍是托特，具体篇章尚未明确；随后明确要求现在启动服务。本轮没有修改业务源码，准备18的来源摘要仍匹配。已启用`P/initialization-login-live-20261018-a`：stdio session **61466**，UUID `382d006e-0a74-4228-bfd1-73ecb4aa5b3d`，manifest `fad1a27afd8e6a3310daef8c73a4954dc1b50b01747466ac56bef159b6c861ac`。READY、主动status身份及本机HTTP健康21字段均核对；SDK/网关/游戏仍为127.0.0.1:18183/18184/18185。保守到期时间为**2026-10-18 04:01:54 UTC+8**，过期须重新开实例并更新绑定，不能沿用。

[启动绑定18](validation/h07/live-preparation-18.json)已保全旧3份DATA计划、CAS后安装新37字段计划；模块/制品角色各21、SDK路由21、认证处理器24，配置v3及catalog全部绑定。旧计划归档`P/lab-plan-archive-20261017-r18`。双PS实际Preview通过、原有3条网络规则Verify通过、客户端关闭，见[预检18](validation/h07/preflight-18.json)。root没有启动客户端。当前控制信息为`P/initialization-live-handoff-r18.json`，上次等待状态已另存before-activation备份。

私有activation helper首次实际执行发现隔离导入遗漏及按目录生成的SDK配置路径比较过严；两次均在DATA写入前拒绝。仅修复该私有辅助脚本，明确当前live配置路径并核对与自测相同的内容摘要、逐制品核对实际哈希；随后实际绑定和双PS预检成功。[修正记录](validation/h07/activation-binding-corrections-01.json)。核心来源及505项回归结论未变化。

当前试跑按第二批集中清单执行，先不播放未接入的好感剧情结算12002。用户两次运行正常关闭后返回目录；无需保持客户端启动，除非root另外明确交待。随后核对实际邮件/关注/外观/阅读持久化，再用status UUID+manifest→shutdown→stopped/exit0/stderr0/bind3关闭并重启验证。H07/G0/G1仍不标记完成。以下“未启动”等内容均是2026-10-17历史状态。

## 当前交接：第二批7个RPC完成本地验收，未启动等待测试的实例

本轮按用户要求批量增加30002/30008/30020/30014/30022普通邮件组，以及14106/14108角色关注/取消，共7个请求处理器。处理器总数24，SDK路由21，模块与不可变制品角色各21，plan新增navigation_catalog_sha256后共37字段。[第二批说明与集中清单](h07-navigation-extension-batch.md)列出原始证据、模板邮件和本地投影边界。

私有P与实验DATA均已准备`h07-navigation-catalog-v1.json`、`h07-settings-store-config-v3.json`。三封普通邮件均有实证30009详情，收藏详情仅一封有实证、另两封由其已观测普通详情作类型相同的本地投影；不宣称3封都捕获过收藏详情。两封模板邮件的空wire正文/发件人保持，当前321配置对应模板存在且文本非空，未重写template0。collection取消opt0与独立star_state分开处理。

最终[回归21](validation/h07/python-regression-21.json)505项、502通过/3项符号链接权限跳过，源码前后摘要一致；双PS各455项。回归20的531项包含重复发现的26项旧夹具测试，报告保留，最终使用去重的21。新导航独立12项RPC测试走真实OwnAccountPlan/OwnAccountConnection；包含无状态查询、读信、收藏幂等/取消/上限、关注、所有权/序号拒绝和落盘失败。

实际受控selftest-r通过196初始化、783任务、7新RPC及原有心链/换装/看板/背景/BGM/语音/心跳，正常shutdown、exit0/stderr0、三端口独占bind验证释放。selftest-q业务及关闭均成功，但runner重复列出10项期望事件，事后汇总失败；原报告保留，修正后r通过。另一个离线进程恢复合成v3全部覆盖并确认取消状态和文件不变，见[恢复02](validation/h07/navigation-store-restart-02.json)。完整启动负例和当前源码/制品摘要统一见[准备18](validation/h07/preparation-18.json)。

r18负例最终49/49通过、21源模块未变、各项无READY/exit1/bind3。首次工具格式断言不接受FILE_HASH_MISMATCH的大写/下划线而中断；修正后从首项完整重跑。首次无report或独立stderr，准备文件被重跑覆盖，只在对话工具记录保留，不能称为已归档的失败报告。最终49项报告未改写。

实际实验存档已在服务关闭时从v2原子迁移v3，revision17、旧展示/战斗皮肤、看板、场景、BGM及心链覆盖全部保持；新增favorite_overrides/mail_reads/mail_collection为空。v2备份位于`P/settings-pre-navigation-extension-v3.json`，[迁移01](validation/h07/navigation-store-migration-01.json)只公开哈希与校验布尔值。新DATA制品沿用只读ACL，存档私有ACL未改，见[权限02](validation/h07/navigation-config-acl-02.json)。原seed/content/LoginPlan、SDK缓存与归属不变。

**当前没有可供试跑的实例，不要直接按下文旧步骤启动客户端。** live-q和本轮所有自测均已关闭；旧DATA里的36字段实例绑定仍保留为历史，不能用于当前启动器。用户已要求先不启动/不保留等待实例，下一轮只有其明确准备好后再执行：

1. 确认准备18与当前source hash、存档和SDK归属仍匹配、客户端关闭及三个端口可独占bind。
2. 由root使用私有`P/initialization_runner_r11.py live-<新后缀>`开启受控实例，读取READY并发送status核对UUID/manifest；不能复用旧TTL。
3. 使用私有`P/activate_initialization_r18.py --live-dir <新目录>`绑定37字段计划。该辅助脚本本轮只准备和静态复核，尚未在新live上执行；实际执行需复核真实health、CAS归档的旧3文件与所有新哈希，并在双PS实际Preview通过后才交给用户。
4. 给用户[第二批说明](h07-navigation-extension-batch.md)中的一次集中清单：邮件详情/收藏/取消、关注/取消、心链、独立皮肤/看板/场景/BGM、语音；保留变更，关闭重开核验，再受控重启服务做第三次恢复。需要用户保持客户端运行时必须事先明确说，否则默认正常关闭即可。

额外好感剧情12002仍待用户补具体角色及段落。当前12001是完成历史，缺项才发12002，不是解锁许可；已有成功抓包没有该命令成功对。本轮未用固定成功/任意写进度绕过，亦未实现任务领奖、赠礼、信赖、普通邮件领奖/删除或特殊信件。异常请求后的旧ack重连、统计上报400仍单列。完整H07/G0/G1未关闭。本轮未提交推送。

以下观察13及准备17是前一批执行记录；旧实例信息已失效。

## 最新观察13：设置与心链恢复有效，实例按用户要求关闭

用户完成`c7486298-7727-433f-a498-37d87be93048`与`3ef3a7ef-adfc-4dc2-9c34-6867009b41b2`两次试跑，确认主界面角色设置生效、已读心链不再显示红点。[观察13](validation/h07/native-observation-13.json)核实两次helper均exit0，关键输入与网络规则通过，两份日志HTTP404/Lua/空引用标记均0，HTTP400分别11/12处。journal无run UUID与时间戳，按连接先后与两次完整初始化关联；此映射为推断，报告未伪称逐连接包含UUID。

首个游戏连接无拒绝，14102一次、14034六次、14046四次、32016三次、32108三次均完成对应响应。实际存档v2/revision17，包含3个展示皮肤覆盖、4个战斗覆盖、看板/场景和1项阅读覆盖。BGM未写入、32044无原生请求，不能算已验收。停止后新的离线Python进程打开实际存档，恢复上述字段且存档hash不变；这仍不等于重启完整服务后的原生画面验证。

额外好感剧情在12002 `{story_id}`被`unsupported-client-command`拒绝，随后新10042携旧ack201触发已知prefix拒绝。日志无HTTP404，不能把用户口述的“404”认定为HTTP响应。该请求是剧情进度变更：当前Lua对已有完成项本地同步，对缺项才发12002；12003只有result，参考服务还可能涉及图鉴/插图解锁。现有两个官方成功样本无12002，未以固定成功代替进度保存。

用户明确要求不提前启动或保留等待试跑的实例。live-q已经status核对UUID/manifest后shutdown，exit0/stderr0、stopped事件及三个端口独占bind均通过；r16 handoff标记关闭并清空exec session。**当前没有供客户端试跑的服务；旧16:20到期时间作废。** 下一轮须待用户准备好再创建、绑定新的限时实例。用户随后要求本轮再按功能组多接接口，以便集中测试；正在从现有成功抓包、当前Lua及源项目盘点可批量落地的契约与状态边界。

## 历史准备17：首批导航实现及当时live-q绑定（现已关闭）

用户已完成官方七组导航采样，Run directory 为 `d34f8f5d-c922-4276-a531-428dbe497cdf`。908,091,012字节原始PCAP保留，离线筛选完整网关/游戏流后解码390条业务帧；3个等价游戏流含2个重复采集副本。人工阶段混入的信息/档案/礼物/语音、关系网、独立作战皮肤、特殊场景、邮件收藏、周常领奖、章节下载和光标取消均按实际协议分开记录。不能把phase名字当精确语义，也不能把14035的4条重复wire帧当额外业务回复。[批量证据](validation/h07/navigation-contract-batch-01.json)。

用户已明确本轮先完成H07核心：旧seed已读项与本次成功项的阅读持久化，其余解锁、信赖、赠礼、领奖后续。新增14102→14103、32044→32045、14046→14047、32016→32017，认证清单由13增至17，模块及制品角色仍各20、SDK处理器21。policy只新增一个成功阅读槽位，游戏内入口为**托特，第5个心链文本**；角色名有当前HeroRecordCfg映射，具体篇章标题未可靠恢复，不猜标题。旧快照未覆盖，正式凭据和采样中的额外礼物/奖励未导入。

设置存档v2分别保存展示与战斗皮肤、看板、场景/BGM和阅读。14034保留用户此前选择的展示/战斗联动，14046只写战斗皮肤。不可变配置为P/DATA下`h07-settings-store-config-v2.json`，policy绑定新capture/decoded与旧seed摘要；允许新旧capture不同，但要求确切seed、档案归属、规范槽位。root离线核对目标账号昵称/等级/角色及装备、钥从实例集合一致，目标档案初态与旧seed逐字段相等。五项关键文件在原客户端和副本重新算hash均一致。[policy准备](validation/h07/navigation-policy-preparation-01.json)。

回归19：483项，480通过/3权限跳过，source_unchanged。回归18的失败原件保留，原因是Windows连接拒绝后socket abort未被测试助手兼容；修复仅扩展与reset同类的异常处理，完整拒绝正文断言保留。双PS各426项通过；真实selftest-p通过196初始化、783任务、四新RPC及心跳，受控exit0/stderr0/三端口释放。[跨进程存档恢复](validation/h07/navigation-store-restart-01.json)确认新计划恢复全部六类覆盖且不改seed/存档。实际bootstrap负例最终35项全部未READY且三监听exclusive bind成功；原34项、补充1项及汇总均在私有selftest-p下保留，准备17绑定最终摘要。原r16脚本曾把unowned-scene用例误写为extra-field畸形v2，原报告保留；汇总更正显示名并加入真实未拥有场景补例，未以误标case冒充覆盖。

[准备17](validation/h07/preparation-17.json)、[启动绑定17](validation/h07/live-preparation-17.json)和[预检17](validation/h07/preflight-17.json)已完成。实际存档从v1原子迁移v2，迁移前原件私有备份`P/settings-pre-navigation-r16.json`；revision、来源绑定、旧皮肤/背景/BGM逐项保留，旧皮肤复制到战斗皮肤，新覆盖为空。实际目录历史名字`h07-settings-v1`保留。新DATA配置复制已有只读制品ACL，实验用户只读；存档目录的私有ACL未改。[权限核验](validation/h07/navigation-config-acl-01.json)。SDK缓存与归属、原seed/content/LoginPlan均不变，未启动客户端。

**当时live-q（已关闭，以下信息失效）**：stdio session `53788`，UUID `25814467-c8e2-4614-9f22-44ff4c7b79a1`，manifest `70804d74ba769e4875ef9469d544c45cd40049137538fb9cd451334452d001c3`。三监听127.0.0.1:18183/18184/18185，双PS实际Preview、status身份和三条原有网络规则只读核验通过。`P/initialization-live-handoff-r16.json`曾记录30分钟TTL及**2026-10-17 16:20:21 UTC+8**到期，该绑定现已作废。runner曾为`P/initialization_runner_r10.py`，准备/绑定为`P/renew_initialization_r16.py`，preflight为`P/record_initialization_preflight_r16.py`。旧live-p仍是control不可用/监听已消失/正常退出未证明，准备17如实保留这一状态，没有按PID或进程名结束它。

下一轮用户在有效期内运行同一`InitializationLogin`：进入托特档案读第5个心链文本并查看已读项，试听已拥有角色语音；先改展示皮肤，再用独立入口改作战皮肤；换一个已拥有看板角色、场景和BGM。**第一次保留变更，不恢复原选项**，正常关闭后同命令重新登录，检查阅读和全部改动是否保留。第二次正常关闭，返回两次Run directory、实际修改项及恢复结果；无需保持客户端打开。先不进行赠礼、信赖升级、其他未证实红点、关系网、邮件操作或任务领奖。随后root核对日志/落盘，再status核对UUID+manifest后受控重启服务，给第三次原生恢复验收；不在原生证据前关闭H07。异常RPC后携旧ack的重连缺口及已知统计上报400仍单列，不宣称全游戏功能通过。

本轮未提交推送。以下各节为历史记录，旧实例和旧回归不能当当前绑定。

## 最新状态：观察12，改为官方页面批量采样

用户运行 `21ebaf7d-5235-4f66-ba36-22c7f4be21d3` 已通过启动器，14042得到14043；点击红点心链档案触发14102 unsupported-client-command，随后新游戏认证带旧ack被拒绝。[观察12](validation/h07/native-observation-12.json)记录完整安全摘要：无404/Lua/空引用，未出现14034/32108/12026设置修改请求。客户端已通过只读进程盘点确认关闭。14102属于阅读标记，需要合法性和持久化，尚未用固定成功占位。

按用户减少逐条重启的要求，已准备[一轮官方导航采样](h07-official-navigation-batch.md)：`start-official-sdk-sample.ps1 -Mode Capture -Purpose hall-navigation`，手动Wireshark提前开、正常账号正常登录、七组页面操作，每组回终端Enter标记UTC，`s`跳过、`q`中止。脚本保存私有计划/时间线，原始抓包由用户保存hall-navigation.pcapng；不自动导入数据。双PS纯函数/AST各33项通过，双PS实际Preview和5.1 PrepareOnly通过；[采样准备01](validation/h07/navigation-sampling-preparation-01.json)绑定代码和实际准备结果，实际Capture等待用户。PrepareOnly生成的私有目录`46244c1f-8922-48d7-945f-d44fd9087692`是空准备样本，不能误当用户正式采集run。

[既有证据盘点01](validation/h07/role-page-existing-evidence-01.json)核对旧启动236帧及自有大厅224帧，角色档案/心链、好感查询和语音门槛目标命令均无覆盖；密码抓包尚无这些业务命令计数，不将SDK HTTPS不可见混同为游戏TCP命令不存在。当前Lua/源服务已按页面成组研究，后续结合成功响应/推送/已读状态差异集中实现，再做一轮本地验收。完整H07仍未通过。

[当前契约清单01](validation/h07/role-page-contract-inventory-01.json)绑定24组静态请求契约和完整bundle补提ArchiveAction证据。71108/71114均已找到实际SendWithLoadingNew调用；早先106份trace子集未命中不能当不存在。14102/14104/71114为已读状态路径，71108还处理reward_list；14100送礼涉及消耗。尚未实现这批新请求，也未用固定成功绕过；等待官方七组导航Capture后一次补齐明确的数据/已读契约。采样主脚本及新增33项验证源码已变，未来全源码回归须重新记录，不能拿权限修复02的全源码摘要声称当前全仓库未变；Python服务模块未在本轮改动。

live-p控制stdio54198现已不可用，controller完成报告与journal stopped事件缺失，三个端口独占bind均确认无监听；原因尚未确定，不能声称正常关闭。r15 handoff已标记`control_session_unavailable_listeners_absent_clean_exit_unproven`并清除旧exec_session_id，旧14:54有效期不能当作仍在线。此次没有按PID/名字结束进程。官方采样独立于本地服务，收到新样本后再以当前代码和存档准备新实例。

## 最新状态：观察11与必要设置持久化

最新启动失败 `e7f0f7b1-6b7a-4c2d-9c34-55dcd3220f48` 仍在 static_bindings，未启动游戏。[失败02](validation/h07/launcher-failure-02.json)更正第一次诊断：共享检查在存档目录之前无条件读取私有 QA 母本，前次修复只隔离了目录探测，遗漏母本读取。现在共享检查仅读 data 副本，母本 hash 由 parent-only Assert-TaskMixPrivateMaster 保留校验，所有 ACL 保持原样。后续权限修复02回执须证明完整共享预检在私有 QA 文件I/O被拒绝时仍通过；不能沿用修复01的408项结果宣称此遗漏已覆盖。

[权限修复02](validation/h07/launcher-permission-fix-02.json)已记录双PS各409项通过及两个实际Preview，完整child预检在拒绝整个私有QA文件I/O的fixture下通过。随后live-o已status核对UUID/manifest并shutdown，exit0/stderr0/三端口释放通过。为保留完整30分钟试跑窗口续开同Python模块及存档的live-p，后续以准备16、预检16及私有handoff-r15为准；r14停止有效，不能继续用其exec session。原生启动与必要设置验收仍待用户实际试跑。

live-p 已启动并刷新DATA绑定：[准备16](validation/h07/preparation-16.json)、[预检16](validation/h07/preflight-16.json)。当前stdio54198，UUID `b6b87cdc-e398-46ea-84b5-1c89689d86ce`，manifest `efadfdd83124763ba1807351732e078cb4dc4fa55ad03346593aabea715ed6eb`，有效至2026-10-17 14:54（UTC+8）。r15 handoff记录完整摘要及保守有效期；r14已标记正常关闭并清除旧exec session。双PS实际Preview、三条既有网络规则和客户端关闭核验均通过，SDK缓存/存档ACL保持不变。用户仍用原InitializationLogin命令进行角色信息和两轮设置恢复测试。

用户随后运行 `d5a1f3ad-8f50-4fe8-8939-5f87df8af016` 在 `static_bindings` 阶段 PermissionDenied，尚未启动客户端；详见[启动失败01](validation/h07/launcher-failure-01.json)。原因是隔离 helper 执行了服务侧私有存档目录检查。已将目录访问限定到服务账户的 parent；child 仍验证不可变配置与来源摘要，并检查实时服务身份。存档权限、SDK缓存及Python业务源码未改。live-o 的 UUID/manifest 仍经 status 确认正常，双PS实际Preview通过，后续修复回执需覆盖两个child检查点和parent实际检查。

[权限修复验收01](validation/h07/launcher-permission-fix-01.json)已完成：PS5/7各408项通过，包括9项新增边界及真实调用点AST检查；双PS实际Preview通过，配置绑定与服务健康正常。源码相比回归17只变化启动器与其PowerShell验证文件，20个运行模块未变，沿用准确匹配的Python回归、selftest-o及27项启动负例。live-o和14:37有效期沿用，不因启动器修复延长。私有handoff-r14已绑定修复回执及新源码摘要。用户可原命令继续两轮设置验证，不需额外系统操作。

`6044dd44-122a-49e6-a5bb-9e73e5bda7a9` 已正常收尾。用户确认服务重启后等级、角色及大厅外观一致，点击角色并停留60秒；打开角色信息触发14042拒绝。随后同网关10038重试成功，但新游戏10042携带旧ack204，被首帧契约拒绝。见[观察11](validation/h07/native-observation-11.json)。未修改快照的服务重启门槛通过，可变设置恢复和异常重连尚不能据此通过。live-m已核对生命周期并正常关闭。

已补14042/14043的拥有角色只读响应，并实现独立设置存档：背景32108→32009、BGM12026→12029、皮肤14034→14009。用户选择展示与战斗皮肤联动保存；原seed保持不变。新增20th模块/制品角色，存档打开、来源与所有权校验在监听前执行；单写者和原子写入成功后才确认请求。[详细说明](h07-settings-persistence.md)。回归17为466项/463通过/3权限跳过，双PS各399项；selftest-o已通过。首轮回归16的mock遗漏及selftest-m事件断言遗漏已修正，selftest-n复用前轮测试存档导致预期差异，已改每轮独立存档；失败记录保留，不作验收证据。

当前交接以本节及后续准备15/预检15为准，下面的r13实例与“尚未实现持久化”描述属于历史记录。下一轮要求原生验证角色信息页、改变已拥有设置后关闭重开；再由代理受控重启服务做最终设置恢复。异常断线后携旧ack的认证还需独立会话关联设计，不应放松首帧检查。完整H07/G0/G1仍未通过。

27项实际bootstrap负例全部拒绝且无监听，详见[准备15](validation/h07/preparation-15.json)。live-n因启动控制管道收到EOF而自动正常关闭（exit0/stderr0/端口释放），未更新客户端绑定。已改为保留交互控制的live-o：stdio62255，UUID `c779fc3d-495a-4ea4-aed6-e5d6ab33fb95`，manifest `346c7226ff0668c6e3bd02e50139e2803af3cd96ac2ad9d2e1a840e116931642`；DATA绑定已切到live-o。控制命令使用该会话，先status核对UUID/manifest，再shutdown；禁止只凭PID关闭。使用QA runner r9，每次selftest独立存档；live固定使用私有master配置。有效期与预检回执见私有handoff-r14。

## 最新状态：观察10通过触摸及关闭后重登协议复核

两次run `d79b5420-4850-475c-b30b-c879bba9fdcf`、`69aca3fb-8689-4b62-a159-a6554281624d`均helper退出0；见[观察10](validation/h07/native-observation-10.json)。4次32054均回复32055，32次游戏心跳，2轮认证/初始化；游戏拒绝及超时0，两个Player.log均无404和Lua/空引用异常。用户已完成触摸、三分钟待机唤醒和关客户端重登；未诱发断线，同socket10038重试只有合成证据。各11个统计400、各一个gateway tcp-io-error/read仍保留，缺少OS错误及精确事件时间，不能直接判正常关闭。

live-l已status核对UUID/manifest后shutdown，exit0/stderr0/三端口释放通过。为下一项服务重启原生验收，使用相同源码、运行时及账号快照创建live-m/r13：[准备14](validation/h07/preparation-14.json)、[预检14](validation/h07/preflight-14.json)。stdio86426，UUID `bef6d57e-0d3c-4180-a952-e5c3fd938a40`，manifest `65f60ca3cd062a105451032df10298b3dd4d0c096ebca2cea5797411b138c9ef`，有效期与恢复操作记录于私有`initialization-live-handoff-r13.json`。DATA绑定已更新，双PS预览及既有规则通过；未启动客户端，未改SDK缓存或快照。下一次用户登录应确认身份、等级、角色、初始大厅外观与前两次一致，点击角色、观察60秒后正常关闭。

H07必要可变设置持久化尚未实现：14034/32108/12026连接内行为不能算磁盘写回；32132是通知，不未经静态语义核验用作设置变更。后续需独立、单写者、原子更新的版本化设置存档，绑定本地session与来源快照，新增明确可变存储契约；保持seed/LoginPlan不可变。先核实14009皮肤与32009背景覆盖语义；BGM初始化恢复路径待查。不能仅靠未修改快照跨重启读取就关闭这一项。完整H07/G0/G1未通过。

用户提出的ida-re-mcp已只读评估：[适用性](ida-re-mcp-assessment.md)。可能适合后续SDK原生/IL2CPP取证，要求授权IDA9.3+、Hex-Rays及独立Python3.13环境；当前未安装、未启动、未配置MCP，不阻塞H07。

## 实例续开：live-l / r12

用户错过上次有效期后请求重新启动。live-k已核实controller报告及末尾stopped事件，正常退出0、stderr0、三监听释放；r11已标记关闭。代码与回归15来源哈希一致，沿用原验收结果，新[准备13](validation/h07/preparation-13.json)、[预检13](validation/h07/preflight-13.json)完成。当前live-l：stdio10432，UUID `c897c609-d514-4958-b5ae-431f5312f6f5`，manifest `9ed404ac3fbe15566d6555e7911a60cea31a8f95ad42cf6c65a8a594da7f558e`。DATA绑定已刷新；有效期见私有`initialization-live-handoff-r12.json`。双PowerShell Preview及三条既有规则核验通过，客户端关闭；未启动客户端，未修改快照或SDK缓存。沿用下述待机/触摸/重登试跑步骤。

## 最新状态：观察09定位触摸RPC与同连接重登

最新两次为`initialization-login-7e0b9e30-f002-48e4-b5ba-2f8d8d6aad82`及`initialization-login-695a7927-0aee-4224-b3b0-b911fdc174dd`，均helper退出0、绑定live-j。[观察09](validation/h07/native-observation-09.json)确认两次均0个404及Lua/空引用异常，各11处400。SDK公告/配置/协议更新/年龄提示/Mix公告均200，38016已处理；剩余400为统计上报，未默认成功。用户确认第二次所有角色模型可见，但待机激活掉线。两次游戏断连实际均由32054 unsupported引起，无读写超时；首轮之后同gateway重发10038也被拒绝。live-j已受控shutdown，exit0/stderr0及三个独占bind通过；r10私有handoff标记关闭。

新修复为32054空请求→32055 result0，严格RPC序号/ack和编码后提交；仅连接内触摸计数，不实现源项目每日/累计持久化与任务广播。gateway_issued允许有界10038重登：marker8/index0、合法现有ack，用新H06连接完整重验凭据/签发新票据，10039延续本流server_index；不重置序号或复用已消费票据。测试包含17次心跳后ack17→10039 SI18、新旧票据重放拒绝、坏凭据及上限；实际客户端同socket续号仍待验证。

全量回归[15](validation/h07/python-regression-15.json)：447项，446通过/1权限跳过，sources_unchanged。PowerShell5.1/7各385项；实际selftest-l验证196通知、783任务记录、32055及其后心跳。新绑定准备/原生试跑结果以本文件后续记录为准；当前H07完整验收、修改持久化和服务重启重登仍未通过。本轮未提交推送。

第三批[准备12](validation/h07/preparation-12.json)与[预检12](validation/h07/preflight-12.json)完成；20项实际bootstrap负例全部拒绝，双PowerShell Preview及原有三条防火墙规则只读核验通过。live-k已启动，stdio session41896，UUID `3a6cca21-04f0-4595-aac8-c81b483591e3`，manifest `334af39e8f6d5eae05e8d6dc5ceacfe00b4b0d45b46968c7efbdb783b2d797ef`；私有`initialization-live-handoff-r11.json`记录有效期1800秒和恢复步骤。DATA绑定已刷新，未修改SDK缓存/所有权/账号快照。下一轮要求大厅点击角色、至少待机3分钟后激活，正常关闭后同命令再启动验证退出重登；若客户端掉回标题，可点击一次登录并记录结果。测试结束正常关闭，不要求保持客户端运行。完整H07仍未通过。

## 最新状态：观察08仍有剩余项，已完成第二批修复

最新run为`initialization-login-39380b48-eaf1-4164-b220-0338ca5c6d70`，helper退出0；用户确认大厅、列表及查看过的多个模型正常。[观察08](validation/h07/native-observation-08.json)确认0个Lua/空引用异常、1处404、13处400。两项Mix公开查询200，两项SDK查询400；另有agreementupdate404、11次已分类上报400。38016原生marker7/index0/ack206/body22被拒绝；网关为read I/O error而非超时。已status核对live-i UUID/manifest后正常shutdown，exit0/stderr0/独占bind三端口通过，r9handoff已标记关闭。

第二批修复：公开agreement响应来自正常样本第946行；gamecfg与SDKnotice新增明确有界GET/POST正文兼容（Mixnotice仍GET）；38016按当前schema和index0 Push接受有界停留时间列表后丢弃，无回复、无保存/上报。旧服务相关方法、GM邮件/角色聊天持久化及其建表缺口已[记录](h07-residual-request-audit.md)，没有迁入GM功能或原作者存档。三项未知SDK上报仍不默认成功。

最终本地回归14：441项，440通过、1权限跳过，sources_unchanged=true；双PowerShell各383项。selftest-k包含7项公开HTTP正例、3项负例、38016之后心跳无多余回复和原有196条初始化。启动准入与新实例以准备11、预检11及私有`initialization-live-handoff-r10.json`为准；不要用旧r9/10预检绑定。新实例使用同一v5账号数据，19模块/19制品角色/21SDK处理器/11游戏处理器。

下一次用户用InitializationLogin正常进入大厅、查看列表/模型、停留60秒、正常退出，随后同命令重开一次并停留30秒后关闭，返回两个run。仅验收同实例重登及剩余请求；之后再受控重启服务做同构建重登。快照文件可重新加载，但目前背景/BGM/皮肤选择只在连接内，修改写回未实现；不能宣布H07全要求完成。需继续落实必要设置持久化，不借旧GM数据库绕过该缺口。

## 上轮：第一批公开查询补丁

2026-10-17后续核对三份已有PCAP及目标账号正常Player.log，补齐四个公开SDK查询；未知三项上报不默认成功。[剩余请求核对及历史错误统计修正](h07-residual-request-audit.md)。旧报告的“网关超时”应解读为未分类的传输失败；23次HTTP拒绝包含7次与空连接探活吻合的早期连接。新增固定路径分类和读超时/写超时/分帧/EOF/I/O分类，不改变现有超时限额。

最终回归为[python-regression-13](validation/h07/python-regression-13.json)：433项，432通过、1权限跳过，sources_unchanged=true；PowerShell5.1/7各381通过。selftest-j完整196条大厅初始化、四项公开查询TLS正例、三项请求负例、原有资源/认证/RPC/关闭均通过；18项实际bootstrap负例均拒绝且三个监听未开放。[归档](validation/h07/residual-request-audit-01.json)。较早regression-12/selftest-i未包含允许空正文GET携带Content-Length:0和Content-Type的最终兼容调整，应取13/j。

新版19模块/19制品角色/18个SDK处理器。自有账号v5数据与本地身份未改。旧live-h已关闭；新live-i由`initialization_runner_r8.py live-20261017-i`创建，绑定准备10，启动预检10；动态实例、exec session及到期时间以私有`initialization-live-handoff-r9.json`为准。入口仍为InitializationLogin，禁止运行旧manifest。下一次原生进入大厅、打开角色列表、停留60秒后正常关闭，回传新run；不要求保持客户端打开。该次用于核对四公开查询和剩余三项上报，不能以本地合成测试认定404已清零。必要持久化与重登验收仍待完成。本轮未提交推送。

## 上轮状态：原生大厅可见，live-h已关闭

2026-10-17续作已恢复每日/七日两笔签到，生成私有`own-account-snapshot-v2.json`；7项更新，pending/unresolved为0。新增账号provider，使用196条绑定初始化消息，原账号历史时间保留，运行时重新生成10503/10201时钟，登录仍为本地身份。v4最小种子不覆盖。详情见[账号快照文档](h07-own-account-snapshot.md)。

运行制品为`h07-content-config-v5.json`、`local-hall-seed-v5.json`、`h07-login-plan-v5.json`，主目录仍为`qa/h05/local-token-login-20261014-a`；DATA副本同名同哈希，AGLocalLab只读，其他仅AnnaC/SYSTEM/Administrators。ACL证据见`validation/h07/own-account-artifact-acl-01.json`。三份数据不进入Git；正式凭据不进入本地服务。

本地验收：Python417项中416通过/1权限跳过，双PowerShell各381项；受控selftest完整验证196条消息和783条任务记录，以及背景/BGM/皮肤/看板、本地房间、心跳、正常关闭。报告`python-regression-11.json`及`preparation-09.json`。首次负例检查的wrong-provider用例误改了本来即为snapshot的首条消息，正常被接受；已改为明确针对10503时钟provider，最终结果取`negative-admission-r2/report.json`。旧失败材料保留，不算最终通过证据。

启动入口仍为`tools/lab/start-client-initialization-login.ps1 -Mode InitializationLogin`，已经绑定v5、19模块和19制品角色。实际live-h／r8实例与有效期以私有`initialization-live-handoff-r8.json`为准；公开预检为`validation/h07/preflight-09.json`。实例有1800秒寿命，过期须先核实其生命周期记录，再按`initialization_runner_r8.py`创建新实例和刷新DATA绑定；不能沿用过期manifest。关闭仍需status核对UUID+manifest，再shutdown并核验exit0/stderr0/三个独占bind成功。

本次run为initialization-login-be098279-3afc-4e5a-922d-f660c5faab7c，用户确认大厅及角色可见，角色列表头像正常，全部角色模型未测试。[观察07](validation/h07/native-observation-07.json)核实196条初始化、0个LuaException/NullReferenceException、0个游戏连接业务拒绝；仍有4处HTTP/1.1 404标记、23次HTTP请求拒绝和1次网关超时，不宣称全功能无错。helper退出0；live-h经status核对UUID+manifest后shutdown，退出0、stderr0、独占bind三端口成功。旧绑定不得重跑。下一步先归类HTTP剩余项，再准备重登和必要持久化验收；当前选择仍只在连接内有效。H07可见门槛通过，完整H07要求及G0/G1未通过；本轮未提交推送。

以下为历史取证记录，关于未接入运行时和旧绑定失效的描述仅指v1/v4阶段。

用户已明确改变数据路线：希望用自己已有正式账号的角色、等级等业务数据作为本地存档，并选择为目标账号重新采集正常登录至大厅的记录。原作者存档不作为导入源，旧password-login使用过新注册账号，旧两份PCAP均未选用。原最小种子保留为独立历史基线。[新路线和用户执行步骤](h07-own-account-snapshot.md)。

最新运行initialization-login-d7653753-a5fa-48ad-bc4b-74a7838b5e58：[观察06](validation/h07/native-observation-06.json)。12项v4初始化后旧MainHomeView nil消失，14034被接受；32132触发poster-selection-not-supported，正文值尚未取证。Player.log LF5809有ActivityNewbieTools nil。用户听到角色放置语音，仍黑屏；不要把此前已消失的MainHome错误继续当作当前阻塞，也不要将新异常与拒绝的因果关系当成已知。

实例40cbe5ee-8524-4978-82ee-5eef1249b2fb（live-g／r7／stdio70387）已status核对UUID和manifest后shutdown，退出0、空stderr、三个端口释放。私有handoff-r7已标记关闭，DATA中的旧InitializationLogin绑定不可继续运行。原生运行绑定准备07与回归07；随后仅修改官方采样脚本，不能宣称旧全量回归覆盖新的采样器。

start-official-sdk-sample.ps1新增Purpose own-account-hall，允许用户在原官方客户端切到目标账号并停大厅。新运行私有目录保存capture.json、Player.log及同哈希sampler-source.ps1；抓包由用户在Wireshark手动开始和停止，过滤器留空。PowerShell5.1／7 Preview及PrepareOnly均已通过，未由代理启动客户端或抓包。[采样准备](validation/h07/own-account-capture-preparation-01.json)。Wireshark位于E:\Program Files\Wireshark。

已收到目标账号新Run directory f258619e-b9ea-4e55-932a-3961f2353028，用户确认已进入大厅、领取每日弹窗奖励后关闭。PCAP位于Documents/own-account-hall.pcapng，同哈希副本已放入该私有目录。先校验日志、PCAPNG、版本、来源哈希和采集完整性，再实现私有快照提取及独立provider／LoginPlan；当前没有承诺或实现完整存档导入。既有analyzer输出元数据、TLS不解密，startup-only extractor不能自动接受新purpose。需要新的明确输入契约，不能绕过旧校验。业务状态与本地SDK身份分开，官方token／密码／签名不作本地认证，标识映射和缺失数据显式记录，原始数据不进Git。

收到数据后结合当前静态调用链批量核实ActivityNewbieTools及32132，再组合验收和试跑。可见大厅、H07、重登及G0/G1均未通过。本轮未提交推送。

## 本轮离线恢复结果（2026-10-17）

已经生成私有`own-account-snapshot-v1.json`，位置为上述官方采样run内；输入PCAP SHA b7c9aef770d30634352d2fd40ef7f139377b90fdbeca36c48da1ce6cee8ef3da。来源报告`validation/h07/own-account-source-and-references-01.json`，快照报告`validation/h07/own-account-snapshot-01.json`。195业务通知+10201，57角色/1134刻印/1104钥从/145材料项/33货币项；引用闭合。三条完全相同双向game流去重成一条，业务212帧解码，认证/心跳正文跳过。

用户实际领了奖励。Reducer按17023覆盖余额而非累加，53003按ID局部覆盖，34025 result0置月卡已签；共5次已应用。11010/11011两事务成功但日期状态未应用，候选partial_not_final，不能直接激活。原始业务typed records私有保全，未导入runtime，未创建listener。

Root独立审计TimeMgr发现此前verify_timestamp=now错误。真实10503/10201锚316800；TimeMgr p9 SetServerTime将_AnchorDelta设verify_timestamp-345600；p17 STimeDescS减去该偏移；p49是GetTodayFreshTime（当前刷新点），p48是GetNextFreshTime，p50才是GetToday并格式!%d。前序agent口头总结有prototype名字混淆，以root读取trace为准。静态原件位于qa/h07/current-assets-20261017-v-time，另GameSetting来自current-assets-20261016-b，refresh_time1.value=[[5,0,0]]。下一步可结合10201服务器时间和捕获时间差恢复两次签到；不可把抓包本机墙钟直接当服务器时钟。0皮肤归一为hero_id已由HeroTools p74确认，显式unlocked_skin无需含默认ID。

时钟源修复覆盖h06_session10043及h07_initialization10503/10201/10051；两个运行器的对应自检同步修正。旧manifest未刷新，保持不可试跑。新的账号provider、数据迁入隔离存档、phase绑定和真实可见大厅验收仍待做。工作树大量未提交文件为既有工作，禁止重置/删除；本轮不提交推送。

全量回归09：392项，391通过/1符号链接权限跳过，sources_unchanged=true，失败/错误0。回归08保留了旧auth断言失败记录，root已将test_h06_local_authentication实际10043断言改316800后重跑通过。快照v1文件1,585,157字节，新文件ACL复核仍仅当前用户/SYSTEM/Administrators的继承FullControl。未运行新的双PowerShell预检或刷新原生实例，因此不要用回归成功替代新账号provider或真实大厅验收。
