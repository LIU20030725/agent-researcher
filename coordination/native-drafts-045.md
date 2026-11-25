# 原生草稿实现批次 045

2026-11-25。用户要求继续补齐功能，代码由子 Agent 编写，root 协调验收；不让前端启动或桌面工具刷新阻塞独立实现。不重复已有真实调研。

基线：reports/development-baseline-044.md、平台附件 043。起始 HEAD 941da7c。历史脏文件保留，旧主服务/主数据库不变。

本批互斥所有权：
- native_drafts_backend：research_service/ 与 skills/research/，原生草稿持久化、版本冲突、手动选项保护、冻结确认及 HTTP/MCP。
- native_drafts_frontend：frontend/，草稿预览、保存恢复及确认入口；只构建，不启动服务。
- native_drafts_tests：tests/ 新增本批相关离线协议测试；临时 SQLite，拒绝外网及真实模型派发。
- root：本协调记录、代码审查及相关验证。

范围：先补现有不可变原生方案之前缺失的草稿链路。旧 native plan/hash/task 保持兼容。项目树、平台扩展、结构化层级提纲及完整浏览器验收仍分别跟踪，不能用本批通过代替全产品完成。

限制：3100 启动曾被自动审批策略拒绝，本批不换命令/端口绕过；桌面原生 MCP 工具是否激活仍未验证。离线协议测试不会称为真实研究成功。

## 草稿批次结果

- 后端 eece299；测试 ed9a009、9de3e68；前端 5f35fc3。
- 隔离 ASGI/SQLite 9组相关检查通过（零外网/零模型/零子进程）；前端 typecheck 与 .next-native 构建通过，BUILD_ID cAzOQpmOxbiOhkrNE431Y。浏览器未验证。
- 可操作源码入口：/native 草稿列表，/native/drafts/[id] 草稿预览；HTTP /api/native/drafts，MCP create/get/list/update/start_native_draft。运行服务尚未部署本批。

## 功能台账（持续更新，不代表全产品验收）

状态：未实现 / 已实现待验证 / 已验证（限注明范围） / 外部阻塞。

