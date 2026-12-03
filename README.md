# Agent Researcher

Agent Researcher 是在本机运行的跨平台调研工具。你可以先确认问题、提纲和资料范围，再执行调研，在项目库里查看引用、追问已有报告，并导出 Markdown、HTML 或 PDF。它提供独立浏览器界面和 Codex 本地插件。当前插件版本为 **0.2.26**。

## 从 GitHub 获取源码

以下命令使用 Windows PowerShell 7.1 或更新版本，需要 Git、CPython 3.12、uv 0.11.21 和 Node.js 22（含 npm）。若本机还没有 Python 3.12，可先运行 `uv python install 3.12`。插件安装另需支持本地 marketplace 的 Codex CLI。

```powershell
git clone --branch codex/m0-m1 https://github.com/LIU20030725/agent-researcher.git
Set-Location agent-researcher

$basePython = uv python find --system 3.12
if ($LASTEXITCODE) { throw '未找到 Python 3.12' }
& $basePython scripts/prepare_upstream.py
if ($LASTEXITCODE) { throw '上游源码准备失败' }
```

`upstream/` 是独立检出目录。脚本从公开上游检出 GPT Researcher 0.17.0，验证并应用项目补丁，生成锁定的 Git 提交。GitHub Actions 使用同一脚本。[上游锁定记录](upstream.lock.json)

## 构建并运行本地网页

在仓库根目录安装依赖和构建前端。

```powershell
uv venv --python $basePython .venv
if ($LASTEXITCODE) { throw '虚拟环境创建失败' }
$python = (Resolve-Path -LiteralPath .venv/Scripts/python.exe).Path
uv pip install --python $python --require-hashes --no-deps --no-build-isolation -r requirements.artifacts.lock.txt
if ($LASTEXITCODE) { throw 'Python 锁定依赖安装失败' }
uv pip install --python $python --no-build-isolation --no-deps -e ./upstream -e .
if ($LASTEXITCODE) { throw '本地源码安装失败' }

npm ci --prefix frontend
if ($LASTEXITCODE) { throw '前端依赖安装失败' }
npm run build:mcp --prefix frontend
if ($LASTEXITCODE) { throw 'MCP 界面构建失败' }
$env:RESEARCH_UI_DIST_DIR = '.next'
npm run build --prefix frontend
if ($LASTEXITCODE) { throw '网页构建失败' }
```

在第一个终端启动后端。请在启动服务前按需设置模型和来源配置。

```powershell
.venv/Scripts/python.exe -m uvicorn research_service.app:app --host 127.0.0.1 --port 8765
```

在第二个终端的仓库根目录启动网页，然后打开 <http://127.0.0.1:3100/>。

```powershell
pwsh -File scripts/start-next-ui.ps1 -BuildDir .next -Backend http://127.0.0.1:8765
```

后端健康检查在 <http://127.0.0.1:8765/health>，HTTP API 文档在 <http://127.0.0.1:8765/docs>。研究记录保存在本机 SQLite，默认文件为 `state/research.sqlite3`。可通过 `RESEARCH_DB` 指定其他文件。

## 配置模型和来源

在研究方案中选择 **Codex** 或 **API**。Codex 路线使用本机 ChatGPT 登录。后端目前接受 `codex-cli 0.153.4`、`0.172.0` 和 `0.173.0`，可通过 `codex --version` 核对。API 路线使用你配置的 OpenAI 兼容接口，供应商可能按 token 计费。

使用 API 时，将下面的 JSON 保存到 `work/model-config.local.json`，或将 `RESEARCH_MODEL_CONFIG` 指向你自己的配置文件。填写供应商的 HTTPS API 前缀和模型 ID，服务在前缀后追加 `/chat/completions`。通过启动后端的终端给 `api_key_env` 指定的环境变量注入密钥。[完整配置示例](examples/model-config.example.json)

```json
{
  "base_url": "https://api.example.com/v1",
  "model": "YOUR_MODEL_ID",
  "api_key_env": "RESEARCH_GATEWAY_API_KEY",
  "max_output_tokens": 4096
}
```

使用上面示例中的环境变量名称时，在启动后端的 PowerShell 终端中输入密钥。

```powershell
$env:RESEARCH_GATEWAY_API_KEY = Read-Host -MaskInput '模型 API Key'
```

