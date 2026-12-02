# 原生来源配置

打开平台目录时读取本地配置与已保存的检查结果。`ready_unverified` 表示本机具备运行条件，授权与连通状态仍待验证。缺配置、权限拒绝和限流时停止对应路线，不会付费回退。

在「设置 → 调研平台」选平台。若当前是 Codex 内嵌页，先点「在本机浏览器登录并授权」或「在本机网页连接」。在本机表单填写凭据后，查看「账号授权」和「能力检测」两栏。B 站、小红书和知乎的「检测并连接」先检查会话，通过后才保存。

## 使用常用浏览器连接

1. 在常用 Chrome 或 Edge 登录相应官网，停留在官网标签页，确认头像或账号菜单已出现。
2. 在官网标签按 **F12**。如顶部只显示「元素」，点击开发者工具工具栏的「+」或「»」，选择「应用程序（Application）」。
3. 在左侧展开「存储 → Cookie」，选择下表的站点。使用 Cookie 表格筛选框搜索字段名，在对应行双击「值（Value）」单元格，复制完整值。
4. 回到本机设置，在同名输入框粘贴值并提交。每一项取自同一次登录。成功后可关闭开发者工具。

| 平台 | 在 Cookie 树选择 | 填写字段 | 设置入口 |
| --- | --- | --- | --- |
| B 站 | `https://www.bilibili.com` | `SESSDATA` | 使用常用浏览器登录 |
| 小红书 | `https://www.xiaohongshu.com` | `web_session`、`a1` | 使用常用浏览器登录 |
| 知乎 | `https://www.zhihu.com` | `z_c0`、`d_c0` | 使用常用浏览器登录 |
| X | `https://x.com` | `auth_token`、`ct0` | 登录并授权 |

## 开发者授权与匿名来源

| 平台 | 操作 |
| --- | --- |
| GitHub Discussions | 点「登录并授权」，登录 GitHub 并创建有权读取目标仓库 Discussions 的个人访问令牌，将令牌填入表单。公开仓库、Issue、Release 可直接走匿名路线。 |
| EPO OPS | 注册并登录 EPO 开发者门户，在 Open Patent Services 创建应用。复制 Consumer Key 和 Consumer Secret，填写表单并确认使用免费额度。 |
| 抖音 | 网页自动搜索使用本机 OpenCLI 1.8.6 和已连接的 Chrome 扩展。在 Chrome 登录普通抖音账号，回到设置点击「检测平台能力」。已有开放平台授权也可继续使用官方接口。 |
| YouTube | 使用固定版本 yt-dlp 匿名搜索，并从同一视频的公开页面读取简介。在设置点「检测平台能力」，分别查看搜索和简介的结果。直连失败时可使用已获授权的本机 HTTP 代理，通过 `RESEARCH_YOUTUBE_PROXY` 明确配置。 |
| Google Patents | 公开检索可在平台设置启用。 |

## 重开与续期

表单中保存的会话和令牌会用 Windows 为当前账号加密，存入本项目的本机数据库。同一 Windows 账号打开同一项目数据库时会自动读取，关闭网页、插件或本机服务后仍可复用。成功检测的记录有效期为 24 小时，逾期可点击「检测平台能力」复检。平台会话到期、账号退出导致会话失效、撤销令牌时需更新授权。切换 Windows 用户、项目数据库或主动断开后，在新环境重新连接。

从研究方案内进入「配置」后，关闭设置可回到原平台选择器。未就绪或只能读取元数据的渠道会在开始前提示。任务固定确认时的渠道与配置版本，报告的来源覆盖分别显示执行范围、读取的资料与正文引用。

运行 `.venv/Scripts/python.exe -m research_service.launcher --check-dependencies` 只显示依赖版本，不启动服务、不写数据库、不联网。社交可选依赖在 `pyproject.toml` 的 social 组固定为 twscrape 0.21.1、yt-dlp 2026.11.23；PDF 使用既有 pypdf 7.1.1。此检查不会自动安装。

## 配置入口

