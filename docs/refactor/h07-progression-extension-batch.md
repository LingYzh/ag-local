# H07 progression extension batch

This document records the historical preparation-19 scope. Current config7 dynamically enables 156 ordinary and 36 later stories from current-client rules, subject to ownership and live favor/trust gates. The single Thoth entry in the original artifact is not the active runtime ceiling. See [batch26](h07-role-generalization-and-relogin.md); the service is currently off.

## Scope

This batch adds four explicitly allowlisted progression requests for the current 5.3.1 / 307 / 321 client. The ordinary story allowlist contains only Thoth's (托特) first selected story, **“约会还是取材？”**. It does not authorize arbitrary story IDs or unlock other story segments.

| Request → reply | Accepted behavior | Durable effect |
| --- | --- | --- |
| 12002 → 12003 | Complete the one catalog-authorized ordinary story after its bound archive experience gate passes. Repeats return success without repeating new-state notifications. | Merge the story ID into the completion ledger. |
| 14104 → 14105 | Mark only catalog-authorized story IDs for the matching archive as read, subject to the same bound archive gate. The request uses the same completion ledger as 12002. | A later 12002 for the same story does not duplicate state or its notifications. |
| 73020 → 73021 | Unlock trust only for an owned, catalog-authorized hero after the bound affection/archive gate passes. Choose one permitted mood from 1, 2, or 3 on first unlock; persist it and reuse it on later requests. | Store the hero's first trust unlock and selected mood. No gifts or rewards are granted. |
| 73016 → 73017 | Unlock only catalog-listed node/group pairs for an owned hero, after checking the effective trust tier against the configured tier. The catalog groups are limited to those verified against the bound seed and current requirements. | Merge the group into that node's completed groups. |

Gift consumption 73012, trust-level upgrades 73014, task claims 28010, and archive reward claims are outside this batch. They must not receive unconditional success replies.

14122 is the **heart-rate query**, not a voice-read marker. It remains out of scope until its value provider and successful response contract are established. Voice checks are a separate request family already covered by the prior navigation batch.

## Bound rules and persistence

The immutable progression catalog is bounded to 256 KiB and binds the current tuple, schema, session configuration, seed, bundle, and source-asset hashes. It carries the single story allowlist, eligible trust heroes and archive-experience thresholds, the three permitted moods, and relation node/group/tier allowlists. IDs must be canonical, unique, sorted where required, and present in the bound seed; runtime handlers still enforce ownership and effective progression gates.

The mutable settings store is version 4. It retains all earlier settings fields and adds exactly these progression fields:

- `story_completions`: sorted unique authorized story IDs shared by 12002 and 14104.
- `trust_unlocks`: the first stored mood for each locally unlocked hero.
- `relation_unlocks`: sorted completed groups for each authorized relation node.

Initialization overlays these values onto fresh copies of the seed. Completed story IDs are merged into the archive `video_list`, 12001 `story_list`, and 52001 plot information. Related illustration entries are added to 52001 `inbetweening_info` as unclaimed and unread only when absent. Existing illustration receipt/read flags are preserved. The progression handlers do not grant any illustration or other reward.

New story state can emit 52027 plot information and 52011 illustration information before its RPC reply. Notifications contain only newly added records; a picture already present in the seed is not re-emitted with reset flags. 14104 and 12002 share the same ledger and projection rules, so completing the same story through one path suppresses duplicate notifications through the other.

Each RPC validates and encodes the complete push/reply sequence before committing state. A failed save does not advance request, acknowledgement, or server indexes. Notification frames use index 0; the correlated reply advances the request index. Repeated accepted operations are idempotent.

## Validation status

The focused progression suite passes 12 tests. It exercises catalog binding and malformed inputs, the four authenticated RPCs, notification/reply indexes, failed-save sequence behavior, same-ledger 14104→12002 idempotence, preservation of already-read/claimed illustration state, and persistence after constructing a new plan. [Python regression 22](validation/h07/python-regression-22.json) ran 527 tests: 524 passed and 3 symlink privilege cases skipped, with unchanged source hashes. PowerShell 5.1 and 7 each passed 483 synthetic cases. The [controlled service selftest](validation/h07/progression-service-selftest-01.json) passed the four RPCs, seven total calls including retries, and exactly three necessary writes, then exited normally with empty stderr and three listeners released. Two fresh Python processes restored the selftest overlays without changing either store; [restart 02](validation/h07/progression-store-restart-02.json). All [68 admission negatives](validation/h07/progression-admission-01.json) failed before READY with the expected rejection layer and listeners absent. Final provenance is bound by [preparation 19](validation/h07/preparation-19.json). These are local results, not final H07 acceptance.

Two earlier native run attempts succeeded, but they did not add new favorite or BGM coverage. The observed `io-error2` attribution remains unverified. H07, G0, and G1 are still open. The old live instance is closed and no new instance is running.

The next combined run should exercise these four RPCs with the previously implemented navigation interfaces in one controlled client session, then close normally and verify the same changes after a complete service restart. Both the combined run and full restart persistence check remain pending. The 38-field plan and future activation helper are prepared; actual live activation remains pending user readiness.

## 当前配置核验与执行偏差

进度清单含一个指定剧情、22 个有当前配置的已拥有信赖角色，以及 65 个节点的 132 个关系网条件组。高层节点仍受运行时信赖层级限制；当前不支持培养及赠礼，条件清单固定绑定旧快照，未来新增这些变更时须重新计算有效角色状态。采样中的成功解锁和关系网请求均由这份旧快照满足，没有导入采样时额外赠礼/领奖的结果。

好感等级 2/5 门槛来自当前累计经验表，分别为 100/1000；武器等级依当前 `WeaponTools.ExpToLv` 和 `DefalutHeroDataTemplate` 换算，阈值包含等号，上限取当前 `weapon_exp_limit` 末值 **60**，不把等级表中存在的 80 行当作实际函数上限。[门槛来源](validation/h07/progression-gate-source-01.json)绑定静态资产摘要、函数和比较行为。指定剧情没有新增关联插画，真实输入自测只产生一条 52027；52011 的新增及已有领取标记保留由合成测试覆盖。

恢复验证首次误用实际存档配置，存储对象构造时提前执行了 v3→v4 迁移。[失败恢复01](validation/h07/progression-store-restart-01.json)保留，未作通过证据。root 独立对照事先保全的备份逐字段核验：revision 33 和所有旧设置完全保持，只增加三个空进度字段，没有奖励或 SDK 变更。修正后的工具在构造前同时核验自测路径、目录和 controller 绑定摘要；第二个失败断言也独立保全，最终采用恢复02。[事件记录](validation/h07/progression-store-restart-incident-01.json)。

实际文件原子替换后继承私有父目录权限；父目录仍保护继承，仅原用户、SYSTEM 和管理员可访问，实验用户不能读取。DATA 新制品与私有母本一致，沿用既有只读权限。迁移审计与最终权限结果以准备19绑定材料为准。

下一轮启用实例后，可集中在托特页面完成「约会还是取材？」、普通剧情阅读、首次信赖和满足条件的第一层关系组，再一并测邮件收藏、角色关注、外观/场景/BGM。不要赠礼、升级信赖或点击领奖。待机三分钟唤醒后正常关闭，重开确认记录；返回两次目录后再由 root 受控重启完整服务，验证全部修改恢复。未明确要求保持运行时，用户正常关闭客户端即可。
