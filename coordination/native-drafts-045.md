# 原生草稿实现批次 045

2026-11-25。用户要求继续补齐功能，代码由子 Agent 编写，root 协调验收；不让前端启动或桌面工具刷新阻塞独立实现。不重复已有真实调研。

基线：reports/development-baseline-044.md、平台附件 043。起始 HEAD 941da7c。历史脏文件保留，旧主服务/主数据库不变。

本批互斥所有权：
- native_drafts_backend：research_service/ 与 skills/research/，原生草稿持久化、版本冲突、手动选项保护、冻结确认及 HTTP/MCP。
- native_drafts_frontend：frontend/，草稿预览、保存恢复及确认入口；只构建，不启动服务。
- native_drafts_tests：tests/ 新增本批相关离线协议测试；临时 SQLite，拒绝外网及真实模型派发。
- root：本协调记录、代码审查及相关验证。

范围：先补现有不可变原生方案之前缺失的草稿链路。旧 native plan/hash/task 保持兼容。项目树、平台扩展、结构化层级提纲及完整浏览器验收仍分别跟踪，不能用本批通过代替全产品完成。

限制：3100 启动曾被自动审批策略拒绝，本批不换命令/端口绕过；该草稿批次当时未验证桌面原生 MCP 激活；当前结果见⑨。离线协议测试不会称为真实研究成功。

## 草稿批次结果

- 后端 eece299；测试 ed9a009、9de3e68；前端 5f35fc3。
- 隔离 ASGI/SQLite 9组相关检查通过（零外网/零模型/零子进程）；前端 typecheck 与 .next-native 构建通过，BUILD_ID cAzOQpmOxbiOhkrNE431Y。浏览器未验证。
- 可操作源码入口：/native 草稿列表，/native/drafts/[id] 草稿预览；HTTP /api/native/drafts，MCP create/get/list/update/start_native_draft。运行服务尚未部署本批。

## 功能台账（持续更新，不代表全产品验收）

状态：未实现 / 已实现待验证 / 已验证（限注明范围） / 外部阻塞。