- Google Patents：显式 `PATENTS_PUBLIC_ENABLED=1`；可选 `PATENTS_PUBLIC_PROXY` 仅使用用户已有代理。读取摘要及实际页面权利要求，不代表法律状态。
- EPO OPS：`RESEARCH_EPO_OPS_CONFIG` 指向用户自行管理的绝对 JSON 文件，字段示例：`{"enabled":false,"free_only":true,"free_account_confirmed":false,"consumer_key":"","consumer_secret":""}`。只有用户明确启用并确认免费账号才请求；不刷新令牌、不购买额度。
- X：也可通过 `RESEARCH_X_ACCOUNTS_DB` 明确指定已有可用授权账号的 twscrape SQLite。设置表单保存的会话优先使用，按账号范围访问。
- YouTube：固定 yt-dlp 负责搜索。简介用一次匿名 GET 读取已命中的公开视频页面，核对页面中的视频 ID 和非空简介。需要额外验证、视频受限或简介为空时，设置页会显示相应限制。`RESEARCH_X_PROXY` / `RESEARCH_YOUTUBE_PROXY` 可选，仅支持已有的无凭据本机 HTTP 代理。
- GitHub：仓库、README、Issue 正文和本次仓库发现的首项 Release 使用匿名 REST。Discussion 单独要求 `RESEARCH_GITHUB_TOKEN_FILE` 指向用户准备的绝对纯文本 token 文件，只发给官方 GraphQL；未配置不阻断其他分项。没有自动凭据扫描或评论抓取。
- 指定政策、企业、统计、采购、行业站点是 `site_discovery`：通用搜索发现后验证域与实际读取 URL，不是站内原生检索或官方数据 API。固定域不能被覆盖。动态 company_ir / industry_associations / product_docs / other_government / local_statistics 在草稿 plan 中显式填写 `source_domains`，例如 `{"company_ir":["example.org"]}`，且该来源必须已选择。该字段进入固定方案、版本 CAS 及手动保护。高校机构库 university_ir 同样要求明确学术机构域；中科院机构库 cas_ir 默认 ir.cas.cn，可显式限定其他允许的机构域。域名格式检查不代表已核实机构所有权。国内/出版商网页发现只接收显式学术摘要/正文标记，不把普通 description 或页面导航当论文。

视频简介不等于看过视频；帖子仅是作者陈述。工具操作可能内部多次 HTTP，事件会标 `tool_operation_internal_http_unknown`，不伪称一次网络请求。PDF 只提取有文本层的有界页数，保留页码、遗漏与截断，不进行 OCR。

## MediaCrawler 四平台

B 站、小红书和知乎可通过独立窗口登录。选择本机安装的 Edge 或 Chrome，再点击「登录」。B 站默认用 Edge 打开官网首页，请在页面右上角点击「登录」。在官网完成登录后保留窗口，回到设置点击「完成登录并检测」。服务只在用户点完成后验证该次独立窗口的站点会话，通过后加密保存。成功、取消、超时或服务退出会关闭独立窗口。官网在独立窗口要求额外验证时，可打开常用浏览器登录入口，按上表提交已登录会话。

已有专用会话 JSON 的用户可以展开导入选项，选择文件并点击「导入并检测」。界面只接收状态。登录检测对平台发出一次会话验证请求，不能证明搜索或读取已成功。失效后可重新登录或检测。断开会删除本机加密保存的会话。

手动配置仍可用于已有部署或其他支持的 MediaCrawler 平台：

`RESEARCH_MEDIACRAWLER_CONFIG` 指向绝对 JSON 文件。示例：

```json
{"enabled":false,"checkout":"H:/tools/MediaCrawler","python":"H:/tools/MediaCrawler/.venv/Scripts/python.exe","commit":"用户核实的40位提交SHA","sessions":{"bilibili":"H:/private/bilibili-session.json","douyin":"H:/private/douyin-session.json","xiaohongshu":"H:/private/xhs-session.json","zhihu":"H:/private/zhihu-session.json"}}
```

