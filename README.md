# Codex Research — 当前集成预览

完整范围以 `../search-research-plugin-plan/第一版方案.md` v0.10 为准。本项目尚未通过整体发布验收。当前运行应用快照见 `coordination/coding-status.json` 的 `latest_snapshot`；MCP 任务 ID 边界修复已单独提交，包装/文档工作不改变该运行应用。

使用真实 GPT Researcher 0.17.0 源码，固定提交见 `upstream.lock.json`；原版 `frontend/index.html` 未修改，通过附加控件接入同一 HTTP/SQLite 任务服务。Next.js 源码保留，但当前入口使用原版静态前端。

## 本地入口与启动

从项目根目录运行，Python 3.12+（已有环境验证为 3.12.11）：

```powershell
.venv/Scripts/python.exe -m uvicorn research_service.app:app --host 127.0.0.1 --port 8765
```

- 原版界面：[本地研究入口](http://127.0.0.1:8765/)。API 返回的 `view_url` 含持久任务 ID，可刷新或从历史恢复查看；查看不会重新发起研究。
- API 文档：[OpenAPI](http://127.0.0.1:8765/docs)；健康和构建标识：[health](http://127.0.0.1:8765/health)。
- 当前零预算验收任务：[打开既有任务](http://127.0.0.1:8765/?task_id=93a08fdf112e4586aa9756dfe0303a8a)。这是部分完成的零调用任务，不是来源或模型成功样本。

全新环境需要检出官方仓库到 `upstream/` 并固定 `ddd4db36208d9c8e49f3b2436efda97baecb5433`，不能静默切换到 main。依赖复现命令：

```powershell
# 已有 Windows CPython 3.12 与 uv 0.11.21；目标 venv 必须不存在
python scripts/rebuild_local.py --checkout . --venv work/verified-venv --python C:/工具/Python312/python.exe
python scripts/install_local.py --checkout . --python work/verified-venv/Scripts/python.exe --check-only
```

只运行基础服务可使用 `requirements.lock.txt`，但这不代表完整 GPTR 依赖已就绪。模型 worker 使用固定 GPTR planner/writer 和已保存证据检索器；不开放原生在线搜索、图片生成、付费 ASR 或未知检索器回退。

服务只监听 loopback。不要另起第二份服务占用 8765。修改配置后，应先完成或明确取消活动任务，再停止原服务并从配置所在的 PowerShell 进程重新启动；启动器同时校验构建哈希与 checkout/有效数据库的实例摘要；旧 health 缺少实例字段或身份不同也拒绝复用，不自动杀进程或换端口。默认数据库在所选 checkout 的 state/research.sqlite3；RESEARCH_DB 可显式覆盖，绝对路径直接使用，相对路径统一相对于 checkout 根目录（不是调用者当前目录）。health 只公开摘要，不返回原始路径或密钥；该摘要不是身份认证，也不证明模型、额度等其他配置相同。配置变化仍须按上述前提手动重启。

## HTTP 与 9 个 MCP 工具

界面、HTTP 和 MCP 共享同一 SQLite 数据库。MCP 通过已安装插件启动器连接本地服务；直接运行 `-m research_service.mcp_server` 则要求服务已运行。

| 工具 | 用途 |
|---|---|
| `create_research` | 创建任务，返回 ID、修订号和原版 UI 链接 |
| `get_research` | 读取任务状态、调用记录、证据及缺口 |
| `get_results` | 读取已保存结果，不触发检索 |
| `cancel_research` | 取消活动任务并保留已取得结果与未知调用 |
| `revise_research` | 追加条件；可明确指定来源和新增预算补搜 |
| `resume_research` | 按来源、报告或仅评估阶段显式恢复 |
| `list_research` | 最近更新的至多 100 条任务摘要 |
| `export_results` | 导出 JSON 或 Markdown |
| `get_source_status` | 检查配置状态；不验证真实可用性、不暴露密钥 |

HTTP 路由：`POST /api/research`、`GET /api/research`、`GET /api/research/{id}`、`POST .../{id}/cancel`、`POST .../{id}/revise`、`POST .../{id}/resume`、`GET .../{id}/export?format=json|markdown`、`GET /api/sources`、`GET /api/quota`。

需求字段包括用途、偏好、硬条件、排除项、目录、地区、语言、ISO 日期、来源专用查询词、本地文件和指定网页。日期匹配基于已取得的发布日期，不证明平台时间窗召回完整；缺日期仍是未知。地区/语言是需求与提示信息，不是已独立验证的来源过滤。

## 修订与按阶段恢复

普通修订复用资料并保存旧版本；明确传入 `supplemental_queries` 和 `additional_source_calls` 才补搜指定来源，本轮不能借用旧的剩余额度。重启后的未完成任务标为 `waiting_for_input`，不会自动重试。

| `resume_research` 模式 | 必须明确提供 | 行为 |
|---|---|---|
| `sources`（默认） | 来源查询和新增来源预算 | 对停止/中断任务发起新的来源请求，不启动模型 |
| `report` | `model_call_limit` | 复用已存资料，重新生成报告；不搜索，模型上限不得超过配置硬上限 |
| `assessment` | `model_call_limit` | 从同任务旧修订的可信报告/检查点仅补条件评估；报告正文不变、最多一次评估，不重新运行 GPTR 报告生成 |

报告模式也可处理 partial；仅评估还允许已有 completed 任务。仅评估的旧报告由服务自行从存储读取，不能通过请求中的 `report`、`prior_task` 或成功状态伪造。创建任务、修订及恢复请求的额外 JSON 字段会被拒绝；MCP 写入工具同样拒绝未知参数。

每次恢复使用新修订账本。此前未知调用与预留不退回、不覆盖；取消、超时或重启可恢复已完成报告的检查点，但评估仍可能未知。`fact_verified=false` 的条件结论是模型建议；引用结构合法不等于事实正确。`retrieval_coverage` 展示每轮候选纳入/遗漏和从未入选 ID，不等于全文已被每条提示使用。

## 原版基础报告控件（U02）

当前接通原版 Summary（`report_type=research_report`）和 Resource（`resource_report`），以及原界面的 15 项 `tone` 名称，默认 Objective。worker 将名称转换成上游 Tone 枚举，调用原 `write_report()` 模板路径；证据约束放在 role 中，不再整体替换类型模板。Resource 原模板本身未使用 tone，因此 role 也明确携带所选语气。默认仍不调用模型，所有写作共用原有 dispatcher/账本/预算。

原 `maxSearchResults` 控件映射到 `max_results=1..5`，含义为**每来源采集上限**。worker 全局候选上限另为至多 5 条，按相关性与跨来源选择并报告遗漏；它不等于每来源上限。两来源各1条的离线真实 worker 检查确认两条都进入写作请求。候选/提示覆盖仍不等于语义使用或事实核验。

`query_domains` 是最多10个裸域名，只约束网页来源，不是 `source_urls`。公开搜索发送 site 条件，Tavily发送 include_domains；搜索结果、指定网页读取和模型网页证据均做精确或点边界子域名检查，不能用 evil-example.com 匹配 example.com。既有 DNS 公网固定、TLS 和重定向限制仍有效；无匹配不会额外补搜。

原来源菜单是在线/local/hybrid 的选择预设，最终实际 `sources` 勾选值为准。本地仍需明确文件与根目录，不进入上游目录扫描或 embedding。原生外部 MCP、Azure 仍未接通受控完整流程；Deep 仅接入下述固定递归模式；Detailed 仅接入下述受控单子主题，完整 Detailed/Deep 是待完成范围，不是永久删除需求，也不因恢复基础控件而宣称完整回归。

## 用户本机模型配置（尚未真实验证）

配置样例：[model-config.example.json](examples/model-config.example.json)。它只保存环境变量名称，不保存密钥。样例中的 `/v1`、模型 ID 和预算都必须由用户核实后采用，不能直接视为已授权运行。

目前只知道用户指定网关 `https://token.x2robot.com:13033`；负责人此前无认证访问 `/v1/models` 得到 401。这个结果不能证明 `/v1` 是正确兼容前缀，也不能证明某模型支持生成。应用会在 `base_url` 后追加 `/chat/completions`，因此这里应填写核实后的 API 前缀，而非完整生成端点。模型 ID 需使用用户/提供方确认的精确标识；未经授权，不自动查询模型列表或尝试不同路径。

1. 在项目根目录将样例复制到被 Git 忽略的本地工作目录，编辑非秘密字段。

   ```powershell
   New-Item -ItemType Directory -Force -Path work | Out-Null
   Copy-Item -LiteralPath examples/model-config.example.json -Destination work/model-config.local.json
   notepad work/model-config.local.json
   ```

2. 在本次启动服务的 PowerShell 进程中，设置配置路径。若用户已经明确设置了 `api_key_env` 指向的环境变量，直接复用，不输出其内容。下面示例使用样例变量名；如果改了 JSON 中的名称，这里也要对应修改。

   ```powershell
   $env:RESEARCH_MODEL_CONFIG = (Resolve-Path -LiteralPath work/model-config.local.json).Path
   $researchEnteredKey = $false
   if (-not $env:RESEARCH_GATEWAY_API_KEY) {
       $researchSecureKey = Read-Host '输入此网关的 API Key（隐藏输入）' -AsSecureString
       $researchKeyBuffer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($researchSecureKey)
       try {
           $env:RESEARCH_GATEWAY_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($researchKeyBuffer)
           $researchEnteredKey = $true
       } finally {
           [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($researchKeyBuffer)
           $researchSecureKey.Dispose()
       }
   }
   ```

   不把明文密钥写进命令、配置文件、聊天、截图或报告。隐藏输入避免将密钥字面值放入命令历史；应用仍需在进程环境/内存中读取明文，环境变量不是加密保险箱。不要打印环境变量，不扫描用户目录、浏览器、无关应用或 Codex 登录凭据。已有本地密钥文件只在用户明确指定路径和读取授权后处理，本例不自动寻找或读取文件。

3. 确认无活动任务后，在同一 PowerShell 中启动服务，让子进程继承显式变量。已经运行的服务、其他终端或已打开的 Codex 进程不会自动继承新变量。

   ```powershell
   try {
       .venv/Scripts/python.exe -m uvicorn research_service.app:app --host 127.0.0.1 --port 8765
   } finally {
       if ($researchEnteredKey) {
           Remove-Item Env:RESEARCH_GATEWAY_API_KEY -ErrorAction SilentlyContinue
       }
   }
   ```

启动服务本身不调用模型。新任务默认 `generate_report=false`；只有用户明确启用报告或提交带模型预算的恢复请求才会尝试模型调用。先核实配置和小任务授权，再做真实最小生成；本次文档整理没有执行这些步骤，也没有调用网关。

模型硬上限：`max_model_calls` 为每修订最多调用数（1–10）；`max_output_tokens` 为每次输出上限（1–8192）；`max_total_input_bytes` 为全部序列化请求累计字节上限（1–500000），**不是输入 token 数**。样例数值不是费用授权。每次派发前先持久化未知预留，失败不重试；真实 usage 仅按供应商返回记录，网关金额仍未知。报告优先、评估使用剩余预算，预算不足保留报告和 unknown。多任务/多轮总预算需另外约定，不能把每修订上限当账户总消费上限。

## 来源配置、免费额度与读取深度

| 来源 | 当前行为与边界 |
|---|---|
| Bilibili Raw（新任务默认） | `BILIBILI_RAW_PYTHON` 必须指向用户明确选择、已装 `bilibili-api-python==17.4.2` 的解释器。准备签名、搜索、每条详情各占一次请求；搜索加两条详情需 4 次。无登录、Cookie 提取、字幕请求或自动 CLI 回退。新版搜索和详情各有真实适配器样本，服务预算有离线验证；不能据此宣称整条服务/UI live 已验收。|
| Bilibili CLI（显式 `cli`） | 保留 0.6.2 兼容路径；命令数不是内部 HTTP 请求数。Raw 可保留发布日期；视频时长可能是多分 P 总长，不是单集。|
| arXiv | 公开 Atom 摘要与日期样本已验证；同进程共享串行门和至少 3 秒间隔。摘要不等于全文；查询使用简短专用词。|
| 公开网页 | 指定 `source_urls` 跳过搜索。普通抓取验证公网 DNS 后固定数字 IP，保留 TLS 主机名验证，无自动重定向。显式 `RESEARCH_WEB_PROXY` 可引用既有无凭据 loopback HTTP 代理。固定搜索域 hostname CONNECT 是单独 opt-in Python 路径，未全局放开；真实探针收到 202 挑战，无搜索结果，不自动绕过。|
| Tavily Free | 显式 `web_backend=tavily`；需要 `TAVILY_API_KEY`、`TAVILY_ENABLED=1`、`TAVILY_FREE_ONLY=1`、`TAVILY_PAYGO_DISABLED_CONFIRMED=1`。每次 usage 检查 + basic 搜索占 2 个 HTTP 预留；搜索另预留 1 credit。只接受已知 Researcher 免费计划及零 PAYGO usage/limit；仅显式 `key.limit=null` 表示无密钥级上限。usage 不提供 PAYGO 开关，用户仍须确认账户已关闭按量付费。|
| YouTube | 显式 `YOUTUBE_API_KEY` 和 `YOUTUBE_FREE_ONLY=true`；保留独立搜索/普通调用额度及 LA 日期窗口。无视频下载、字幕或付费 ASR；真实账户未验证。|
| 专利 | 显式 `SERPAPI_API_KEY`、`PATENTS_ENABLED=1`、`PATENTS_FREE_ONLY=1`、`PATENTS_FREE_PLAN_CONFIRMED=1`；每次操作先核验免费账户，搜索加两详情共 6 HTTP/3 credit。真实免费账户未验收。|
| 本地 | `RESEARCH_LOCAL_ROOTS` 为授权绝对目录的 JSON 数组，`local_files` 逐个指定文件，不扫描目录。支持 txt/md/PDF 文字层，保留截断及行/页定位；无 OCR、远端额度或任意路径读取。模型 payload 排除绝对选择路径与 location 元数据。|
| X | 需要显式可用授权，目前未可用验收；不提取浏览器凭据。|

Tavily 活动许可会预留额度；未派发且过期的许可可释放，已派发/超时未知不返还。服务通过 SQLite 事务持久保存观察到的使用量高水位和本地预留，跨任务、独立实例及重启不能重复消费同一份剩余额度。这个数值不是实际由本应用发出的请求总数，也不是供应商当前余额。当前本地 Tavily 1000 / 专利 250 保守上限不会自动重置，可能提前阻止仍有免费额度的调用。保护不能控制其他客户端对同账户的消费。缺失、未知或耗尽时停止，没有付费回退。

## 插件安装与验证层级

新增 Windows 本地安装/重建入口 `scripts/install_local.py`，只为**已经准备好的目标 checkout**生成一个新的本地 marketplace 目录。它不克隆项目、不下载或安装依赖、不注册插件、不启动服务，不覆盖已有 checkout，也不复制 state、密钥或 .venv。原 `scripts/package_plugin.py` 仍是当前开发目录的便捷打包器，不是可迁移安装器。

先在目标 checkout 中按前面的锁文件步骤准备 Python 3.12+ 虚拟环境、目标项目 editable 安装和固定 upstream。然后显式检查与生成；可从任意 cwd 用绝对路径调用：

```powershell
$researchCheckout = 'D:\研究项目 Research Checkout'
$researchOutput = 'D:\Research Local Marketplace'
& 'C:\工具\Python312\python.exe' 'C:\源码\research-codex\scripts\install_local.py' --checkout $researchCheckout --check-only
& 'C:\工具\Python312\python.exe' 'C:\源码\research-codex\scripts\install_local.py' --checkout $researchCheckout --output $researchOutput
```

工具解释器本身只用标准库；目标解释器默认是目标 checkout 的 `.venv/Scripts/python.exe`，也可显式 `--python` 指向已准备好的虚拟环境。检查包括 Git 根目录、upstream 固定提交和 tracked clean 状态、Python 版本/venv、锁文件中的依赖版本、两个包实际解析路径及 saved retriever entry point。它不导入模型引擎进行生成，也不把元数据检查当完整引擎运行验收。失败输出可读原因，不自动安装或修复环境。

生成目录只包含 marketplace、插件 manifest/workflow/MCP 配置和 `local-install-record.json`。MCP 的 command 根据**目标**解释器生成，模块必须解析到**目标**checkout。从不同 cwd 运行不会依赖当前目录定位代码。移动 checkout 或换虚拟环境后必须重新准备并生成；它仍引用本地源码/环境，**不是独立可搬迁或离线自带依赖的发行包**。

完全相同的已有输出只返回 `unchanged`，不会改写文件。已有目录含修改或非预期内容则拒绝，使用新的输出路径重建；无 force 覆盖和删除分支。服务的研究数据库默认位于目标 checkout 的 state；显式 RESEARCH_DB 可覆盖数据库位置（相对路径按 checkout 根目录解析），不会因此搬迁模型账本。重新生成包不修改已有研究数据库或账本。生成失败可能保留新建的临时 staging 目录供检查，不递归清理未知路径。

确认要在当前 Codex 配置中安装此目标后，才手动执行：

```powershell
codex plugin marketplace add $researchOutput
codex plugin add codex-research-local@research-codex-local --json
codex plugin list --marketplace research-codex-local --json
```

目录使用同一 `research-codex-local` 名称；切换 checkout 前应明确处理旧安装和运行服务，不能同时启动多份占用 8765。安装脚本不自动改变已有 Codex 配置。卸载插件与删除研究数据分开：

```powershell
codex plugin remove codex-research-local@research-codex-local
codex plugin marketplace remove research-codex-local
```

以上卸载不停止服务、不删除 checkout/state/模型账本。默认保留全部研究数据；删除数据必须另行明确授权，本工具不提供删除数据命令。

离线 F15 验证在项目 work 下新建含中文/空格的 checkout、输出目录和不同 cwd，检查重复生成、拒绝修改过的输出、缺依赖、错误 upstream、state/模拟密钥文件不复制不改动。测试 venv 通过仅写在隔离 venv 的 `.pth` 共享已有依赖，避免第二次下载；没有改当前插件安装，也没有启动隔离服务。因此验证的是路径/重建/拒绝边界，不是新机器完整依赖安装或目标插件宿主 E2E。

当前默认用户和隔离配置均安装/刷新过；使用桌面 CLI `0.169.0-alpha.11.1` 验证，实际全局缓存 MCP 从无关 cwd 初始化并列出 9 个工具。**安装成功、stdio 成功、当前聊天动态发现、完整宿主 E2E 是不同层级**；后两项仍未证明。相关官方格式：[插件构建文档](https://developers.openai.com/plugins/build/plugins)。

## 当前证据与仍未验收事项

当前状态只看 `coordination/coding-status.json` 的 current 字段及 latest_snapshot；history_snapshots 为保留的历史，不代表现在仍待委派或重启。历史 `reports/coding-*`、`reports/testing-*`、`reports/acceptance-*` 不覆盖。

- Raw、评估、恢复、覆盖记录及 Tavily 已完成代码集成，不再处于委派等待。真实 GPTR 子进程与假模型测试是协议/预算证据，不是真实模型质量证据。
- 原版状态/历史点击与刷新已有负责人真实浏览器证据；整套最新界面和发布门槛仍由独立验收负责。
- 测试 026 的 7 项服务层检查通过，含实际 ASGI/SQLite、两个假模型 worker；覆盖持久化部分使用合成 worker 输出，不证明语义覆盖或真实模型效果。
- 当前源码稳定验收仍在进行；Tavily 最后额度重复预留 P1 已实现修复并有本方离线计数证据，独立复验结论以测试/验收报告为准。
- 仍需用户明确的模型地址前缀、模型 ID、密钥来源及预算，完成真实网关最小生成、研究质量和对比基准；不得凭文档样例自动调用。
- Tavily/YouTube/专利免费账户 live、X 授权、Raw 服务到 UI 的真实链路、当前聊天工具动态发现与宿主 E2E、各来源全文/字幕深度仍各有未验收边界。不能把部分来源或离线通过当完整计划完成。


## 来源关联与历史引用

F09 仅按保守规范化原链接、至少512非空白字符的已读正文/摘录精确匹配、或有原始 provider 字段依据的专利 family 分组，保留文档和引用；未分组也不证明独立性。JSON、模型上下文和界面列出判据与成员。

新修订在更新前保存完整文档、证据、报告、条件和分组到 revisions；按 revision_id 与 evidence_id 解析旧引用。缺失旧快照为 unknown，不能用当前文本补造。界面提供只读版本选择器，历史缺失字段不回退当前资料；历史查看禁用修改动作，切回当前版本后操作。JSON 导出完整任务全部版本，Markdown 导出所选版本报告。F09 独立034局部通过；本轮 UI 证据见 coding016，独立测试与真实页面验收待完成，Detailed/Deep 仍未完成。


新报告按当前标题/简介排除词、发布日期范围和网页域名范围确定性筛选，文档/引用/分组成员同步过滤；未知日期仍为候选，不宣称语义理解。排除记录与检索未选记录分开，原始资料和旧版本不删除。仅补评估保留历史报告原文并说明其可能引用当前排除资料；无模型报告逐项展示可读排除原因。本批证据 coding017，独立验证待完成。


## 受控 Detailed（单子主题）

`report_type=detailed_report`、`detailed_max_subtopics=1` 复用原版 DetailedReport 和 Subtopics 解析器，根/子研究者仅使用本修订已有候选资料，共用模型账本。正常有效输出实测7次调用；配置预算低于7时零模型调用明确失败，不自动提高默认预算或改用 Summary。条件评估只用剩余额度。Deep 仅支持下述固定递归模式，单章节不等于原默认完整验收。

阶段草稿单独保存为 `.draft.json`，不是完整报告、不能用于仅补评估，也不支持从中间节点续跑。中断后可只读查看草稿；重新运行需要新修订及明确预算。最终完整报告才进入原 `.report.json` 信任链。章节相似度使用本地关键词排名，禁止 embedding/新来源调用。代码/作者离线证据 coding018，独立验收待完成。


## 受控 Deep（固定递归范围）

`report_type=deep` 固定 `deep_depth=2`、`deep_breadth=1`、`deep_concurrency=1`；保留原算法第二层2个查询，根+3子研究者共用10次模型调用预算。预算小于10时零派发拒绝，不自动提高预算。原 Deep 递归、解析器和最终模板真实执行，仅在已采集、已过滤来源池内研究，不新增外网搜索；自动澄清回答不是用户确认。

learning 只有关联到当前可用来源的引用才参与后续上下文，仍为未核实的模型建议。独立 schema2 草稿绑定任务/修订/源快照/成功账本，可只读查看，不是完整报告或可自动续跑节点。节点失败立即停止派发并取消、等待兄弟；最后报告失败保留草稿与未知调用。作者14条实际算法离线边界验证见 coding020，独立测试待完成；不代表原默认更宽递归或真实报告质量已验收。

### 显式 YouTube 公开元数据路线

`youtube_backend=public` 选择无需 API key 的公开搜索 + oEmbed 元数据；默认 `official` 保留原免费配额 API，不自动切换。可显式设置 `YOUTUBE_PUBLIC_PROXY`，不继承系统代理，不自动使用任何端口。每次搜索、每条详情各在持久账本预留 1 次请求；超时或取消不退回预留，无重试。一次搜索和详情复用同一实例，详情只接受本次搜索返回的 ID；恢复必须显式给新查询/预算，不暗中重搜。公开元数据不代表读取字幕、音视频，发布日期与时长保持未知。配置状态仅为 unverified，不代表 live 验证。

### 显式公共专利路线

`patents_backend=public` 且服务端 `PATENTS_PUBLIC_ENABLED=1` 启用公共 Google Patents 搜索／详情；可设置 `PATENTS_PUBLIC_PROXY`，无系统代理继承或默认端口。默认 `serpapi` 仍保留已验证免费账户与每操作账户检查，不自动替换。公共搜索和每条详情各在持久账本预留 1 次请求，`last_request` 仅为诊断，不作额度账本。读取有边界的搜索摘要、详情摘要及可明确编号的 claims，不代表法律结论、完整专利族或附件全文。失败不重试、不退回未知请求预留，不进行付费兜底。UI 仅在后端声明支持后允许选择公开路线，主服务协调部署前不可用。

### X 实验性接入（默认禁用）

只有选择 `sources=["x"]` 且服务端显式设置 `X_ENABLED=1`、`TWITTER_AUTH_TOKEN`、`TWITTER_CT0`、`X_HELPER_PYTHON` 才尝试 X 路线。解释器须已存在并具有固定版本纯解析依赖；不自动安装、不调用 CLI/TwitterClient/auth.get_cookies、不读取浏览器凭据。状态 unverified 只说明配置存在，不证明登录有效。

首页准备、脚本准备、单页搜索、每条详情各在持久账本预留1次 HTTP；搜索前至少须有3次剩余预算。失败、401或取消不退回预留、不重试、不刷新 query ID、不隐式分页，不读取媒体或文章、不走付费兜底。恢复仅按用户显式新增查询及预算重新准备，不复用失效凭据或暗中重放未知调用。当前批次只有离线验证，未做真实 X 验证或主服务部署。

### 追加明确网页 URL

修订／来源恢复新增 `additional_source_urls`（每次最多5条）；旧 `source_urls` 只用于创建，误传给修订／恢复会被拒绝，不再静默忽略。原 UI 的“本轮新增网页 URL”与 MCP 使用相同字段。新增0预算仅保存待办，正预算只读取本轮接受的URL，不借历史余额；无需改 `web_backend`，指定URL仍走既有受控公共 fetch，不调用搜索。指定URL任务的单独 supplemental web query 因语义含糊被拒绝。

URL按既有规范去重（域名／默认端口／片段归一，路径与query保留），已有 page_text 或受限正文 text_excerpt，且有非空正文及格式有效的持久响应 SHA256，才按成功读取去重；重复队列项给出解释。初始已选但没有成功正文记录的URL，只有用户再次显式提交时才加入队列，标 `legacy_selected_unconfirmed`，旧预算不退回。每次派发前持久保存 URL、修订及 source_runs 索引。失败、未知、未派发可见；取消和重启不自动重试。

已有未完成追加列表时，`resume(mode="sources", additional_source_calls=N)` 只处理该列表未成功项；成功项不会重读，失败重试保留旧尝试并使用新预算。成功后清除旧错误。新增正文保留原始证据并应用原排除条件，原报告正文保留且标明尚未针对新增资料重生成；旧修订冻结不变。report/assessment 恢复不能同时携带新URL。此功能不执行宿主搜索，不证明宿主工具免费或完成发现记录协议。

### YouTube 失败诊断白名单

公开 YouTube 路线在既有单次请求失败时，将安全 `diagnostics` 保存到对应 `source_runs`：HTTP状态、受限规范MIME、已消费解码字节数及SHA256、body_complete，以及初始化／videoRenderer／consent／captcha结构布尔。无响应时状态与哈希未知；非200保持原有不读取正文策略。中断或超限时hash只针对已经消费的字节，结构检查只覆盖有界保留前缀，false不证明整页没有该结构。MIME参数和未知自定义类型不直接保存。

不保存原headers、HTML、标题、Cookie、visitor或查询token，不增加请求、重试、跳转、回退、字节上限或超时预算。诊断用于将来的失败归因；root060原失败响应缺失，原因仍未知，此改动不是该失败的修复证明。


### 宿主发现来源链（新任务）

`discovery_mode=host_discovered` 接受 Codex 宿主实际发现过程的有界声明 `host_discovery`：最多2次工具调用，每次最多10条候选，选中候选的规范化 URL 集合须等于 `source_urls`，且启用 web。记录查询、工具、实际可得的调用引用、候选排名与选择理由；引用不可得时使用 `host_attested` 和 `reference_kind=unavailable`，不得伪造回执。失败或未知搜索不能贡献选中候选。服务不执行宿主搜索，也不把声明认证成工具回执。

宿主调用数和插件读取预算分别记录；底层供应商 HTTP 次数未知时为 null，费用声明不是服务端账单认证，费用未知时技能不得自动搜索。插件对选中 URL 逐条预留预算并保存候选 ID、读取状态、文档及证据关联；片段只作发现元数据，不进入正文证据或模型输入。JSON 保留完整有界记录，Markdown 附不含片段的来源链摘要，原界面以折叠详情展示。旧后端缺少能力标记时界面拒绝提交该模式。

草稿修改保留来源链并更新版本/hash；历史及旧签名字段集合保持兼容。当前不支持在修订或恢复中提交新的宿主发现记录，会明确拒绝；普通 `additional_source_urls` 仍可使用并保留旧来源链，新 URL 不会被冒认为原宿主发现结果。


### 本地构建材料与严格安装校验

`requirements.lock.txt` / `requirements.gptr.lock.txt` 保留原精确版本格式；`requirements.build.lock.txt` 固定 setuptools 84.2.1 和 poetry-core 2.5.0。独立 `requirements.artifacts.lock.txt` 与 `requirements.build.artifacts.lock.txt` 保存缓存包索引给出的分发 SHA256，不把展开缓存或安装后文件摘要冒充原始 wheel/sdist 字节摘要。重建命令实际使用 `--require-hashes`，先安装固定构建工具，再以 `--no-build-isolation --no-deps` 安装依赖和两份 editable 源码；不修改锁定上游。

重建脚本始终离线，只使用已有 uv 缓存或显式 `--wheelhouse`；缓存缺失会失败，没有联网回退、解释器下载或全局安装。保留失败的新环境供检查，重试须选择新目录。产物仍依赖保留指定 checkout 和 venv，不是独立可搬迁发行包；验证范围为本机 Windows CPython 3.12，不承诺跨 OS 或位级可重现。

新环境的 `research-build-record.json` 记录项目/上游 commit、锁/源码/UI/构建脚本文件哈希、工具版本和安装后分发文件摘要。安装器核对全部精确版本、文件摘要及 editable 来源后，才生成现有五文件 marketplace；原四个生成文件哈希继续保留，记录新增构建材料关联。依赖改变、缺 hash、源码改变或无构建记录均拒绝，安装器自身仍不下载、不安装、不启动服务。记录是本地完整性证据，不是签名认证。

项目自己的许可证仍未指定；上游 LICENSE Apache 文本与包元数据 MIT 的冲突原样记录，不在此作法律判断。外部 Bili CLI / X helper 为条件依赖，其独立环境和传递依赖未统一锁定，不包含在这次重建闭环中。