| 子功能 | 状态与范围 | 代码入口 |
|---|---|---|
| ① Codex对话整理/修订提纲并保存 | 已实现；桌面新聊天已发现草稿工具，实际对话整理、修订与写入链路待验 | mcp_server.py、skills/research/SKILL.md |
| ① 独立API网页对话生成/修订提纲 | 已验证隔离协议；网页构建中，真实API对话待验证 | native_chat.py、DraftConversation.tsx |
| ① 结构化层级提纲 | 已验证schema/旧hash兼容离线；递归页面待验证 | native_research.py、ResearchOutline.tsx |
| ① 实时预览、恢复、固定版本确认 | 已验证：隔离协议/构建；浏览器待验证 | native_drafts.py、DraftScreen.tsx |
| ② 深度/平台/时间/地域手选优先 | 已验证：CAS与MCP保护离线；页面待验证；平台当前web/arxiv | native_drafts.py、DraftScreen.tsx |
| ③ GPTR标准/详细/深入及真实进度 | 已验证：006/007b/008历史样本限定，不重复跑 | native_research.py、native_worker.py、NativeScreen.tsx |
| ③ 步骤快照回看 | 已实现待验证：真实事件分组及固定快照，构建通过 | NativeActivity.tsx、NativeScreen.tsx |
| ③ 取消 | 已验证：既有进程树离线/握手；保留成果 | owned_job.py、native_research.py |
| ③ 中断恢复/继续 | 已验证隔离协议/离线GPTR：保留资料创建新固定版本，非原进程断点恢复；页面待验证 | native_projects.py、native_worker.py |
| ③ 同任务暂停/恢复派发 | 6b468e5/067f551已实现且root独立离线复跑通过；同task恢复、在途收尾、重启interrupted，不等同取消后新任务 | native_research.py、native_worker.py、NativeScreen.tsx |
| ④ 分类、收藏、最近、全局搜索完整路径、根计数 | 已验证隔离协议，界面待验证 | native_projects.py、ProjectLibrary.tsx |
| ⑤ 根/子独立报告及同题版本 | 已验证隔离协议；精确task绑定，不改父报告 | native_projects.py |
| ⑤ 明确汇总并绑定子版本 | 已验证快照与真实GPTR离线写作消费；真实模型效果待验证 | native_projects.py、native_context.py、native_worker.py |
| ⑤ 子研究继承可修改范围、父证据出处 | 已验证隔离协议与离线GPTR消费；手选锁保留 | native_projects.py、native_context.py |
| ⑤ 返回恢复画布 | 已实现待验证：sessionStorage | ProjectScreen.tsx、ResearchMap.tsx |
| ⑥ 项目地图折叠/平移/缩放/报告联动 | f053ba5双击/Enter/阅读入口与返回状态；导航与类型检查通过，真实浏览器待验 | ResearchMap.tsx、ProjectScreen.tsx |
| ⑥ 单报告画布布局与章节联动 | f74af2f分栏、拖分隔、连续HTML正文、折叠、反向高亮与窄屏切换；结构离线检查通过，浏览器待验 | NativeReport.tsx、ReportStructureMap.tsx |
| ⑥ 确认提纲至实际问题至最终章节 | 4c337b2/1ffdb54独立分支身份和真实事件；并行同名隔离/任务级事件离线通过，详细及深入端到端待验 | native_report_branches.py、ReportBranches.tsx |
| ⑦ 网页/arXiv原生路由及内容范围 | 已验证：既有Codex/论文样本；API网页限流/超时外部阻塞 | native_worker.py、arxiv.py |
| ⑦ 国内论文知网/万方/维普/科技论文在线/机构库 | 已实现指定站点发现、题录/显式摘要/PDF文本层；原生站内搜索未实现，实时未测 | native_paper_routes.py、web.py |
| ⑦ OpenAlex | 已验证匿名basic Works题录/摘要协议及GPTR消费离线；实时连通未验证，全文/分页未实现 | openalex_public.py、native_worker.py |
| ⑦ IEEE/ACM/Springer/ScienceDirect | 已实现指定站点发现及公开摘要/PDF文本层；原生站内搜索未实现，实时未测 | native_paper_routes.py、web.py |
| ⑦ Google Patents / EPO OPS | Google摘要/权利要求及OPS已验证离线；OPS同公开号availability后读取可用权利要求/说明书，记录范围、出处、截断及配额；实时需免费账号配置 | native_patents.py、native_worker.py |
| ⑦ Espacenet/CNIPA/WIPO | Espacenet/WIPO支持用户已保存HTML导入草稿及冻结阅读，实站保存页面未测；网页自动检索受官方规则限制。CNIPA在线仍缺可验证接口 | native_patent_import.py、native_patent_routes.py |
| ⑦ MediaCrawler B站/抖音/小红书/知乎 | B站/小红书/知乎显式MediaCrawler及离线协议；真实checkout/会话待验证。抖音网页签名受阻，独立官方垂搜已实现并通过离线检查，需app权限/有效client_token/设备ID/免费配额；只保存候选基础元数据 | native_mediacrawler.py、native_douyin_official.py |
| ⑦ 微信公众号发现/读取 | 已实现公开文章发现/#js_content正文/失败状态；Web→GPTR离线通过，不是微信站内或全站搜索 | native_wechat.py、web.py |
| ⑦ X twscrape | 已集成并通过实装库假边界及GPTR消费；账号/网络未测 | native_x.py、native_social_tools.py |
| ⑦ YouTube yt-dlp基础信息 | 已集成并通过实装库假边界及GPTR消费；实时未测，禁下载/字幕/评论 | native_youtube.py、native_social_tools.py |
| ⑦ GitHub仓库/README | 已验证匿名REST协议及GPTR消费离线，实时连通未验证 | github_public.py、native_worker.py |
| ⑦ GitHub Issues/Discussions/Releases | 已实现并通过实际adapter/GPTR离线消费；Discussions需显式token，实时未测 | native_github_content.py、native_worker.py |
| ⑦ 企业披露/统计/政策/采购/行业产品：指定站点 | 26条site_discovery已集成并通过离线GPTR消费，不是站内检索或官方数据API | native_site_routes.py |
| ⑦ 官方统计/披露/采购数据API | SEC显式CIK官方submissions/companyfacts已实现且离线集成通过；其他统计/采购为044允许的指定站点路线，不冒充API | native_site_routes.py、043清单 |
| ⑦ Crossref后台DOI核对 | 8526035/df0997f真实GPTR假边界集成通过；不新增正文/独立证据 | native_crossref.py |
| ⑦ 全范围registry/availability | 已实现52渠道清单与真实状态；未实现渠道明确not_implemented，全不可用不派模型 | native_platforms.py |
| ⑦ 凭据配置、失败与内容层级 | 已实现当前adapter显式配置及失败状态；匿名不读凭据、429停止；真实登录/限流逐站待验证 | native_worker.py及各适配器 |
| ⑧ 中文报告目录、真实来源引用 | 已实现正文引用/已读区分及离线AST检查；真实浏览器待验证 | NativeScreen.tsx、nativePresentation.ts |
| ⑧ 分层可折叠目录/阅读定位 | 已实现待验证：折叠、跳转、高亮及窄屏目录 | NativeReport.tsx |
| ⑧ 图片 | 已验证原生候选绑定/PNG缓存/私网防护离线；前端接入及构建通过，真实图片未测 | native_images.py、NativeSourceImages.tsx |
| ⑧ 表格 | 已实现markdown真实数据表格渲染，报告数据可靠性逐样本验证 | NativeReport.tsx |
| ⑧ 受控结构图 | 已验证flow/mindmap/architecture有限SVG渲染及来源约束离线；实际模型生成未测 | nativeDiagram.ts、native_worker.py |
| ⑧ HTML/PDF导出 | HTML实现且离线安全检查通过；152b028/640d9f8直接PDF与端点通过ab17abb实际本机owned子进程/ASGI检查；1c8049f受控结构图已补且离线通过，实际浏览器未测 | nativeReport.ts、NativeReport.tsx |
| ⑨ MCP与HTTP共用服务 | 独立SDK握手列出38工具并读到项目；桌面重启后的新聊天发现草稿、项目、暂停/恢复、报告读取工具，并实际通过MCP只读查询现有项目 | app.py、mcp_server.py；桌面证据见下 |
| ⑨ 安装配置与桌面激活 | 已安装并启用0.2.0，旧marketplace条目已停用；Codex已重启，新聊天实际加载工具并读到两个已完成报告节点 | launcher.py、plugin元数据、skills/research；桌面证据见下 |

