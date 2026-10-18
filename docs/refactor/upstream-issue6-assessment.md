# 源项目 issue #6 对当前工程的启示

2026-10-18只读核对[源项目issue #6](https://github.com/Mint-ARK/Alpha-Persei-Cluster/issues/6)及当前源码。issue是第三方对旧安装版的复现报告，不能直接认定当前实现也有同样缺陷；下表区分报告与本地核对结果。

| 源项目报告 | 当前核对 | 执行口径 |
| --- | --- | --- |
| schema缺失引发FileNotFoundError，被宽泛OSError处理吞掉 | `phase_runtime.py`在导入业务、开放监听前核验schema、入口、模块、环境及运行时；当前链不是旧server_net.py | 发布包必须保留缺schema、错误摘要和模块来源偏离的启动前拒绝验收。未知失败保留阶段与实例关联 |
| 启动器两个网站版本接口HTTP200空data，客户端仍解析失败 | 当前直启链使用SDK的getLatest与本地固定资源索引；网站接口get_update_version/get_game_hot_update_version未实现 | 网站启动器后续接入时单独取证；不把当前SDK成功算成网站启动器支持 |
| 支持列表仅229/311，切321仍回落；单层扫描遗漏子目录 | 当前客户端盘点从完整根目录读取StreamingAssets/Windows，业务锁定app307/resource321，无旧资源回退 | 继续维护完整根目录契约；如增加目录形态，再显式识别，不能失败后静默选旧版本 |

issue建议321“活动基线沿用311”，本工程不采纳：活动和奖励表继续绑定当前321材料及账号证据。公开报告中的版本号、目录、响应示例也不能代替本机候选哈希。

本次补充一个针对性回归：正确输入摘要和HTTP成功语义下，空更新data仍须以`h05-update-response-data`拒绝，且不得进入TLS准备。`tests/network/test_h05_tls_resources_probe.py`单文件11项通过。修复仅在测试中，不改变已通过客户端验收的运行模块，因此沿用此前运行模块回归证据；新证据见[SDK更新语义回归](validation/h07/sdk-update-semantic-regression-01.json)。

当前优先级为H08重启验收与必要壳接入。网站启动器、商店、刻印和完整任务系统另行排期；从旧工程借鉴处理思路前，仍须核对307/321协议和数据语义。
