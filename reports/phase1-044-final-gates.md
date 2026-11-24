# 基线 044：第一阶段最终门槛矩阵

核对日期：2026-11-25。依据 [统一基线 044](development-baseline-044.md) 第 3、7、8、9、10 节及第一阶段交付行。**第一阶段尚未通过。** 本次仅审阅已有文件，未测试、调用模型/来源、操作服务或数据库。008 按 root 的在途状态处理，不提前列为通过。

`pass` 仅表示该行注明的范围；`partial` 表示存在分层证据但仍有缺口；`pending` 表示必要证据未完成。各报告所载源码哈希分别有效，不把历史通过自动提升为最终部署全量回归。

| 044 要求 / 第一阶段门槛 | 可复核证据 | 状态与边界 |
|---|---|---|
| 原生 GPTR 规划、动态查询、检索、综合、写作，非保存池汇总 | [worker](testing-phase1-worker.json) 的真实 upstream 方法 trace；[Codex 003](leader-native-phase1-live-003.json)、[API 006](leader-native-phase1-api-006.json)、[007b](leader-native-phase1-mcp-detailed-007b.json) | **pass，执行机制**。真实任务完成与报告质量分开；003 已知历史读取问题不抹去。 |
| Codex 单模型及原生搜索桥接 | [真实 transport](leader-native-phase1-transport.json)、[transport 回归](testing-phase1-transport.json)、003 | **pass，已测桥接**。原始 webSearch 结果绑定 URL，模型虚构 URL / 无原始结果拒绝；与当前桌面插件是否激活无关。 |
| 标准／详细／深入三个原生入口 | worker 两 provider 三模式；[nested](testing-phase1-nested.json)；003、007b | **partial**。Codex 标准、详细已有真实运行；deep 008 在途，语义待审。API 详细/deep 目前仅真实类离线外部 fixture。 |
| 保留模型 API 的提供商/模型/地址/服务端凭据，任务固定路径 | [API provider](testing-phase1-api-provider.json)、[API coordinator](testing-phase1-api-coordinator.json)、006 | **pass，API 标准＋arXiv 实测及离线契约**。006 task `6d9d4dcea6864f89afd66c2a2888ceaa` 完成；不扩大为 API 所有模式/所有来源实测。 |
| 无新增付费搜索、embedding、生图等隐藏回退 | 上述 worker/nested 的网络 guard；provider 错误锁、禁 search；真实任务 provider/事件记录 | **pass，已测路径与拒绝分支**。不表示账户永久免费或全机网络审计；允许用户模型 token/既有 Codex 用量。 |
| 对话形成提纲→用户确认固定方案→启动同一版本 | [API](testing-phase1-api.json)、[coordinator](testing-phase1-coordinator.json)、[MCP 007b 写链](leader-native-phase1-mcp-detailed-007b.json) | **partial**。协议 plan/hash/key 实际闭环；007b 是验证脚本提交提纲，并非真实用户对话＋页面确认验收。 |
| 双入口共用服务，Codex 场景不假定自动唤醒聊天 | [独立 MCP 只读](testing-phase1-mcp-stdio-readonly.json)、007b prepare/start/get＋SDK cleanup；[launcher](testing-phase1-launcher.json) | **partial**。独立 SDK 客户端已通，**不等于 Codex Desktop 当前工具已激活**；桌面实际调用待验。 |
| 网页／论文真实资源池，已选平台有记录 | 003 网页/Codex；006 arXiv；007b 22 篇摘要及事件；worker web/arxiv fixtures | **partial**。两类来源真实可用，但 **API 模式独立公开网页后端仅离线接线，未有成功实测**；不可宣称已经覆盖该组合。 |
| 实际读取层级、失败、限流、无资料不假成功 | [content](testing-phase1-content.json)、worker read_fail/来源失败诊断；006、007b来源范围 | **pass，已测内容边界**。验证码/合法短摘要/真实截断/无来源拒绝有回归；平台覆盖状态的浏览器呈现待验。 |
| 来源去重、代表内容升级、保留实际平台观察 | worker cross_channel/upgrade/no_downgrade；[abstract scope](testing-phase1-abstract-scope.json) | **pass，第一阶段 arXiv/URL 范围**。非 DOI 全生态去重或专利同族能力。 |
| 原始证据支持结论，区分定性、定量及不确定性 | [007b 独立语义复核](phase1-live-semantic-review-007b.json)；[跨章节证据](testing-phase1-report-integrity.json) | **partial**。旧 007 HySenSe 跨章节 P1 在 007b 样本限定关闭；不等于任意报告语义正确。 |
| 不把模型选段说成来源被截断，保留真实摘要和作者 | abstract scope：真实原生选择后恢复完整短摘要、8000/8001、长网页、原始作者/缺失值 | **partial**。8fddbcc / b19e346 离线通过；007b 原报告不改。最终运行中是否正确表述仍需后续报告审核，008 不提前通过。 |
| 报告默认中文、真实引用与基础可阅读结果 | 006、007b；report integrity 中文框架/代码块保护；[prompt scope](testing-phase1-prompt-scope.json) | **partial**。基础报告及引用已产出；最终中文标题/目录跳转/窄屏等浏览器未验。提示测试不能保证模型措辞。 |
| 真实进度事件持久化，不用模型伪造进度 | 006、007b events；coordinator 顺序事件；前端受控测试 | **partial**。服务记录有证据；最终页面实时更新/历史与实时区分待浏览器验收。 |
| 方案、事件、来源、报告持久化；重复确认不重复执行 | coordinator 临时 SQLite；API coordinator 配置指纹/旧 003 记录原样重放；007b 存档 | **pass，核心存储/幂等范围**。项目分支、版本汇总属于后续阶段，不能借此称其完成。 |
| 断线观察不重派发，进程中断不盲目重放 | [observer](testing-phase1-observer.json)、coordinator recover；007b 独立观察器与持久 launch intent | **pass，已测恢复分支**。失败未知 start 不自动重复；不声称所有操作系统异常均已实测。 |
| 取消停止新增派发、保留成果并清理资源 | [process](testing-phase1-process.json)、[process coordinator](testing-phase1-process-coordinator.json)、nested detailed/deep取消 | **partial**。真实 Python worker 与真实原生协程取消已验；**实际 Codex 模型/远端 HTTP 在途时的完整进程树终止尚无直接证据**。旧首次取消发生在模型零派发阶段。 |
| API 限流/超时/输出截断不误报完成，不自动扩大费用 | API provider 16 项：原始错误保留，429/timeout/length 空及非空均一次 HTTP，无自动回退；真实 004/005失败、006完成 | **pass，协议/分支范围**。最新非空截断修复是离线证据，不能改写旧任务运行版本。 |
| 中文前端有可运行构建 | [build 005](phase1-frontend-build-005.json)：exit 0，`WPB3Yp-a0xkhqKL-I5xfg` | **pass，仅构建**。**不是浏览器交互验收**；不能用 build 关闭上一组 UI 门槛。 |
| 完成后独立新会话验收，再推进第二阶段 | [独立验收](acceptance-phase1-independent.json)；会话 `01a20e9e-3a7c-7042-872c-c5d5d6fc8806` | **pending，最终冻结复验**。此前结论针对旧冻结，仍是未通过；开发者自测不能替代。 |

