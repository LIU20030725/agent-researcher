# 原生来源配置

所有状态检查只读本地配置；ready_unverified 表示代码与配置可运行，不是已登录或连通验证。缺配置、权限拒绝和限流不会付费回退。

运行 `.venv/Scripts/python.exe -m research_service.launcher --check-dependencies` 只显示依赖版本，不启动服务、不写数据库、不联网。社交可选依赖在 `pyproject.toml` 的 social 组固定为 twscrape 0.21.1、yt-dlp 2026.11.23；PDF 使用既有 pypdf 7.1.1。此检查不会自动安装。

## 配置入口

- Google Patents：显式 `PATENTS_PUBLIC_ENABLED=1`；可选 `PATENTS_PUBLIC_PROXY` 仅使用用户已有代理。读取摘要及实际页面权利要求，不代表法律状态。
- EPO OPS：`RESEARCH_EPO_OPS_CONFIG` 指向用户自行管理的绝对 JSON 文件，字段示例：`{"enabled":false,"free_only":true,"free_account_confirmed":false,"consumer_key":"","consumer_secret":""}`。只有用户明确启用并确认免费账号才请求；不刷新令牌、不购买额度。
- X：`RESEARCH_X_ACCOUNTS_DB` 为用户自行准备的绝对 twscrape SQLite 文件，需有可用授权账号。不会扫描其他凭据、登录、轮换重试或导入浏览器凭据。每个操作选择一个可用账号，不保证不同操作始终同账号。
- YouTube：固定 yt-dlp 仅搜索与读取视频基础信息/简介。不会下载媒体、字幕、评论或读取 cookie。`RESEARCH_X_PROXY` / `RESEARCH_YOUTUBE_PROXY` 可选，仅已有无凭据 loopback HTTP 代理。
- GitHub：仓库、README、Issue 正文和本次仓库发现的首项 Release 使用匿名 REST。Discussion 单独要求 `RESEARCH_GITHUB_TOKEN_FILE` 指向用户准备的绝对纯文本 token 文件，只发给官方 GraphQL；未配置不阻断其他分项。没有自动凭据扫描或评论抓取。
- 指定政策、企业、统计、采购、行业站点是 `site_discovery`：通用搜索发现后验证域与实际读取 URL，不是站内原生检索或官方数据 API。固定域不能被覆盖。动态 company_ir / industry_associations / product_docs / other_government / local_statistics 在草稿 plan 中显式填写 `source_domains`，例如 `{"company_ir":["example.org"]}`，且该来源必须已选择。该字段进入固定方案、版本 CAS 及手动保护。高校机构库 university_ir 同样要求明确学术机构域；中科院机构库 cas_ir 默认 ir.cas.cn，可显式限定其他允许的机构域。域名格式检查不代表已核实机构所有权。国内/出版商网页发现只接收显式学术摘要/正文标记，不把普通 description 或页面导航当论文。

视频简介不等于看过视频；帖子仅是作者陈述。工具操作可能内部多次 HTTP，事件会标 `tool_operation_internal_http_unknown`，不伪称一次网络请求。PDF 只提取有文本层的有界页数，保留页码、遗漏与截断，不进行 OCR。

## MediaCrawler 四平台

`RESEARCH_MEDIACRAWLER_CONFIG` 指向绝对 JSON 文件。示例：

```json
{"enabled":false,"checkout":"H:/tools/MediaCrawler","python":"H:/tools/MediaCrawler/.venv/Scripts/python.exe","commit":"用户核实的40位提交SHA","sessions":{"bilibili":"H:/private/bilibili-session.json","douyin":"H:/private/douyin-session.json","xiaohongshu":"H:/private/xhs-session.json","zhihu":"H:/private/zhihu-session.json"}}
```

会话文件由用户自行准备，schema 为 `{"cookies":{},"local_storage":{},"user_agent":""}`。不会提取浏览器凭据，也不会自动登录或打开浏览器。配置检查要求显式源码 checkout 的 Git HEAD 与 commit 一致、已跟踪代码无修改；客户端依赖实际导入、签名能力及登录仅在显式执行时确认，配置通过不等于运行成功。缺某平台 session 只停该平台。

隔离子进程只调用官方客户端搜索首屏/单条详情方法，替换请求层以限定元数据路径、响应大小、请求数量并禁重试/代理轮换。不调用 bulk crawler main，不取视频/字幕/评论。抖音当前运行器不具备浏览器签名，配置预检固定为 unconfigured（browser_signing_unavailable），不伪造浏览器签名或回退旧适配器。本轮仅离线接口与控制边界验证，未安装/探测 MediaCrawler 平台会话。

客户端方法依据：[MediaCrawler 官方源码](https://github.com/NanmiCoder/MediaCrawler/tree/main/media_platform)。仅用户已确认的个人学习用途。


微信公众号采用 `site_discovery`，仅 `mp.weixin.qq.com/s/...` 或带公开文章参数的 `/s`。搜索结果需要再次通过实际文章路径验证；正文只读取 `#js_content`，不把搜索摘要、登录/验证码/删除提示当文章。图片仍走显式候选确认及本地缓存。不是微信原生搜索，也不保证全站覆盖；未读取评论或通过验证码。


已知 DOI 会由 Crossref 官方免费接口作题录核对（同任务 DOI 缓存），保存 `crossref_check`，不替换原始摘要、作者或日期，也不增加一条独立证据。限流停止该核对渠道。SEC 显式配置见 [native-sec.md](native-sec.md)，只对查询匹配的已配置公司读 submissions/companyfacts；其余查询仍明确为已选站点发现。

日期范围对每份新读及复用来源的明确发布日期执行筛选；明确范围外排除，未知日期保留并标记 unknown，月/年精度按区间相交处理。统计期间不冒充发布日期。地域作为研究约束保留，未实施关键词硬过滤，来源显示 not_evaluated，不声称已自动核实地域。