## 当前批次与所有权

- backend：research_service（除下述独占文件）、skills/research；8526035/f149aea已冻结；只读核对CNIPA具体阻塞，不改应用文件。
- frontend：frontend及native_pdf_export.py、新受控PDF图解helper；PDF图解1c8049f已补；最终构建通过，BUILD_ID JorJLvGqyZTlWExsdJ_jP；唯一源码审阅包已生成。不启动服务。
- tests：新增集成测试，隔离SQLite/实际GPTR假外部边界；不重复长调研。
- root：本台账、审查及必要独立复跑。历史脏文件/主服务/主库保留。

## 关键实现与验证索引

- 草稿eece299/5f35fc3；项目b6330e6/8b81e4a；API提纲e108fe4/65e1b06；恢复ef366cb/6765ad8。实际ASGI/SQLite和真实GPTR假边界通过，浏览器未测。
- 图片0b2cadd、结构图9ea2564；平台c85ab13、专利b1ad72c、社交18517ac/cac47f2；站点54d137b、论文48ff6fb、PDF读取c29e647、GitHub ff87418。各相关离线检查通过，非实时平台可用证明。
- MediaCrawler182631c/微信cd71688；真实checkout、登录及签名未验证，抖音明确browser_signing_unavailable。root独立公众号Web→GPTR离线检查通过。
- 报告追问276954f/c2da0f5/96d3f1d及代理c24b522；673c8ae隔离工作台串联：5 held任务/2 fake模型/零网络。历史同plan双task独立导入、同task幂等/跨node拒绝、summary复用证据无新source请求已验证。
- 暂停6b468e5/067f551：root独立复跑tests/testing_native_pause.py通过；API锁队列、Codex假RPC turn前、复合HTTP、同task恢复/取消/重启中断，零真实模型。
- PDF152b028/640d9f8；ab17abb实际ASGI+本机owned子进程中文/表格/引用/缓存PNG与超时/取消回收通过；结构图1c8049f及相关检查已补，非浏览器验证。
- 4941a5b正文引用AST区分已读/正文引用，不计参考清单/代码/图片；5fc1cdd数据摘录非全文。日期58a1760、Crossref b1cf881、SEC f6f53d8已由8526035整合并通过df0997f真实GPTR/MockTransport验证。
- 打包3a03d01：核对本地上游补丁HEAD/diff/hash；审阅包是源码时间点快照，非已安装/可搬运独立发行包。该历史审阅包生成时尚未激活桌面；当前结果见⑨。