| 子功能 | 状态与范围 | 代码入口 |
|---|---|---|
| ① Codex对话整理/修订提纲并保存 | 已实现待验证：MCP新增草稿；桌面未激活 | mcp_server.py、skills/research/SKILL.md |
| ① 独立API网页对话生成/修订提纲 | 已验证隔离协议；网页构建中，真实API对话待验证 | native_chat.py、DraftConversation.tsx |
| ① 结构化层级提纲 | 已验证schema/旧hash兼容离线；递归页面待验证 | native_research.py、ResearchOutline.tsx |
| ① 实时预览、恢复、固定版本确认 | 已验证：隔离协议/构建；浏览器待验证 | native_drafts.py、DraftScreen.tsx |
| ② 深度/平台/时间/地域手选优先 | 已验证：CAS与MCP保护离线；页面待验证；平台当前web/arxiv | native_drafts.py、DraftScreen.tsx |
| ③ GPTR标准/详细/深入及真实进度 | 已验证：006/007b/008历史样本限定，不重复跑 | native_research.py、native_worker.py、NativeScreen.tsx |
| ③ 步骤快照回看 | 已实现待验证：真实事件分组及固定快照，构建通过 | NativeActivity.tsx、NativeScreen.tsx |
| ③ 取消 | 已验证：既有进程树离线/握手；保留成果 | owned_job.py、native_research.py |
| ③ 中断恢复/继续 | 已验证隔离协议/离线GPTR：保留资料创建新固定版本，非原进程断点恢复；页面待验证 | native_projects.py、native_worker.py |
| ③ 同任务暂停/恢复派发 | 前端067f551已实现且类型/状态离线检查通过，后端派发闸门验证中；取消后新任务继续不能替代 | native_research.py、native_worker.py、NativeScreen.tsx |
| ④ 分类、收藏、最近、全局搜索完整路径、根计数 | 已验证隔离协议，界面待验证 | native_projects.py、ProjectLibrary.tsx |
| ⑤ 根/子独立报告及同题版本 | 已验证隔离协议；精确task绑定，不改父报告 | native_projects.py |
| ⑤ 明确汇总并绑定子版本 | 已验证快照与真实GPTR离线写作消费；真实模型效果待验证 | native_projects.py、native_context.py、native_worker.py |
| ⑤ 子研究继承可修改范围、父证据出处 | 已验证隔离协议与离线GPTR消费；手选锁保留 | native_projects.py、native_context.py |
| ⑤ 返回恢复画布 | 已实现待验证：sessionStorage | ProjectScreen.tsx、ResearchMap.tsx |
| ⑥ 研究地图折叠/平移/缩放/报告联动 | 已实现待验证：真实节点接口，无静态假数据 | ResearchMap.tsx、ProjectScreen.tsx |
| ⑦ 网页/arXiv原生路由及内容范围 | 已验证：既有Codex/论文样本；API网页限流/超时外部阻塞 | native_worker.py、arxiv.py |
| ⑦ 国内论文知网/万方/维普/科技论文在线/机构库 | 已实现指定站点发现、题录/显式摘要/PDF文本层；原生站内搜索未实现，实时未测 | native_paper_routes.py、web.py |
| ⑦ OpenAlex | 已验证匿名basic Works题录/摘要协议及GPTR消费离线；实时连通未验证，全文/分页未实现 | openalex_public.py、native_worker.py |
| ⑦ IEEE/ACM/Springer/ScienceDirect | 已实现指定站点发现及公开摘要/PDF文本层；原生站内搜索未实现，实时未测 | native_paper_routes.py、web.py |
| ⑦ Google Patents / EPO OPS | 已验证原生adapter及GPTR消费离线；Google需显式启用，OPS需免费非付费账号配置；实时未测 | native_patents.py、native_worker.py |
| ⑦ Espacenet/CNIPA/WIPO | 原生接入未实现，登录/逐站能力缺口保留，不用其他平台代替 | native_platforms.py |
| ⑦ MediaCrawler B站/抖音/小红书/知乎 | 已实现显式MediaCrawler客户端及离线协议；实际checkout/依赖/会话外部阻塞，抖音签名不可用明确unconfigured | native_mediacrawler.py |
| ⑦ 微信公众号发现/读取 | 已实现公开文章发现/#js_content正文/失败状态；Web→GPTR离线通过，不是微信站内或全站搜索 | native_wechat.py、web.py |
| ⑦ X twscrape | 已集成并通过实装库假边界及GPTR消费；账号/网络未测 | native_x.py、native_social_tools.py |
| ⑦ YouTube yt-dlp基础信息 | 已集成并通过实装库假边界及GPTR消费；实时未测，禁下载/字幕/评论 | native_youtube.py、native_social_tools.py |
| ⑦ GitHub仓库/README | 已验证匿名REST协议及GPTR消费离线，实时连通未验证 | github_public.py、native_worker.py |
| ⑦ GitHub Issues/Discussions/Releases | 已实现并通过实际adapter/GPTR离线消费；Discussions需显式token，实时未测 | native_github_content.py、native_worker.py |
| ⑦ 企业披露/统计/政策/采购/行业产品：指定站点 | 26条site_discovery已集成并通过离线GPTR消费，不是站内检索或官方数据API | native_site_routes.py |
| ⑦ 官方统计/披露/采购数据API | 未实现API；044允许统计/采购指定站点路线，SEC官方免费接口仍待补 | native_site_routes.py、043清单 |
| ⑦ Crossref后台DOI核对 | 模块b1cf881离线验证通过，worker待集成；不新增正文/独立证据 | native_crossref.py |
| ⑦ 全范围registry/availability | 已实现52渠道清单与真实状态；未实现渠道明确not_implemented，全不可用不派模型 | native_platforms.py |
| ⑦ 凭据配置、失败与内容层级 | 已实现当前adapter显式配置及失败状态；匿名不读凭据、429停止；真实登录/限流逐站待验证 | native_worker.py及各适配器 |
| ⑧ 中文报告目录、真实来源引用 | 已实现待验证页面；既有样本语义有限检查 | NativeScreen.tsx、nativePresentation.ts |
| ⑧ 分层可折叠目录/阅读定位 | 已实现待验证：折叠、跳转、高亮及窄屏目录 | NativeReport.tsx |
| ⑧ 图片 | 已验证原生候选绑定/PNG缓存/私网防护离线；前端接入及构建通过，真实图片未测 | native_images.py、NativeSourceImages.tsx |
| ⑧ 表格 | 已实现markdown真实数据表格渲染，报告数据可靠性逐样本验证 | NativeReport.tsx |
| ⑧ 受控结构图 | 已验证flow/mindmap/architecture有限SVG渲染及来源约束离线；实际模型生成未测 | nativeDiagram.ts、native_worker.py |
| ⑧ HTML/PDF导出 | HTML实现且离线安全检查通过；152b028直接PDF中文/表格/引用/PNG离线检查通过，端点集成中；结构图仅HTML保留，实际浏览器未测 | nativeReport.ts、NativeReport.tsx |
| ⑨ MCP与HTTP共用服务 | 已验证既有native4独立SDK；新增draft MCP离线验证；桌面外部阻塞 | app.py、mcp_server.py |
| ⑨ 安装配置与桌面激活 | 已有源码/launcher；当前桌面旧工具，新工具未激活 | launcher.py、plugin元数据、skills/research |

