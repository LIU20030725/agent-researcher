# 050 引擎审查（第 1 轮，2026-11-26）

遵循 AGENTS、development-baseline-044 与 native-drafts-045；本批 root 分配覆盖旧所有权。仅离线作者验证，无服务启动、真实模型/来源调用、生产库或依赖修改。

| 范围 / 实际文件 | 实现与本轮证据 | 未关闭的 PRD 缺口 |
|---|---|---|
| native_worker.py（NativeSources 内嵌，无 native_sources.py） | 真 GPTR conduct/write、DetailedReport.run、DeepResearchSkill 接线；三模式 × 两 provider 的隔离 transport 生命周期均通过 | 真实模型语义/真实渠道效果不由 mock 证明 |
| native_codex.py / native_api.py | 固定模型路径，无 API 计费回退；API 截断已有拒绝，本轮修复过滤/工具终止部分响应被接受 | 真实 Codex app-server/API 配置及额度可用性未重测 |
| native_platforms.py / native_source_scope.py；native_{site,paper,patent}_routes.py；各 native_* adapter | availability 与已选来源记录；站点发现与直接接口区分；正文/摘要/视频元数据边界 | 不能将 IMPLEMENTED 或 ready_unverified 当站点实测；日期未知不证明满足范围，地域无自动事实核验 |
| native_dispatch.py / native_report_branches.py（本轮只读） | 暂停门控、任务/子题 ContextVar 归属与缓存接线存在 | 在途取消、持久片段和恢复跨文件需第二轮/交叉验证 |
| native_worker.py 报告校验 / 图表提示 | 引用必须命中已有来源或 alias；diagram 要求来源 URL；非空报告门控 | URL 提取对合法括号地址值得第二轮复现；来源链接存在不证明每条事实受支持；图表渲染属前端复验 |

## 先失败再修复

`work/audit050-engine-check.py` 使用 MockTransport、禁 socket/DNS、禁子进程。修复前 `content_filter` 携非空部分文本触发断言 `incomplete content_filter response accepted`（exit 1）。

修复 native_api.py：`content_filter` → `api_content_filtered`；`tool_calls/function_call` → `api_unexpected_tool_call`。保留失败粘性、无自动重试，诊断不携响应正文；正常返回补 `model_completed` 与 Codex 生命周期一致。

修复后作者检查：content_filter/tool_calls/function_call/length/stop 共 5 场景通过，每场景仅 1 次 mock HTTP；失败后的下一次调用不派发。`--lifecycle` 复用现有 case 函数（不运行写报告入口），实际 GPTR 标准/详细/深入 × Codex/API fake transport 共 6 场景通过，exit 0，网络尝试 0。上游日志的 `$0.0` 是禁用估算器遗留日志，不作真实账户费用结论。

命令：`.venv/Scripts/python work/audit050-engine-check.py`；追加 `--lifecycle` 检查三模式。没有生成新 HTML 大报告。

已通知 root：旧 API 测试依赖最后事件为 usage，需测试所有者按事件名获取；本 agent 不编辑 tests/。本轮作者通过不等于独立验收、UI/全平台通过。

## 第 2 轮（root 追加授权）

root 授权仅修 `tests/testing_phase1_api_provider.py` 的事件定位断言并检查完成事件。已改按 `model_usage` 取用量、检查仅 1 个末尾 `model_completed`；现有 16 项检查通过（直接调用 main，不写旧报告）。native_research 只在 model_started 增 model_calls、model_usage 收集用量；model_completed 仅保存事件/展示，不触发新请求、不增加次数。

报告括号链接先经真实 GPTR + fake source/model 复现：保存 `https://example.org/Tactile_sensor_(robotics)`，Markdown 与 diagram 均引用同一地址，旧 regex 截断右括号，最终误报 `report_missing_source_citations`（exit 1）。新增 `report_urls` 保留平衡括号，仅去除超出左括号数量的尾部 Markdown 右括号；仍对完整 URL 与已保存来源/alias 做精确集合比较，不按前缀放行。

