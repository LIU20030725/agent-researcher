# 原生来源配置

打开平台目录时读取本地配置与已保存的检查结果。`ready_unverified` 表示本机具备运行条件，授权与连通状态仍待验证。缺配置、权限拒绝和限流时停止对应路线，不会付费回退。

在「设置 → 调研平台」选择 GitHub、EPO OPS 或抖音，展开「登录并授权」。打开官方页面取得所需凭据，回到本机网页点「保存并验证授权」。Windows 为当前账号加密保存。Codex 插件的授权入口会打开本机网页填写凭据。仍可使用下文的后台文件配置。

保存后会使用固定样本检查，可在设置中再次点「检测平台能力」。账号授权、连接响应和不同读取能力分别显示，成功样本状态有效期为 24 小时。断开路线前需等待相关任务结束或明确停止任务。断开会移除通过表单保存的本地凭据。GitHub Discussion 断开后仍可使用公开匿名 REST。

从研究方案内进入「配置」后，关闭设置可回到原平台选择器。未就绪或只能读取元数据的渠道会在开始前提示。任务固定确认时的渠道与配置版本，报告的来源覆盖分别显示执行范围、读取的资料与正文引用。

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

在「设置 → 调研平台 → B 站」，可使用已登录的常用浏览器。按页面提示复制 B 站的 `SESSDATA` 值，在本机设置页点击「检测并连接 B 站」。服务验证通过后，才在本机加密保存会话。检测失败时保留现有授权。

B 站和小红书也可通过独立窗口登录。选择本机安装的 Edge 或 Chrome，再点击「登录」。B 站默认用 Edge 打开官网首页，请在页面右上角点击「登录」。在官网完成登录后保留窗口，回到设置点击「完成登录并检测」。仅在用户点击完成后，服务读取该次专用窗口的目标站所需会话字段，验证通过后写入 Windows 当前账号加密的凭据存储。登录窗口成功后关闭，取消、超时或服务退出也会关闭。

已有专用会话 JSON 的用户可以展开导入选项，选择文件并点击「导入并检测」。界面只接收状态。登录检测对平台发出一次会话验证请求，不能证明搜索或读取已成功。失效后可重新登录或检测。断开会删除本机加密保存的会话。

手动配置仍可用于已有部署或其他支持的 MediaCrawler 平台：

`RESEARCH_MEDIACRAWLER_CONFIG` 指向绝对 JSON 文件。示例：

```json
{"enabled":false,"checkout":"H:/tools/MediaCrawler","python":"H:/tools/MediaCrawler/.venv/Scripts/python.exe","commit":"用户核实的40位提交SHA","sessions":{"bilibili":"H:/private/bilibili-session.json","douyin":"H:/private/douyin-session.json","xiaohongshu":"H:/private/xhs-session.json","zhihu":"H:/private/zhihu-session.json"}}
```

可导入用户主动提供的 MediaCrawler 专用会话，结构为 `{"cookies":{},"local_storage":{},"user_agent":""}`，其中 `cookies` 存放对应平台的会话，另两项可选。配置检查要求源码 checkout 的 Git HEAD 与 commit 一致、已跟踪代码无修改。客户端依赖和平台登录状态通过实际检测确认。每个平台独立管理会话。

隔离子进程只调用所选 MediaCrawler 客户端搜索首屏/单条详情方法，替换请求层以限定元数据路径、响应大小、请求数量并禁重试/代理轮换。不调用 bulk crawler main，不取视频/字幕/评论。抖音当前运行器不具备浏览器签名，配置预检固定为 unconfigured（browser_signing_unavailable），不伪造浏览器签名或回退旧适配器。本轮仅离线接口与控制边界验证，未安装/探测 MediaCrawler 平台会话。

