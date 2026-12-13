# 2026-12-12 18:33 resume_motors 恢复自动清除越界 FAULT

应用户要求，`resume_motors` 恢复原版行为：Move 的"实测关节越界" FAULT（失能那一帧的假读数）不再拦截，
上劲后自动 `clear_fault` 再 `enable`。读数真的越界时 Move 会再次 FAULT，3 次重试后失败，不 arm。

- 只改了 `_resume_locked`（src 与 install 两份 robot_ops.py），`gentle_stop` 和 `circle_square_test` 的越界保留逻辑未动。
- 原文件备份：`backup-before-autoclear/`。测试：`autoclear-tests.log`（128 passed，test_robot_ops 中越界相关测试已按新行为改写）。
- motion_server 用 `deployment/switch.py` 的 stop/start 重启：149804 → 新 PID 见 `deployment/motion_server.pid`。重启前后均 16 Reset、零故障位、未 arm。
