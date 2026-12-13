# reports/lib 真机问题记录

## 2026-12-13 09:38 route 起点判定太严（accept-1213-right）
- 现象：上电后右臂在下垂静止位，`lite route right raise` 拒绝："离已知位姿都远（最近的 home 差 0.21 rad）"。
- 实测：上电后右肩 shoulder_roll 1.278，home 是 1.483，差约 0.2 rad；其他关节差 ≤0.15。失能 / 上电时右肩比左肩下垂更多。
- 当时的绕法：`lite move right <home 的 q> --speed 0.1` 先回 home（4.5 s，误差 0.064），之后 route raise 正常。
- 建议：home 的起点容差放宽到约 0.3 rad（按单关节最大差算），或者离 home 不远时自动先 move 回 home。
- **已修（09:45）**：`route` 新增 `HOME_SNAP = 0.35`。最近位姿是 home、差值在 0.15–0.35 rad 之间时，先以 0.1 倍速回 home，结果里带 `rehome`，再按从 home 出发处理（试探段 + 路径）。超过 0.35 仍然拒绝。离线回归补了 3 项（27/27）。修改前的文件备份在 `reports/backup-skills-20261213/lite_exec.py.bak-20261213-0945`。09:47 真机复测：这次上电后右臂离 home 只有 0.11 rad，直接判在 home，没有走到 rehome 分支；回 home 分支还没在真机上跑过。下垂量每次不同（0.11–0.21）。

## 2026-12-13 09:47 move_pose_global 测试后，在桌沿高位直接 power off（pose-global-1213）
- 经过：左臂在 `high` 用 move_pose_global 上抬 4 cm，成功。MoveIt 换了一组关节解（肩 roll -0.67→-1.46，wrist_pitch 0→-0.70），之后 `route left lower` 因为“离已知位姿都远（side_high 差 0.65）”被拒绝。我测试脚本的 finally 接着调了 `power_off`：指尖 y=-0.227，没过 edge_y=-0.25 的“桌面上方”检查，于是在 z≈0.55 直接 gentle_stop，臂阻尼下沉回到下垂位。用户看到后按了电源，11 台电机故障位 0x2，Move FAULT；恢复后 resume_motors 清除，再 gentle_stop 正常。桌面没有被碰到（头图前后对比）。
- 问题 1（脚本，我的错）：收尾不能在“回位失败”后无条件 power off。应该停在原地 hold，报告给操作员。
- 问题 2（lib）：`power_off` 只按指尖 y 判断是否在桌面上方，没有看高度。指尖 z 高于桌面（约 0.41）+ 5 cm 时也应该拒绝，除非 force。
- 问题 3（lib）：MoveIt 移动后，臂可能停在任何已知位姿附近都没有的地方，`route lower` 就回不去了。用 move_pose_global 之前先记下关节值，之后用 `lite move` 回到这个关节值，再走 route。