客户端方法依据：[MediaCrawler 官方源码](https://github.com/NanmiCoder/MediaCrawler/tree/main/media_platform)。仅用户已确认的个人学习用途。


微信公众号采用 `site_discovery`，仅 `mp.weixin.qq.com/s/...` 或带公开文章参数的 `/s`。搜索结果需要再次通过实际文章路径验证；正文只读取 `#js_content`，不把搜索摘要、登录/验证码/删除提示当文章。图片仍走显式候选确认及本地缓存。不是微信原生搜索，也不保证全站覆盖；未读取评论或通过验证码。


已知 DOI 会由 Crossref 官方免费接口作题录核对（同任务 DOI 缓存），保存 `crossref_check`，不替换原始摘要、作者或日期，也不增加一条独立证据。限流停止该核对渠道。SEC 显式配置见 [native-sec.md](native-sec.md)，只对查询匹配的已配置公司读 submissions/companyfacts；其余查询仍明确为已选站点发现。

日期范围对每份新读及复用来源的明确发布日期执行筛选；明确范围外排除，未知日期保留并标记 unknown，月/年精度按区间相交处理。统计期间不冒充发布日期。地域作为研究约束保留，未实施关键词硬过滤，来源显示 not_evaluated，不声称已自动核实地域。


## 抖音：官方视频垂搜与网页签名分开

2026-11-25 核对[抖音视频搜索官方文档](https://developer.open-douyin.com/docs/resource/zh-CN/dop/develop/openapi/douyin-search-capability/aweme-dy-video-search)：官方只读 `GET https://open.douyin.com/dy_open_api/v1/search/video/` 使用 `aweme.dy.video_search`（抖音视频垂搜对外）应用权限和 `client_token`，不是旧 `video.list` 的授权账号视频列表，也不是网页 `a_bogus` 签名。应先在[能力管理](https://developer.open-douyin.com/docs/resource/zh-CN/dop/ability/common-solution)核实应用获批范围及免费配额。文档存在不代表当前账号已授权或免费额度充足。

仅在用户已有获批应用、现成未过期 client token、该应用合法设备 ID，并确认免费配额及不会自动计费后，设置 `RESEARCH_DOUYIN_OFFICIAL_CONFIG` 指向本机绝对 JSON 路径：

```json
{"enabled":false,"app_id":"your-approved-app","approved_scopes":["aweme.dy.video_search"],"client_token_file":"H:/private/douyin-client-token.txt","device_id":"assigned-device-id","expires_at":"2026-11-25T12:00:00+08:00","free_quota_confirmed":false,"no_automatic_billing":true}
```

示例刻意不可执行：设备 ID 须是官方场景获得的有效正 Int64 十进制字符串；有效期与免费配额须据真实授权填写，不生成、猜测设备标识，不为测试开通应用/额度。配置不含 app secret；token 文件单独保存，不打包或在诊断中输出。这里只消费已准备的 client token，不执行授权码交换、自动刷新、购买额度。缺配置、权限拒绝、过期、限流或配额用尽即停止该路由，绝不退回网页签名或付费通路。

官方适配器只取首屏最多 5 条；请求前记一次真实 HTTP 操作。后续读取仅复用该查询已返回的标题、作者和时间等基础信息；`high_quality_text` 的公开契约未明确是作者简介，因此默认忽略该字段，不下载视频、字幕、评论。标题保持 `metadata` 线索，`content` 为空、`usable_body=false`，不能当作已读正文或作者简介。本批只有离线协议测试，实际应用权限和可用性未验证。

MediaCrawler 仓库的抖音客户端包含页面签名/网页网关参数逻辑；本机未发现 `RESEARCH_MEDIACRAWLER_CONFIG` 指定的已固定 checkout，故本次核对的是[项目当前公开源码](https://github.com/NanmiCoder/MediaCrawler/blob/main/media_platform/douyin/client.py)，不能称本机已安装版本验证。网页客户端保持 `browser_signing_unavailable`，直接子进程入口同样拒绝抖音网页执行；不会复刻签名、填充虚假网关签名头、导出浏览器状态或处理验证码。官方路由的显式配置独立于 MediaCrawler Cookie 文件。


OPS 专利读取先取摘要，再调用官方 `fulltext` availability；只对同一 docdb 公开号（包括 kind）明确声明可用的 `claims` / `description` 发起读取，每层最多一次。不同 A1/B1 或同族不替换。每层保留请求 URL、语言、claim/段落定位与截断、失败状态；缺一层不会伪称完整专利，图纸和法律状态仍未读取。401/429/免费额度耗尽停止后续请求，已读文本保留。正文说明依据 [OPS 3.2 官方参考指南 §3.1.2](https://link.epo.org/web/searching-for-patents/data/en-ops-v3.2-documentation-version-1.3.20.pdf) 和 [官方覆盖说明](https://www.epo.org/en/service-support/faq/searching-patents/open-patent-services/coverage/what-coverage-full-text)；availability 不等于取得正文，官方覆盖不代表每篇均可读。本批仅离线协议验证，无真实专利请求。


已选 WIPO/Espacenet 的草稿可附加用户主动选择的本地保存 HTML：上传字节而非服务器路径/远程抓取，URL、公开号与文内号必须一致。仅存提取文本及原文/提取文本 hash；摘要、权利要求按限额保存，CAS 修改/移除形成新版本，冻结后不受后续编辑影响。来源明确 `user_provided_publication_not_live_verified`，不是官方在线读取认证；只有真实可用正文才供 worker 离线消费。CNIPA/PDF 导入未据此扩展。

抖音官方视频垂搜是独立显式应用授权路线（见官方适配配置说明），不自动使用 MediaCrawler Cookie 或网页签名。默认仅标题、作者、时间、封面 URL 等元数据候选；平台提取关键词不作简介或正文，封面不自动抓取。只有这类元数据而无其他正文证据时研究会报无可用证据，不生成假成功报告。
