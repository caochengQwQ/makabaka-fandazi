# Prime Lite 关节反馈和 MIT 仲裁修复
[最新部署与实测](diagnosis/README.md) 已更新。下文记录早期离线阶段。

与 [Issue #2](https://github.com/LiteCommunity-DeepCybo/lite_hackthon_repo/issues/2) 相关。仅供本地审查和离线测试。未替换官方包，未重启服务，未操作电机。

- `src/` 基于本机备份 `../backup-mit-20261212-170250/`，保留本机 MCP 扩展。
- `bridge.patch` 和 `mcp.patch` 的路径相对于包含 lite_bridge 和 lite_mcp_server 的目录。已对备份做正向、对本机修复副本做反向 git apply --check。
- `repo/` 为上游 0be6999 的本地分支 fix/mit-feedback-hold。未推送。
- `build/local/` 为本机副本的 CMake 编译结果。

## 反馈处理

MCP 使用两个执行线程，关节订阅单独分组，队列深度为 1。帧龄包含接收前的延迟和接收后经过的单调时间，同时检查 ROS 源时间。重复、乱序、无效时间戳和非有限位置不会刷新缓存。关节轨迹起点拒绝超过 200 ms 的反馈。状态查询仍可显示旧样本及帧龄。时钟回退至缓存时间戳之前时样本不可用，直至时间重新同步。

Move 的订阅回调和跟踪插件在交付版中为预编译库。MCP 改动只影响其自己的订阅和读取，无法证明 Move 内部的超时已消失。未修改 Move 的 200 ms 阈值或跟踪插件的 100 ms 阈值。

## 控制权与阻尼

仲裁器在活跃源丢失后持续报告 SAFE_HOLD。MIT 在首条跟踪命令实际转发后计时，转发间隔达到 100 ms 或失去来源时锁存 FAULT，阻止迟到命令恢复跟踪。定时回调请求切换到阻尼 HOLD。失败后间隔至少 500 ms 重试。收到切换应答后，清故障还需要最近 500 ms 内发起的控制器列表查询确认只有 HOLD 模式控制器活跃。过期、乱序和切换前的回读不可用。清故障会清除旧源和锁定信息。

100 ms 取自现场配置，插件参数若变化须重新核对。计时始于 Bridge 转发，插件另行计时。调度及切换有延迟，仍可能存在被动卸力窗口。阻尼控制无法保证静态承重或防止下沉。尚未验证真机、控制器管理器服务交互和高负载时序。

## 验证结果

C++ 5 组通过，Python 117 项通过，另有一条 lifespan 类型注解警告。见 tests-local.log 和 mcp-tests.log。replay-*.log 对比相同输入，旧仲裁器在 1520 ms 回到 IDLE，新版继续报告 SAFE_HOLD。

trace.log 使用另一次现场记录。监听器收到 9881 条关节帧，最大间隔 69.88 ms，Move 状态最大间隔 476.17 ms，跟踪命令最大间隔 161.61 ms。仅用命令接收时间近似 Bridge 转发时间，第 221 帧触发锁存。回放未模拟清故障或物理控制器。记录只含两个关节的位置，反馈回放只验证帧龄。

## 从项目根目录离线复测

```bash
source reports/rosenv.sh
cd reports/mit-fix
cmake -S src/lite_bridge -B build/local -DCMAKE_INSTALL_PREFIX="$PWD/install" -DBUILD_TESTING=ON
cmake --build build/local -j2
ctest --test-dir build/local --output-on-failure
(cd src/lite_mcp_server && python3 -B -m pytest -o addopts='' -p no:cacheprovider tests/test_{ros_io,runtime,state_tools,session,gripper,robot_ops,node_attributes,node_params}.py -q)
g++ -std=c++17 -I src/lite_bridge/include replay_trace.cpp -o build/replay_trace
python3 -B replay_trace.py
```
