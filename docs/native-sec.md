# SEC 官方数据接口（本机显式配置）

`NativeSEC` 读取 SEC 免费公开 submissions / companyfacts JSON；无需 API key。不安装账号、不猜公司 CIK、不下载 ticker 全库或批量 ZIP、不写入 SEC，也不自动回退到付费服务。现有 `sec` 指定站点发现保持独立；缺配置只表示官方数据路线未配置，不能据此阻断网页发现。

## 配置

将 `RESEARCH_SEC_CONFIG` 设置为本机 JSON 文件的绝对路径。文件仅允许以下字段。请自行核对目标公司的十位 CIK，并填写实际使用者和联系邮箱；不要把下方合成示例直接用于真实请求。

```json
{
  "user_agent": "Your Research App your-contact@example.org",
  "companies": [
    {
      "cik": "0000000123",
      "name": "Synthetic Example Company",
      "queries": ["explicit company phrase", "明确公司名称"]
    }
  ]
}
```

CIK 必须是十位数字（包含前导零）。最多配置 30 个公司，每公司 1–20 个明确查询词；ASCII 名称按词边界匹配，中文按完整配置词组匹配。不匹配的研究查询不触发 SEC API。配置状态只返回已配置公司数量，不返回联系方式、路径或 User-Agent；User-Agent 仅作为固定 `data.sec.gov` 请求头。

## 可读范围

- `search(query, limit=3)`：最多处理 3 个匹配公司，读取每公司的 recent submissions，检查至多 1,000 条当前返回记录；总体最多返回 5 个指定表格类型的候选。没有历史分页、全站关键字搜索或公司自动发现。
- `fetch(original_id, query)`：只能读取该实例同一查询已发现的 filing；companyfacts 必须匹配 CIK，财务事实必须精确匹配 accession number。没有该申报的可用 XBRL 事实时返回 `no_content`，不会将题录升级为已读财报。
- 只保留标准、公司整体层级的 XBRL 数据；最多 400 个事实。每个事实保留 taxonomy、concept、unit、value、period_start、period_end、filed、form、fiscal_year / fiscal_period 和 accession。期间与提交日、不同货币和不同单位不得混用；不自动换算、聚合或选“最新正确值”。
- `read_depth=data_excerpt`、`content_kind=sec_xbrl_facts`、`full_report_read=false`。引用 URL 指向精确 filing 的官方 Archives 文档，`api_url` 指明实际数据来自 companyfacts；未读取财报 HTML 正文。保留 `filing_date` 与 `report_period`，避免将发布日期当统计期间。

## 请求与集成

官方数据与网站发现不是同一种访问方式。官方路线标记 `access_mode=official_data_api`，`native_search=false`（只查显式映射公司，不宣称全站原生关键字检索）。`companies_for(query)` 可供 worker 决定适用路线。

实例应在同一任务内复用。submissions JSON 上限 4 MB，companyfacts 上限 16 MB，单请求 25 秒，无跳转、重试或历史页加载；成功结果按 endpoint 缓存。请求在每实例串行执行、相隔至少 250 ms；这不是所有进程总请求量的保证，服务调度仍须遵守 SEC 按使用者总量的访问限制。401 / 403 / 429 会停止该实例后续 HTTP，不更换身份或代理。

`request_event` 在每次实际 HTTP 前以关键字参数调用，支持同步或异步函数：`operation`, `query`, `url`。异步回调可接同任务暂停闸门。缓存读取不产生新 HTTP 事件。

离线测试：`.venv/Scripts/python.exe tests/testing_native_sec.py`。测试采用合成公司数据与 HTTP MockTransport，不证明实际公司配置、网络连通或在线 SEC 可用性。

官方依据：[SEC EDGAR API 文档](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)、[SEC 开发者访问规则](https://www.sec.gov/about/developer-resources)。
