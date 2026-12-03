# 本地原生插件升级准备

插件版本 0.2.25，显示名 Agent Researcher，内部 ID 为 `codex-research-local`。详细和深度报告按正文小节匹配来源图。HTML 和 PDF 保留通过校验的配图，导出继续受本机资源容量限制。新包生成的本地 marketplace 名为 `research-codex-prepared`，已有平台配置可复用。[平台连接指南](../skills/research/references/platform-setup.md)

`scripts/package_plugin.py` 只生成源码审阅快照，**不是已验证安装包**。MCP 实际运行所选 checkout 的 Python，不运行包内 `source/` 快照。已安装 cache 0.1.0 不会因为仓库源码或版本号变化自动更新。

严格准备流程（PowerShell；按需调整本地路径，虚拟环境和 marketplace 须使用新目录）：

```powershell
$repo = 'H:/codex/skill插件安装/research-codex'
$venv = "$repo/work/parallel-v025-mixed-r02-venv"
$marketplace = "$repo/work/parallel-v025-mixed-r02-marketplace"
$basePython = 'C:/Users/liuchengji/AppData/Roaming/uv/python/cpython-3.12-windows-x86_64-none/python.exe'
Push-Location "$repo/frontend"
try {
    npm run build:mcp
    if ($LASTEXITCODE -ne 0) { throw 'MCP 构建失败。' }
    $env:RESEARCH_UI_DIST_DIR = '.next-parallel-025-mixed-r02'
    npm run build
    if ($LASTEXITCODE -ne 0) { throw 'Next.js 构建失败。' }
} finally {
    Pop-Location
}
& "$repo/.venv/Scripts/python.exe" "$repo/scripts/rebuild_local.py" --checkout $repo --venv $venv --python $basePython
if ($LASTEXITCODE -ne 0) { throw '离线环境重建失败。' }
& "$venv/Scripts/python.exe" "$repo/scripts/install_local.py" --checkout $repo --python "$venv/Scripts/python.exe" --service-url http://127.0.0.1:8774 --db "$repo/state/canvas-045-live.sqlite3" --output $marketplace
if ($LASTEXITCODE -ne 0) { throw '本地 marketplace 准备失败。' }
```

重建只使用离线缓存（可显式传 `--wheelhouse`）；缺材料即失败，不联网补装。receipt 校验源码、上游补丁、依赖和安装文件；源码修改后必须重新准备新环境，不能改写 receipt 冒充通过。当前开发 `.venv` 缺严格 receipt，不能直接视为可安装环境。

服务地址与数据库必须成对给出，只接受 `http://127.0.0.1:<port>` 和现有本地绝对数据库路径。生成 `.mcp.json` 仅写这两个非秘密 env 值；不复制凭据、账号库、state、日志或工作目录。绑定后 launcher 只检查指定现有服务的代码和数据库身份，失败拒绝启动，不另起 8765。准备不代表服务健康验证。

用 `scripts/start-next-ui.ps1 -BuildDir .next-parallel-025-mixed-r02 -Backend http://127.0.0.1:8774 -CheckOnly` 核对新前端与服务的绑定。启动时去掉 `-CheckOnly`，并沿用相同的构建目录和服务地址。

用户执行注册前，先停用或卸载旧插件条目；将新输出目录登记为本地 marketplace，再从 `research-codex-prepared` 安装插件。应在项目之外的目录检查实际解析的 marketplace root，必须指向新输出，不能仍指向仓库旧 catalog。本地目录不能依赖 `plugin marketplace upgrade`（该命令只更新 Git marketplaces）。

随后重启桌面应用并新建聊天，检查新会话实际工具清单含 `pause_native_research`、草稿、项目工具及新技能。旧会话缓存的工具可能保持不变，不能以版本号或包内源码证明桌面已经加载。此流程不自动注册、卸载、重启或修改 cache。可选平台助手和凭据仍需各自显式配置；核心依赖 receipt 不代表这些平台已验证。

以下仅供用户选择执行，准备脚本不会执行；先保存当前工作。`codex.exe` 应为支持 plugin 命令的桌面 CLI（本机核对 0.171.0-alpha.13），不要混用另一版本 npm 包的 `codex.ps1`。

```powershell
Set-Location $env:TEMP  # 在项目外登记，避免项目内旧 catalog 影响解析
codex.exe --version
# 仅当旧条目确实安装且决定替换；也可先在桌面停用旧条目
codex.exe plugin remove codex-research-local@research-codex-local
codex.exe plugin marketplace add 'H:/codex/skill插件安装/research-codex/work/parallel-v025-mixed-r02-marketplace'
codex.exe plugin marketplace list
# 先核对 research-codex-prepared 的 root 正是上一行路径，再执行
codex.exe plugin add codex-research-local@research-codex-prepared --json
```

也可从桌面选择这个已准备的本地 marketplace 安装。重启应用、新建聊天后再核实际工具；这些命令不保证当前聊天热刷新。若输出目录尚未通过严格准备而不存在，不要登记源码审阅目录替代。
