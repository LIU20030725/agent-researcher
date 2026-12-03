# 本地原生插件升级准备

插件版本 0.2.26，显示名 Agent Researcher，内部 ID 为 `codex-research-local`。Web 和插件任务页新增按事件更新的调研进度，以及首轮取证的小节完成数。配置本地 Web 只读进度见[启动本地前端](start-next-ui.md#调研进度)。新包生成的本地 marketplace 名为 `research-codex-prepared`，已有平台配置可复用。[平台连接指南](../skills/research/references/platform-setup.md)

`scripts/package_plugin.py` 只生成源码审阅快照，**不是已验证安装包**。MCP 实际运行所选 checkout 的 Python，不运行包内 `source/` 快照。已安装 cache 0.1.0 不会因为仓库源码或版本号变化自动更新。

在 PowerShell 7.1 或更新版本中进入仓库根目录。按[源码安装说明](../README.md#从-github-获取源码)准备 Git、uv、Node.js 和离线依赖缓存。绑定现有后端时，先在当前终端将 `RESEARCH_SERVICE_URL` 设为该服务的本机 HTTP 地址，将 `RESEARCH_DB` 设为该服务实际使用的 SQLite 文件的绝对路径。虚拟环境和 marketplace 须使用新目录。

```powershell
$repo = (Get-Location).Path
$serviceUrl = $env:RESEARCH_SERVICE_URL
if (-not $serviceUrl -or -not $env:RESEARCH_DB -or -not [IO.Path]::IsPathFullyQualified($env:RESEARCH_DB)) {
    throw '请设置 RESEARCH_SERVICE_URL 和 RESEARCH_DB，数据库必须使用绝对路径。'
}
$database = (Get-Item -LiteralPath $env:RESEARCH_DB -ErrorAction Stop).FullName
$basePython = uv python find --managed-python --system 3.12
if ($LASTEXITCODE -ne 0) { throw '请先运行 uv python install 3.12。' }
& $basePython scripts/prepare_upstream.py
if ($LASTEXITCODE -ne 0) { throw '上游源码准备失败。' }
npm ci --prefix frontend
if ($LASTEXITCODE -ne 0) { throw '前端依赖安装失败。' }
npm run build:mcp --prefix frontend
if ($LASTEXITCODE -ne 0) { throw 'MCP 构建失败。' }
$env:RESEARCH_UI_DIST_DIR = '.next-progress-fallback'
npm run build --prefix frontend
if ($LASTEXITCODE -ne 0) { throw 'Next.js 构建失败。' }
New-Item -ItemType Directory -Force work | Out-Null
$venv = Join-Path $repo 'work/task-progress-v026-venv'
$marketplace = Join-Path $repo 'work/task-progress-v026-marketplace'
& $basePython scripts/rebuild_local.py --checkout $repo --venv $venv --python $basePython
if ($LASTEXITCODE -ne 0) { throw '离线环境重建失败。' }
$pluginPython = Join-Path $venv 'Scripts/python.exe'
& $pluginPython scripts/install_local.py --checkout $repo --python $pluginPython --service-url $serviceUrl --db $database --output $marketplace
if ($LASTEXITCODE -ne 0) { throw '本地 marketplace 准备失败。' }
```

重建只使用离线缓存（可显式传 `--wheelhouse`）；缺材料即失败，不联网补装。receipt 校验源码、上游补丁、依赖和安装文件；源码修改后必须重新准备新环境，不能改写 receipt 冒充通过。当前开发 `.venv` 缺严格 receipt，不能直接视为可安装环境。

服务地址与数据库必须成对给出，只接受 `http://127.0.0.1:<port>` 和现有本地绝对数据库路径。生成 `.mcp.json` 仅写这两个非秘密 env 值；不复制凭据、账号库、state、日志或工作目录。绑定后 launcher 只检查指定现有服务的代码和数据库身份，失败拒绝启动，不另起 8765。准备不代表服务健康验证。

用 `pwsh -File scripts/start-next-ui.ps1 -BuildDir .next-progress-fallback -Backend $serviceUrl -CheckOnly` 核对新前端与服务的绑定。启动时去掉 `-CheckOnly`，并沿用相同的构建目录和服务地址。

用户执行注册前，先停用或卸载旧插件条目；将新输出目录登记为本地 marketplace，再从 `research-codex-prepared` 安装插件。应在项目之外的目录检查实际解析的 marketplace root，必须指向新输出，不能仍指向仓库旧 catalog。本地目录不能依赖 `plugin marketplace upgrade`（该命令只更新 Git marketplaces）。

随后重启桌面应用并新建聊天，检查新会话实际工具清单含 `pause_native_research`、草稿、项目工具及新技能。旧会话缓存的工具可能保持不变，不能以版本号或包内源码证明桌面已经加载。此流程不自动注册、卸载、重启或修改 cache。可选平台助手和凭据仍需各自显式配置；核心依赖 receipt 不代表这些平台已验证。

保存当前工作后，可在同一终端登记上一步得到的 `$marketplace`。请使用支持 `plugin` 命令的桌面 `codex.exe`。

```powershell
Set-Location $env:TEMP  # 在项目外登记，避免项目内旧 catalog 影响解析
codex.exe --version
# 仅当旧条目确实安装且决定替换；也可先在桌面停用旧条目
codex.exe plugin remove codex-research-local@research-codex-local
codex.exe plugin marketplace add $marketplace
codex.exe plugin marketplace list
# 先核对 research-codex-prepared 的 root 正是上一行路径，再执行
codex.exe plugin add codex-research-local@research-codex-prepared --json
```

也可从桌面选择这个已准备的本地 marketplace 安装。重启应用、新建聊天后再核实际工具；这些命令不保证当前聊天热刷新。若输出目录尚未通过严格准备而不存在，不要登记源码审阅目录替代。
