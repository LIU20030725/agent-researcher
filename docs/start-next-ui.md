# 启动本地前端

双击 `启动 Agent Researcher.cmd` 打开项目库。此入口使用 `frontend/.next` 和本机后端 `http://127.0.0.1:8774`。按最新源码更新前端时，在项目根目录运行 `npm --prefix frontend run build`。可用 `pwsh -File scripts/start-next-ui.ps1 -BuildDir .next -Backend http://127.0.0.1:8774 -CheckOnly` 核对运行版本。

从项目库打开右上角「设置」，选择「调研平台」。窄屏在设置顶部横向标签中选择。平台详情显示配置、授权、连接检测和功能范围，支持的路线提供保存配置、官方授权步骤或检测入口。

在项目根目录手动执行下列命令，会使用保留的 Canvas 071 构建并连接后端 8774：

```powershell
pwsh -File scripts/start-next-ui.ps1 -CanvasBuild -Backend http://127.0.0.1:8774
```

脚本启动前显示构建目录、BUILD_ID、后端及端口 3100 监听 PID；端口占用时退出 1，不切换、不杀进程、不构建。先由用户确认并结束旧前端，释放端口后再执行。脚本不会启动后端。

仅检查、不启动：

```powershell
pwsh -File scripts/start-next-ui.ps1 -CanvasBuild -Backend http://127.0.0.1:8774 -CheckOnly
```

`-VerifiedBuild` 选择 `.next-verify`，默认后端为 8765。直接运行前端脚本时，无构建参数与 `-CanvasBuild` 都选择 `.next-canvas071`。也可用 `-BuildDir` 显式选择受支持目录。三个构建选择参数互斥，`-Backend` 可显式指定本机 HTTP 地址。`-CheckOnly` 只读取运行状态。

## 调研进度

任务页按已记录的事件显示准备方案、收集资料和撰写报告三个阶段。首轮取证有小节统计时同时显示完成数。Web 和 Codex 插件都通过正常任务接口更新进度。

本地 Web 可选用 SQLite 中最近保存的进度应对任务接口暂时不可用。启用时需要 Node.js 22.13 或更新版本，并在启动前将 `RESEARCH_UI_PROGRESS_DB` 设为所选后端正在使用的同一数据库的绝对路径。前端以只读方式打开数据库，仅返回状态、阶段、小节计数和更新时间。

```powershell
$env:RESEARCH_UI_PROGRESS_DB = (Resolve-Path -LiteralPath 'state/canvas-045-live.sqlite3').Path
pwsh -File scripts/start-next-ui.ps1 -BuildDir .next -Backend http://127.0.0.1:8774
```
