# 原生来源配置

所有状态检查只读本地配置；ready_unverified 表示代码与配置可运行，不是已登录或连通验证。缺配置、权限拒绝和限流不会付费回退。

运行 `.venv/Scripts/python.exe -m research_service.launcher --check-dependencies` 只显示依赖版本，不启动服务、不写数据库、不联网。社交可选依赖在 `pyproject.toml` 的 social 组固定为 twscrape 0.21.1、yt-dlp 2026.11.23；PDF 使用既有 pypdf 7.1.1。此检查不会自动安装。

## 配置入口

- Google Patents：显式 `PATENTS_PUBLIC_ENABLED=1`；可选 `PATENTS_PUBLIC_PROXY` 仅使用用户已有代理。读取摘要及实际页面权利要求，不代表法律状态。
- EPO OPS：`RESEARCH_EPO_OPS_CONFIG` 指向用户自行管理的绝对 JSON 文件，字段示例：`{"enabled":false,"free_only":true,"free_account_confirmed":false,"consumer_key":"","consumer_secret":""}`。只有用户明确启用并确认免费账号才请求；不刷新令牌、不购买额度。
- X：`RESEARCH_X_ACCOUNTS_DB` 为用户自行准备的绝对 twscrape SQLite 文件，需有可用授权账号。不会扫描其他凭据、登录、轮换重试或导入浏览器凭据。每个操作选择一个可用账号，不保证不同操作始终同账号。
- YouTube：固定 yt-dlp 仅搜索与读取视频基础信息/简介。不会下载媒体、字幕、评论或读取 cookie。`RESEARCH_X_PROXY` / `RESEARCH_YOUTUBE_PROXY` 可选，仅已有无凭据 loopback HTTP 代理。
- GitHub：仓库、README、Issue 正文和本次仓库发现的首项 Release 使用匿名 REST。Discussion 单独要求 `RESEARCH_GITHUB_TOKEN_FILE` 指向用户准备的绝对纯文本 token 文件，只发给官方 GraphQL；未配置不阻断其他分项。没有自动凭据扫描或评论抓取。
- 指定政策、企业、统计、采购、行业站点是 `site_discovery`：通用搜索发现后验证域与实际读取 URL，不是站内原生检索或官方数据 API。固定域不能被覆盖。动态 company_ir / industry_associations / product_docs / other_government / local_statistics 在草稿 plan 中显式填写 `source_domains`，例如 `{"company_ir":["example.org"]}`，且该来源必须已选择。该字段进入固定方案、版本 CAS 及手动保护。

视频简介不等于看过视频；帖子仅是作者陈述。工具操作可能内部多次 HTTP，事件会标 `tool_operation_internal_http_unknown`，不伪称一次网络请求。PDF 只提取有文本层的有界页数，保留页码、遗漏与截断，不进行 OCR。

MediaCrawler 四平台尚在接入，当前 registry 的 not_implemented 不表示已连通；不得将旧 B站适配器或普通公开网页当作 MediaCrawler 成功。
