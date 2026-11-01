# 10月31日 SDK 与生产链交接

> 2026-11-01 更正：用户已确认当前版本没有手动营业功能。此前把客户端残留的 RestaurantManual/58120 分支当成现有业务是错误判断；该项已从待对接、缺证和采集计划彻底撤除，禁止据历史代码制造此功能。最新现场见 [11月1日交接](handoff-20261101-canteen-sampling.md)。

实际仓库 D:/ag-local。先读 [实现与边界](h08-sdk-producers-20261031.md)、[证据82](validation/h08/sdk-producers-82.json)、[剩余资料与用户操作](offline-gap-plan-20261031-sdk-producers.md)。本轮未新增官服采样，旧证据81及原始材料冻结。经济调度仍以Luna max执行明确任务，关键联调用Terra high；Computer Use是6.1 Terra，SDK有界流程xhigh，跨业务集中复核max。用户负责演出/战斗通关。

## 当前状态

- 146模块 / 197认证处理器 / 24 SDK路由；22个artifact roles不扩展，原196条初始化provider / 198个启动包保留。
- 正式存档 **r619 / 515条事务**，SHA `60cee8b7c9fde8076b2ced9b99c941d308e8f3a5a82ea9e241f32d0c4a14fdc9`。原512条逐条保留，本轮只增加两笔家具旋转/恢复和一笔四位置委托领取；未回滚早樱、头像、培养或本轮所得。
- profile SHA `3dd37142278c5ce658c83263e2441b00f77d2549730e16c7651d8d6617a7cb72`；approved manifest SHA `3c43d6da723b276eacfc8f30ba4a3ef50a55b5208741f9b53f1c3fa6b4dc138d`；role rules SHA `8869a639684235ad59d9b69b84bc5974702fd61eb77c952f67bda6497900d56c`。
- settings config SHA `e7ed394b614e1379ccd7ff81a2f920f0febe4f840fb140451e3dd1c27dc1b158`，client template为v37。导航仍d214b69b…的v5-backhome内容，Lab副本仍叫v4-supplies；不能按文件名回退内容。
- 桌面开发与打包外置runtime及latest-package摘要已同步，EXE/ASAR未重建。入口仍 `Start-Masurca-Regulus.bat`。
- 最后客户端 `5e8a4b0a-17b9-4aa9-b964-578eadbd3ec9` 已正常退出；服务 `18691086-f3d6-49c2-b8e0-6c57e5d076e7` 已正常停止、exit0、stderr0、无强制终止，listener独占绑定复查通过。旧未保存Wireshark窗口未动。

## 本轮实际验收

家具：GET STS→真实签名PUT→JPEG落盘→58010提交，恢复原方向再保存；两张400×225图片与冷启动均核验。SDK原稿POST误记已勘误，失败预览已放弃，绝非伪造回调。图片位于正式存档的 `.sdk-images-v1` 附属目录；只收本地短期凭据，不保存官服密钥到代码。对象数64/总64MiB是明确资源边界，未来调整保留策略需单独做路径/原子性验证。

餐厅：点击右侧「委托任务」自动结清四个已到期任务，四条17023再58019，实际请求约181ms；不要把左侧历史16000柜台当成本轮领取入口。花币4187→4214，11类库存增量见native audit。cold重开不再弹奖，formal字节完全不变；UI前三项待派遣可见、第四只有边缘，root独立重放确认四项均idle。仓库可见四项数量、早樱Lv7 140/200、头像及家具保留。

舞台：首关101、当前1084/默认外观、确定性type1评分、pending冷续接、三积分任务及正常手动领取已接。正式副本4141分/两任务领奖/重复幂等/再冷启通过；官服既有冷数据也佐证未赢但达4083分时前两任务完成。原生只查看训练室1-1准备页和三项门槛，**没有开始演出、没有在正式档写入舞台分数或领取舞台奖励**。这部分由用户手测，操作在后续计划文档。

完整回归2161项0失败/错误、4项Windows符号链接权限跳过；初始化PowerShell5.1/7各1048项，桌面启动两版通过。冻结142模块重放与新146模块的r618/514副本，provider/wire/富详情和存档字节等价。最终机器报告在 `qa/h08-sdk-producers-20261031/final-stage/`，原生分别在 `sdk-native/` 与 `producer-native/`，最终快照在 `final-snapshot/`。

## 下一轮

1. 用户本地完成训练室「关卡挑战」1-1演出，保持预设和默认外观，不赠花/礼花，应援0或1次；看分数、达标手动领奖、重登保留。此前黑区Ω怨念30双队完整通关/结算仍待用户验证，与本次及官服44026补采分开。
2. 不直接重跑本轮任何独占writer。先备份当前r619/515和图片附属目录，再继续开发；源码/规则变更后按既有manifest/profile/runtime链重新绑定。
3. 新委托派遣体力扣除时机/分摊、自动营业收入/库存/体力、手动订单和舞台第2/3关效果仍缺完整合同。详见最小辨识采样计划；不要据TaskCfg.cost=120资格门槛猜扣除量，也不要据静态16000反复发钱。领取同ID保时长的idle重置、本地舞风与最大分策略均已明确标注兼容策略。
4. 原生自动启动若遇工具裁剪环境，已证做法是启动进程级COMPUTERNAME取 `[Environment]::MachineName`、PSModulePath取Windows PowerShell5.1目录，再运行同一start-desktop.ps1。不是跳过身份/证书校验，不改全局系统环境，也不通过CUA的Run/终端UI启动。
5. 其余既有缺口仍沿用上一轮清单；1066档案缺失不造档案，普通重复/Ω、PLUS/誓约及自然资格仍按已证门槛。原始Player.log含临时密钥，只在原位脱敏分析，不复制明文到文档或聊天。

未提交Git变更。继承工作树有大量历史修改，不reset/clean，不以HEAD覆盖现行已验收源码；后续若要提交，先看真实最近提交格式。