## 明确保留

- 运行服务尚未部署本批；3100启动历史策略拒绝，不换命令/端口绕过。浏览器交互/真实账号/实时来源逐项未验证，不重跑008。
- 用户已确认045双层报告画布（19f6aeb，044第5/6节及report-canvas-demo-045.html）。研究节点、报告版本、章节及实际研究问题各有身份；按确认提纲→实际分支事件→最终HTML章节导航实现，不按标题猜归属。
- CNIPA专利系统、Espacenet/WIPO自动读取缺口保留；Espacenet/WIPO已接用户主动选择的保存HTML，须验证公开号/记录身份，未实测两站真实文件。统计/采购允许指定站点路线，不因缺API否定已有合法实现，也不宣称官方API已接通。

最终集成：df0997f 10次MockTransport HTTP与source_started一致，3保存来源；日期范围外DOI不发Crossref，未知保unknown；SEC提交日与统计期间分离；核对差异/429不覆盖原证据，复用保元数据且旧snapshot不变。823ad85仅PDF代理35s，f149aea MCP pause/resume拒未知参数。地域仅模型约束与not_evaluated，不称自动核实。

冻结应用代码f149aea；最终构建JorJLvGqyZTlWExsdJ_jP通过。审阅包work/plugin-review-freeze-f149aea-20261125（74文件，tree SHA256 492fc630ebc92bf89b2830876396a6e2bb9b0dd038b785217e82c9749b092979），对应json记录；source-review-only-not-installed，非运行部署或独立可安装发行物。应用/前端/skills/scripts tracked干净，仅原历史2份tracked修改保留。

CNIPA只读核对：官方2025-05-21答复要求免费注册登录检索/下载（https://www.cnipa.gov.cn/jact/front/mailpubdetail.do?sysid=12&transactId=494044）；2025-06-27 API咨询指向注册数据服务，未提供已验证检索API契约（https://www.cnipa.gov.cn/jact/front/mailpubdetail.do?sysid=12&transactId=496965）。因此在线适配仍未实现且缺认证/检索/详情契约，不是填配置即接通。自然人可注册；不称必须机构授权。官方导出本地导入仅候选后续，未冒充在线检索，未新增未确认产品流程。

本轮分工：backend负责OPS公开权利要求/说明书、adapter登记与真实研究分支事件；tests负责Espacenet/WIPO用户已保存HTML通过草稿固定引用；frontend负责抖音官方授权视频垂搜adapter、草稿入口与单报告画布。CNIPA在线仍缺接口契约；抖音媒体网页签名不可用与官方应用授权是独立状态。未部署，不重复长调研。

本轮已落地f57e5cd OPS可用全文分项、a8da5fa/ef1aee1/c3b20a0专利HTML草稿导入、04b6ced/69b6e02/a12c843抖音官方适配，以及9a376d9共用worker集成。root复跑相关三份脚本通过，零平台/模型请求。Espacenet规则 https://www.epo.org/en/service-support/ordering/fair-use 及PATENTSCOPE条款 https://www.wipo.int/en/web/patentscope/data/terms_patentscope 已核。抖音合同见docs/native-platforms.md。

045画布落地f053ba5/f74af2f/4c337b2/1ffdb54。根研究事件按任务级呈现；详细真实子题与深入实际派发问题有独立ID；深入缺可传递的递归父关系时归入任务根。完成后按当前版本HTML正文锚点渲染。结构、版本、同名并行与导航相关离线/类型检查通过；前端当批构建通过，最后状态标签小修通过类型及离线检查；实际窄屏/拖动/滚动及详细深入链路未跑。