## 除四项既知门槛外，仍须明确处理的核心缺口

既知四项为：008 深入研究语义、真实 UI、桌面激活、最终独立验收。另有两项不能在最终交付中遗漏：

1. **API 模式公开网页后端的实际搜索→读取→报告链路**：006 只使用 arXiv。两 provider 共用模型/资料逻辑已离线验证，但 API 的独立网页搜索并非 Codex 原生搜索，不能借用 Codex 网页成功证明。应补免费来源验证或明确标为未验证能力，不默认为通过。
2. **模型已派发后的取消与完整资源清理**：目前已覆盖真实 Python worker、嵌套协程与错误锁；未直接证明活跃 Codex app-server 子进程/远端请求中的取消。可先以真实本机假模型子进程验证进程树与不再派发，不必为测试专门增加真实模型消耗。远端已发请求是否停止计费不能由本机退出保证。

API 详细/deep 的真实模型质量亦为显式未测组合：现有离线原生入口＋API 标准真实闭环支持结构兼容，不能宣称组合质量已验。若第一阶段验收标准要求两 provider 每个模式分别真实运行，应补验；若采用“模式兼容离线＋每 provider 至少一个真实闭环”，须在最终验收中明确此覆盖规则，不暗中把未测组合写成通过。

## 明确留待后续阶段的功能

044 第二阶段的国内外站点扩展、登录/额度逐站记录；第三阶段完整项目收藏/地图/父子研究/版本/明确汇总；第四阶段图文图表、完整目录/HTML/PDF及同题三方效果比较，均未被本矩阵宣告完成。它们不是补齐第一阶段核心闭环时必须顺带开发的项目，也不能从最终产品承诺中删去。

作者归因：应用由 core 编写，开发期测试由 tests 编写；真实调用和 MCP SDK 实测由 root 运行；007b语义复核及前端构建由对应审查角色提供。8d503bb曾包含core预暂存升级源码，保留历史归因，不改变独立测试性质。