`--citations` 修复后通过：真 GPTR 合法括号来源 + diagram URL，纯提取嵌套括号/伪造后缀/陌生 diagram URL，以及原有真实 GPTR missing/unknown citation 拒绝。图表 fixture 仅证明 URL 提取，不证明图表 JSON 结构或前端渲染。

部分成果边界：详细章节 writer 已返回章节但只发 completed progress，未产生 fragment；NativeActivity 已支持任意事件 markdown 快照，native_research 通用事件可保存，但最终 task.report 仅在 report 事件写入。已报 root 协调此缺口；不得把章节完成当整个报告完成。

root 授权后修复：`detailed_type` 可选 on_fragment 回调，默认不暴露未校验正文（保留旧分支测试安全契约）；worker 的回调只保留有已存引用且无陌生 URL 的章节，发 `research_branch_fragment(markdown, question, validation='pending_final_report', final_report=False)`，branch_id 沿真实上下文，sequence/time 由持久层赋值。无引用/陌生引用只发拒绝诊断，不含正文。终态和 task.report 不变，最终报告校验不删除历史阶段片段。

`--fragments` 在实际 GPTR 详细研究完成章节后让 fake model 结论失败：修复前断言“completed chapter lost”失败；修复后 replay worker 事件至实际 NativeResearch.run（仅进程边界 fake），临时 SQLite 回读保留准确 markdown/branch_id，task.status=failed、report=''，未冒充最终成功。另测陌生引用章节只有拒绝记录而无片段/泄漏地址。原有分支并发归属/默认不暴露 UNCHECKED_BODY 两项通过；三模式×provider 六项复验通过。标准/深入单次写作在返回前的流式保存仍未实现，此次只保完整返回的详细章节。

## 第 2 轮续查：平台与复用

`--platforms` 使用真实 OpenAlexPublic + MockTransport：同时选择 openalex/x/epo_ops/wipo，四者各有明确状态，只有 OpenAlex 发请求；空结果与没有开放摘要均不得生成最终报告；429 仅 1 次 mock HTTP，后续查询 source_skipped，无通用网页/其他 provider 回退。所有运行清空外部配置环境，未读取用户账号配置。

发现 arXiv 翻译失败前已发 source_started，错误增加来源次数。先复现“arxiv translation rejection counted as dispatched source request”，再把该事件移到翻译合法后、调用 adapter 前。修复后非法翻译 0 来源事件/0 网络；真实 Arxiv Atom adapter + MockTransport 正常查询的来源事件与 HTTP 请求逐一相等，正文仍标 abstract。

`--context` 复用既有实际 GPTR 上下文检查：父来源原文不重复读取，父报告仅上下文、不变成原始证据；仅用户提供资料且所选平台不可用时 0 source_started，保留未联机验证标记。真实 NativeDouyinOfficial + MockTransport 官方题录/关键词不变成可用正文。真实 NativeYouTube + fake tool runner（该适配器不是 HTTP 协议，未冒充 MockTransport 或 yt-dlp 实测）把 description、video_content_read=false、transcript_read=false 与“未读视频/字幕”约束送进 GPTR writer，详情读取 1 次后缓存复用；工具内部 HTTP 次数仍 unknown。

这批未修改平台清单、已选来源或付费路径；未断言全部站点可用。日期排除事件 source_excluded 的前端中文映射遗漏已通知 frontend agent，不改历史事件名称。

## 独立复验反馈修复

independent_backend_050 发现相邻 Markdown 链接 `[a](https://example.org/A_(B_(C)))[b](https://example.net/e)` 首 URL 吸入后续标记；已先追加作者断言复现失败，再改为扫描平衡括号并在首个多余闭括号处结束，而非仅删除尾部闭括号。精确白名单继续保留，引用检查通过。裸地址句末英文句号有 URL/标点歧义，本批不擅自删除真实地址字符。

同轮显式 `finish_reason='unexpected_vendor_reason'` 被接受已先复现，修复为 `api_unknown_finish_reason` 粘性失败、诊断仅 `other`、不重试。按 root 指示缺省/None 保留兼容，不声称确认完整性；新错误中文已交 frontend。作者 7 项结束状态检查（含 None 兼容）和既有 16 项 API 检查通过，等待独立复验，不改独立脚本。