045真实接入复核：前端ab1735e，生产目录frontend/.next-native，BUILD_ID U89VqsEEkB4LJRnMfJuX8；Next启动运行目录frontend，RESEARCH_UI_DIST_DIR=.next-native，RESEARCH_UI_BACKEND=http://127.0.0.1:8774，显式写操作需RESEARCH_UI_ALLOW_WRITES=1。当前新版隔离后端GET /health build_hash 0a8073eeb7465a35308ec6381b7ed76cedb1a097b787c3ea84aece01beca559e；GET /api/native/nodes/7cdbf14d86284b198083ffad37aa2357/tree确认新整理根含007b 049fe20b3daa4e5ebb5fc08526f8beb4、子含008 f8180ce55c4e427085b3463e4f6c27e9，008节点7558484ba4da44b09e4ce24daa372cd7。项目画布 /native/projects/7cdbf14d86284b198083ffad37aa2357；008 /native?task_id=f8180ce55c4e427085b3463e4f6c27e9&root_id=7cdbf14d86284b198083ffad37aa2357&node_id=7558484ba4da44b09e4ce24daa372cd7。无需再创建记录或运行模型。f6d8b88隔离ASGI+真实008快照DOM验证通过（4章节锚点、原报告/来源/事件未改）；浏览器由协调会话实测。

真实045阅读页优化524aa61：顶部短标题优先项目名，无项目名读保存H1，完整问题进可展开范围；去重复标题/导出说明，默认38/62分栏，表格局部横滚与打印宽度独立。真实008标题/章节/引用、007b六表DOM、类型与生产构建通过。新版frontend/.next-canvas045 BUILD_ID dvL7igYKopoKuIL5766RU。当前3100仍运行.next-native U89VqsEEkB4LJRnMfJuX8；由协调会话安排用户在frontend目录沿用npm run start、后端8774、写入配置1，仅切换RESEARCH_UI_DIST_DIR=.next-canvas045后验真实布局。

插件升级准备aadd39e/efc45ef：严格离线rebuild exit0、install_local exit0。可注册目录work/plugin-upgrade-020-final-20261125/marketplace，marketplace research-codex-prepared，插件codex-research-local 0.2.0；同父目录/venv，receipt固定efc45ef及202依赖。root复核清单77文件摘要匹配，MCP env仅RESEARCH_SERVICE_URL=http://127.0.0.1:8774及RESEARCH_DB=state/canvas-045-live.sqlite3（配置内绝对路径）；真实配置从TEMP启动launcher后SDK 38工具，get_native_node(tree=true)返回已知007b根/008子，零模型/来源/写操作。此段记录安装前的独立SDK验证；桌面结果见下。精确命令见docs/plugin-upgrade.md，已有记录为work/plugin-upgrade-020-final-20261125/marketplace/local-install-record.json。既有两个前端构建ID未变。

⑨ 桌面实测（2026-11-25）：旧`codex-research-local@research-codex-local`已停用，`codex-research-local@research-codex-prepared`已启用，桌面安装缓存为`C:/Users/liuchengji/.codex/plugins/cache/research-codex-prepared/codex-research-local/0.2.0`。退出重启Codex后，首次验证聊天`01a21186-e062-74f0-8c08-757417fd9ae4`因后端随桌面退出未完成MCP握手；在原`state/canvas-045-live.sqlite3`只读启动预检通过后，恢复`127.0.0.1:8774`（PID43228，session22166）。验证新聊天`01a21189-3411-7893-98b4-925d7c183321`实际调用`get_native_node(tree=true)`成功（工具记录`exec-12d505e9-9efe-4ec8-b91f-a0a5b2d2279e`），返回根`7cdbf14d86284b198083ffad37aa2357`和子`7558484ba4da44b09e4ce24daa372cd7`，均为第1版、completed、有报告；实际看见`create_native_draft`、`list_native_projects`、`pause_native_research`、`resume_native_research`、`get_native_research`等。主库`state/research.sqlite3`及隔离库重启前后SHA-256一致，未重新派发调研。38工具总数来自此前独立SDK，不作为桌面工具总数；本次桌面实测仅确认工具暴露和项目只读链路。3100布局仍单列待验。

2026-11-25 root实际浏览器已验Canvas045：短标题显示凝胶灵敏度与耐久性；1440宽默认38/62，键盘左/右调整36/38；点击核心结论/方案与依据定位，滚动正文后局限与来源反向高亮；390宽页面无横溢，表格容器302/内容640，实际横滚scrollLeft=338。桌面/手机截图reports/canvas-045-new-desktop.jpg与canvas-045-new-mobile.jpg。仅现有008报告阅读验证，未派发研究、模型或来源；未宣告全PRD通过。

