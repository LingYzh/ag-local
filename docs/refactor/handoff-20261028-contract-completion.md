# 同调与钥从续接交接

2026-10-28。本轮继续任务已完成；实际仓库 `D:\ag-local`，经济优先路由沿用。先读 [完成说明](h08-contract-completion-20261028.md)、[证据74](validation/h08/contract-completion-74.json)及根目录 AGENTS.md。旧 [交接28](handoff-20261028-current-state.md)与证据73保留上一批历史。

## 当前运行状态

| 项目 | 当前事实 |
| --- | --- |
| 正式存档 | `D:\ag-local-lab\saves\5.3.1-307-321\h07-settings-v1\settings.json`；format7，**r568／473条角色事务** |
| 存档SHA256 | `77a63be9ff360ad3226f3b99a9c18029202f71a51d0232921da67a2ba653df73` |
| 运行绑定 | **104模块／157认证处理器／196种子provider／v34**；保留旧153处理器前缀 |
| profile SHA256 | `45cf70b8f29e41467328afe9eb1db8256e75ec488cd8b809396badc4b8ecfc14` |
| base manifest SHA256 | `58a46218c19486c79eb17a54e40816825795ad540b833ec9f658b9209ee3fc93` |
| role rules SHA256 | `3d532c5e608769ac8d31fc9810952e57090786465bfc06e692c3624a22430f0e` |
| master config SHA256 | `6b6fb75946313f9609dd8e602606be556308a594565b997b7a616b2f45955794` |
| 入口 | `D:\ag-local\Start-Masurca-Regulus.bat`，包以 `desktop/out/latest-package.json` 为准 |
| 包状态 | 本轮未重建EXE/ASAR；开发及包内外置runtime与metadata已更新 |
| 最后服务 | `7a7c0e5e-be93-4f03-b2d4-bbe44388e15f`，stopped／passed，正常停止，监听释放 |
| 最后客户端 | `76ba0bc9-6d57-44a0-94f0-1f96ff52ed6c`，正常退出，client/helper exit0 |
| 凭据 | AGLocalLab隔离账户＋Windows凭据管理器免输入，不修改账户口令 |

## 本轮变化与证据边界

新接14118材料分解、14116同调三级升级、46032三星／四星stage1钥从分解、46030共82专属目标的有界唤名。修复神格1007从权钥EXP推导等级，以及跨日商店缓存热读／冷读限购差异。973项回归、精确正式档副本与四组双PowerShell启动校验通过；真实游戏完成两项分解、普通商店准备和雏心同调Ⅱ→Ⅲ，再冷重启复核。

四个新入口是冻结客户端确定性合同的有界本地兼容，未补到官服成功capture。唤名正式账号缺沉睡钥从，成功只由临时fixture验证；神格1007正向资格也不冒称实机完成。真实行为与截图以原生记录为准。不能因这批通过而称全游戏完成。

## 后续顺序

1. 14016角色解锁仍需实际扣片／余片／新英雄初始化／通知合同。已重查11份保留decoded无相关交易，20／30／50只证明UI门槛。先读本批 `hero-unlock/14016-offline-contract.md`，不要再把门槛直接实现为扣费。
2. 养成剩余分支继续离线恢复：14112／14114跃迁、stage>1钥从分解返还、同调任务进度的新事件。此次同调升级只读取已有任务完成状态，没有凭空补造任务进度。
3. 经济侧：available_limit条件商品真实谓词、自动失效队列、特殊选择包、直接货币兑换。周期履约／支付／福袋／抽卡保底需要各自合同，不能套本次确定性规则。
4. 战斗侧：4031053等其他教学胜利、44026黑区队伍重置和未覆盖模式仍缺具体迁移证据；已接高怨念／奖励／梦境重置不重列待办。**今后完成战斗由用户测试，Computer Use仍用gpt-6.1-terra。**

没有把上述候选标成“资料充分、只待编码”。先闭合资料，再批量接入并集中原生测试；不要重复要求采已有轨迹。

## 接手保护

- 新批次从当前合法进度重新备份；若用户继续推进，以更新后的正式档为准。`qa/h08-contract-completion-20261028/before/`是历史r561证据，不是恢复源；本轮自然奖励和四笔测试消费均保留。
- 本批代码冻结差异21个源码／启动／测试文件见 `reviewed-source.diff/json`。仓库存在前轮累计未提交变更；本轮未提交，不reset/clean，也不整仓回退。
- `prepare.py`、`freeze-extra.py`、`rebind.py`、native-status阶段及最终发布是一次性证据，勿重跑覆盖。`integration-cold-differences.json`保留修复前商店诊断；最终成功以integration.json为准。
- 固定Python只用 `D:\ag-local\qa\python-environment\h02-clean-20261011-c\venv\Scripts\python.exe -B`。未运行Lua、未安装依赖。
- 工具宿主可能继承错误COMPUTERNAME／PSModulePath；只在启动管理器的子环境恢复真实MachineName及Windows PowerShell模块路径，随后恢复父环境。不要关安全校验或重设凭据。
- UI操作用Computer Use技能的node_repl＋@oai/sky；退出客户端后核对started/exited/operation/manifest及helper回执，再按owner协议停服。禁止单凭PID／进程名终止；删除先核对绝对路径、清单和摘要。
- 用户新增操作偏好已写入根AGENTS.md：稳定重复动作批量执行，考虑异步及防连点间隔；长列表先拖拽，滚轮效率低则加大幅度，关键确认与未知转场重新观察。
