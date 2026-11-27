# 冻结 JSON 存档解释器 v1

这里保留原发布 SQLite v1 包的 162 个模块、bootstrap 和经过复核的离线迁移工具。源包 manifest SHA-256 为 `80eaf18cf66b53b320fb2b2b8076c8c2e46ab527f884c7179b9cae7627fd72f4`，业务规则为 `440c10aca7a7795e0592d671aa883704c6db7e730029e238bbb519949e7dd6a4`。逐文件摘要由父目录 `legacy_json_bridge.py` 的固定 manifest 摘要约束。

此目录只在独立离线解释器中，将旧 JSON 的原规则结果转换为 schema1 SQLite 当前态。正常启动、查询、业务提交及 SQLite 冷恢复均不调用它。旧意图不得使用后来新增的抽卡、临时物品、任务或地图规则重新解释。

不从备份中恢复或执行 Python，不复制私有账号、证书、密钥、客户端或 Python runtime。版本内文件保持原样；若后续必须修正历史解释语义，应另立版本、记录差异并重做逐 provider/资产/凭证/冷态对比，不就地跟随当前业务代码。