## 当前下一模块所有权

沿用同三名子Agent：backend owns research_service/、skills/research/；frontend owns frontend/；tests owns tests/。项目研究树先对齐契约并实现真实持久数据，不等浏览器启动。root维护本台账及审查。只提交各自文件。


项目后端 b6330e6；测试 8a82c03、5a1d8f1：7组项目协议+9组草稿回归，真实上游GPTR/假外部边界消费检查6.8秒通过、零网络。前端项目地图构建中。下一模块：结构化层级提纲、独立API网页对话；仍三子Agent互斥所有权。

项目界面 8b81e4a：/native/projects 分类收藏最近搜索；/native/projects/[id] 地图/版本/子研究/重做/汇总。前端typecheck与优化build通过，BUILD_ID X3976ZvBf2dRfQ_ZWCvpe；未启动服务，交互待验证。


第三模块后端 e108fe4；测试5af64e4：9组API对话/层级提纲检查通过（假API+实际ASGI/SQLite），零外网、无研究启动；前端构建中。下一模块原生继续恢复、报告步骤回看/目录导出；后端随后统一平台registry与GitHub/OpenAlex分项接入，不把注册选项称为已可用。

第三模块前端65e1b06：API入口采用显式网页对话，Codex预览不附加聊天框；递归outline_tree与冻结方案渲染。typecheck/build通过，BUILD_ID NdjT2rNhqzrM6bJDMm6Dz。真实浏览器/API对话未验证。


继续研究测试7f15dd1、96ae192通过：实际ASGI/SQLite+真实GPTR假边界，原task/report/events不变，原provider/model保留，saved URL及aliases命中缓存不fetch；没有网络/真实模型。


恢复后端ef366cb；报告/继续前端6765ad8 typecheck/build通过，BUILD_ID Vgva6auzMySRwqCOIYE-Z。7bc7f8c实际markdown/DOMPurify/JSDOM导出检查通过，无server/新依赖。下一批平台分组选择、原生图片缓存、受控结构图。



平台后端c85ab13，573526c共11组离线检查通过（实际协议与GPTR消费、DOI去重、429任务级停止、未实现渠道不派发）。web/arxiv/github/openalex实现，不代表此刻网络可用；其余清单尚未原生接通。