可导入用户主动提供的 MediaCrawler 专用会话，结构为 `{"cookies":{},"local_storage":{},"user_agent":""}`，其中 `cookies` 存放对应平台的会话，另两项可选。配置检查要求源码 checkout 的 Git HEAD 与 commit 一致、已跟踪代码无修改。客户端依赖和平台登录状态通过实际检测确认。每个平台独立管理会话。

隔离子进程可检查选定平台的会话、搜索首屏和读取单条详情。请求层对元数据路径、响应大小和请求次数设有上限。抖音使用单独配置的开放平台视频垂搜接口。

客户端方法依据：[MediaCrawler 官方源码](https://github.com/NanmiCoder/MediaCrawler/tree/main/media_platform)。仅用户已确认的个人学习用途。


微信公众号采用 `site_discovery`，仅 `mp.weixin.qq.com/s/...` 或带公开文章参数的 `/s`。搜索结果需要再次通过实际文章路径验证；正文只读取 `#js_content`，不把搜索摘要、登录/验证码/删除提示当文章。图片仍走显式候选确认及本地缓存。不是微信原生搜索，也不保证全站覆盖；未读取评论或通过验证码。


已知 DOI 会由 Crossref 官方免费接口作题录核对（同任务 DOI 缓存），保存 `crossref_check`，不替换原始摘要、作者或日期，也不增加一条独立证据。限流停止该核对渠道。SEC 显式配置见 [native-sec.md](native-sec.md)，只对查询匹配的已配置公司读 submissions/companyfacts；其余查询仍明确为已选站点发现。

日期范围对每份新读及复用来源的明确发布日期执行筛选；明确范围外排除，未知日期保留并标记 unknown，月/年精度按区间相交处理。统计期间不冒充发布日期。地域作为研究约束保留，未实施关键词硬过滤，来源显示 not_evaluated，不声称已自动核实地域。


## 抖音自动搜索

### 抖音公开索引

在调研方案勾选「抖音（公开索引）」即可按关键词检索抖音公开收录的视频，无需登录或安装浏览器扩展。Codex 模式使用实际返回的网页搜索结果，API 模式使用既有公开网页搜索。Agent 只保留抖音原视频地址和可用的索引摘要，同一视频的跟踪链接只计一次。报告标注「原页未核验」。收录范围与更新时间取决于索引。

### 抖音网页版关键词搜索

1. 需要本机 Node.js，可用 `npm install -g @jackwener/opencli@1.8.6` 安装 OpenCLI。下载并解压[该版本附带的浏览器扩展](https://github.com/jackwener/OpenCLI/releases/download/v1.8.6/opencli-extension-v1.0.22.zip)。在 `chrome://extensions` 打开「开发者模式」，点「加载已解压的扩展程序」，选择解压后的目录并保持 Chrome 运行。
2. 在同一个 Chrome 配置中打开 [抖音](https://www.douyin.com/) 并完成普通账号登录，再到 Agent Researcher「设置 → 调研平台 → 抖音」点击「检测平台能力」。若显示扩展未连接，打开 Chrome 扩展检查 OpenCLI 是否启用，然后重试检测。登录状态由 Chrome 保留，失效时在同一浏览器重新登录。
3. 在调研方案勾选抖音并开始。Agent 发起关键词搜索，读取首屏最多 5 条公开视频搜索卡片。卡片文字作为搜索摘要保留，报告可追溯到原视频链接。仅使用已选平台，遇到登录限制时按实际结果记录。

多个浏览器连接到 OpenCLI 时，Agent 使用 `opencli profile use` 选定的默认配置。保持该浏览器打开并登录抖音。每次搜索在任务专用标签页读取抖音站内「视频」搜索结果的公开卡片，结束后释放标签页。标签页打不开或卡片未加载时，Agent 最多另开一次标签页重试。检测通过需要实际返回卡片。若提示无法打开或接管标签页，这次检测未能核对登录和搜索。若提示未加载视频卡片，可在同一个浏览器查看抖音能否正常显示该关键词的「视频」结果。

已有可用的官方应用授权时，优先使用官方视频垂搜。网页搜索使用正常浏览器登录和页面展示的卡片，搜索调用按本机工具操作计数，具体浏览器 HTTP 数量未知。

### 抖音开放平台视频垂搜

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
