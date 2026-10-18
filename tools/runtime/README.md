# 阶段运行制品绑定

`build_phase_manifest.py` 只生成待审阅的清单，不启动服务。配置必须明确给出 `phase`、`entry`、`modules`、`artifacts`、`listeners`、`handlers` 六个字段。模块映射必须包含每个父包的 `__init__.py`，入口及所有业务依赖均须列入。当前实现只允许标准库：运行时以 `-I -S -B` 启动，已安装的 UnityPy/lz4 不属于业务依赖，也不会启用。

生成清单时必须传入解释器路径及其独立核验的 SHA-256、新输出目录、实际工作目录和配置路径，全部使用绝对路径。例：

```powershell
& $python -I -B 'D:\ag-local\tools\runtime\build_phase_manifest.py' --config $config --python $python --python-sha256 $pythonSha --output $newBindingDirectory --cwd $trialDirectory
```

`v5_server/bootstrap/phase_runtime.py` 是可信启动入口。调用时传入 `--manifest`、独立固定的 `--manifest-sha256` 和新的 `--instance-id`，环境必须与清单完全相同。它在导入业务入口之前核验实际解释器、标准库/DLL 文件集合及内容、模块搜索路径、无 site 状态、工作目录、环境、入口、所有声明的业务模块和本阶段制品。业务源码和制品只读取一次；哈希通过后，业务从捕获的源码字节加载，并接收同一批制品字节。

本阶段监听能力决定实际启用范围。后续阶段必须禁用；网关/认证需要 schema，但不要求大厅 LoginPlan 或种子，也不接受这两种占位制品。业务入口还须校验其处理器和数据语义，再开放声明的 loopback 监听。清单的来源需要独立审阅：新生成的哈希不是可信来源的证明，入口也不是防御恶意本地管理员的沙箱。

`tools/validation/check_phase_bootstrap.py` 用独立真实 Python 进程验证准入、私有实例身份及正常停机，并验证入口替换、环境偏离、工作目录偏离会阻止启动。该探针只属于合成测试，没有 SDK 或游戏接受结论。
