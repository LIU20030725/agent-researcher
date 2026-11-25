# 050 Windows 控制文件修复（作者验证）

root 在真实隔离 worker 快速 resume/pause 第 10 轮遇到 WinError5。本子 Agent 随后获授权修应用，因此本批不再称独立验收。

先使用实际 Windows CreateFileW 读句柄（共享读写但不共享删除）、临时 SQLite 复现三项失败：短占用 pause、持续占用 pause、持续占用 resume；不仅报 PermissionError，而且已错误保存 pausing/running 和递增 seq。before JSON 保留。

修复：native_dispatch.read_control 在 Windows 使用 FILE_SHARE_DELETE 的读取句柄，允许控制端原子替换；非 Windows 仍用原读取。控制端保留原子替换，对 WinError5/32/33 进行最多约 155ms 有界重试。pause/resume 先成功发布控制再保存状态/事件；持续失败返回 NativeConflict，原快照、事件、序号、控制文件不变。初始化写入纳入 run 的异常清理。重试只针对短共享冲突，不放宽模型/来源并发。

仅写侧重试的中间方案在未限速普通 reader 压力下仍有失败，未采用其作为最终通过。最终作者验证 `.venv/Scripts/python.exe work/audit050-independent-backend.control.py` 4/4 exit 0：三个普通句柄冲突场景（仍保留）及实际生产 read_control 连续读取/200 次无节流切换。后者 11163 次读取、0 读取错误、0 控制错误、seq 10→210。零网络、真实worker进程、主库或服务动作。root 的 8775 动态 fixture 仍需部署后复验；这些本地测试不替代服务级长测。