Agent Researcher 0.2.1（2026-11-25）：品牌提交83d1af8，严格离线rebuild/install均exit0，work/plugin-brand-021/marketplace的78文件hash通过，正式cache已更新至research-codex-prepared/codex-research-local/0.2.1。root CUA实见详情AR图标、中文简介、0.2.1，输入框＋菜单可选择并显示Agent Researcher标签；8774由root恢复（session37505/PID35316），沿用canvas-045-live.sqlite3。plugin_brand_package随后仅从正式cache .mcp.json启动SDK stdio（子进程cwd为TEMP），一次get_native_node(tree=true)成功返回既有根7cdbf14d86284b198083ffad37aa2357、子7558484ba4da44b09e4ce24daa372cd7及007b/008任务ID，原始返回存work/plugin-brand-021/installed-node-read.json。该SDK验证无模型/来源派发、无研究写入、未启停后端；菜单证据归root，SDK证据归本子agent，不扩大为全产品验收。

画布入口修复批（2026-11-26）：root部署8774（session83559，build 2b25fbb…），以CAS将既有草稿6fc2f7d592db4d06bd713f78c1c54350绑定根cced174b68314777a643e96c4eb1b1b0，未重派发研究。插件0.2.2已正式安装；本子agent从正式cache进行3次SDK只读GET，节点/草稿v1、plan/hash及launch=null一致，detail/draft返回3100的project_canvas链接（work/plugin-canvas-022/installed-sdk-check.json）。root实际部署047（session43864），736宽项目图、嵌入方案及提纲/来源展开验证成功；报告左右并排但章节裁剪。frontend补丁3e6ec95及.next-canvas048构建exit0归作者证据，BUILD_ID D9F9960w86I1LOWZkvZbj；root停止047后，同端口npm start启动048被自动审批审查拒绝（blocked by policy），未绕过，当前3100停止。已向用户提供完整手动048启动命令等待Ready；048最终CUA未验，不宣告最终通过。

2026-11-26 独立前端复核（canvas_acceptance）：启动入口05cdc87/2f21e69默认明确.next-canvas049与8774，校验画布路由/BUILD_ID，端口占用只读比对所选build manifest且不杀进程；启动前health须ok。真实ProjectScreen的隔离JSDOM检查复现刷新导致未保存草稿卸载，2f21e69修复刷新/轮询替换及DraftScreen内部Next链接防护，保留同页hash、新窗口、修饰键和外链语义；同名章节、折叠、150–400px窄栏状态切换及现有导航pure检查通过（work/check-canvas-049.cjs），不是实际浏览器布局验收。最终源码2f21e69+b5c7e17，typecheck及最终build session64262 exit0，.next-canvas049 BUILD_ID r5twq5ByXuir5lOezCBlr（work/canvas049-build.log）；旧048未覆盖，未启停服务。root已告用户先停旧3100再手动运行唯一启动脚本，049实际页面/章节跳转仍待CUA；插件0.2.3与真实MCP只读证据归root/entry_acceptance，不在本子agent前端检查范围。

2026-11-26 root实际049 CUA补验（本段按root提供的操作证据记录，非canvas_acceptance独立点击）：用户手动启动后，r5twq5ByXuir5lOezCBlr版本manifest与项目路由均200、标题Agent Researcher。736宽关节电机项目图/方案并排，提纲及来源展开保持原URL，未开始节点双击保留方案；既有GelSight子节点双击进入正确008 task/root/node。章节“方案与依据”点击定位offset20且选中正确；Home分栏至左169.75px，节点均在栏内、字号14px，折叠/展开恢复；390宽点击图节点切到正文、offset20且页面无横溢。736报告表格实际向右滚动scrollLeft274/client366/full640；返回正确root/node，console errors为空。真实草稿保持v1/原hash/launch=null，未启动研究。截图reports/canvas049-project-live.png、reports/canvas049-report-live.png；当前保留关节电机项目。上述为root实际浏览器路径验收，独立JSDOM/pure检查仍按上一段分开归因，不扩大为全部功能或平台实测通过。
