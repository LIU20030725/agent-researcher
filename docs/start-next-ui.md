# 切换已有前端构建

在项目根目录手动执行下列命令，会使用已有 Canvas 045 构建并连接隔离后端 8774：

```powershell
pwsh -File scripts/start-next-ui.ps1 -CanvasBuild -Backend http://127.0.0.1:8774
```

脚本启动前显示构建目录、BUILD_ID、后端及端口 3100 监听 PID；端口占用时退出 1，不切换、不杀进程、不构建。先由用户确认并结束旧前端，释放端口后再执行。脚本不会启动后端。

仅检查、不启动：

```powershell
pwsh -File scripts/start-next-ui.ps1 -CanvasBuild -Backend http://127.0.0.1:8774 -CheckOnly
```

`-VerifiedBuild` 仍选择 `.next-verify`，无构建参数仍选择 `.next`；二者默认后端仍为 8765。也可用 `-BuildDir .next-canvas045` 显式选择受支持目录，Canvas 默认后端 8774。三个构建选择参数互斥，`-Backend` 可显式覆盖本机 HTTP 地址。`-CheckOnly` 不改环境变量，端口占用仍返回 1。
