# 2026-12-12 18:5x 去掉多余保护（应用户要求）

用户反馈这版补丁带来大量无意义的保护/FAULT。改动（备份 `backup-before-relax/`，测试 `relax-tests.log` 128 passed）：

- `gentle_stop`：恢复原版——失能后自动清掉失能假读数造成的"实测关节越界" FAULT；电机全部断使能即判成功，控制器/仲裁残余状态（非 IDLE、仍 TRACKING 等）只随结果返回，不再判失败；`standby_after_release` 被拒不再判失败。
- `resume_motors`：电机检查回到原版（采样到的电机全部 Run 即可，不要求 16 台一个不差都被 candump 采到）；Bridge clear_fault 被拒不再直接失败。
- `circle_square_test` 启动：不再因越界 FAULT 拒绝（会照常 clear_fault，读数真越界会再 FAULT）。
- `ops_io` Move 状态新鲜度窗口 200 ms → 1 s；`ros_io` 关节反馈过期阈值 0.2 s → 0.5 s（日常 DDS 抖动就超过 200 ms）。
- 保留：常驻 ROS 客户端（OpsIO）、关节反馈独立回调线程、重复/乱序帧过滤。
- Bridge：MIT 看门狗（100 ms 跟踪间隔即锁存 FAULT + 阻尼 HOLD）计划换回官方 bridge_node（需电机 Reset 后执行）。
