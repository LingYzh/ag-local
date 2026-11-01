# 下一批业务采样：上游证据与移植边界（2026-10-20）

## 结论与基线

上游远端 HEAD / main 仍指向 [b5cdab1477dca8731ef09864f3f22dd9349fa82e](https://github.com/Mint-ARK/Alpha-Persei-Cluster/commit/b5cdab1477dca8731ef09864f3f22dd9349fa82e)；v5.0.1 仍为 [041738120e53eed7228c7500e6be4c94060e8325](https://github.com/Mint-ARK/Alpha-Persei-Cluster/tree/041738120e53eed7228c7500e6be4c94060e8325)。本轮 git ls-remote 再次确认这些 refs。已核对的 [v5.0.1...main 比较](https://github.com/Mint-ARK/Alpha-Persei-Cluster/compare/041738120e53eed7228c7500e6be4c94060e8325...b5cdab1477dca8731ef09864f3f22dd9349fa82e)只列出 README 文件；最新 main 没有比 v5.0.1 新增业务源码或配置。

本次只读固定 commit 的 raw 源码到忽略目录 qa/upstream-followup-next-20261020/，没有执行下载源码、启动游戏/服务或读取正式账号数据。源码 URL、字节数和 SHA-256 清单在 [manifest.json](../../qa/upstream-followup-next-20261020/manifest.json)。本地 schema 是 app307-resource321-static，SHA-256 为 917010C2BC0CF4E4BFB21DFDF66C77128CFF61D9A47C848A30F0A1C1D4A842B0。

现有三份相关解码记录只看到 34031 状态帧，各一条；没有 34030/34032/34034 请求、没有 30004/30006 邮件领取/删除请求，也没有 14014/14030/14036/46016/46018 成功请求对。对应样本：role-detail SHA-256 a1ffcebe46e67409ec606e6fb775717d1e4dfbf1671616ddd75ada50593de0ac、navigation SHA-256 8cbef2a58f20fe9044f52035165bb53fdb3183721937d6fa2bd9373f7e9bc169；计数和范围记录见 [capture-gap-inventory-r26.md](../../qa/h07/capture-gap-inventory-r26.md)。因此下面是采样优先级与上游代码行为，不能把上游回包当成当前 321 的成功样本。

## 适合合并采样的业务

| 组 | 当前 schema / 上游路径 | 本轮采样能闭合什么 | 采样时要留下的证据 |
|---|---|---|---|
| 角色与权钥普通养成 | 321 已有 14014→14015（角色经验）、14030→14031（技能）、14036→14037（角色突破）、46016→46017（权钥经验）、46018→46019（权钥突破）消息。上游对应实现见 [operations.py 1389–1467、2844–2973](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/operations.py#L1389-L1467) 与 [hero_service.py 533–665、829–1062](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/hero_service.py#L533-L1062)。 | 每种普通动作一次，使用已有、普通且低数量的材料；验证配置成本、角色/权钥经验或突破状态、资源差量和成功后任务进度。 | 动作前后保留目标行的 14009、相关 15009/17009 资产状态和 28007 任务行；按原始顺序记录 17023、操作 ACK、14007 刷新。 |
| 通行证已完成任务 + 免费单档领取 | 321 有 34030→34031、34032{id,is_pay}→34033；34034 是一键领取，34036 是购买等级。上游单领在 [operations.py 2641–2728](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/operations.py#L2641-L2728)。 | 先查询当期状态，再只领取一个已完成的免费档；确认当前赛季 ID、实际奖励、receive_info 持久化及资产变更。 | 保留查询 34031、单领请求/34033、其资产帧与任务前后行；以查询返回的真实赛季和已完成档为准，不从上游静态奖励表替代当前客户端数据。 |
| 单封普通邮件附件 + 任务前后 | 321 有 30004{id}→30005；id>0 表示单封，id=0 会领取所有待领邮件。上游领取实现见 [operations.py 2418–2466](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/operations.py#L2418-L2466) 与 [mail_service.py 290–360](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/mail_service.py#L290-L360)。 | 一封单独、普通材料或普通货币附件足以验证领取顺序、库存与邮件状态变更；不需抽卡、战斗、付费或稀有物品。 | 保留领取前邮件行、30004/30005、17023 及任务前后状态。上游对 ID 22/23/35 另有活跃点事件分支；本轮不为采样制造此类邮件，普通附件不能假定会推进任务。 |

### 通行证的跨期边界

上游 res_version_manager.py 的 Theme 44 配置 battlepass_list_id=20033、battlepass_season=33；同一 commit 的 battlepass_cfg.json 中 list 20033 指向 type 33，70 条 entries 都带 type=33。因此 [PassportClaimBonusOp](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/operations.py#L2659-L2728) 的 entry.get("type", 32) fallback 对这组明确填了 type 的 20033 条目不会触发。当前绑定 seed 的 battlepass_list_id=20033 已由主代理核验，但当前客户端通行证配置尚未从本地资产提取；不可把上游 battlepass_cfg.json 当作客户端事实。

已确认的跨期风险在入口校验和状态对齐：单档领取按全局 entries[id] 查奖励，没有把所请求 ID 限制到当前 battlepass_list_id；[get_or_create_battlepass](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/account_db.py#L3070-L3097) 仅在无行时插入当前 list id，不迁移已有行；[gen_payload(34031)](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/generator.py#L1014-L1044) 回当前版本预期 list id，却从 DB 取 pay_level 与 receive_info。所以采样必须先拿当前 34031 的 list ID 和 receive info，再使用客户端确认当期的已达成免费档。跳过 34034，避免批量领取免费/付费轨；跳过 34036，它会按每级 150 个 ID 1 资源购买等级（见 [operations.py](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/operations.py#L2800-L2827)）。

### 邮件与任务联动的已知边界

上游 MailReceiveOp 声明在事务中预编码回执，成功返回顺序为资产刷新、角色/场景附加刷新（若有）、最后 30005 ACK。MailService.claim_mail_attachments 先批量调用 InventoryService.grant_items(..., source="mail")，再把被领邮件标记为 attach_flag=2/read_flag=2。普通奖励的本轮样本应避免英雄、皮肤、装备和场景，因为这些会额外触发 14007 或 32009。

邮件删除（30006）不放进本轮：上游 delete_mails(id>0) 只按 mail ID 查行，没有拒绝 attach_flag=1 的检查，单封删除可能直接移除未领取附件；见 [MailDeleteOp](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/operations.py#L2392-L2416) 与 [MailService.delete_mails](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/mail_service.py#L370-L389)。

任务侦听器订阅 HERO_UPGRADE、ACTIVITY_POINT_GAIN 等事件，但没有邮件领取专属事件。养成的经验、技能、突破和钥从操作都能触发 HERO_UPGRADE，侦听器将其投影到 condition 8；邮件发 ID 22/23/35 时，InventoryService 会发 ACTIVITY_POINT_GAIN，对应 condition 300/2021。普通材料没有这个分支。具体代码见 [hero_service.py](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/hero_service.py#L533-L665)、[inventory_service.py](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/inventory_service.py#L325-L435) 与 [task_listener.py](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/task_listener.py#L343-L350)。采样需读出任务前后行；不要假定当前 321 事件映射等同于上游。

## 不可照搬的实现细节

- 14030 技能服务会把未知 skill_id 追加为新技能，且不限制请求 num；等级虽封顶 35，但回包成功后客户端本地按请求 num 增加。当前 321 需按角色配置验证技能 ID、单次合法升级量和上限。上游对应 [SkillUpOp 与 HeroService.upgrade_skill](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/operations.py#L2928-L2973)。
- 上游角色突破 14036→14037 与经验 14014→14015 把 ACK 排在 14007 刷新之前；技能也要求目标角色的整卡刷新晚于 14031，以免客户端回调先叠加、后被刷新覆盖。
- 上游权钥经验 46016→46017 的 service 对未知材料使用 WEAPON_MAT_EXP.get(iid, 100)，且在读取目标角色记录前扣材料；不能照抄该宽松规则。突破 46018→46019 则是资源差量帧、ACK、角色刷新。参考 [HeroWeaponStrOp/HeroWeaponBreakOp](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/operations.py#L1389-L1439) 与 [HeroService.enhance_weapon/break_weapon](https://github.com/Mint-ARK/Alpha-Persei-Cluster/blob/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/hero_service.py#L968-L1062)。
- 单封邮件只领当前 attach_flag=1 邮件；不要用 id=0 替代，它会批量领取。
- 通行证只做 is_pay=0 的一档单领，不采一键领或购买等级。源代码里旧的默认 type32 和 global-entry 查询都不能用来推定当前客户端当期条目/奖励。

## 固定源文件校验和

以下 SHA-256 是 b5cdab1477dca8731ef09864f3f22dd9349fa82e raw 文件的本地核验值，完整清单另见 ignored QA 的 manifest.json。

| 上游文件 | SHA-256 |
|---|---|
| [operations.py](https://raw.githubusercontent.com/Mint-ARK/Alpha-Persei-Cluster/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/operations.py) | 99643f41b164ac88072d70b8a32b33623a379cdc572a71c76742079f21893394 |
| [mail_service.py](https://raw.githubusercontent.com/Mint-ARK/Alpha-Persei-Cluster/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/mail_service.py) | 66a0741f075b34d006f44f52e8b88423bd059bc8f2b5a8c44b695e6ec9eb1ace |
| [hero_service.py](https://raw.githubusercontent.com/Mint-ARK/Alpha-Persei-Cluster/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/hero_service.py) | 4992398fa2afac90e96af2615d5ae0a722094b89614b14c3d52a189dcb772d9a |
| [inventory_service.py](https://raw.githubusercontent.com/Mint-ARK/Alpha-Persei-Cluster/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/inventory_service.py) | 71a5c0275abee44c240b4c737333b64048cfe79e42396c3b9036864ebfdbd283 |
| [task_listener.py](https://raw.githubusercontent.com/Mint-ARK/Alpha-Persei-Cluster/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/task_listener.py) | 180a71170a6707f6511bd00c21dcfefdffb9330275a2ea98fda20cf3a5b5f901 |
| [generator.py](https://raw.githubusercontent.com/Mint-ARK/Alpha-Persei-Cluster/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/generator.py) | 943f4095a1242e05c5e28d060f04fd77d43bf718a7be414c6785d66f74b30be1 |
| [account_db.py](https://raw.githubusercontent.com/Mint-ARK/Alpha-Persei-Cluster/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/account_db.py) | f513bc54de14a7112b1d0e16c2f6dc4c51aa7645fdef76f1bfb7d7759240f67c |
| [res_version_manager.py](https://raw.githubusercontent.com/Mint-ARK/Alpha-Persei-Cluster/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/res_version_manager.py) | cc819f9f16d3cd00dd304bd38a5a88f7edd057a9e01957e9a5670a51e30886e6 |
| [battlepass_cfg.json](https://raw.githubusercontent.com/Mint-ARK/Alpha-Persei-Cluster/b5cdab1477dca8731ef09864f3f22dd9349fa82e/v5_server/battlepass_cfg.json) | ef9f35443a946557b15ac535e750a610df460f5363d865c9c21e275a3cbdfc5d |