在网页右上角打开 **设置 → 调研平台**，查看每个平台的配置、授权和能力检测。公开网页、arXiv、已知链接和你明确选择的本机资料，可以作为调研起点。部分社交、视频、专利与开发者平台依赖独立授权、适配器或免费额度。报告分别呈现已读取和已引用的资料。仅取得摘要、简介或元数据时，证据范围以实际读到的材料为准。[平台配置与能力说明](docs/native-platforms.md)

## 创建并查看报告

1. 新建研究，填写用途或问题，选择平台与深度。检查提纲、排除项和资料范围，再确认方案。
2. 在网页或插件任务页查看准备方案、收集资料和撰写报告的进度。界面按已记录的任务事件更新，首轮并发取证会显示已完成的小节数，补充取证会单独显示。阅读报告时可打开来源引用，核对证据和未覆盖的问题，也可追问现有报告或基于项目继续深入调研。
3. 按需导出 Markdown、HTML 或 PDF。详细和深度报告可以在正文小节嵌入匹配的来源图或有数据依据的对比图，HTML 和 PDF 保留通过校验的配图。

中文有效正文的最低要求为 **详细 3,000 字、每个实质性末级子题 300 字**，**深度 5,000 字、每个实质性末级子题 500 字**。目录、术语表、引文列表和重复句子不计入。深度模式还会围绕具体证据缺口规划有针对性的补搜。

详细档最多同时运行 5 个子题，深度档最多 8 个，实际并发取决于确认后的提纲和并发上限。Codex 路线可选择主笔模型和多个候选子题模型，由主笔按子题分配。最终汇总使用主笔模型。API 路线使用本机配置中的单一模型。

例如，可先用公开网页和 arXiv 对比两种柔性触觉传感方案，要求报告分别列出适用条件、公开证据以及仍缺少的实测数据。

## 本地 Codex 插件

插件引用本机 checkout 和 Python 环境。严格重建会验证上游提交、源码及依赖，并使用本机 uv 离线缓存。上面的联网安装会预先缓存锁定依赖，也可向重建命令传入 `--wheelhouse`，指定已准备好的离线 wheels 目录。

在仓库根目录运行以下命令，虚拟环境和 marketplace 输出使用新目录。

```powershell
$basePython = uv python find --system 3.12
if ($LASTEXITCODE) { throw '未找到 Python 3.12' }
New-Item -ItemType Directory -Force work | Out-Null
& $basePython scripts/rebuild_local.py --checkout . --python $basePython --venv work/plugin-venv
if ($LASTEXITCODE) { throw '严格环境重建失败' }
$pluginPython = (Resolve-Path -LiteralPath work/plugin-venv/Scripts/python.exe).Path
& $pluginPython scripts/install_local.py --checkout . --python $pluginPython --check-only
if ($LASTEXITCODE) { throw '插件环境校验失败' }
& $pluginPython scripts/install_local.py --checkout . --python $pluginPython --output work/marketplace
if ($LASTEXITCODE) { throw '本地 marketplace 生成失败' }

$marketplace = (Resolve-Path -LiteralPath work/marketplace).Path
Push-Location $env:TEMP
try {
    codex.exe plugin marketplace add $marketplace
    codex.exe plugin marketplace list
    codex.exe plugin add codex-research-local@research-codex-prepared --json
} finally {
    Pop-Location
}
```

安装后重启 Codex 并打开新会话，核对 Agent Researcher 和调研工具是否加载。在对话里说明调研主题、范围和预期交付形式，再确认方案。网页、插件和 API 在绑定同一本机数据库的情况下可查看相同记录。[插件升级与后端绑定](docs/plugin-upgrade.md)

## 验证与部署范围

准备依赖后，离线回归可在仓库根目录运行。

```powershell
New-Item -ItemType Directory -Force work | Out-Null
.venv/Scripts/python.exe scripts/verify.py --output work/verification.json
npm run typecheck --prefix frontend
```

离线检查覆盖草稿、来源范围、任务续跑、平台选择、报告结构及前端展示。实际模型接入与平台搜索由本机授权、网络和供应商能力决定。服务和前端以单用户回环地址运行，项目资料及本机凭据应留在各自的运行环境中。

项目基于 [GPT Researcher](https://github.com/assafelovic/gpt-researcher)，上游修订和补丁见 [upstream.lock.json](upstream.lock.json)，前端第三方许可见 [frontend/UPSTREAM-LICENSE](frontend/UPSTREAM-LICENSE)。本仓库尚未声明项目整体许可证。