图片/图解tests cc85c6e：后端5组与前端6组通过，0网络。后续平台并行ownership：native_drafts_tests独占新native_x.py/native_youtube.py/native_social_tools.py及相关tests，负责twscrape/yt-dlp；backend不得编辑这些文件直至handoff，继续其他research_service(专利/MediaCrawler/集成)；frontend独占frontend。

平台后续ownership扩展：frontend在图片build提交后独占新research_service/native_site_routes.py及对应新tests，负责043允许的指定站点网页发现纯路由（必须site_discovery标识，非平台原生搜索）；backend不得碰该文件直至handoff，负责集成/专利/MediaCrawler；social agent仍独占其3个新模块。社交依赖本地安装仅新增固定包（twscrape0.21.1/yt-dlp2026.11.23等），未升级既有GPTR/httpx/pydantic。

图片后端0b2cadd；平台/图片/结构图前端9ea2564。前端相关JSDOM安全回归、typecheck与优化build通过，BUILD_ID lK2ofIDBgdbXdwb3GMpb9；图文真实浏览器未验证。

讨论中设计约束（未批准布局重写）：项目research node与报告version/task及内部section身份分开；文章heading不创建研究child。将来双击报告内部图/文章章节联动仍待用户确认，当前只保留分离设计，不移植ReasonGraph/新增Claude依赖。
后续ownership：frontend独占scripts/package_plugin.py、scripts/install_local.py、.codex-plugin/plugin.json、plugins/源码副本及其新tests，核对新MCP/skills分发与排除敏感状态；不修改已安装cache、不杀宿主。backend保留research_service与skills/research、集中配置依赖说明；social agent继续GitHub分项模块。


新交付：social18517ac/cac47f2，5组实装库fake边界检查；专利b1ad72c，root独立执行patents4组+platforms11组通过，无网络；站点ed4f596(26条)8组纯路由检查；PDF f9e64ef 7组真实合成文档解析。后端当前按social→site→PDF接原生，随后MediaCrawler。GitHub内容分项由social agent新文件单独实现。


本批整合：182631c MediaCrawler接口；96d3f1d报告追问路由及GitHub回调修复；c24b522前端追问代理与取消来源域名清理；673c8ae实际ASGI/临时SQLite全工作台串联通过，5 held任务、2 fake模型、零真实网络/子进程。历史同plan双task导入独立版本、重复task幂等、跨node拒绝；真实GPTR假边界确认全平台不可用时明确summary仍可消费保存证据，不启动来源请求。

报告追问：276954f/c2da0f5/96d3f1d，API报告固定hash和来源快照，只回答/引用，不修改报告或派发研究；离线验证通过，浏览器及真实模型未测。打包3a03d01验证本地补丁commit/源码hash，当前审阅包为时间点快照，非已安装或独立可搬运发行包。

当前所有权/下一批：backend继续微信公众号公开文章专门解析及MediaCrawler签名状态；frontend核对直接PDF导出可实施路径（新增后端文件先协调）；tests只读核对官方数据API/专利剩余缺口及MediaCrawler协议。root维护台账。内部章节图新布局仍仅讨论，不实施。

公众号cd71688：root独立重跑相关Web/GPTR离线fixture通过，零网络；不代表实时公众号可读。PDF新模块复用现有PyMuPDF，中文/表格/引用/缓存PNG检查通过，接口仍集成中；结构图仅HTML保留，PDF如实提示。暂停/恢复同task派发闸门编码中。

当前剩余批次：backend同任务暂停/恢复与PDF受控子进程端点，随后集成Crossref/SEC；tests独占native_sec.py及docs/native-sec.md；frontend独占native_patent_routes.py补Espacenet/WIPO官方域发现边界。SEC需显式CIK映射和User-Agent，未配置仍保持既有指定站点路线；专利新闻/登录页不能冒充原文。
